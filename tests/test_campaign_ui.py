import copy
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QInputDialog

from engine.process import EngineClient
from ui.qt.campaign_plots import calculate_maps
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
                w.go(8)
                page = w.campaign_page
                page.load_setup()
                potential = w.method.inputs[0]["potential_v"]
                old = potential.value()
                potential.setValue(0.81)
                with self.assertRaisesRegex(ValueError, "Setup changed"):
                    page.spec()
                potential.setValue(old)
                page.ca_target.setCurrentIndex(1)
                self.assertTrue(page.ca_duration.isHidden())
                self.assertTrue(page.target_potential.isHidden())
                self.assertFalse(page.ca_start.isHidden())
                page.ca_start.setValue(0.5)
                page.ca_end.setValue(2)
                self.assertEqual(page.spec()["target"]["kind"], "ca_window")
                self.assertEqual(page.spec()["target"]["start_s"], 0.5)
                page.ca_target.setCurrentIndex(0)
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
                self.assertTrue(page.axis_y.isHidden())
                self.assertFalse(page.actions_by_name["Pause"].isEnabled())
                self.wait(lambda: len(page.canvas.figure.axes) == 3)
                self.wait(lambda: bool(page.trace_axes.lines))
                self.assertEqual(page.trace_axes.get_xlabel(), "Time (s)")
                # Compare two distinct pairs in a three-variable conditional model.
                state = copy.deepcopy(page.state)
                state["id"] = "three-variable-view"
                state["spec"]["variables"] += [
                    dict(key="run_time_s", label="Duration (s)", low=3, high=8),
                    dict(key="conditioning_time_s", label="Pulse (s)", low=0, high=2),
                ]
                for record in state["records"]:
                    record["values"] += [5, 1]
                page.timer.stop()
                # Drain the final real status reply before injecting a different campaign.
                self.wait(
                    lambda: "campaign-status" not in w.pending and not page.map_busy
                )
                page.show_state(state)
                page.axis_x.setCurrentIndex(0)
                page.axis_y.setCurrentIndex(1)
                page.pin_pair()
                page.axis_x.setCurrentIndex(1)
                page.axis_y.setCurrentIndex(2)
                started, release = threading.Event(), threading.Event()

                def slow_maps(*args):
                    started.set()
                    release.wait(5)
                    return calculate_maps(*args)

                try:
                    with patch(
                        "ui.qt.campaign_page.calculate_maps", side_effect=slow_maps
                    ):
                        page.draw()
                        self.wait(started.is_set)
                        heartbeat = []
                        QTimer.singleShot(0, lambda: heartbeat.append(True))
                        self.wait(lambda: bool(heartbeat))
                        self.assertTrue(page.map_busy)
                        release.set()
                        self.wait(
                            lambda: (
                                not page.map_busy and len(page.canvas.figure.axes) == 10
                            )
                        )
                finally:
                    release.set()
                self.assertEqual(len(page.pinned_pairs), 1)
                self.assertIn("Duration", page.pair_note.text())
                # An unchanged request reuses the rendered result.
                previous = page.last_rendered
                with patch.object(page.map_tasks, "run") as task:
                    page.calculate()
                    task.assert_not_called()
                self.assertEqual(page.last_rendered, previous)

            finally:
                w.timer.stop()
                w.campaign_page.timer.stop()
                w._closed_ready = True
                w.close()
                client.close()
