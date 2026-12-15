"""Exercise the desktop UI with the same isolated engine used in production."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import threading
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

from engine.process import EngineClient
from ui.qt.window import MainWindow


class DesktopTests(unittest.TestCase):
    def wait(self, predicate, seconds=10):
        end = time.monotonic() + seconds
        while not predicate() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_close_ignores_late_status_errors_and_recovers_from_failed_close(self):
        self.app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            client = EngineClient(Path(directory), simulate=True)
            window = MainWindow(client)
            window.show()
            release = threading.Event()
            try:
                self.wait(lambda: window.snapshot is not None and not window.pending)
                window._finished("snapshot", None, "Lost connection")
                self.assertTrue(window.reconnect_button.isVisible())

                def failed_close():
                    release.wait(5)
                    raise RuntimeError("Engine still busy")

                with patch.object(client, "close", failed_close):
                    window.close()
                    self.assertFalse(window.timer.isActive())
                    self.assertFalse(window.campaign_page.timer.isActive())
                    window._finished("snapshot", None, "Interface is disconnected")
                    window.poll()
                    self.assertNotIn("snapshot", window.pending)
                    self.assertFalse(window.reconnect_button.isVisible())
                    release.set()
                    self.wait(lambda: "close" not in window.pending)
                    self.assertIn("Engine still busy", window.message.text())
                    self.assertTrue(window.timer.isActive())
                    self.assertTrue(window.campaign_page.timer.isActive())
                window.close()
                self.wait(lambda: not window.isVisible())
                self.assertTrue(client._closed)
            finally:
                release.set()
                if not client._closed:
                    window._closed_ready = True
                    window.close()
                    client.close()

    def test_guided_simulated_experiment_and_results(self):
        self.app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            client = EngineClient(Path(directory), simulate=True)
            window = None
            errors = []
            original = QMessageBox.warning
            QMessageBox.warning = lambda *args: errors.append(str(args[-1]))
            try:
                window = MainWindow(client)
                window.show()
                self.wait(
                    lambda: (
                        window.configuration is not None and window.snapshot is not None
                    )
                )
                window.connect_simulated()
                self.assertIn(
                    "Connect simulated instruments", window.activity_label.text()
                )
                self.wait(lambda: "connect-simulated-instruments" not in window.pending)
                client.experiment.set_source_line_state(
                    selector_port=7, status="air_filled"
                )
                window.poll()
                self.wait(
                    lambda: (
                        window.snapshot.runze_connected
                        and window.snapshot.emstat_connected
                    )
                )
                window.build_plan()
                self.wait(lambda: bool(window.plans) or bool(errors))
                self.assertFalse(errors)
                self.assertTrue(window.start.isEnabled())
                window.step_details.setChecked(True)
                window.show_plan([window.plans[0]] * 2, window.budget)
                self.assertEqual(window.review_methods_model.rows[1][2], "Experiment 1")
                self.assertFalse(window.preview.isColumnHidden(4))
                self.assertIn("µL", window.preview_model.headers[2])
                window.show_plan([window.plans[0]], window.budget)
                self.assertTrue(window.review_methods.isColumnHidden(2))
                window.go(2)
                self.app.processEvents()
                window.grab().save("/private/tmp/autonomous-flow-plan.png")
                window.start_queue(False)
                self.wait(lambda: "command-run_queue" not in window.pending)
                self.wait(lambda: bool(window.result_records))
                self.assertEqual(window.result_records[0][1].status, "completed")
                self.assertFalse(errors)
                window.go(3)
                window.poll()
                self.wait(lambda: bool(window.protocol_live.previous))
                self.app.processEvents()
                window.grab().save("/private/tmp/autonomous-flow-protocol.png")
                self.assertGreater(window.protocol_live.tree.topLevelItemCount(), 10)
                window.go(4)
                window.result_table.selectRow(0)
                window.results_actions.load_result()
                self.wait(lambda: window._last_measurement is not None)
                self.assertGreater(window._last_measurement.point_count, 0)
                self.assertEqual(window.pages.currentIndex(), 4)
                self.assertGreater(len(window.saved_axes.lines), 0)
                self.assertIsNot(window.axes, window.saved_axes)
                window.mark_peaks.setChecked(True)
                self.assertGreater(len(window.saved_axes.texts), 0)
                window.go(0)
                self.app.processEvents()
                window.grab().save("/private/tmp/autonomous-flow-desktop.png")
            finally:
                QMessageBox.warning = original
                if window:
                    window.timer.stop()
                    window._closed_ready = True
                    window.close()
                client.close()
