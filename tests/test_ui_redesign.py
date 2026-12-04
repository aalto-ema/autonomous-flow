"""Regression checks for complete templates, simulation entry and direct editing."""

import os
import tempfile
import time
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog

from engine.process import EngineClient
from engine.service import ExperimentEngine
from ui.qt.templates import read_templates, save_template
from ui.qt.theme import stylesheet
from ui.qt.widgets import FractionInput, number
from ui.qt.window import MainWindow


class RedesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, predicate):
        deadline = time.monotonic() + 15
        while not predicate() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_numeric_fields_render_and_percent_edit_round_trips(self):
        field = number(0.5, suffix=" V")
        field.setStyleSheet(stylesheet())
        field.show()
        self.app.processEvents()
        self.assertGreater(field.lineEdit().width(), 80)
        self.assertIn("0.5000", field.text())
        field.close()
        percent = FractionInput(0.25)
        percent.show()
        percent.setFocus()
        percent.selectAll()
        QTest.keyClicks(percent, "12.5")
        QTest.keyClick(percent, Qt.Key.Key_Return)
        self.assertAlmostEqual(percent.value(), 0.125)
        self.assertEqual(percent.text(), "12.5 %")
        percent.close()

    def test_example_complete_batch_template_and_search(self):
        with tempfile.TemporaryDirectory() as directory:
            client = EngineClient(directory, simulate=True)
            window = MainWindow(client)
            window.show()
            try:
                self.wait(
                    lambda: (
                        window.configuration is not None and window.snapshot is not None
                    )
                )
                window.simulation_example()
                self.wait(
                    lambda: (
                        "command-prepare_simulation_example" not in window.pending
                        and "sources" not in window.pending
                    )
                )
                self.assertEqual(
                    client.repository.current_recipe_allowances()[None], 100
                )
                window.queue.selectRow(0)
                window.duplicate_queue()
                self.assertEqual(window.queue.rowCount(), 2)
                with patch.object(
                    QInputDialog, "getText", return_value=("Example batch", True)
                ):
                    save_template(window)
                saved = read_templates(window)["Example batch"]
                self.assertEqual(len(saved["rows"]), 2)
                self.assertNotIn("tube_state", saved)
                self.assertNotIn("allowance", saved)
                window.build_plan()
                self.wait(lambda: bool(window.plans))
                self.assertEqual(window.experiment_tabs.currentIndex(), 2)
                window.start_queue(False)
                self.wait(lambda: "command-run_queue" not in window.pending)
                self.wait(lambda: len(window.result_records) == 2)
                matches = client.experiment.list_saved_experiment_runs(
                    search="replicate", limit=1
                )
                self.assertEqual(len(matches), 1)
                self.assertIn("replicate", matches[0].measurements[0].measurement_name)
                self.assertEqual(
                    client.experiment.list_saved_experiment_runs(
                        search="does-not-exist"
                    ),
                    (),
                )
                window.go(4)
                window.result_table.selectRow(0)
                self.wait(lambda: window._last_measurement is not None)
                self.assertTrue(window.saved_axes.lines)
            finally:
                window.timer.stop()
                window._closed_ready = True
                window.close()
                client.close()

    def test_zero_allowance_and_untracked_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.repository.record_recipe_allowance(stock_id=None, volume_ml=0)
                self.assertEqual(engine.repository.current_recipe_allowances()[None], 0)
                engine.repository.clear_recipe_allowance(stock_id=None)
                self.assertNotIn(None, engine.repository.current_recipe_allowances())
            finally:
                engine.close()

    def test_example_can_load_after_acknowledged_recovery(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.prepare_simulation_example()
                engine.configure_simulation(speed="fast", fail_next_transfer=True)
                with self.assertRaisesRegex(RuntimeError, "partial movement"):
                    engine.runze.aspirate(volume_ml=0.1, rpm=10, source="inlet")
                engine.runze.disconnect()
                self.assertEqual(
                    engine.experiment.snapshot.workflow_phase, "recovery_required"
                )
                with self.assertRaisesRegex(ValueError, "Maintenance"):
                    engine.prepare_simulation_example()
                engine.experiment.acknowledge_experiment_recovery()
                self.assertEqual(engine.experiment.snapshot.workflow_phase, "complete")
                self.assertTrue(engine.prepare_simulation_example())
                self.assertTrue(engine.runze.connected)
            finally:
                engine.close()

    def test_simulation_fault_and_profile_expansion(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ):
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                payload = asdict(engine.plumbing)
                payload["selector_ports"] = list(payload["selector_ports"]) + [
                    dict(
                        key="extra_stock",
                        label="Extra stock",
                        number=1,
                        source_kind="liquid",
                        source_line_dead_volume_ml=0.2,
                    )
                ]
                engine.configure_plumbing(payload)
                entries = engine.repository.load_current_source_configuration().entries
                self.assertEqual(len(entries), 4)
                self.assertTrue(
                    next(e for e in entries if e.source_config_key == "water").enabled
                )
                engine.close()
                engine = ExperimentEngine(Path(directory), simulate=True)
                engine.prepare_simulation_example()
                engine.configure_simulation(speed="fast", fail_next_transfer=True)
                with self.assertRaisesRegex(RuntimeError, "partial movement"):
                    engine.runze.aspirate(volume_ml=0.1, rpm=10, source="inlet")
                engine.runze.disconnect()
                engine.emstat.disconnect()
                with self.assertRaisesRegex(ValueError, "recovery"):
                    engine.configure_plumbing(payload)
            finally:
                engine.close()
