import inspect
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine.commands import COMMANDS, CommandError, UnsupportedCommand
from engine.process import EngineClient
from engine.service import ExperimentEngine


class CommandPolicyTests(unittest.TestCase):
    def test_only_declared_operations_reach_targets(self):
        with tempfile.TemporaryDirectory() as root:
            engine = ExperimentEngine(Path(root), simulate=True)
            try:
                for target, name in COMMANDS:
                    with self.subTest(target=target, name=name):
                        inspect.getattr_static(engine.targets[target], name)
                for target, name in (
                    ("engine", "invoke"),
                    ("engine", "publish"),
                    ("experiment", "finish_manual_play_stage"),
                    ("repository", "save_experiment_workspace_state"),
                    ("runze", "set_step_observer"),
                    ("emstat", "request_pause"),
                ):
                    with self.assertRaises(UnsupportedCommand):
                        engine.invoke(target, name)
                with (
                    patch.object(
                        engine, "campaign_status", return_value={"status": "paused"}
                    ),
                    patch.object(engine.runze, "aspirate") as move,
                ):
                    with self.assertRaisesRegex(RuntimeError, "campaign"):
                        engine.invoke("runze", "aspirate")
                    move.assert_not_called()
            finally:
                engine.close()

    def test_wire_rejects_unlisted_calls_and_attributes(self):
        with tempfile.TemporaryDirectory() as root:
            client = EngineClient(root, simulate=True)
            try:
                for kind in ("get", "call", "other"):
                    with self.assertRaises(CommandError) as raised:
                        client.request(
                            kind, "repository", "save_experiment_workspace_state"
                        ).result(timeout=5)
                    self.assertEqual(raised.exception.code, "UnsupportedCommand")
                self.assertTrue(client.engine.snapshot().simulation)
            finally:
                client.close()
