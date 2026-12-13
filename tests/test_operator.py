from types import SimpleNamespace
import unittest
from ui.qt.workflow import status


class Operator(unittest.TestCase):
    def test_batch(self):
        from ui.qt.matrix import expand, validate

        self.assertAlmostEqual(validate([20, 30], 10, None), 40)
        for shares in ([float("nan")], [90, 30]):
            with self.assertRaises(ValueError):
                validate(shares, 0, None)
        with self.assertRaises(ValueError):
            validate([20], 0, 0.6)
        self.assertEqual(len(expand([("a", [0.5], None)], 4, 2, ("ref", [0], None))), 6)

    def test_design_roundtrip(self):
        import time, tempfile
        from PySide6.QtWidgets import QApplication
        from engine.process import EngineClient
        from ui.qt.window import MainWindow

        app = QApplication.instance() or QApplication([])

        def wait(predicate):
            deadline = time.monotonic() + 15
            while not predicate() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.01)
            self.assertTrue(predicate())

        with tempfile.TemporaryDirectory() as root:
            client = EngineClient(root, simulate=True)
            w = MainWindow(client)
            try:
                wait(lambda: w.configuration and not w.pending)
                w.simulation_example(control=True)
                p = w.campaign_page
                wait(lambda: p.base and not w.pending)
                p.recipe_row.setValue(w.queue.rowCount() + 1)
                self.assertIn("existing", p.stale())
                p.recipe_row.setValue(1)
                p.use_row.setChecked(True)
                self.assertTrue(p.stale())
                p.use_row.setChecked(False)
                p.total.setValue(15)
                w.drafts.save()
                w.method.inputs[0]["potential_v"].setValue(0.35)
                self.assertFalse(p.actions_by_name["Start new campaign"].isEnabled())
                p.total.setValue(8)
                w.free_waste.setValue(250)
                w.drafts.restore()
                self.assertEqual(p.total.value(), 15, w.message.text())
                self.assertFalse(w.plans)
                self.assertEqual(w.free_waste.value(), 0)
                self.assertEqual(p.spec()["settings"]["potential_v"], 0.45)
            finally:
                w._closed_ready = True
                w.close()
                client.close()

    def test_interruption_overrides_queue(self):
        e = SimpleNamespace(
            workflow_phase="recovery_required",
            manual_play_plan_index=1,
            manual_play_state="inactive",
        )
        for stage in (None, "prime", "prepare", "measure", "clean"):
            e.manual_play_next_stage = stage
            self.assertIn("Recovery required", status(SimpleNamespace(experiment=e)))
