"""A compact water-calibration guide; every device action belongs to the engine."""

from common.atomic_write import atomic_open, write_json
import copy
import csv
import json
import statistics
from typing import Any
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.qt.widgets import ChoiceBox, CurrentPageTabs, integer, number
from runze.sy01b import SY01B_MAX_DYNAMIC_SPEED_RPM


class CalibrationPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.data: dict[str, Any] = {}
        self.write_buttons = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = self.note(layout, "Loading calibration…")
        tools = QHBoxLayout()
        layout.addLayout(tools)
        for label, fn in (
            ("Save progress", self.save),
            ("Export file…", self.export_file),
            ("Load file…", self.import_file),
            ("New session…", self.reset),
        ):
            tools.addWidget(self.button(label, fn))
        tools.addStretch()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumHeight(5)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.steps = CurrentPageTabs()
        layout.addWidget(self.steps, 1)
        self.setup_step()
        self.tubes_step()
        self.collect_step()
        self.verify_step()
        self.review_step()
        footer = QHBoxLayout()
        layout.addLayout(footer)
        back = self.button(
            "← Previous",
            lambda: self.steps.setCurrentIndex(max(0, self.steps.currentIndex() - 1)),
            write=False,
        )
        nxt = self.button(
            "Next step →",
            lambda: self.steps.setCurrentIndex(min(4, self.steps.currentIndex() + 1)),
            write=False,
        )
        footer.addWidget(back)
        footer.addStretch()
        footer.addWidget(nxt)
        self.w.tasks.finished.connect(self.finished)
        self.reload()

    def button(self, text, callback, *, write=True):
        button = QPushButton(text)
        button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        button.setAccessibleName(text)
        button.clicked.connect(lambda: self.attempt(callback))
        if write:
            self.write_buttons.append(button)
        return button

    def attempt(self, callback):
        try:
            callback()
        except (ValueError, KeyError, OSError, TypeError) as error:
            self.status.setText(str(error))
            QMessageBox.warning(self, "Calibration", str(error))

    def note(self, layout, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(label)
        return label

    def page(self, title):
        area = QScrollArea()
        area.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("pageSurface")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        area.setWidget(content)
        self.steps.addTab(area, title)
        return layout

    def form(self, layout):
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        layout.addLayout(form)
        return form

    def setup_step(self):
        box = self.page("1 · Prepare")
        self.note(
            box,
            "Calibrate with clean water. First measure the tubing, then collect about 10 mL per delivery test. Start with ±5% acceptance (9.5–10.5 mL at 10 mL). You can change that limit below.",
        )
        self.note(
            box,
            "Use a clean, level measuring cylinder and read the bottom of the water meniscus at eye level. Let bubbles and droplets settle consistently. Collect into the cylinder directly; pouring from another container can leave water behind. Check the cylinder markings rather than assuming these defaults.",
        )
        form = self.form(box)
        self.cylinder = number(25, 1, 1000, 1, " mL")
        self.division = number(0.1, 0.01, 100, 2, " mL")
        self.tolerance = number(5, 0.1, 20, 1, " %")
        self.cylinder_label = QLineEdit()
        self.cylinder_label.setPlaceholderText(
            "Optional cylinder ID / class / marked tolerance"
        )
        form.addRow("Cylinder capacity", self.cylinder)
        form.addRow("Smallest marked division", self.division)
        form.addRow("Acceptable delivery error", self.tolerance)
        form.addRow("Cylinder identification", self.cylinder_label)
        self.resolution = self.note(box, "")
        self.division.valueChanged.connect(self.resolution_hint)
        self.cylinder.valueChanged.connect(self.resolution_hint)
        self.notes = QTextEdit()
        self.notes.setPlaceholderText(
            "Operator, water temperature, tubing changes, observations…"
        )
        self.notes.setMaximumHeight(85)
        box.addWidget(self.notes)
        box.addWidget(self.button("Save checked cylinder details", self.save))
        self.note(
            box,
            "Connect and initialize the pump in Laboratory → Instruments. No electrochemical measurement is needed. Finish any experiment or recovery before starting water tests. Use Stop instruments in the top bar to interrupt a test.",
        )
        if self.w.client.info["simulation"]:
            self.note(
                box,
                "SIMULATION: no real water moves. The guide provides virtual readings from a syringe that delivers 3% less than its nominal volume, so you can practice the correction and verification workflow. These records cannot be loaded into Instruments mode.",
            )
        box.addStretch()

    def resolution_hint(self):
        target = max(10, 20 * self.division.value())
        self.resolution.setText(
            f"Suggested collection: {target:g} mL or more, using a cylinder with at least {target * 1.1:g} mL capacity. "
            f"At 10 mL, one marked division is {100 * self.division.value() / 10:g}% of the target. "
            "This describes readability, not a certified uncertainty."
        )

    def tubes_step(self):
        box = self.page("2 · Tube volumes")
        self.note(
            box,
            "Measure each route separately. Collecting 10 mL helps delivery testing, but it does not make a 0.5 mL tube-volume difference more readable. Use a finer measure or record a dimensional estimate when needed.",
        )
        self.route = ChoiceBox()
        self.route.setMinimumContentsLength(25)
        box.addWidget(self.route)
        self.route_help = self.note(box, "")
        self.route.currentIndexChanged.connect(self.show_route)
        self.method = ChoiceBox()
        self.method.addItem("Water withdrawn to fill a dry route", "cylinder")
        self.method.addItem("Estimate from tubing dimensions", "dimensions")
        box.addWidget(self.method)
        self.cylinder_fields = QWidget()
        form = QFormLayout(self.cylinder_fields)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.tube_initial = number(10, 0, 1000, 2, " mL")
        self.tube_final = number(9.5, 0, 1000, 2, " mL")
        form.addRow("Cylinder before filling", self.tube_initial)
        form.addRow("Cylinder after filling", self.tube_final)
        box.addWidget(self.cylinder_fields)
        self.dimensions_fields = QWidget()
        form = QFormLayout(self.dimensions_fields)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.diameter = number(1, 0.01, 100, 3, " mm")
        self.length = number(500, 0.1, 100000, 1, " mm")
        self.extra = number(0, 0, 1000, 3, " mL")
        form.addRow("Internal diameter", self.diameter)
        form.addRow("Tube length", self.length)
        form.addRow("Known fitting / cell volume", self.extra)
        box.addWidget(self.dimensions_fields)
        self.method.currentIndexChanged.connect(self.show_route)
        self.tube_result = self.note(box, "")
        for field in (
            self.tube_initial,
            self.tube_final,
            self.diameter,
            self.length,
            self.extra,
        ):
            field.valueChanged.connect(self.show_route)
        row = QHBoxLayout()
        box.addLayout(row)
        row.addWidget(self.button("Record this route", self.record_tube))
        row.addWidget(self.button("Clear route readings", self.clear_tube))
        row.addStretch()
        self.tube_table = self.table(
            box, ["Route", "Configured mL", "Recorded mL", "Basis"]
        )
        box.addWidget(self.button("Review and apply tube volumes…", self.apply_tubes))
        self.note(
            box,
            "Tube values update the actual plumbing configuration. They do not change clearances, rinse doses or vessel reserve automatically; those are operational allowances to validate separately. Applying volume measurements preserves bottle assignments and invalidates old delivery plans.",
        )

    def show_route(self):
        if not hasattr(self, "tube_result"):
            return
        dimensions = self.method.currentData() == "dimensions"
        self.dimensions_fields.setVisible(dimensions)
        self.cylinder_fields.setVisible(not dimensions)
        if not self.data or self.route.currentIndex() < 0:
            return
        target = next(
            t for t in self.data["targets"] if t["key"] == self.route.currentData()
        )
        instructions = (
            "Measure internal diameter and length. Include independently known fittings/cell capacity. This is an estimate; nominal tube dimensions do not measure valve cavities."
            if dimensions
            else "With the pump idle, isolate this route and begin dry. Using an independent hand syringe, draw water from the graduated cylinder to fill the route exactly to its end without bubbles. Do not include water left in the filling syringe or spilled outside the route. Record the cylinder decrease. If the change is too small to read, use a finer measure or a dimensional estimate. Reconnect correctly before operating the pump."
        )
        self.route_help.setText(
            f"{target['route']}\n{target['help']}\n\n{instructions}"
        )
        try:
            from config.calibration import tube_reading

            result = tube_reading(self.tube_input())["value_ml"]
            relative = 100 * self.division.value() / result
            self.tube_result.setText(
                f"Proposed route volume: {result:.3f} mL · current {target['value']:.3f} mL. "
                + (
                    "Dimensional estimate."
                    if dimensions
                    else f"One cylinder division is {relative:.1f}% of this volume; use a finer measure if that is too coarse."
                )
            )
        except ValueError as error:
            self.tube_result.setText(str(error))

    def tube_input(self):
        return dict(
            method=self.method.currentData(),
            initial_ml=self.tube_initial.value(),
            final_ml=self.tube_final.value(),
            diameter_mm=self.diameter.value(),
            length_mm=self.length.value(),
            extra_ml=self.extra.value(),
        )

    def collect_step(self):
        box = self.page("3 · Collect water")
        self.note(
            box,
            "Use syringe delivery to calibrate the volume per motor step. Use bottle-to-vessel delivery to check the complete recipe path; route losses never become a syringe correction.",
        )
        form = self.form(box)
        self.kind = ChoiceBox()
        self.kind.setMinimumContentsLength(38)
        self.kind.addItem("Syringe delivery · correction allowed", "syringe")
        self.kind.addItem("Bottle → mixing vessel · validation only", "route")
        self.source = ChoiceBox()
        self.source.setMinimumContentsLength(24)
        for port in self.w.plumbing.liquid_sources:
            self.source.addItem(f"{port.label} · port {port.number}", port.number)
        self.source.setCurrentIndex(self.source.findData(self.w.plumbing.water.number))
        self.target = number(10, 0.1, 500, 2, " mL")
        self.doses = integer(1, 1, 200)
        self.doses.setToolTip(
            "Example: collect 50 separate 0.2 mL deliveries in one 10 mL reading."
        )
        self.doses.valueChanged.connect(self.collection_hint)
        self.target.valueChanged.connect(self.collection_hint)
        self.rpm = number(75, 1, SY01B_MAX_DYNAMIC_SPEED_RPM, 0, " rpm")
        self.aspiration = number(10, 1, SY01B_MAX_DYNAMIC_SPEED_RPM, 0, " rpm")
        for label, widget in (
            ("Test", self.kind),
            ("Water source", self.source),
            ("Total in cylinder", self.target),
            ("Doses per cylinder (route only)", self.doses),
            ("Dispense / handling speed", self.rpm),
            ("Aspiration speed", self.aspiration),
        ):
            form.addRow(label, widget)
        self.diagram = self.note(box, "")
        self.kind.currentIndexChanged.connect(self.collection_hint)
        self.source.currentIndexChanged.connect(self.collection_hint)
        self.collection_hint()
        self.note(
            box,
            "A · Prepare to waste. Fill the selected bottle with water and keep the cylinder aside. The guide automatically fills and conditions the selected path.",
        )
        box.addWidget(self.button("Prepare water path to waste…", self.prepare))
        self.prepared_note = self.note(box, "Water path not prepared in this session.")
        self.note(
            box,
            "B · Place the cylinder under the indicated tip and run one collection. Read, save and empty it. Repeat three syringe collections at the same target and speeds before calculating a correction.",
        )
        self.collect_button = self.button("Run one collection…", self.collect)
        box.addWidget(self.collect_button)
        self.reading_panel(box, "baseline")
        box.addStretch()

    def update_sources(self):
        previous = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        for port in self.w.plumbing.liquid_sources:
            self.source.addItem(f"{port.label} · port {port.number}", port.number)
        self.source.setCurrentIndex(max(0, self.source.findData(previous)))
        self.source.blockSignals(False)
        self.collection_hint()

    def collection_hint(self):
        syringe = self.kind.currentData() == "syringe"
        if syringe:
            self.source.setCurrentIndex(
                self.source.findData(self.w.plumbing.water.number)
            )
        self.source.setEnabled(not syringe)
        self.doses.setEnabled(not syringe)
        self.diagram.setText(
            "Water → selector → syringe IN → syringe OUT → measuring cylinder\nUse the OUT discharge tip. The paths stay water-filled between syringe collections."
            if syringe
            else "Water bottle → selector / syringe motion → mixing-vessel delivery tube → measuring cylinder\nCollect at the mixing-vessel inlet instead of in the vessel. Keep the original route tubing. The normal air chase is included."
            + f"\n{self.doses.value()} separate deliveries of {self.target.value() / self.doses.value():.5g} mL. One cylinder reading estimates mean dose, not dose-to-dose scatter."
        )

    def reading_panel(self, layout, key):
        self.note(
            layout,
            "Enter the cylinder reading (final minus initial). A zero delivery can be recorded as a failed test.",
        )
        row = QHBoxLayout()
        layout.addLayout(row)
        initial = number(0, 0, 1000, 2, " mL")
        final = number(0, 0, 1000, 2, " mL")
        initial.setAccessibleName("Cylinder initial reading")
        final.setAccessibleName("Cylinder final reading")
        row.addWidget(QLabel("Initial"))
        row.addWidget(initial)
        row.addWidget(QLabel("Final"))
        row.addWidget(final)
        row.addStretch()
        setattr(self, key + "_readings", (initial, final))
        reading_actions = QHBoxLayout()
        layout.addLayout(reading_actions)
        save = self.button("Save cylinder reading", lambda: self.record(key))
        save.setProperty("reading_key", key)
        reading_actions.addWidget(save)
        if self.w.client.info["simulation"]:
            virtual = self.button(
                "Use virtual cylinder reading", lambda: self.virtual_reading(key)
            )
            virtual.setProperty("reading_key", key)
            reading_actions.addWidget(virtual)
        reading_actions.addStretch()
        label = self.note(layout, "No collection is awaiting a reading.")
        setattr(self, key + "_pending", label)

    def verify_step(self):
        box = self.page("4 · Verify correction")
        self.correction = self.note(
            box, "Record at least three direct syringe collections in step 3."
        )
        self.note(
            box,
            "The proposed correction is used only for a fresh test first. The app uses the same water path, target and speeds automatically. Empty the cylinder before starting. Future experiments retain their current calibration until the measured verification passes and you activate it.",
        )
        box.addWidget(
            self.button(
                "Calculate correction and run verification…", self.propose_verify
            )
        )
        box.addWidget(self.button("Repeat verification collection…", self.verify))
        self.reading_panel(box, "verification")
        self.activate_button = self.button(
            "Use verified correction for future dosing", self.activate
        )
        box.addWidget(self.activate_button)
        self.note(
            box,
            "The initial acceptance limit is ±5%, editable in step 1. Passing at 10 mL validates that collection and those speeds. Smaller recipe additions and other liquids still need their own checks. A failed verification leaves the previous dosing calibration active.",
        )
        box.addStretch()

    def review_step(self):
        box = self.page("5 · Review")
        self.summary = self.note(box, "No calibration measurements yet.")
        self.results = self.table(
            box, ["Test", "Target mL", "Measured mL", "Error", "Outcome", "Status"]
        )
        row = QHBoxLayout()
        box.addLayout(row)
        row.addWidget(self.button("Exclude selected collection…", self.exclude))
        row.addWidget(self.button("Export measurements CSV…", self.export_csv))
        row.addWidget(self.button("Export calibration file…", self.export_file))
        row.addStretch()
        self.note(
            box,
            "Finish by moving the syringe OUT tube back to waste. The purge clears water from the common line and OUT tubing. Water remains in source tubes: after returning stock bottles, inspect/empty/prime the relevant source lines through Maintenance before experiments. Source-line labels remain unknown until reviewed.",
        )
        box.addWidget(
            self.button("Finish: purge common and outlet lines to waste…", self.finish)
        )
        self.note(
            box,
            "Files include cylinder details, route measurements, test commands, raw readings, and correction evidence. Loading a file does not run the pump or activate an imported correction; use fresh tests before changing dosing on this apparatus.",
        )

        self.note(
            box,
            "For an independent check, import a balance CSV. Group repeats by source, workflow, RPM and volumes. The report stays in this workspace and cannot activate a correction.",
        )
        box.addWidget(
            self.button("Check delivery from balance CSV…", self.check_balance)
        )

    def check_balance(self):
        from analysis.delivery import FIELDS, save_report
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        dialog = QDialog(self)
        dialog.setWindowTitle("Independent delivery check")
        layout = QVBoxLayout(dialog)
        self.note(
            layout,
            "1. Use one row per delivery. Record the before and after masses of the same receiving vessel in grams and the liquid density in g/mL. Divide the recipe target and pump setting in µL by 1,000 to enter mL.",
        )
        self.note(
            layout,
            "2. Copy these headers into a comma-separated UTF-8 file. Repeat readings with matching conditions are grouped.",
        )
        self.note(layout, FIELDS)
        self.note(
            layout,
            "3. Select the CSV to save the readings and summary in delivery-validation. The current calibration is recorded as context at import time.",
        )
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        file, _ = QFileDialog.getOpenFileName(
            self, "Balance measurements", "", "CSV (*.csv)"
        )
        if not file:
            return
        root = self.w.client.root
        simulation = self.w.client.info["simulation"]
        client = self.w.client

        def ready(result):
            path, groups = result
            box = QMessageBox(self)
            box.setWindowTitle("Delivery check")
            box.setText(
                f"{len(groups)} groups saved to {path}. Open details for the mean and signed bias. No dosing settings changed."
            )
            box.setDetailedText(
                "\n".join(
                    f"{r['source']} · {r['workflow']} · {r['rpm']} RPM · n={r['n']} · mean {r['mean_delivered_ml']:.5g} mL · vs requested {r['requested_ml']:g} mL {r['bias_vs_requested_percent']:+.2f}% · vs pump {r['commanded_ml']:g} mL {r['bias_vs_commanded_percent']:+.2f}%"
                    for r in groups
                )
            )
            box.exec()

        self.w.run(
            "balance-report",
            lambda: save_report(
                root,
                file,
                simulation=simulation,
                calibration=client.engine.calibration_profile(),
            ),
            ready,
        )

    def table(self, layout, columns):
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        table.setMinimumHeight(155)
        table.setMaximumHeight(265)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)
        return table

    def rows(self, table, rows):
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                table.setItem(i, j, item)
        table.resizeColumnsToContents()
        table.setColumnWidth(0, min(260, table.columnWidth(0)))
        table.setMaximumHeight(
            max(155, min(265, table.horizontalHeader().height() + 30 * len(rows) + 6))
        )

    def reload(self):
        self.w.run(
            "calibration-load",
            lambda: self.w.client.engine.calibration_profile(),
            self.receive,
        )

    def command(self, name, args=None, callback=None):
        self.status.setText(
            name.removeprefix("calibration_").replace("_", " ").capitalize() + "…"
        )

        def done(data):
            self.receive(data)
            if callback:
                callback(data)

        self.w.call("engine", name, args or {}, done)

    def finished(self, key, value, error):
        if key.startswith("command-calibration_") or key == "calibration-load":
            if error:
                self.status.setText(error)
            self.update_controls()

    def update_controls(self):
        busy = bool(
            self.w.pending - {"snapshot", "events", "live-points", "campaign-status"}
        ) or bool(self.w.snapshot and self.w.snapshot.busy)
        self.progress.setVisible(busy)
        for button in self.write_buttons:
            enabled = not busy and bool(self.data)
            if key := button.property("reading_key"):
                pending = self.pending_reading()
                enabled = enabled and bool(
                    pending and pending["verification"] == (key == "verification")
                )
            button.setEnabled(enabled)
        candidate = self.data.get("candidate")
        if candidate:
            checks = [
                r for r in self.data["runs"] if r["candidate_id"] == candidate["id"]
            ]
            self.activate_button.setEnabled(
                not busy
                and not candidate.get("activated_at")
                and bool(
                    checks
                    and checks[-1]["status"] == "measured"
                    and checks[-1]["within_limit"]
                )
                and self.pending_reading() is None
            )
        else:
            self.activate_button.setEnabled(False)

    def receive(self, data):
        self.data = data
        eq = data["equipment"]
        self.cylinder.setValue(eq["capacity_ml"])
        self.division.setValue(eq["division_ml"])
        self.tolerance.setValue(eq["tolerance_percent"])
        self.cylinder_label.setText(eq["label"])
        self.notes.setPlainText(data["notes"])
        self.resolution_hint()
        previous = self.route.currentData()
        self.route.blockSignals(True)
        self.route.clear()
        for target in data["targets"]:
            self.route.addItem(target["label"], target["key"])
        self.route.setCurrentIndex(max(0, self.route.findData(previous)))
        self.route.blockSignals(False)
        self.show_route()
        tube_rows = []
        for t in data["targets"]:
            readings = data["tubes"].get(t["key"], [])
            tube_rows.append(
                (
                    t["label"],
                    f"{t['value']:.3f}",
                    f"{statistics.mean(r['value_ml'] for r in readings):.3f}"
                    if readings
                    else "—",
                    readings[-1]["method"] if readings else "Not recorded",
                )
            )
        self.rows(self.tube_table, tube_rows)
        prepared = data.get("prepared")
        self.prepared_note.setText(
            f"Prepared: {prepared['kind']} · port {prepared['source_port']} · {prepared['rpm']} / {prepared['aspiration_rpm']} rpm"
            if prepared
            else "Water path not prepared. Prepare again after other manual operations or reconnecting."
        )
        candidate = data.get("candidate")
        text = f"Active conversion: {data['active_capacity_ml']:.4f} mL per full syringe stroke."
        if candidate:
            text += f"\nProposed: {candidate['capacity_ml']:.4f} mL per stroke, based on {len(candidate['basis_ids'])} collections. "
            text += (
                "Activated after measured verification."
                if candidate.get("activated_at")
                else "Pending verification / activation."
            )
        else:
            text += (
                "\nCollect three syringe measurements before proposing a correction."
            )
        self.correction.setText(text)
        rows = []
        all_runs = data["runs"] + data.get("imported_history", [])
        for index, r in enumerate(all_runs):
            label = (
                "Verification"
                if r["verification"]
                else "Syringe"
                if r["kind"] == "syringe"
                else f"Port {r['source_port']} → vessel"
            )
            if r.get("dose_count", 1) > 1:
                label += f" · {r['dose_count']} doses"
                if "mean_dose_ml" in r:
                    label += f" · mean {r['mean_dose_ml']:.5g} mL"
            if index >= len(data["runs"]):
                label = "Imported · " + label
            rows.append(
                (
                    label,
                    f"{r['commanded_ml']:.2f}",
                    f"{r['measured_ml']:.2f}" if "measured_ml" in r else "—",
                    f"{r['error_percent']:+.2f}%" if "error_percent" in r else "—",
                    ("Within limit" if r["within_limit"] else "Outside limit")
                    if "within_limit" in r
                    else "—",
                    "Active verification"
                    if r["id"] == data.get("active_evidence", {}).get("verified_run")
                    else r["status"].replace("_", " ").capitalize(),
                )
            )
        self.rows(self.results, rows)
        pending = self.pending_reading()
        if pending and pending["id"] != getattr(self, "_reading_id", None):
            self._reading_id = pending["id"]
            for key in ("baseline", "verification"):
                initial, final = getattr(self, key + "_readings")
                initial.setValue(0)
                final.setValue(0)
                final.setSpecialValueText("Enter reading")
        for key in ("baseline", "verification"):
            label = getattr(self, key + "_pending")
            matches = pending and bool(pending["verification"]) == (
                key == "verification"
            )
            label.setText(
                f"Collection complete: {pending['commanded_ml']:.2f} mL commanded. Read the cylinder now."
                if matches and pending is not None
                else "No collection is awaiting a reading here."
            )
        self.summary.setText(
            text
            + f"\n{len(data['tubes'])} routes recorded · {sum(r['status'] == 'measured' for r in data['runs'])} delivery readings · tolerance ±{eq['tolerance_percent']:g}%."
            + (
                f"\n{len(data.get('imported_history', []))} imported historical records retained in the file; fresh tests are required for correction."
                if data.get("imported_history")
                else ""
            )
        )
        self.status.setText(
            ("Simulation" if data["simulation"] else "Instruments")
            + " · Calibration saved in this workspace"
            if data["revision"]
            else "Check cylinder details to start. Defaults are not measured values."
        )
        if data.get("restore_required"):
            self.status.setText(
                "Calibration water path active · finish the purge in step 5 before experiments"
            )
        count = sum(
            r["kind"] == "syringe"
            and not r["verification"]
            and r["status"] == "measured"
            for r in data["runs"]
        )
        hint = (
            "Record the cylinder reading"
            if pending
            else "Collect under syringe OUT"
            if prepared and prepared["kind"] == "syringe"
            else "Collect at the vessel inlet"
            if prepared
            else "Check equipment and routing"
        )
        self.status.setText(
            self.status.text()
            + f"\nActive {data['active_capacity_ml']:.4f} mL/stroke · {count} baseline readings in session · "
            + hint
        )
        self.update_controls()

    def pending_reading(self):
        return (
            next(
                (r for r in self.data["runs"] if r["status"] == "awaiting_reading"),
                None,
            )
            if self.data
            else None
        )

    def save(self):
        self.command(
            "calibration_save",
            dict(
                equipment=dict(
                    capacity_ml=self.cylinder.value(),
                    division_ml=self.division.value(),
                    tolerance_percent=self.tolerance.value(),
                    label=self.cylinder_label.text(),
                ),
                notes=self.notes.toPlainText(),
            ),
        )

    def record_tube(self):
        self.command(
            "calibration_tube",
            dict(target=self.route.currentData(), reading=self.tube_input()),
        )

    def clear_tube(self):
        self.command(
            "calibration_tube", dict(target=self.route.currentData(), reading=None)
        )

    def confirm(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def apply_tubes(self):
        changes = []
        for t in self.data["targets"]:
            readings = self.data["tubes"].get(t["key"], [])
            if readings:
                changes.append(
                    f"{t['label']}: {t['value']:.3f} → {statistics.mean(r['value_ml'] for r in readings):.3f} mL"
                )
        if not changes:
            raise ValueError("Record a route measurement first")
        if self.confirm(
            "Apply measured route volumes",
            "\n".join(changes)
            + "\n\nApply to plumbing and invalidate old delivery plans?",
        ):
            self.command("calibration_apply_tubes", callback=self.refresh_configuration)

    def refresh_configuration(self, _):
        self.w.refresh_plumbing()
        self.w.invalidate_plan()
        self.w.reload_sources()

    def prepare(self):
        if self.confirm(
            "Prepare water path",
            "Selected bottle contains clean water; syringe is empty; air port is open; syringe OUT and the mixing-vessel discharge go to waste. The cylinder is not collecting yet.\n\nRun automatic preparation?",
        ):
            self.command(
                "calibration_prepare",
                dict(
                    kind=self.kind.currentData(),
                    source_port=self.source.currentData(),
                    rpm=int(self.rpm.value()),
                    aspiration_rpm=int(self.aspiration.value()),
                    confirmed=True,
                ),
            )

    def collect(self):
        prepared = self.data.get("prepared")
        expected = dict(
            kind=self.kind.currentData(),
            source_port=self.source.currentData(),
            rpm=int(self.rpm.value()),
            aspiration_rpm=int(self.aspiration.value()),
        )
        if not prepared or any(prepared[k] != v for k, v in expected.items()):
            raise ValueError("Prepare the selected water path at these speeds first")
        tip = (
            "syringe OUT" if prepared["kind"] == "syringe" else "mixing-vessel delivery"
        )
        doses = 1 if prepared["kind"] == "syringe" else self.doses.value()
        if self.confirm(
            "Collect water",
            f"Place the empty cylinder directly under the {tip} tip. Keep the tip above the collected water and preserve its height.\n\nCollect {doses} × {self.target.value() / doses:.5g} mL ({self.target.value():g} mL total) automatically?",
        ):
            self.command(
                "calibration_run",
                dict(
                    requested_ml=self.target.value(), confirmed=True, dose_count=doses
                ),
            )

    def record(self, key, *, virtual=False):
        pending = self.pending_reading()
        if not pending or bool(pending["verification"]) != (key == "verification"):
            raise ValueError("Run a collection in this step first")
        initial, final = getattr(self, key + "_readings")
        if final.value() < initial.value():
            raise ValueError("Final reading must be at least the initial level.")
        if final.value() == initial.value() and not self.confirm(
            "Confirm zero delivery",
            "Record this collection as a measured failure with no water delivered?",
        ):
            return
        previous = next(
            (r for r in reversed(self.data["runs"]) if r["status"] == "measured"), None
        )
        if (
            not virtual
            and previous
            and previous["initial_ml"] == initial.value()
            and previous["final_ml"] == final.value()
            and not self.confirm(
                "Identical reading",
                "These readings match the previous collection. Confirm you measured the new collection independently.",
            )
        ):
            return
        self.command(
            "calibration_record",
            dict(
                run_id=pending["id"], initial_ml=initial.value(), final_ml=final.value()
            ),
        )

    def virtual_reading(self, key):
        pending = self.pending_reading()
        if not pending or "simulated_reading_ml" not in pending:
            raise ValueError("Run a simulated collection first")
        initial, final = getattr(self, key + "_readings")
        initial.setValue(0)
        final.setValue(pending["simulated_reading_ml"])
        self.record(key, virtual=True)

    def propose_verify(self):
        if self.confirm(
            "Calculate and verify",
            "Empty the cylinder and place it under syringe OUT. The guide will calculate a correction from your direct syringe measurements and immediately run a fresh verification collection. The active dosing calibration stays unchanged until you record a passing result and activate it. Continue?",
        ):
            self.command(
                "calibration_propose",
                callback=lambda _: self.command(
                    "calibration_run", dict(verification=True, confirmed=True)
                ),
            )

    def verify(self):
        if self.confirm(
            "Repeat verification",
            "Empty the cylinder and place it under syringe OUT. Run another verification collection using the proposed correction?",
        ):
            self.command("calibration_run", dict(verification=True, confirmed=True))

    def activate(self):
        self.command("calibration_activate", callback=self.refresh_configuration)

    def finish(self):
        if self.confirm(
            "Finish calibration",
            "Move syringe OUT back to waste. Purge the common and outlet paths with air now? Source tubes will still need inspection before returning to stock solutions.",
        ):
            self.command("calibration_finish", dict(confirmed=True))

    def reset(self):
        if self.confirm(
            "New calibration session",
            "Archive this session and start new readings? The active dosing calibration stays in place.",
        ):
            self.command("calibration_reset")

    def export_file(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Export calibration", "water-calibration.json", "Calibration (*.json)"
        )
        if name:
            data = copy.deepcopy(self.data)
            for key in ("targets", "prepared", "current_hash"):
                data.pop(key, None)
            write_json(name, data)
            self.status.setText("Calibration file exported: " + name)

    def import_file(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Load calibration", "", "Calibration (*.json)"
        )
        if name:
            if Path(name).stat().st_size > 2_000_000:
                raise ValueError("Calibration file is too large")
            payload = json.loads(Path(name).read_text())
            if self.confirm(
                "Load calibration file",
                "Archive the current session and load these readings for review? This will not move the pump or activate a dosing correction. Fresh delivery tests will be required for a new correction.",
            ):
                self.command("calibration_import", dict(payload=payload))

    def exclude(self):
        row = self.results.currentRow()
        if row < 0 or row >= len(self.data["runs"]):
            raise ValueError("Select a current-session collection in the table")
        if self.confirm(
            "Exclude collection",
            "Keep this record for audit but exclude it from correction calculations? You can repeat the collection afterward.",
        ):
            self.command(
                "calibration_exclude", dict(run_id=self.data["runs"][row]["id"])
            )

    def export_csv(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Export delivery measurements", "water-delivery.csv", "CSV (*.csv)"
        )
        if name:
            fields = [
                "id",
                "kind",
                "source_port",
                "rpm",
                "aspiration_rpm",
                "requested_ml",
                "commanded_ml",
                "capacity_ml",
                "initial_ml",
                "final_ml",
                "measured_ml",
                "error_percent",
                "within_limit",
                "verification",
                "status",
                "simulation",
            ]
            with atomic_open(name) as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=fields, extrasaction="ignore"
                )
                writer.writeheader()
                writer.writerows(
                    self.data["runs"] + self.data.get("imported_history", [])
                )
            self.status.setText("Delivery measurements exported: " + name)
