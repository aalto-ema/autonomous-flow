import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import test_campaigns as fixtures
from test_campaigns import campaign_spec

from analysis.campaigns import target_value
from palmsens.emstat4s import ChronoamperometrySettings


class TargetWindowTests(unittest.TestCase):
    def test_interpolated_time_and_time_weighted_window(self):
        curve = SimpleNamespace(x_values=(0, 1, 2, 4), currents_ua=(0, 2, 4, 8))
        settings = ChronoamperometrySettings(0.1, 0.5, 4)
        for target, expected in [
            (dict(kind="ca_at_time", time_s=1.5), 3),
            (dict(kind="ca_window", start_s=0.5, end_s=2.5), 3),
            (dict(kind="ca_tail", duration_s=1), 7),
            (dict(kind="ca_tail"), 6),
        ]:
            self.assertAlmostEqual(target_value([curve], settings, target), expected)
        with self.assertRaisesRegex(ValueError, "covered"):
            target_value([curve], settings, dict(kind="ca_at_time", time_s=5))
        with self.assertRaisesRegex(ValueError, "complete"):
            target_value(
                [curve],
                replace(settings, run_time_s=6),
                dict(kind="ca_window", start_s=0, end_s=1),
            )


# Reuse setup/teardown without inheriting and rerunning the whole campaign suite.
class CampaignControlTests(unittest.TestCase):
    setUp = fixtures.CampaignEngineTests.setUp
    tearDown = fixtures.CampaignEngineTests.tearDown

    def test_graceful_stop_records_and_cleans_current_experiment(self):
        original = self.engine.run_queue

        def run(**kwargs):
            result = original(**kwargs)
            self.engine.request_campaign_stop()
            return result

        with patch.object(self.engine, "run_queue", side_effect=run):
            state = self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(len(state["records"]), 1)
        self.assertIsNone(self.engine.experiment.prepared_mixture)
        self.assertEqual(self.engine.experiment.snapshot.workflow_phase, "ready")
        next_run = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertEqual(next_run["status"], "completed")

    def test_graceful_stop_during_selection_does_not_start_a_transfer(self):
        from engine.campaign import choose

        def selecting(engine, state):
            value = choose(engine, state)
            engine.request_campaign_stop()
            return value

        with patch("engine.campaign.choose", side_effect=selecting):
            state = self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(state["records"], [])
        self.assertEqual(len(self.engine.runze._syringe.trace), 0)

    def test_paused_prepared_campaign_can_finish_and_stop(self):
        original = self.engine.experiment.finish_manual_play_stage

        def stage(name):
            if name == "prepare":
                self.engine.request_pause()
            return original(name)

        with patch.object(
            self.engine.experiment, "finish_manual_play_stage", side_effect=stage
        ):
            self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs={"resume": True, "finish_current": True}
        )
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(len(state["records"]), 1)
        self.assertIsNone(self.engine.experiment.prepared_mixture)

    def test_abort_during_measurement_reset_preserves_bottles_and_can_run_again(self):
        original = self.engine.instrument.measure_chronoamperometry
        revision = self.engine.experiment.source_configuration.revision

        def measure(**kwargs):
            on_data = kwargs.get("on_data")

            def point(batch):
                if on_data:
                    on_data(batch)
                self.engine.abort()

            kwargs["on_data"] = point
            return original(**kwargs)

        with patch.object(
            self.engine.instrument, "measure_chronoamperometry", side_effect=measure
        ):
            with self.assertRaises(RuntimeError):
                self.engine.invoke(
                    "engine", "run_campaign", kwargs={"spec": campaign_spec()}
                )
        self.assertEqual(self.engine.campaign_status()["status"], "stopped")
        self.assertEqual(len(self.engine.campaign_status()["records"]), 0)
        self.engine.invoke("engine", "reset_stopped_simulation")
        self.assertEqual(self.engine.experiment.source_configuration.revision, revision)
        state = self.engine.invoke(
            "engine", "run_campaign", kwargs={"spec": campaign_spec()}
        )
        self.assertEqual(state["status"], "completed")

    def test_window_rejected_if_any_duration_is_too_short(self):
        spec = campaign_spec()
        spec["target"] = dict(kind="ca_window", start_s=1, end_s=4)
        with self.assertRaisesRegex(ValueError, "cover"):
            self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})

    def test_abort_between_steps_latches_and_ends_queue(self):
        engine = self.engine
        seen = []

        def observe(name, target, status):
            if status == "completed" and not seen:
                seen.append(engine.invoke("engine", "abort"))

        engine.runze.set_step_observer(observe)
        with self.assertRaises(RuntimeError):
            engine.invoke("engine", "run_campaign", kwargs={"spec": campaign_spec()})
        self.assertTrue(seen[0].runze_stop_requested)
        self.assertEqual(len(engine.runze._syringe.trace), 0)
        self.assertEqual(engine.campaign_status()["status"], "stopped")
        self.assertEqual(engine.experiment.snapshot.manual_play_state, "inactive")

    def test_control_and_constrained_sampler(self):
        from analysis.campaigns import rank_candidates

        variables = [dict(key=f"fraction:{i}", low=0.1, high=0.7) for i in (1, 2)]
        ranked = rank_candidates(
            variables,
            [],
            seed=17,
            mode="balanced",
            initial=True,
            fraction_budget=0.8,
            exact=True,
        )
        for point, *_ in ranked:
            self.assertAlmostEqual(sum(point), 0.8)
        self.engine.prepare_simulation_example(control=True)
        spec = campaign_spec()
        stock = next(
            e.source_stock_id
            for e in self.engine.experiment.source_configuration.enabled_entries
            if e.source_stock_id
        )
        spec["fractions"] = {str(stock): 0.6}
        state = self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
        self.assertGreater(max(r["target"] for r in state["records"]), 0.1)

    def test_paused_queue_protected_during_review(self):
        original = self.engine.experiment.finish_manual_play_stage

        def pause(stage):
            if stage == "prime":
                self.engine.request_pause()
            return original(stage)

        with patch.object(
            self.engine.experiment, "finish_manual_play_stage", side_effect=pause
        ):
            self.engine.invoke(
                "engine", "run_campaign", kwargs={"spec": campaign_spec()}
            )
        from engine.campaign import build

        with self.assertRaisesRegex(RuntimeError, "paused queue"):
            build(self.engine, campaign_spec(), [0.2], "different draft")
        self.assertEqual(self.engine.experiment.snapshot.manual_play_state, "paused")
        self.assertEqual(
            self.engine.invoke("engine", "run_campaign", kwargs={"resume": True})[
                "status"
            ],
            "completed",
        )

    def test_replicates_confirmation_and_multiobjective_share_budget(self):
        spec = campaign_spec()
        spec.update(initial_runs=1, total_runs=5, replicates=1, confirmations=1)
        spec["target"].update(
            secondary=dict(kind="ca_noise", duration_s=2, transform="negative"),
            secondary_weight=0.25,
            primary_scale=2,
            secondary_scale=0.2,
        )
        state = self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
        records = state["records"]
        self.assertEqual(
            [r["phase"] for r in records],
            ["initial", "replicate", "adaptive", "replicate", "confirmation"],
        )
        self.assertEqual(records[0]["signature"], records[1]["signature"])
        self.assertIsNotNone(records[1]["replicate_sd"])
        self.assertEqual(len(records[0]["objectives"]), 2)
        self.assertEqual(state["spec"]["target"]["unit"], "score")
        self.assertIn(records[-1]["signature"], {r["signature"] for r in records[:-1]})
        spec.update(total_runs=4)
        with self.assertRaisesRegex(ValueError, "complete replicate groups"):
            self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})

    def test_peak_charge_and_stability_targets(self):
        ca = ChronoamperometrySettings(1, 0.1, 3)
        curve = SimpleNamespace(x_values=(0, 1, 2, 3), currents_ua=(1, 2, 3, 4))
        self.assertAlmostEqual(target_value([curve], ca, dict(kind="ca_charge")), 7.5)
        self.assertAlmostEqual(
            target_value([curve], ca, dict(kind="ca_noise", duration_s=2)), 1
        )
        cv = SimpleNamespace(
            x_values=(-2, -1, 0, 1, 2, 1, 0, -1, -2),
            currents_ua=(0, 1, 2, 4, 0, -1, -4, -1, 0),
        )
        self.assertEqual(
            target_value([cv], None, dict(kind="peak_current", branch="increasing")), 4
        )
        self.assertEqual(target_value([cv], None, dict(kind="peak_separation")), 1)
        with self.assertRaisesRegex(ValueError, "interior peak"):
            target_value([curve], None, dict(kind="peak_current", branch="increasing"))

    def test_quality_limit_prevents_model_update_without_losing_raw_data(self):
        spec = campaign_spec()
        spec["qc_current_ua"] = 0.00001
        with self.assertRaisesRegex(ValueError, "No model update"):
            self.engine.invoke("engine", "run_campaign", kwargs={"spec": spec})
        state = self.engine.campaign_status()
        self.assertEqual(state["records"], [])
        self.assertIn("exceeded", state["active"]["qc"])
        self.assertEqual(len(self.engine.experiment.list_saved_experiment_runs()), 1)
