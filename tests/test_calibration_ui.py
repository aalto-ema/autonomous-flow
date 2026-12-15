import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox
from engine.process import EngineClient
from ui.qt.widgets import CurrentPageTabs
from ui.qt.window import MainWindow


class CalibrationDesktopTests(unittest.TestCase):
    def wait(self, condition, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not condition():
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_operator_can_collect_verify_and_activate_at_laptop_size(self):
        self.app = QApplication.instance() or QApplication([])
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S="0"),
            patch.object(
                QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
            ),
        ):
            client = EngineClient(root, simulate=True)
            window = None
            try:
                client.runze.connect(port="simulation")
                window = MainWindow(client)
                window.resize(1024, 720)
                window.show()
                window.go(1)
                page = window.calibration_page
                setup = next(
                    t
                    for t in window.findChildren(CurrentPageTabs)
                    if t.indexOf(page) >= 0
                )
                setup.setCurrentWidget(page)
                self.wait(lambda: bool(page.data) and not window.pending)
                self.assertEqual(page.steps.count(), 5)
                page.save()
                self.wait(
                    lambda: page.data["equipment_confirmed"] and not window.pending
                )
                page.prepare()
                self.wait(
                    lambda: bool(page.data.get("prepared")) and not window.pending
                )
                for count in range(1, 4):
                    page.collect()
                    self.wait(
                        lambda: bool(page.pending_reading()) and not window.pending
                    )
                    self.assertEqual(page.baseline_readings[1].value(), 0)
                    page.virtual_reading("baseline")
                    self.wait(
                        lambda count=count: (
                            len(
                                [
                                    r
                                    for r in page.data["runs"]
                                    if r["status"] == "measured"
                                ]
                            )
                            == count
                            and not window.pending
                        )
                    )
                page.propose_verify()
                self.wait(
                    lambda: (
                        len(page.data["runs"]) == 4
                        and bool(page.pending_reading())
                        and not window.pending
                    )
                )
                page.virtual_reading("verification")
                self.wait(
                    lambda: (
                        page.data["runs"][-1]["status"] == "measured"
                        and not window.pending
                    )
                )
                page.activate()
                self.wait(
                    lambda: (
                        abs(page.data["active_capacity_ml"] - 4.85) < 0.001
                        and not window.pending
                    )
                )
                for index in range(5):
                    page.steps.setCurrentIndex(index)
                    self.app.processEvents()
                    self.assertEqual(
                        page.steps.widget(index).horizontalScrollBar().maximum(), 0
                    )
                    if folder := os.environ.get("AF_CALIBRATION_SCREENSHOTS"):
                        Path(folder).mkdir(exist_ok=True)
                        window.grab().save(
                            str(Path(folder) / f"calibration-{index + 1}.png")
                        )
                self.assertEqual(page.results.rowCount(), 4)
                page.finish()
                self.wait(
                    lambda: not page.data["restore_required"] and not window.pending
                )
            finally:
                if window:
                    window._closed_ready = True
                    window.close()
                client.close()
