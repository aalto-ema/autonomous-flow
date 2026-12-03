import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QInputDialog

from engine.process import EngineClient
from ui.qt.conditions import edit_conditions, row_payload, row_settings
from ui.qt.templates import read_templates, save_template
from ui.qt.widgets import MethodEditor
from ui.qt.window import MainWindow


class CampaignUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, predicate):
        deadline = time.monotonic() + 15
        while not predicate() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_repeat_block_preserves_methods_and_template_and_campaign_plots(self):
        with tempfile.TemporaryDirectory() as directory:
            client = EngineClient(directory, simulate=True)
            w = MainWindow(client)
            w.show()
            try:
                self.wait(lambda: w.configuration is not None and not w.pending)
                w.simulation_example()
                self.wait(lambda: not w.pending)
                first = w.method.settings()
                w.queue.selectRow(0)
                w.duplicate_queue()

                def enter():
                    dialog = self.app.activeModalWidget()
                    editor = dialog.findChild(MethodEditor)
                    editor.inputs[0]["potential_v"].setValue(0.8)
                    editor.inputs[0]["conditioning_time_s"].setValue(1)
                    dialog.findChild(QDialogButtonBox).button(
                        QDialogButtonBox.StandardButton.Save
                    ).click()

                QTimer.singleShot(20, enter)
                edit_conditions(w, repeat=True)
                self.assertEqual(w.queue.rowCount(), 4)
                self.assertEqual(row_settings(w, 0), first)
                self.assertEqual(row_settings(w, 2).potential_v, 0.8)
                self.assertEqual(row_settings(w, 2).conditioning_time_s, 1)
                w.queue.selectRow(2)
                w.duplicate_queue()
                self.assertEqual(row_payload(w, 4), row_payload(w, 2))
                with patch.object(
                    QInputDialog, "getText", return_value=("Methods", True)
                ):
                    save_template(w)
                saved = read_templates(w)["Methods"]
                self.assertEqual(saved["rows"][2][2]["settings"]["potential_v"], 0.8)
                w.build_plan()
                self.wait(lambda: bool(w.plans))
                self.assertEqual(w.plans[0].measurement_settings, first)
                self.assertEqual(w.plans[2].measurement_settings.potential_v, 0.8)
                page = w.campaign_page
                page.load_setup()
                page.initial.setValue(1)
                page.total.setValue(2)
                page.start()
                self.wait(lambda: "command-run_campaign" not in w.pending)
                page.poll()
                self.wait(
                    lambda: (
                        page.state is not None and page.state["status"] == "completed"
                    )
                )
                self.assertEqual(page.state["status"], "completed", w.message.text())
                self.assertEqual(len(page.state["records"]), 2)
                self.assertEqual(len(page.canvas.figure.axes), 3)
            finally:
                w.timer.stop()
                w.campaign_page.timer.stop()
                w._closed_ready = True
                w.close()
                client.close()
