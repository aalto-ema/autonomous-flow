"""Regression checks for complete templates, simulation entry and direct editing."""

import os
import tempfile
import time
import unittest
from dataclasses import asdict, replace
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
                import json
                import zipfile
                from PySide6.QtWidgets import QMessageBox

                target = str(Path(directory) / "bundle.zip")
                with patch(
                    "ui.qt.results_actions.QFileDialog.getSaveFileName",
                    return_value=(target, ""),
                ):
                    window.results_actions.export_bundle()
                with zipfile.ZipFile(target) as bundle:
                    info = json.loads(bundle.read("metadata.json"))["experiments"][0]
                    self.assertIn("resolved_plan", info["mixture"])
                with patch.object(
                    QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
                ):
                    window.results_actions.repeat_result()
                self.wait(lambda: len(window.plans) == 1)
                self.assertIn("Repeat", window.plans[0].measurement_name)
                window.go(4)
                previous = window._last_measurement
                window.search.setText("unmatched-query")
                self.wait(lambda: not window.result_records)
                self.assertIn(
                    "No matching measurements", window.result_plot_hint.text()
                )
                self.assertFalse(window.saved_axes.lines)
                self.assertIsNone(window._last_measurement)
                self.assertFalse(window.objective_model.rows)
                window.result_plot_mode.setCurrentIndex(1)
                with patch("ui.qt.results_actions.QFileDialog.getSaveFileName") as save:
                    window.results_actions.export_bundle()
                    save.assert_not_called()
                window.results_actions.show_loaded(previous)
                self.assertEqual(window.result_plot_mode.currentIndex(), 0)
                self.assertIs(window._last_measurement, previous)
                self.assertTrue(window.saved_axes.lines)
            finally:
                window.timer.stop()
                window._closed_ready = True
                window.close()
                client.close()

    def test_maintenance_buttons_follow_phase_connection_and_command_state(self):
        with tempfile.TemporaryDirectory() as directory:
            client = EngineClient(directory, simulate=True)
            window = MainWindow(client)
            try:
                self.wait(lambda: window.snapshot is not None and not window.pending)
                base = window.snapshot
                buttons = {
                    button.text(): button
                    for button, _ in window.maintenance_prerequisites
                }
                rinse = buttons["Rinse lines"]
                empty = buttons["Empty maintained lines"]
                for phase in ("not_started", "sources_recovered", "sources_rinsed"):
                    window.snapshot = replace(
                        base,
                        runze_connected=True,
                        experiment=replace(
                            base.experiment, line_maintenance_phase=phase
                        ),
                    )
                    window.update_buttons()
                    self.assertEqual(rinse.isEnabled(), phase == "sources_recovered")
                    self.assertEqual(empty.isEnabled(), phase == "sources_rinsed")
                    self.assertEqual(window.purge_button.isEnabled(), empty.isEnabled())
                window.pending.add("command-wash")
                window.update_buttons()
                self.assertFalse(window.purge_button.isEnabled())
                window.pending.remove("command-wash")
                window.snapshot = replace(window.snapshot, runze_connected=False)
                window.update_buttons()
                self.assertFalse(window.purge_button.isEnabled())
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
