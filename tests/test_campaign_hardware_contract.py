"""Exercise hardware-mode orchestration with fake devices, never real serial I/O."""

import os
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from test_campaigns import campaign_spec

from adapters.simulated import SimulatedEmStat, SimulatedRunzeController
from engine.service import ExperimentEngine
from palmsens.emstat4s import CyclicVoltammetrySettings, LinearSweepVoltammetrySettings


class FakeNativeWorker(SimulatedEmStat):
    """Use a fake native-session token to exercise the SDK session reload branch."""

    def __init__(self):
        super().__init__()
        self.saved = {}
        self.loads = 0
        self.settings_seen = []

    def acquire(self, **kwargs):
        self.settings_seen.append(kwargs["settings"])
        measurement = self._simulate_measure(**kwargs)
        token = f"FAKE_NATIVE_SESSION_{len(self.saved)}".encode()
        self.saved[token] = measurement
        return replace(measurement, session_bytes=token)

    measure_chronoamperometry = acquire
    measure_cyclic_voltammetry = acquire
    measure_linear_sweep_voltammetry = acquire

    def load_session(self, path):
        self.loads += 1
        return self.saved[Path(path).read_bytes()]


class HardwareCampaignContractTests(unittest.TestCase):
    def test_hardware_mode_feedback_uses_curves_without_locking_native_worker(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                os.environ,
                AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S="0",
                AUTONOMOUS_FLOW_SIMULATION_POINT_DELAY_S="0",
            ),
            patch("engine.service.RunzeController", SimulatedRunzeController),
            patch("adapters.palmsens_worker.PalmSensWorker", FakeNativeWorker),
        ):
            engine = ExperimentEngine(Path(directory), simulate=False)
            try:
                self.assertFalse(engine.snapshot().simulation)
                with self.assertRaisesRegex(ValueError, "Simulation mode"):
                    engine.prepare_simulation_example()
                with self.assertRaisesRegex(ValueError, "Simulation mode"):
                    engine.reset_stopped_simulation()
                with self.assertRaisesRegex(ValueError, "Connect both"):
                    engine.invoke(
                        "engine", "run_campaign", kwargs={"spec": campaign_spec()}
                    )
                self.assertIsNone(engine.campaign_status())
                engine.runze.connect(port="fake")
                engine.emstat.connect()
                for port in engine.plumbing.liquid_sources:
                    engine.experiment.set_source_line_state(
                        selector_port=port.number, status="air_filled"
                    )
                methods = [
                    ("chronoamperometry", None),
                    (
                        "cyclic_voltammetry",
                        CyclicVoltammetrySettings(
                            -0.3, 0.6, -0.3, 0.01, 0.1, 1, conditioning_time_s=0.2
                        ),
                    ),
                    (
                        "linear_sweep_voltammetry",
                        LinearSweepVoltammetrySettings(
                            -0.3, 0.6, 0.01, 0.1, 2, conditioning_time_s=0.2
                        ),
                    ),
                ]
                for kind, settings in methods:
                    with self.subTest(method=kind):
                        spec = campaign_spec()
                        spec.update(method=kind, initial_runs=1, total_runs=2)
                        if settings:
                            spec["settings"] = asdict(settings)
                            spec["variables"] = [
                                dict(
                                    key="scan_rate_v_per_s",
                                    label="Scan rate",
                                    low=0.05,
                                    high=0.2,
                                )
                            ]
                            spec["target"] = dict(
                                kind="current_at_potential",
                                potential_v=0.2,
                                branch="increasing",
                                transform="signed",
                            )
                        state = engine.invoke(
                            "engine", "run_campaign", kwargs={"spec": spec}
                        )
                        self.assertEqual(state["status"], "completed")
                        self.assertEqual(
                            [r["phase"] for r in state["records"]],
                            ["initial", "adaptive"],
                        )
                        self.assertEqual(
                            state["records"][1]["settings"][
                                spec["variables"][0]["key"]
                            ],
                            state["records"][1]["values"][0],
                        )
                self.assertEqual(engine.instrument.loads, 0)
                cache_files = list(Path(directory).rglob("*.curves.npz"))
                self.assertEqual(len(cache_files), 6)
                # Older raw sessions without a sidecar still use the SDK once.
                for cache in cache_files:
                    cache.unlink()
                for run in engine.experiment.list_saved_experiment_runs():
                    for measurement in run.measurements:
                        loaded = engine.experiment.load_saved_experiment_measurement(
                            run=run, measurement=measurement
                        )
                        self.assertTrue(loaded.series)
                self.assertEqual(engine.instrument.loads, 6)
                self.assertEqual(len(list(Path(directory).rglob("*.curves.npz"))), 6)
                self.assertEqual(len(engine.instrument.settings_seen), 6)
                self.assertGreater(len(engine.runze._syringe.trace), 0)
            finally:
                engine.close()
