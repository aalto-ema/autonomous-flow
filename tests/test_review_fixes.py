import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from engine.process import EngineClient
from engine.commands import policy_for
from ui.qt.plot_data import display_points
from runze.bus import RunzeBus, RunzeCommunicationError


class ReviewRegressions(unittest.TestCase):
    def test_decimation_keeps_narrow_peaks_and_scan_order(self):
        y = np.zeros(21001)
        y[9999], y[10001] = 123, -157
        x = np.arange(len(y))[::-1]
        a, b = display_points(x, y)
        self.assertTrue(np.all(np.diff(a) < 0))
        self.assertEqual((b.max(), b.min()), (123, -157))
        self.assertEqual((a[0], a[-1]), (x[0], x[-1]))

    def test_stop_and_pause_bypass_journal(self):
        for name in ("request_pause", "abort"):
            self.assertEqual(policy_for("engine", name).kind, "priority")
        self.assertTrue(policy_for("repository", "water_substance").direct)
        self.assertFalse(policy_for("experiment", "prepare_mixture").direct)

    def test_commanded_volume_requires_an_identifiable_source(self):
        from storage.experiment_repository import ExperimentRepository, MixtureComponent

        with tempfile.TemporaryDirectory() as root:
            repo = ExperimentRepository(Path(root) / "workspace.sqlite3")
            setup = repo.find_or_create_source_setup(source_stock_ids=())
            with self.assertRaisesRegex(ValueError, "source configuration key"):
                repo.create_mixture(
                    source_setup_id=setup,
                    total_volume_ml=1,
                    components=[MixtureComponent(source_stock_id=1, fraction=1)],
                    source_configuration_revision=0,
                    protocol_snapshot={},
                    commanded_volumes_ml={"water": 1},
                )

    def test_inventory_rejects_first_underfunded_experiment(self):
        from engine.service import ExperimentEngine
        from types import SimpleNamespace
        from unittest.mock import Mock

        engine = Mock()
        engine.repository.current_recipe_allowances.return_value = {3: 1.0}
        plan = SimpleNamespace(
            sources=[SimpleNamespace(source_config_key="stock B", source_stock_id=3)],
            mixture_transfers=[
                SimpleNamespace(source_config_key="stock B", nominal_volume_ml=0.4)
            ],
        )
        with self.assertRaisesRegex(ValueError, "experiment 3"):
            ExperimentEngine.check_recipe_allowances(engine, [plan] * 3)

    def test_partial_endpoint_can_restart(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "engine-endpoint.json").write_text("{")
            client = EngineClient(root, simulate=True)
            try:
                self.assertTrue(client.engine.snapshot().simulation)
            finally:
                client.close()

    def test_stop_prevents_late_plunger_write_but_permits_forced_stop(self):
        from runze.protocol import build_common_command
        from controllers.runze_controller import RunzeController, OperationStoppedError

        with patch("runze.bus.serial.Serial") as port, patch("runze.bus.time.sleep"):
            bus = RunzeBus("simulation")
            controller = RunzeController()
            bus.before_motion = controller._check_cancelled
            controller.command_cancelled.set()
            with self.assertRaises(OperationStoppedError):
                bus.send_command(build_common_command(1, 0x4E))
            port.return_value.write.assert_not_called()
            port.return_value.read.return_value = b""
            with self.assertRaises(RunzeCommunicationError):
                bus.send_command(build_common_command(1, 0x49))
            port.return_value.write.assert_called_once()

    def test_serial_short_reply_is_drained(self):
        with patch("runze.bus.serial.Serial") as port, patch("runze.bus.time.sleep"):
            port.return_value.read.return_value = b"abc"
            bus = RunzeBus("simulation")
            with self.assertRaises(RunzeCommunicationError):
                bus.send_command(b"command")
            self.assertEqual(port.return_value.reset_input_buffer.call_count, 2)
            with self.assertRaisesRegex(RunzeCommunicationError, "reconnect"):
                bus.send_command(b"motion")
            self.assertEqual(port.return_value.write.call_count, 1)
            with self.assertRaisesRegex(RunzeCommunicationError, "Stop transmitted"):
                bus.send_command(bytes([0xCC, 1, 0x49, 0, 0, 0xDD, 0, 0]))
            self.assertEqual(port.return_value.write.call_count, 2)

    def test_version_one_upgrade_preserves_stocks_and_allowance(self):
        import sqlite3
        from storage.experiment_repository import ExperimentRepository, _SCHEMA

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "old.sqlite3"
            from contextlib import closing

            with closing(sqlite3.connect(path)) as old:
                old.executescript(_SCHEMA)
                old.execute("PRAGMA user_version=1")
            repo = ExperimentRepository(path)
            repo.record_recipe_allowance(stock_id=None, volume_ml=4.5)
            self.assertEqual(
                ExperimentRepository(path).current_recipe_allowances(), {None: 4.5}
            )

    def test_failed_pump_stop_still_attempts_emstat(self):
        from unittest.mock import Mock
        import threading
        from controllers.experiment_controller import ExperimentController

        controller = Mock()
        controller._state_lock = threading.Lock()
        controller._state = "idle"
        controller.runze_controller.emergency_stop_active.side_effect = RuntimeError(
            "no response"
        )
        controller.emstat_controller.abort_measurement.return_value = True
        with self.assertLogs(level="ERROR"):
            result = ExperimentController.emergency_stop(controller)
        self.assertIn("no response", result.errors[0])
        self.assertTrue(result.emstat_abort_requested)
        controller.runze_controller.emergency_stop_active.assert_called_once()

    def test_proposal_respects_bounds_and_fixed_fraction(self):
        from analysis.proposals import propose

        bounds = [(0.01, 0.2), (0.05, 0.3)]
        for observations in ([], [([0.1, 0.1], 1.0), ([0.05, 0.12], 2.0)]):
            x = propose(bounds, 0.22, observations)
            self.assertTrue(0.01 <= x[0] <= 0.2 and 0.05 <= x[1] <= 0.3)
            self.assertLessEqual(sum(x), 0.220001)
        with self.assertRaises(ValueError):
            propose(bounds, 0.04, [])

    def test_exploration_favors_unsampled_compositions_independent_of_current(self):
        from analysis.proposals import propose

        observations = [([0], 1), ([0.25], 10), ([0.5], 0)]
        bounds = [(0, 1)]
        explore = propose(bounds, 1, observations, strategy="explore")
        self.assertGreater(explore[0], 0.95)
        self.assertLess(propose(bounds, 1, observations)[0], 0.5)
        reversed_currents = [(x, -y) for x, y in observations]
        np.testing.assert_array_equal(
            explore, propose(bounds, 1, reversed_currents, strategy="explore")
        )

    def test_exploration_cold_start_and_exhausted_bounds(self):
        from analysis.proposals import propose

        bounds = [(0.25, 0.25)]
        np.testing.assert_array_equal(
            propose(bounds, 0.25, [], strategy="explore"), [0.25]
        )
        with self.assertRaisesRegex(ValueError, "already been measured"):
            propose(bounds, 0.25, [([0.25], 1.0)], strategy="explore")
