import os
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from analysis.campaigns import posterior, rank_candidates, target_value
from controllers.experiment_controller import (
    ExperimentCleanupSettings,
    ManualExperimentPlanRequest,
)
from engine.service import ExperimentEngine
from palmsens.emstat4s import (
    ChronoamperometrySettings,
    CyclicVoltammetrySettings,
    EmStat4S,
)


def campaign_spec():
    return dict(
        method="chronoamperometry",
        settings=asdict(ChronoamperometrySettings(0.1, 0.5, 3)),
        fractions={},
        protocol=dict(
            handling_rpm=10,
            approach_rpm=8,
            flow_rpm=None,
            workflow_kind="stopped_flow",
            measurement_count=1,
            cleanup_settings=asdict(ExperimentCleanupSettings(1, 1, 1, 0.1)),
        ),
        initial_runs=2,
        total_runs=4,
        seed=5,
        mode="balanced",
        variables=[
            dict(key="potential_v", label="Applied potential (V)", low=-0.4, high=0.6)
        ],
        target=dict(kind="ca_tail", transform="signed"),
    )


class CampaignAnalysisTests(unittest.TestCase):
    def test_model_uses_step_rounded_fractions_and_keeps_settings(self):
        from engine.campaign import commanded_values

        plan = SimpleNamespace(
            sources=[SimpleNamespace(source_stock_id=7, source_config_key="a")],
            mixture_transfers=[
                SimpleNamespace(
                    source_config_key="a", nominal_volume_ml=0.100833333333
                ),
                SimpleNamespace(source_config_key="water", nominal_volume_ml=0.2),
                SimpleNamespace(source_config_key="water", nominal_volume_ml=0.2),
            ],
        )
        requested = [0.2, 0.5]
        spec = {"variables": [{"key": "fraction:7"}, {"key": "potential_v"}]}
        values = commanded_values(spec, plan, requested)
        self.assertAlmostEqual(values[0], 0.100833333333 / 0.500833333333)
        self.assertEqual(values[1], 0.5)
        self.assertEqual(requested, [0.2, 0.5])

    def test_tail_uses_time_weighted_complete_window(self):
        curve = SimpleNamespace(x_values=(0, 1, 1.5, 3), currents_ua=(0, 2, 3, 6))
        self.assertAlmostEqual(
            target_value(
                [curve], ChronoamperometrySettings(0.1, 0.5, 3), {"kind": "ca_tail"}
            ),
            4,
        )
        with self.assertRaisesRegex(ValueError, "complete"):
            target_value(
                [SimpleNamespace(x_values=(0, 1, 2), currents_ua=(0, 1, 2))],
                ChronoamperometrySettings(0.1, 0.5, 3),
                {"kind": "ca_tail"},
            )

    def test_cv_target_distinguishes_branches_and_interpolates(self):
        curve = SimpleNamespace(
            x_values=(-1, 0, 1, 0, -1), currents_ua=(0, 2, 4, -2, 0)
        )
        settings = CyclicVoltammetrySettings(-1, 1, -1, 0.1, 0.1, 1)
        self.assertAlmostEqual(
            target_value(
                [curve],
                settings,
                {
                    "kind": "current_at_potential",
                    "potential_v": 0.5,
                    "branch": "increasing",
                },
            ),
            3,
        )
        self.assertAlmostEqual(
            target_value(
                [curve],
                settings,
                {
                    "kind": "current_at_potential",
                    "potential_v": -0.5,
                    "branch": "decreasing",
                },
            ),
            -1,
        )
        with self.assertRaisesRegex(ValueError, "not covered"):
            target_value(
                [curve],
                settings,
                {
                    "kind": "current_at_potential",
                    "potential_v": 2,
                    "branch": "increasing",
                },
            )

    def test_seeded_sampling_and_uncertainty(self):
        variables = [dict(key="x", low=0, high=1)]
        a = rank_candidates(variables, [], seed=7, mode="balanced", initial=True)
        self.assertEqual(
            a, rank_candidates(variables, [], seed=7, mode="balanced", initial=True)
        )
        _, std = posterior([[0.5]], [10], [[0.5], [0]])
        self.assertLess(std[0], std[1])
        record = [dict(values=[0.5], target=10)]
        exploration = rank_candidates(
            variables, record, seed=7, mode="screening", initial=False
        )
        self.assertGreater(abs(exploration[0][0][0] - 0.5), 0.45)

    def test_pulse_sets_native_pretreatment(self):
        method = SimpleNamespace(pretreatment=SimpleNamespace())
        settings = ChronoamperometrySettings(
            0.1, 0.5, 3, conditioning_potential_v=-0.2, conditioning_time_s=2
        )
        EmStat4S._configure_pulse(method, settings)
        self.assertEqual(method.pretreatment.conditioning_potential, -0.2)
        self.assertEqual(method.pretreatment.conditioning_time, 2)


class CampaignEngineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S="0.001",
            AUTONOMOUS_FLOW_SIMULATION_POINT_DELAY_S="0.001",
        )
        self.env.start()
        self.engine = ExperimentEngine(Path(self.directory.name), simulate=True)
        self.engine.prepare_simulation_example()

    def tearDown(self):
        self.engine.close()
        self.directory.cleanup()
        self.env.stop()

    def test_campaign_reserves_space_before_motion(self):
        spec = campaign_spec()
        spec["session"] = {"project": "Control", "session": "Day 1"}
        forecast = self.engine.estimate_campaign(spec=spec)
        self.assertGreater(forecast["waste"][0], 0)
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs=dict(spec=spec, waste_space_ml=0.1)
        )
        self.assertTrue(state["waste_blocked"])
        self.assertEqual(state["active"]["execution"], "selected")
        self.assertFalse(state["records"])
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs=dict(resume=True, waste_space_ml=500)
        )
        self.assertEqual(state["status"], "completed")
        runs = self.engine.experiment.list_saved_experiment_runs()
        self.assertTrue(runs)
        for run in runs:
            self.assertEqual(
                run.mixture_context["resolved_plan"]["session"], spec["session"]
            )
        self.assertAlmostEqual(
            500 - state["waste_remaining_ml"],
            sum(r["estimated_waste_ml"] for r in state["records"]),
        )

    def test_mixed_methods_are_planned_executed_and_restored(self):
        spec = campaign_spec()
        args = dict(spec["protocol"])
        args["cleanup_settings"] = ExperimentCleanupSettings(**args["cleanup_settings"])
        first = ChronoamperometrySettings(0.1, 0.2, 3)
        second = replace(
            first, potential_v=0.8, conditioning_potential_v=-0.3, conditioning_time_s=1
        )
        protocol = self.engine.experiment.estimate_experiment_protocol(
            measurement_settings=first, **args
        )
        plans = self.engine.experiment.build_manual_experiment_plans(
            requests=[
                ManualExperimentPlanRequest({}, "A", first),
                ManualExperimentPlanRequest({}, "B", second),
            ],
            protocol=protocol,
        )
        self.assertEqual(plans[1].measurement_settings, second)
        plans = tuple(
            replace(p, session={"project": "Study", "session": "Batch A"})
            for p in plans
        )
        self.engine.run_queue(plans=plans)
        runs = self.engine.experiment.list_saved_experiment_runs()
        self.assertEqual(len(runs), 2)
        methods = {m.measurement_name: m.settings for r in runs for m in r.measurements}
        from ui.qt.projects import matches

        self.assertEqual(
            sum(
                matches(
                    r,
                    dict(
                        project="study",
                        session="Batch",
                        variable="potential_v",
                        valueHigh=".3",
                    ),
                )
                for r in runs
            ),
            1,
        )
        self.assertEqual(methods["A"]["potential_v"], 0.2)
        self.assertEqual(methods["B"]["conditioning_time_s"], 1)

    def test_fresh_campaign_runs_feedback_and_ignores_prior_data(self):
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertEqual(state["status"], "completed", state.get("message"))
        self.assertEqual(len(state["records"]), 4)
        self.assertEqual(
            [r["phase"] for r in state["records"]],
            ["initial", "initial", "adaptive", "adaptive"],
        )
        self.assertEqual(len({r["signature"] for r in state["records"]}), 4)
        self.assertTrue(all(-0.4 <= r["values"][0] <= 0.6 for r in state["records"]))
        other = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertNotEqual(state["id"], other["id"])
        self.assertEqual(
            [r["values"] for r in state["records"][:2]],
            [r["values"] for r in other["records"][:2]],
        )
        self.assertEqual(len(other["records"]), 4)

    def test_recovered_example_runs_complete_two_variable_campaign(self):
        self.engine.configure_simulation(speed="fast", fail_next_transfer=True)
        with self.assertRaisesRegex(RuntimeError, "partial movement"):
            self.engine.runze.aspirate(volume_ml=0.1, rpm=10, source="inlet")
        self.engine.runze.disconnect()
        self.assertEqual(
            self.engine.experiment.snapshot.workflow_phase, "recovery_required"
        )
        with self.assertRaisesRegex(ValueError, "Connect both|recovery/cleanup"):
            self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertIsNone(self.engine.campaign_status())
        self.engine.runze.connect(port="simulation")
        with self.assertRaisesRegex(ValueError, "recovery/cleanup"):
            self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.engine.experiment.acknowledge_experiment_recovery()
        self.engine.prepare_simulation_example()
        self.assertEqual(self.engine.experiment.snapshot.workflow_phase, "inactive")
        spec = campaign_spec()
        spec.update(initial_runs=3, total_runs=10, seed=0)
        spec["variables"][0].update(low=-0.3, high=0.6)
        spec["variables"].append(
            dict(key="run_time_s", label="Measurement duration (s)", low=3, high=8)
        )
        state = self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
        self.assertEqual(state["status"], "completed", state.get("message"))
        self.assertEqual(len(state["records"]), 10)
        self.assertEqual(
            [r["phase"] for r in state["records"]], ["initial"] * 3 + ["adaptive"] * 7
        )
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 10)

    def test_reload_example_after_completed_campaign_and_restart(self):
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertEqual(self.engine.experiment.snapshot.workflow_phase, "ready")
        self.assertTrue(self.engine.prepare_simulation_example())
        self.assertEqual(self.engine.experiment.snapshot.workflow_phase, "inactive")
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 4)
        self.engine.close()
        self.engine = ExperimentEngine(Path(self.directory.name), simulate=True)
        self.engine.prepare_simulation_example()
        next_state = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertEqual(next_state["status"], "completed")
        self.assertNotEqual(state["id"], next_state["id"])
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 8)

    def test_clean_stop_can_resume_without_repeating_completed_runs(self):
        original = self.engine.run_queue

        def stop_after_run(**kwargs):
            value = original(**kwargs)
            self.engine._campaign_stop.set()
            return value

        with patch.object(self.engine, "run_queue", side_effect=stop_after_run):
            state = self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertEqual(state["status"], "stopped")
        first = state["records"][0]
        state = self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})
        self.assertEqual(state["status"], "completed")
        self.assertEqual(state["records"][0], first)
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 4)

    def test_failed_attempt_requires_explicit_exclusion_before_resume(self):
        with patch.object(
            self.engine, "run_queue", side_effect=RuntimeError("failure")
        ):
            with self.assertRaisesRegex(RuntimeError, "failure"):
                self.engine.invoke(
                    "engine", "run_campaign", kwargs={"spec": campaign_spec()}
                )
        state = self.engine.campaign_status()
        failed_name = state["active"]["name"]
        with self.assertRaisesRegex(ValueError, "exclude"):
            self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})
        self.engine.experiment._workflow_phase = "recovery_required"
        with self.assertRaisesRegex(ValueError, "recovery"):
            self.engine.invoke("engine", "exclude_interrupted_campaign_run")
        self.engine.experiment._workflow_phase = "inactive"
        state = self.engine.invoke("engine", "exclude_interrupted_campaign_run")
        self.assertEqual(state["excluded"][0]["name"], failed_name)
        self.assertIsNone(state["active"])
        state = self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})
        self.assertEqual(state["status"], "completed")
        self.assertNotIn(failed_name, [r["name"] for r in state["records"]])
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 4)

    def test_pause_resume_does_not_repeat_acquisition(self):
        original = self.engine.run_queue

        def pause_once(**kwargs):
            value = original(**kwargs)
            if not self.engine._pause.is_set():
                self.engine.request_pause()
            return value

        with patch.object(self.engine, "run_queue", side_effect=pause_once):
            state = self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertEqual(state["status"], "paused")
        self.assertEqual(len(state["records"]), 1)
        revision = self.engine.experiment.source_configuration.revision
        with self.assertRaisesRegex(ValueError, "Resume and finish"):
            self.engine.prepare_simulation_example()
        self.assertEqual(self.engine.experiment.source_configuration.revision, revision)
        state = self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})
        self.assertEqual(state["status"], "completed")
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 4)

    def test_pause_inside_stage_then_reconnect_resumes_once(self):
        original = self.engine.experiment.finish_manual_play_stage

        def pause(stage):
            if stage == "prepare":
                self.engine.request_pause()
            return original(stage)

        with patch.object(
            self.engine.experiment, "finish_manual_play_stage", side_effect=pause
        ):
            state = self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertEqual(state["status"], "paused")
        self.assertEqual(len(state["records"]), 0)
        with self.assertRaisesRegex(ValueError, "Finish the current experiment"):
            self.engine.prepare_simulation_example()
        self.assertIsNotNone(self.engine.experiment.prepared_mixture)
        # A live paused prepared mixture cannot be trusted after process loss:
        # the controller's existing recovery requirement must remain in force.
        self.engine.close()
        self.engine = ExperimentEngine(Path(self.directory.name), simulate=True)
        with self.assertRaises((ValueError, RuntimeError)):
            self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})
        self.assertEqual(len(self.engine.campaign_status()["records"]), 0)

    def test_invalid_bounds_and_missing_tail_stop_before_motion(self):
        spec = campaign_spec()
        spec["variables"][0]["low"] = 0.8
        with self.assertRaises(ValueError):
            self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
        self.assertEqual(len(self.engine.runze._syringe.trace), 0)
        spec = campaign_spec()
        spec["settings"]["run_time_s"] = 1
        with self.assertRaisesRegex(ValueError, "two seconds"):
            self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
