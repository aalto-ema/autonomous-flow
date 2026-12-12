"""Behavioral regressions for editable simulation setup and responsive controls."""

import json
import os
import tempfile
import threading
import time
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from adapters.simulated import SimulatedSyringe, simulated_current, simulation_axis
from config.runze_setup import RUNZE_PLUMBING
from engine.process import EngineClient
from engine.service import ExperimentEngine
from palmsens.emstat4s import ChronoamperometrySettings, CyclicVoltammetrySettings
from storage.experiment_repository import SourceStockComponentInput
from ui.qt.connections import (
    default_connections,
    load_connections,
    route_edges,
    validate_connections,
)
from ui.qt.widgets import ChoiceBox
from ui.qt.window import MainWindow


class SimulationRefinementTests(unittest.TestCase):
    def test_cv_vertices_polarity_concentration_and_scan_rate(self):
        settings = CyclicVoltammetrySettings(-0.3, 0.4, -0.4, 0.01, 0.1, 1)
        axis = simulation_axis(settings)
        potentials = [x for x, _ in axis]
        self.assertAlmostEqual(max(potentials), 0.4)
        self.assertAlmostEqual(min(potentials), -0.4)
        self.assertAlmostEqual(potentials[-1], -0.3)
        solution = [("Demo", 0.001)]
        currents = [
            simulated_current(settings, x, direction, solution) for x, direction in axis
        ]
        self.assertGreater(max(currents), 5)
        self.assertLess(min(currents), -5)
        concentrated = [
            simulated_current(settings, x, direction, [("Demo", 0.002)])
            for x, direction in axis
        ]
        faster = [
            simulated_current(
                replace(settings, scan_rate_v_per_s=0.4), x, direction, solution
            )
            for x, direction in axis
        ]
        self.assertGreater(max(concentrated), max(currents) * 1.8)
        self.assertGreater(max(faster), max(currents) * 1.8)

    def test_ca_decay_potential_and_blank(self):
        settings = ChronoamperometrySettings(0.1, 0.5, 5)

        def current(t, solution=(("Demo", 0.001),), method=settings):
            return simulated_current(method, t, 1, solution, time_s=t)

        self.assertGreater(current(0.1), current(2) * 2)
        self.assertLess(current(2, method=replace(settings, potential_v=-0.5)), 0)
        self.assertLess(abs(current(2, solution=())), 0.02)
        self.assertEqual(len(simulation_axis(settings)), 51)
        self.assertEqual(simulation_axis(settings)[-1][0], 5)

    def test_slow_transfer_stop_is_interruptible_and_reset_recovers(self):
        with patch.dict(os.environ, AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S="9"):
            pump = SimulatedSyringe()
            errors = []

            def transfer():
                try:
                    pump.move_plunger_to_position(100)
                except RuntimeError as error:
                    errors.append(error)

            worker = threading.Thread(target=transfer)
            worker.start()
            pump.emergency_stop()
            worker.join(1)
            self.assertFalse(worker.is_alive())
            self.assertTrue(errors)
            pump.reset_syringe()
            self.assertFalse(pump._stopped.is_set())

    def test_connected_ports_apply_in_place_and_survive_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.runze.connect()
                engine.emstat.connect()
                payload = asdict(engine.plumbing)
                payload["selector_ports"] = list(payload["selector_ports"]) + [
                    dict(
                        key="extra",
                        label="Extra",
                        number=1,
                        source_kind="liquid",
                        source_line_dead_volume_ml=0.2,
                    )
                ]
                engine.simulation = False
                engine.configure_plumbing(payload)
                self.assertTrue(engine.runze.connected)
                self.assertTrue(engine.emstat.connected)
                self.assertEqual(engine.runze._fluidics._plumbing, engine.plumbing)
                self.assertIn(
                    "extra",
                    [p.source_config_key for p in engine.experiment.snapshot.priming],
                )
            finally:
                engine.close()
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                self.assertIn("extra", [p.key for p in engine.plumbing.liquid_sources])
            finally:
                engine.close()

    def test_manual_stroke_limits_keep_status_and_allow_next_command(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                pump = engine.runze
                pump.connect()
                with self.assertRaisesRegex(ValueError, "Available to dispense: 0 mL"):
                    pump.dispense(volume_ml=0.1, rpm=10, destination="outlet")
                self.assertEqual(engine.experiment.snapshot.workflow_phase, "inactive")
                self.assertEqual(pump._syringe.trace, [])
                pump.aspirate(volume_ml=5, rpm=10, source="inlet")
                with self.assertRaisesRegex(ValueError, "Available to aspirate: 0 mL"):
                    pump.aspirate(volume_ml=0.1, rpm=10, source="inlet")
                self.assertEqual(len(pump._syringe.trace), 1)
                self.assertEqual(
                    pump.dispense(
                        volume_ml=5, rpm=10, destination="outlet"
                    ).syringe.position,
                    0,
                )
            finally:
                engine.close()

    def test_air_only_requires_confirmation_and_clears_all_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.runze.connect()
                args = dict(air_only=True, water_primed=False, rpm=10)
                with self.assertRaisesRegex(ValueError, "over waste"):
                    engine.invoke("experiment", "wash_all_lines", kwargs=args)
                self.assertFalse(engine.runze._syringe.trace)
                engine.invoke(
                    "experiment",
                    "wash_all_lines",
                    kwargs={**args, "all_tips_over_waste": True},
                )
                self.assertTrue(engine.runze._syringe.trace)
                self.assertTrue(
                    all(
                        s.status == "air_filled"
                        for s in engine.experiment.snapshot.priming
                    )
                )
            finally:
                engine.close()

    def test_whole_apparatus_wash_resumes_purge_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.runze.connect()
                engine.invoke(
                    "experiment",
                    "wash_all_lines",
                    kwargs={"water_primed": False, "rpm": 300},
                )
                self.assertEqual(
                    {stroke[3] for stroke in engine.runze._syringe.trace}, {300}
                )
                s = engine.experiment.snapshot
                self.assertEqual(s.workflow_phase, "sources_rinsed")
                self.assertEqual(
                    set(s.line_maintenance_source_ports),
                    {
                        p.number
                        for p in engine.plumbing.liquid_sources
                        if p != engine.plumbing.water
                    },
                )
            finally:
                engine.close()
            engine = ExperimentEngine(Path(directory), simulate=True)
            try:
                engine.runze.connect()
                engine.invoke("experiment", "air_empty_maintained_source_lines")
                self.assertEqual(
                    {stroke[3] for stroke in engine.runze._syringe.trace}, {300}
                )
                self.assertTrue(
                    all(
                        p.status == "air_filled"
                        for p in engine.experiment.snapshot.priming
                    )
                )
                self.assertEqual(engine.experiment.snapshot.workflow_phase, "complete")
                self.assertEqual(engine.runze.last_snapshot.syringe.position, 0)
                engine.runze._syringe.fail_next = True
                with self.assertRaisesRegex(RuntimeError, "partial movement"):
                    engine.invoke(
                        "experiment", "wash_all_lines", kwargs={"water_primed": True}
                    )
                self.assertEqual(
                    engine.experiment.snapshot.workflow_phase, "recovery_required"
                )
                self.assertTrue(
                    all(
                        p.status == "unknown"
                        for p in engine.experiment.snapshot.priming
                    )
                )
            finally:
                engine.close()

    def test_graph_routes_follow_edited_connections_in_both_directions(self):
        edges = default_connections(RUNZE_PLUMBING)
        nodes = {e[k] for e in edges for k in ("source", "target")}
        mixing = next(
            p.key
            for p in RUNZE_PLUMBING.selector_ports
            if p.destination_kind == "mixing_vessel"
        )
        forward = route_edges(edges, mixing, "waste")
        self.assertEqual(len(forward), 2)
        backward = route_edges(edges, "waste", mixing)
        self.assertEqual(
            backward, [(key, not direction) for key, direction in reversed(forward)]
        )
        self.assertEqual(route_edges(edges, "flow_cell", "emstat"), [])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_connections(edges + edges[:1], nodes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            edited = [e for e in edges if e["target"] != "waste"]
            path.write_text(
                json.dumps({"version": 2, "nodes": list(nodes), "connections": edited})
            )
            loaded = load_connections(path, RUNZE_PLUMBING, nodes)
            self.assertEqual(route_edges(loaded, mixing, "waste"), [])


class InterfaceRefinementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_invalid_port_draft_round_trip(self):
        from ui.qt.setup_editor import SetupEditor, QFileDialog

        editor = SetupEditor(RUNZE_PLUMBING)
        editor.save()
        from config.plumbing_profile import parse_plumbing

        self.assertEqual(parse_plumbing(editor.payload), RUNZE_PLUMBING)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "ports.json")
            editor.rows[0][0].setCurrentText("Water")
            editor.rows[0][1].setText("Draft tube")
            editor.save()
            self.assertTrue(editor.error.text())
            with patch.object(QFileDialog, "getSaveFileName", return_value=(path, "")):
                editor.export_draft()
            editor.rows[0][0].setCurrentText("Unused")
            with patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")):
                editor.import_draft()
            self.assertEqual(editor.rows[0][0].currentText(), "Water")
            self.assertEqual(editor.rows[0][1].text(), "Draft tube")

    def wait(self, predicate):
        deadline = time.monotonic() + 10
        while not predicate() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_long_choices_have_readable_popup_and_tooltip(self):
        box = ChoiceBox()
        label = "Keep a constant percentage across every mixture in this batch"
        box.addItem(label)
        box.resize(190, 40)
        box.show()
        box.showPopup()
        self.app.processEvents()
        self.assertGreater(box.view().minimumWidth(), box.width())
        self.assertEqual(box.toolTip(), label)
        box.hidePopup()
        box.close()

    def test_new_source_appears_in_recipe_and_fast_reads_do_not_flash(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ExperimentEngine(Path(directory), simulate=True)
            payload = asdict(engine.plumbing)
            payload["selector_ports"] = list(payload["selector_ports"]) + [
                dict(
                    key="extra",
                    label="Extra",
                    number=1,
                    source_kind="liquid",
                    source_line_dead_volume_ml=0.2,
                )
            ]
            substance = engine.repository.find_or_create_substance(
                key="demo", label="Demo"
            )
            stock = engine.repository.create_source_stock(
                components=[SourceStockComponentInput(substance, 0.01)]
            )
            replacement = engine.repository.create_source_stock(
                components=[SourceStockComponentInput(substance, 0.01)],
                batch_name="Fresh batch",
            )
            engine.close()
            client = EngineClient(directory, simulate=True)
            window = MainWindow(client)
            window.show()
            try:
                self.wait(
                    lambda: window.configuration is not None and not window.pending
                )
                window.connect_simulated()
                self.wait(lambda: not window.pending)
                from ui.qt.setup_editor import SetupEditor

                def apply(editor):
                    editor.payload = payload
                    return editor.DialogCode.Accepted

                with patch.object(SetupEditor, "exec", apply):
                    window.configure_ports()
                self.wait(lambda: not window.pending)
                self.assertIn("extra", window.apparatus.diagram.nodes)
                self.assertGreaterEqual(window.selector_port.findData(1), 0)
                self.assertTrue(client.runze.connected)
                fields = window.source_widgets[1]
                fields[0].setChecked(True)
                fields[1].setCurrentIndex(fields[1].findData(stock))
                window.save_sources()
                self.wait(lambda: not window.pending)
                self.assertIn(
                    1,
                    [entry.selector_port for entry in window.variable_stocks],
                    window.message.text() + " | " + window.source_hint.text(),
                )
                self.assertEqual(window.queue.columnCount(), 2)
                self.assertEqual(
                    window.queue.horizontalHeaderItem(1).text(), "Demo 10 mM (%)"
                )
                window.queue.cellWidget(0, 1).setValue(0.37)
                window.save_sources()
                self.wait(lambda: not window.pending)
                self.assertAlmostEqual(window.queue.cellWidget(0, 1).value(), 0.37)
                window.queue.selectRow(0)
                window.duplicate_queue()
                window.remove_queue()
                selector = window.source_widgets[1][1]
                selector.setCurrentIndex(selector.findData(replacement))
                window.save_sources()
                self.wait(lambda: not window.pending)
                name = "Fresh batch · Demo 10 mM"
                self.assertEqual(
                    window.queue.horizontalHeaderItem(1).text(), f"{name} (%)"
                )
                self.assertIn(name, window.queue.item(0, 0).text())
                self.assertEqual(window.queue.cellWidget(0, 1).value(), 0)
                window.undo_queue()
                self.assertEqual(window.queue.rowCount(), 1)
                config = window.configuration
                window.configuration = replace(
                    config,
                    entries=tuple(
                        replace(e, locked_fraction=0.25) if e.selector_port == 1 else e
                        for e in config.entries
                    ),
                )
                window.update_queue_columns()
                self.assertIn("25.0% fixed", window.queue.item(0, 0).text())
                self.assertNotIn("water only", window.queue.item(0, 0).text())
                before = window.navigation.isVisible()
                window.toggle_sidebar()
                self.assertNotEqual(window.navigation.isVisible(), before)
                window.toggle_sidebar()
                window.run("quick-read", lambda: None)
                self.assertFalse(window.activity.isVisible())
                self.wait(lambda: "quick-read" not in window.pending)
                QTest.qWait(500)
                self.assertFalse(window.activity.isVisible())
            finally:
                window.timer.stop()
                window._closed_ready = True
                window.close()
                client.close()
