from types import SimpleNamespace
import unittest
from ui.qt.workflow import status


class Operator(unittest.TestCase):
    def test_interruption_overrides_queue(self):
        e = SimpleNamespace(
            workflow_phase="recovery_required",
            manual_play_plan_index=1,
            manual_play_state="inactive",
        )
        for stage in (None, "prime", "prepare", "measure", "clean"):
            e.manual_play_next_stage = stage
            self.assertIn("Recovery required", status(SimpleNamespace(experiment=e)))
