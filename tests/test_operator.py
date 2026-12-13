from types import SimpleNamespace
import unittest
from ui.qt.workflow import status


class Operator(unittest.TestCase):
    def test_review(self):
        from ui.qt.comparison import analyze, report
        from matplotlib.figure import Figure
        from pathlib import Path
        import tempfile

        curve = SimpleNamespace(x_values=[0, 1, 2], currents_ua=[1, 3, 5], label="A")
        run = SimpleNamespace(
            mixture_context={
                "resolved_plan": {
                    "measurement_settings": {"run_time_s": 2, "interval_time_s": 1}
                }
            }
        )
        records = [
            (
                run,
                SimpleNamespace(
                    measurement_id=i,
                    measurement_type="chronoamperometry",
                    sequence_number=1,
                    status="completed",
                ),
            )
            for i in range(3)
        ]
        data = [SimpleNamespace(series=[curve])] * 3
        fig = Figure()
        text = analyze(
            fig.add_subplot(),
            records,
            data,
            {"2": {"status": "Excluded", "reason": "bubble"}},
            True,
            (0, 2),
            True,
        )
        sim = analyze(
            fig.axes[0], records, data, {}, False, (0, 2), False, simulation=True
        )
        self.assertIn("SIMULATED DATA", sim)
        self.assertEqual(fig.axes[0].get_title(), "SIMULATED DATA")
        self.assertIn("2 µA", text)
        self.assertIn("Mean ± SD for #0, #1", text)
        self.assertIn("bubble", text)
        self.assertEqual(curve.currents_ua, [1, 3, 5])
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "report.html"
            report(path, fig, text, [{"notes": "<script>"}], {})
            self.assertIn("&lt;script&gt;", path.read_text())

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
                w.resize(840, 640)
                w.show()
                app.processEvents()
                self.assertTrue(w.navigation.isHidden())
                self.assertTrue(w.stop.isVisible())
                w.resize(1240, 780)
                w.simulation_example(control=True)
                p = w.campaign_page
                wait(lambda: p.base and not w.pending)
                p.recipe_row.setValue(w.queue.rowCount() + 1)
                self.assertIn("existing", p.stale())
                p.recipe_row.setValue(1)
                p.use_row.setChecked(True)
                self.assertTrue(p.stale())
                p.use_row.setChecked(False)
                from ui.qt.projects import attach

                attach(w, {"project": "A", "session": "1"})
                p.total.setValue(15)
                w.drafts.save()
                attach(w, {})
                w.method.inputs[0]["potential_v"].setValue(0.35)
                self.assertFalse(p.actions_by_name["Start new campaign"].isEnabled())
                p.total.setValue(8)
                w.free_waste.setValue(250)
                p.waste.setValue(250)
                w.drafts.restore()
                self.assertEqual(p.total.value(), 15, w.message.text())
                self.assertEqual(w.session["project"], "A")
                self.assertFalse(w.plans)
                self.assertEqual(w.free_waste.value(), 0)
                self.assertEqual(p.waste.value(), 0)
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
