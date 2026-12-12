import copy
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from config.calibration import tube_reading
from engine.service import ExperimentEngine


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = patch.dict(os.environ, AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S="0")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.engine = ExperimentEngine(Path(self.folder.name), simulate=True)
        self.engine.invoke("runze", "connect", kwargs={"port": "simulation"})
        self.call(
            "save",
            equipment=dict(capacity_ml=25, division_ml=0.1, tolerance_percent=5),
            notes="test",
        )

    def tearDown(self):
        if self.engine.runze.connected:
            self.engine.close()

    def call(self, operation, **kwargs):
        return self.engine.invoke("engine", "calibration_" + operation, kwargs=kwargs)

    def prepare(self, kind="syringe", source_port=7):
        return self.call(
            "prepare",
            kind=kind,
            source_port=source_port,
            rpm=75,
            aspiration_rpm=10,
            confirmed=True,
        )

    def collect(self, *, measured=None, verification=False):
        data = self.call("run", confirmed=True, verification=verification)
        run = data["runs"][-1]
        return self.call(
            "record",
            run_id=run["id"],
            initial_ml=0,
            final_ml=run["simulated_reading_ml"] if measured is None else measured,
        )

    def proposal(self):
        self.prepare()
        for _ in range(3):
            self.collect()
        return self.call("propose")

    def test_verified_correction_changes_future_commands_and_survives_restart(self):
        old_revision = self.engine.experiment.source_configuration.revision
        self.proposal()
        with self.assertRaisesRegex(ValueError, "verification"):
            self.call("activate")
        self.assertEqual(self.engine.runze.syringe_capacity_ml, 5)
        data = self.collect(verification=True)
        check = data["runs"][-1]
        self.assertGreater(check["steps"], 12000)
        self.assertLess(abs(check["error_percent"]), 0.01)
        self.assertEqual(self.engine.runze.syringe_capacity_ml, 5)
        data = self.call("activate")
        self.assertAlmostEqual(data["active_capacity_ml"], 4.85)
        self.assertGreater(
            self.engine.experiment.source_configuration.revision, old_revision
        )
        with self.assertRaisesRegex(ValueError, "Finish calibration"):
            self.engine.invoke("engine", "run_queue", kwargs={"plans": ()})
        self.call("finish", confirmed=True)
        self.engine.close()
        self.engine = ExperimentEngine(Path(self.folder.name), simulate=True)
        self.engine.invoke("runze", "connect", kwargs={"port": "simulation"})
        self.assertAlmostEqual(self.engine.runze.syringe_capacity_ml, 4.85)
        self.assertFalse(self.call("profile")["restore_required"])

    def test_failed_verification_never_activates_and_latest_result_matters(self):
        self.proposal()
        self.collect(verification=True)
        self.collect(verification=True, measured=8)
        with self.assertRaisesRegex(ValueError, "verification"):
            self.call("activate")
        self.assertEqual(self.engine.runze.syringe_capacity_ml, 5)
        self.assertFalse((Path(self.folder.name) / "instrument-profile.json").exists())

    def test_active_evidence_survives_tolerance_change(self):
        self.proposal()
        run = self.collect(verification=True)["runs"][-1]
        self.call("activate")
        self.call(
            "save",
            equipment=dict(capacity_ml=25, division_ml=0.1, tolerance_percent=4),
            notes="",
        )
        with self.assertRaisesRegex(ValueError, "active correction"):
            self.call("exclude", run_id=run["id"])

    def test_interrupted_repeat_supersedes_a_pass(self):
        self.proposal()
        self.collect(verification=True)
        self.engine.runze._syringe.fail_next = True
        with self.assertRaises(RuntimeError):
            self.call("run", confirmed=True, verification=True)
        self.engine.invoke("engine", "reset_stopped_simulation")
        with self.assertRaisesRegex(ValueError, "fresh verification"):
            self.call("activate")

    def test_interruption_restores_scale_and_requires_physical_recovery(self):
        self.proposal()
        self.engine.runze._syringe.fail_next = True
        with self.assertRaisesRegex(RuntimeError, "partial movement"):
            self.call("run", confirmed=True, verification=True)
        self.assertEqual(self.engine.runze.syringe_capacity_ml, 5)
        self.assertEqual(
            self.engine.experiment.snapshot.workflow_phase, "recovery_required"
        )
        data = self.call("profile")
        self.assertEqual(data["runs"][-1]["status"], "interrupted")
        self.assertTrue(data["restore_required"])
        with self.assertRaisesRegex(ValueError, "recovery"):
            self.call("run", confirmed=True)

    def test_route_collection_rounds_each_small_dose_independently(self):
        self.prepare(kind="route", source_port=6)
        pump = self.engine.runze
        with patch.object(
            pump,
            "transfer_liquid_to_route_with_common_line_strokes",
            wraps=pump.transfer_liquid_to_route_with_common_line_strokes,
        ) as move:
            run = self.call("run", requested_ml=10, dose_count=17, confirmed=True)[
                "runs"
            ][-1]
        self.assertEqual(move.call_count, 17)
        self.assertEqual(run["steps"], 17 * round(12000 / 17))
        reading = self.call("record", run_id=run["id"], initial_ml=0, final_ml=9.7)[
            "runs"
        ][-1]
        self.assertAlmostEqual(reading["mean_dose_ml"], 9.7 / 17)

    def test_route_check_cannot_be_used_as_syringe_calibration(self):
        self.prepare(kind="route", source_port=6)
        for _ in range(3):
            self.collect()
        with self.assertRaisesRegex(ValueError, "syringe"):
            self.call("propose")
        data = self.call("profile")
        self.assertTrue(all(r["kind"] == "route" for r in data["runs"]))
        self.assertTrue(self.engine.runze._syringe.trace)

    def test_cylinder_limits_and_pending_readings_block_motion(self):
        self.prepare()
        count = len(self.engine.runze._syringe.trace)
        with self.assertRaisesRegex(ValueError, "headroom"):
            self.call("run", requested_ml=25, confirmed=True)
        with self.assertRaisesRegex(ValueError, "divisions"):
            self.call("run", requested_ml=1, confirmed=True)
        self.assertEqual(len(self.engine.runze._syringe.trace), count)
        data = self.call("run", confirmed=True)
        count = len(self.engine.runze._syringe.trace)
        with self.assertRaisesRegex(ValueError, "previous collection"):
            self.call("run", confirmed=True)
        self.assertEqual(len(self.engine.runze._syringe.trace), count)
        self.call("exclude", run_id=data["runs"][-1]["id"])
        self.collect()
        with self.assertRaisesRegex(ValueError, "purge"):
            self.call("reset")

    def test_route_volume_application_preserves_assignments_and_import_has_no_motion(
        self,
    ):
        from storage.experiment_repository import SourceStockComponentInput

        substance = self.engine.repository.find_or_create_substance(
            key="calibration_test", label="Test analyte"
        )
        stock = self.engine.repository.create_source_stock(
            components=[SourceStockComponentInput(substance, 0.01)]
        )
        current = self.engine.experiment.source_configuration
        for port in (6, 7):
            self.engine.experiment.set_source_line_state(
                selector_port=port, status="air_filled"
            )
        self.engine.experiment.replace_source_configuration(
            entries=tuple(
                replace(entry, source_stock_id=stock, enabled=True)
                if entry.selector_port == 6
                else entry
                for entry in current.entries
            ),
            expected_revision=current.revision,
        )
        original = self.engine.experiment.source_configuration.entries
        data = self.call(
            "tube",
            target="source:test_liquid_1",
            reading=dict(method="cylinder", initial_ml=10, final_ml=9.2),
        )
        payload = copy.deepcopy(data)
        self.call("apply_tubes")
        self.assertAlmostEqual(
            self.engine.plumbing.port_by_number(6).source_line_dead_volume_ml, 0.8
        )
        self.assertEqual(self.engine.experiment.source_configuration.entries, original)
        count = len(self.engine.runze._syringe.trace)
        data = self.call("import", payload=payload)
        self.assertIsNone(data["candidate"])
        self.assertEqual(len(self.engine.runze._syringe.trace), count)
        self.assertTrue(data["tubes"])
        payload["simulation"] = False
        with self.assertRaisesRegex(ValueError, "same simulation"):
            self.call("import", payload=payload)
        payload["simulation"] = True
        payload["tubes"]["source:test_liquid_1"][0]["inputs"]["initial_ml"] = float(
            "nan"
        )
        with self.assertRaises(ValueError):
            self.call("import", payload=payload)

    def test_small_tube_geometry_and_negative_measurements(self):
        value = tube_reading(
            dict(method="dimensions", diameter_mm=1, length_mm=500, extra_ml=0.05)
        )["value_ml"]
        self.assertAlmostEqual(value, 0.4426990817)
        with self.assertRaises(ValueError):
            tube_reading(dict(method="cylinder", initial_ml=1, final_ml=2))

    def test_historical_verification_is_viewable_but_cannot_activate(self):
        self.proposal()
        self.collect(verification=True)
        self.call("finish", confirmed=True)
        data = self.call("profile")
        imported = self.call("import", payload=json.loads(json.dumps(data)))
        self.assertEqual(len(imported["imported_history"]), 4)
        self.assertEqual(imported["runs"], [])
        with self.assertRaisesRegex(ValueError, "Propose"):
            self.call("activate")

    def test_acceptance_includes_both_five_percent_boundaries(self):
        self.prepare()
        for volume, accepted in ((9.5, True), (10.5, True), (9.49, False)):
            data = self.collect(measured=volume)
            self.assertEqual(data["runs"][-1]["within_limit"], accepted)

    def test_persistence_failure_preserves_previous_dosing_conversion(self):
        self.proposal()
        self.collect(verification=True)
        with patch(
            "engine.calibration.save_syringe_capacity", side_effect=OSError("disk full")
        ):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.call("activate")
        self.assertEqual(self.engine.runze.syringe_capacity_ml, 5)
        self.assertFalse((Path(self.folder.name) / "instrument-profile.json").exists())
        self.assertNotIn("activated_at", self.call("profile")["candidate"])
