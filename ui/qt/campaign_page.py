"""Bounded autonomous campaigns with live response and uncertainty slices."""

import json
from dataclasses import asdict
from typing import Any, cast

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QMessageBox,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.qt.campaign_plots import calculate_maps, render_maps
from ui.qt.conditions import summary
from ui.qt.plot_data import display_points
from ui.qt.widgets import ChoiceBox, CurrentPageTabs, Tasks, integer, number


class CampaignPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.base = None
        self.state = None
        self.stamp = None
        self.axis_campaign = None
        self.pinned_pairs = []
        self.map_busy = False
        self.map_generation = 0
        self.map_tasks = Tasks(self)
        self.map_tasks.finished.connect(self.maps_ready)
        self.map_timer = QTimer(self)
        self.map_timer.setSingleShot(True)
        self.map_timer.setInterval(200)
        self.map_timer.timeout.connect(self.calculate)
        self.trace_stamp = None
        self.last_rendered = None
        self.finishing = False
        outer = QVBoxLayout(self)
        self.status = QLabel("No campaign started.")
        self.status.setWordWrap(True)
        from ui.qt.history import browse

        top = QHBoxLayout()
        top.addWidget(self.status, 1)
        archive = QPushButton("Campaign history…")
        archive.clicked.connect(lambda: browse(self.w))
        top.addWidget(archive)
        outer.addLayout(top)
        self.sections = CurrentPageTabs()
        outer.addWidget(self.sections)
        setup = QWidget()
        live = QWidget()
        self.sections.addTab(setup, "Campaign setup")
        self.sections.addTab(live, "Live model and progress")
        layout = QVBoxLayout(setup)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        note = QLabel(
            "Start from the configured bottles and Measurement settings. Choose variables and safe bounds. Initial runs are random; later runs use only this campaign’s measurements. Water fills the remaining percentage. All proposals pass the normal delivery checks."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        load = QPushButton("Load current bottles and measurement settings")
        load.clicked.connect(self.reload_limits)
        load.setMaximumWidth(420)
        line = QHBoxLayout()
        line.addWidget(QLabel("Recipe row"))
        self.recipe_row = integer(1, 1, 1000)
        self.recipe_row.setAccessibleName("Starting recipe row")
        line.addWidget(self.recipe_row)
        self.use_row = QCheckBox("Use row method")
        self.use_row.setToolTip(
            "Use the conditions assigned to this row, falling back to the default method."
        )
        line.addWidget(self.use_row)
        line.addWidget(load)
        line.addStretch()
        layout.addLayout(line)
        self.setup_note = QLabel("Load the setup before defining bounds.")
        self.setup_note.setWordWrap(True)
        layout.addWidget(self.setup_note)
        self.change_note = QLabel()
        self.change_note.setWordWrap(True)
        layout.addWidget(self.change_note)
        self.bounds = QTableWidget(0, 5)
        self.bounds.setHorizontalHeaderLabels(
            ["Vary", "Condition", "Fixed / current", "Lower limit", "Upper limit"]
        )
        self.bounds.cellClicked.connect(self.toggle_variable)
        self.bounds.setShowGrid(False)
        self.bounds.verticalHeader().hide()
        self.bounds.verticalHeader().setDefaultSectionSize(34)
        self.bounds.horizontalHeader().setStretchLastSection(True)
        self.bounds.setColumnWidth(0, 50)
        self.bounds.setColumnWidth(1, 270)
        self.bounds.setColumnWidth(2, 110)
        for col in (3, 4):
            self.bounds.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.Stretch
            )
        self.bounds.setMinimumHeight(220)
        self.bounds.setMaximumHeight(240)
        layout.addWidget(self.bounds)
        form = QFormLayout()
        counts = QHBoxLayout()
        self.initial = integer(5, 1, 200)
        self.total = integer(20, 1, 200)
        self.seed = integer(0, 0, 1000000)
        for title, field in [
            ("Random conditions", self.initial),
            ("Total runs", self.total),
            ("Seed", self.seed),
        ]:
            field.setMinimumWidth(80)
            field.setMaximumWidth(110)
            field.setAccessibleName(title)
            counts.addWidget(QLabel(title))
            counts.addWidget(field)
        counts.addStretch()
        layout.addLayout(counts)
        budget_row = QHBoxLayout()
        budget_row.addWidget(QLabel("Usable waste space"))
        self.waste = number(0, 0, 100000, 2, " mL")
        self.waste.setSpecialValueText("Unchecked")
        self.waste.setAccessibleName("Campaign waste space after margin in mL")
        self.waste.setMaximumWidth(145)
        budget_row.addWidget(self.waste)
        estimate = QPushButton("Estimate consumption")
        estimate.clicked.connect(self.estimate)
        budget_row.addWidget(estimate)
        budget_row.addStretch()
        layout.addLayout(budget_row)
        self.forecast = QLabel()
        self.forecast.setWordWrap(True)
        layout.addWidget(self.forecast)
        self.setup_columns = QHBoxLayout()
        layout.addLayout(self.setup_columns)
        strategy = QFormLayout()
        for column in (strategy, form):
            column.setFieldGrowthPolicy(
                QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint
            )
            column.setFormAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            self.setup_columns.addLayout(column)

        self.mode = ChoiceBox()
        for label, key in [
            ("Balanced · response + uncertainty", "balanced"),
            ("Hot spots · favor higher target", "hotspot"),
            ("Screening · favor uncertainty", "screening"),
        ]:
            self.mode.addItem(label, key)
        strategy.addRow("Selection goal", self.mode)
        self.ca_target = ChoiceBox()
        self.ca_target.addItem("Average over final N seconds", "ca_tail")
        self.ca_target.addItem("Average between two times", "ca_window")
        self.ca_target.addItem("Current at a specified time", "ca_at_time")
        self.ca_target.addItem("Integrated charge (µC)", "ca_charge")
        self.ca_target.addItem("Final current SD (µA)", "ca_noise")
        self.volt_target = ChoiceBox()
        self.volt_target.addItem("Current at potential", "current_at_potential")
        self.volt_target.addItem("Peak current (µA)", "peak_current")
        self.volt_target.addItem("Peak separation (CV, V)", "peak_separation")
        form.addRow("Voltammetry target", self.volt_target)
        self.ca_duration = number(2, 0.0001, 86400, 4, " s")
        self.ca_start = number(0, 0, 86400, 4, " s")
        self.ca_end = number(2, 0, 86400, 4, " s")
        form.addRow("CA target", self.ca_target)
        form.addRow("Final averaging duration", self.ca_duration)
        form.addRow("Window start", self.ca_start)
        form.addRow("Window end / target time", self.ca_end)
        self.ca_target.currentIndexChanged.connect(self.update_ca_fields)
        self.target_form = form
        self.target_potential = number(0, -10, 10, 4, " V")
        self.branch = ChoiceBox()
        self.branch.addItem("Increasing potential", "increasing")
        self.branch.addItem("Decreasing potential", "decreasing")
        self.transform = ChoiceBox()
        self.transform.addItem("Maximize value", "signed")
        self.transform.addItem("Maximize magnitude", "absolute")
        self.transform.addItem("Minimize value", "negative")
        self.target_note = QLabel()
        self.target_note.setWordWrap(True)
        layout.addWidget(self.target_note)
        form.addRow("Target potential (CV/LSV)", self.target_potential)
        form.addRow("Scan direction (CV/LSV)", self.branch)
        strategy.addRow("Optimize for", self.transform)
        self.replicates = integer(0, 0, 199)
        self.confirmations = integer(0, 0, 199)
        strategy.addRow("Extra repeats per condition", self.replicates)
        strategy.addRow("Final runs at best conditions", self.confirmations)
        self.budget_hint = QLabel()
        self.budget_hint.setWordWrap(True)
        layout.addWidget(self.budget_hint)
        for field in (self.replicates, self.confirmations, self.total, self.initial):
            field.valueChanged.connect(self.update_budget)
        self.update_budget()
        self.secondary = ChoiceBox()
        self.secondary.addItem("None", "")
        self.secondary_weight = number(30, 1, 99, 1, " %")
        self.primary_scale = number(1, 0.000001, 1000000, 6)
        self.secondary_scale = number(1, 0.000001, 1000000, 6)
        strategy.addRow("Second objective", self.secondary)
        self.qc_current = number(0, 0, 1e9, 4, " µA")
        self.qc_current.setSpecialValueText("Off")
        self.qc_current.setToolTip(
            "After acquisition, withhold the run from the model if any absolute current exceeds this threshold. This does not limit the instrument."
        )
        strategy.addRow("Flag measured |I| above", self.qc_current)
        form.addRow("Second weight", self.secondary_weight)
        form.addRow("First reference", self.primary_scale)
        form.addRow("Second reference", self.secondary_scale)
        self.secondary.currentIndexChanged.connect(self.update_ca_fields)
        self.volt_target.currentIndexChanged.connect(self.update_ca_fields)
        for combo in (self.mode, self.ca_target, self.branch, self.transform):
            combo.setSizeAdjustPolicy(ChoiceBox.SizeAdjustPolicy.AdjustToContents)
            combo.setMinimumWidth(
                max(
                    combo.fontMetrics().horizontalAdvance(combo.itemText(i))
                    for i in range(combo.count())
                )
                + 54
            )
        self.update_ca_fields()
        actions = QHBoxLayout()
        outer.insertLayout(1, actions)
        self.actions_by_name = {}
        for label, action in [
            ("Start new campaign", self.start),
            ("Resume campaign", self.resume),
            ("Pause", lambda: self.w.call("engine", "request_pause")),
            ("Finish current and stop", self.finish_and_stop),
            ("Stop immediately", self.w.stop_instruments),
        ]:
            button = QPushButton(label)
            button.clicked.connect(action)
            self.actions_by_name[label] = button
            button.setEnabled(False)
            actions.addWidget(button)
        maintenance = QPushButton("Maintenance")
        recovery = QMenu(maintenance)
        maintenance.setMenu(recovery)
        actions.addWidget(maintenance)
        actions.addStretch()
        if self.w.client.info["simulation"]:
            reset = recovery.addAction("Reset stopped simulation")
            reset.setToolTip(
                "Discard the unfinished virtual sample, retain bottles and saved results, and mark virtual lines air-filled."
            )
            reset.triggered.connect(self.w.reset_simulation)
        exclude = recovery.addAction("Exclude interrupted campaign run…")
        exclude.triggered.connect(self.exclude_interrupted)
        wash = recovery.addAction("Wash / empty lines…")
        wash.triggered.connect(lambda: self.w.go(5))
        prime = recovery.addAction("Re-prime sources")
        prime.triggered.connect(self.w.reprime_sources)
        layout.addStretch()
        layout = QVBoxLayout(live)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.live_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        layout.addLayout(self.live_columns)
        trace = QVBoxLayout()
        trace.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.live_columns.addLayout(trace, 3)
        map_controls = QVBoxLayout()
        map_controls.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.live_columns.addLayout(map_controls, 2)
        self.trace_note = QLabel("Waiting for the first electrochemical measurement.")
        self.trace_note.setWordWrap(True)
        trace.addWidget(self.trace_note)
        self.trace_canvas = FigureCanvasQTAgg(
            Figure(figsize=(6, 2.8), tight_layout=True)
        )
        self.trace_canvas.setFixedHeight(205)
        self.trace_axes = self.trace_canvas.figure.add_subplot(111)
        self.trace_axes.set_ylabel("Current (µA)")
        self.trace_canvas.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        trace.addWidget(self.trace_canvas)
        map_controls.addWidget(QLabel("Map controls"))
        controls = self.map_form = QFormLayout()
        controls.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        map_controls.addLayout(controls)
        self.axis_x = ChoiceBox()
        self.axis_y = ChoiceBox()
        self.reference = ChoiceBox()
        self.reference.addItems(
            ["Best observed conditions", "Most recent conditions", "Midpoint of bounds"]
        )
        for label, box in [
            ("X", self.axis_x),
            ("Y", self.axis_y),
            ("Hold others at", self.reference),
        ]:
            controls.addRow(label, box)
            box.setAccessibleName(label)
            box.currentIndexChanged.connect(lambda _: self.draw())
        pairs = QHBoxLayout()
        pin = QPushButton("Pin this X–Y pair")
        pin.clicked.connect(self.pin_pair)
        clear = QPushButton("Clear pinned pairs")
        clear.clicked.connect(self.clear_pairs)
        self.pair_buttons = (pin, clear)
        pairs.addWidget(pin)
        pairs.addWidget(clear)
        pairs.addStretch()
        map_controls.addLayout(pairs)
        self.pair_note = QLabel(
            "Pin a pair, then choose another X and Y to compare maps (up to six pairs)."
        )
        self.pair_note.setWordWrap(True)
        map_controls.addWidget(self.pair_note)
        self.map_note = QLabel(
            "Maps are model slices, not measured surfaces. Uncertainty is posterior model standard deviation, not an instrument accuracy estimate."
        )
        self.map_note.setWordWrap(True)
        layout.addWidget(self.map_note)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(10, 3.8), tight_layout=True))
        self.canvas.setFixedHeight(340)
        layout.addWidget(self.canvas)
        layout.addStretch()
        self.map_note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self.sections.currentChanged.connect(lambda _: self.draw())
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.poll()

    def update_budget(self):
        size = 1 + self.replicates.value()
        unique, remainder = divmod(
            self.total.value() - self.confirmations.value(), size
        )
        valid = not remainder and unique >= self.initial.value()
        self.budget_hint.setText(
            f"{unique} distinct conditions × {size} preparations + {self.confirmations.value()} confirmation runs = {self.total.value()} total."
            if valid
            else "Adjust the total to include all random conditions, complete repeat groups and final confirmations."
        )

    def toggle_variable(self, row, column):
        if column == 1:
            check = self.bounds.cellWidget(row, 0)
            if isinstance(check, QCheckBox):
                check.toggle()

    def reload_limits(self):
        from ui.qt.drafts import campaign_fields

        old = campaign_fields(self) if self.base else None
        self.load_setup()
        if not old or not self.base or self.stale():
            return
        compatible = old["base"]["method"] == self.base["method"]
        saved = old["limits"]
        keep = [
            (i, saved[v[0]])
            for i, v in enumerate(self.variables)
            if compatible and v[0] in saved and saved[v[0]][0]
        ]
        if keep:
            text = "\n".join(
                f"{self.variables[i][1]} · {a:g} to {b:g}" for i, (_, a, b) in keep
            )
            if (
                QMessageBox.question(
                    self,
                    "Review limits",
                    "Keep these matching limits? Other settings use the reloaded defaults.\n"
                    + text,
                )
                == QMessageBox.StandardButton.Yes
            ):
                for i, (_, a, b) in keep:
                    cast(Any, self.bounds.cellWidget(i, 0)).setChecked(True)
                    cast(Any, self.bounds.cellWidget(i, 3)).setValue(a)
                    cast(Any, self.bounds.cellWidget(i, 4)).setValue(b)
        self.status.setText(
            "Review the refreshed variables and objectives before starting."
        )

    def source(self):
        from ui.qt.conditions import row_settings, payload

        row = self.recipe_row.value() - 1
        if row >= self.w.queue.rowCount():
            raise ValueError("Choose an existing recipe row.")
        method = (
            row_settings(self.w, row)
            if self.use_row.isChecked()
            else self.w.method.settings()
        )
        return row, method, payload(method)["method"]

    def load_setup(self):
        try:
            if self.w.configuration is None or self.w.dirty:
                raise ValueError("Save source assignments first.")
            if not self.w.queue.rowCount():
                raise ValueError("Add a recipe first.")
            row, method, kind = self.source()
            protocol = self.w.protocol_parameters()
            protocol.pop("measurement_settings")
            protocol["cleanup_settings"] = asdict(protocol["cleanup_settings"])
            self.base = {
                "method": [
                    "chronoamperometry",
                    "cyclic_voltammetry",
                    "linear_sweep_voltammetry",
                ][kind],
                "settings": asdict(method),
                "protocol": protocol,
                "fractions": {
                    str(e.source_stock_id): self.w.queue.cellWidget(row, c).value()
                    for c, e in enumerate(self.w.variable_stocks, 1)
                },
            }
            self.revision = self.w.configuration.revision
            self.source_choice = (row, self.use_row.isChecked())
            labels = {
                key: title + suffix
                for key, title, _, _, _, suffix in self.w.method.definitions[kind][2]
            }
            labels.update(
                conditioning_potential_v="Pre-measurement pulse potential (V)",
                conditioning_time_s="Pulse duration (s; 0 = off)",
            )
            variables: list[tuple] = [
                (
                    f"fraction:{e.source_stock_id}",
                    f"{self.w.assigned_stock_name(e)} (%)",
                    self.base["fractions"][str(e.source_stock_id)] * 100,
                    0,
                    100,
                    True,
                )
                for e in self.w.variable_stocks
            ]
            for key, value in asdict(method).items():
                delta = max(abs(value) * 0.5, 0.1)
                low, high = value - delta, value + delta
                if "potential" not in key:
                    low = max(0.0001, low)
                if key == "conditioning_time_s":
                    low, high = 0, max(5, value)
                if key == "equilibration_time_s":
                    low, high = 0, max(2, value)
                if key == "run_time_s":
                    low, high = max(2, low), max(3, high)
                if key.endswith("_count"):
                    low, high = max(1, int(value) - 1), int(value) + 1
                variables.append((key, labels[key], value, low, high, False))
            self.bounds.setRowCount(len(variables))
            self.variables = variables
            for row, (key, label, value, low, high, is_fraction) in enumerate(
                variables
            ):
                check = QCheckBox()
                check.setAccessibleName("Vary " + label)
                check.setToolTip("Vary " + label + " within the limits")
                check.setChecked(
                    is_fraction or not self.w.variable_stocks and key == "potential_v"
                )
                self.bounds.setCellWidget(row, 0, check)
                check.toggled.connect(self.w.drafts.changed)
                self.bounds.setItem(row, 1, QTableWidgetItem(label))
                self.bounds.setItem(row, 2, QTableWidgetItem(f"{value:g}"))
                for col, val in [(3, low), (4, high)]:
                    field = number(
                        val,
                        0 if is_fraction else -100000,
                        100 if is_fraction else 100000,
                        4,
                    )
                    field.setAccessibleName(
                        label + (" lower limit" if col == 3 else " upper limit")
                    )
                    field.setStyleSheet(
                        "QDoubleSpinBox:disabled {background:transparent; color:#8494a6; border-color:transparent}"
                    )
                    field.setEnabled(check.isChecked())
                    check.toggled.connect(field.setEnabled)
                    self.bounds.setCellWidget(row, col, field)
                    field.valueChanged.connect(self.w.drafts.changed)
                for col in (1, 2):
                    cast(QTableWidgetItem, self.bounds.item(row, col)).setFlags(
                        cast(QTableWidgetItem, self.bounds.item(row, col)).flags()
                        & ~Qt.ItemFlag.ItemIsEditable
                    )
            self.setup_note.setText(
                f"Recipe {self.recipe_row.value()} · {'Row method' if self.use_row.isChecked() else 'Default method'} · "
                + summary(method)
                + " · Unchecked conditions stay at the displayed fixed values. Limits are operator-defined, not chemically certified safe limits."
            )
            ca = self.base["method"] == "chronoamperometry"
            self.ca_target.setEnabled(ca)
            self.secondary.blockSignals(True)
            self.secondary.clear()
            self.secondary.addItem("None", "")
            if ca:
                self.secondary.addItem("Minimize final current SD", "ca_noise")
                self.secondary.addItem("Maximize charge magnitude", "ca_charge")
            else:
                self.secondary.addItem("Maximize peak magnitude", "peak_current")
                if self.base["method"] == "cyclic_voltammetry":
                    self.secondary.addItem(
                        "Minimize peak separation", "peak_separation"
                    )
            self.secondary.blockSignals(False)
            self.volt_target.setCurrentIndex(0)
            self.target_potential.setEnabled(not ca)
            self.branch.setEnabled(not ca)
            self.update_ca_fields()
            self.w.drafts.changed()
            self.update_actions()
        except Exception as exc:
            self.status.setText(str(exc))

    def check_inputs(self):
        if self.base is None:
            raise ValueError("Load the setup first.")
        if not self.w.queue.rowCount():
            raise ValueError("Setup changed. Add a recipe before loading.")
        if self.w.dirty or self.w.configuration.revision != self.revision:
            raise ValueError(
                "Bottle configuration changed. Reload setup before starting."
            )
        current = self.w.protocol_parameters()
        current.pop("measurement_settings")
        row, method, kind = self.source()
        if self.source_choice != (row, self.use_row.isChecked()):
            raise ValueError("Recipe selection changed. Reload setup.")
        settings = asdict(method)
        current["cleanup_settings"] = asdict(current["cleanup_settings"])
        fractions = {
            str(e.source_stock_id): self.w.queue.cellWidget(row, c).value()
            for c, e in enumerate(self.w.variable_stocks, 1)
            if self.w.queue.rowCount()
        }
        changed = [
            key
            for key, value in (settings | current | fractions).items()
            if value
            != (
                self.base["settings"] | self.base["protocol"] | self.base["fractions"]
            ).get(key)
        ]
        if (
            self.base["method"]
            != ["chronoamperometry", "cyclic_voltammetry", "linear_sweep_voltammetry"][
                kind
            ]
        ):
            changed.append("method")
        if changed or fractions.keys() != self.base["fractions"].keys():
            raise ValueError(
                "Setup changed. Reload bottles and measurement settings before starting. Check "
                + ", ".join(
                    key.replace("_", " ") for key in changed or ["first recipe"]
                )
            )

    def stale(self):
        try:
            self.check_inputs()
            return ""
        except (ValueError, RuntimeError, AttributeError, TypeError) as exc:
            return str(exc)

    def spec(self):
        self.check_inputs()
        spec = json.loads(json.dumps(self.base))
        if self.w.session:
            spec["session"] = dict(self.w.session)
        spec.update(
            initial_runs=self.initial.value(),
            replicates=self.replicates.value(),
            qc_current_ua=self.qc_current.value(),
            confirmations=self.confirmations.value(),
            total_runs=self.total.value(),
            seed=self.seed.value(),
            mode=self.mode.currentData(),
        )
        spec["variables"] = []
        for row, (key, label, *_) in enumerate(self.variables):
            if cast(QCheckBox, self.bounds.cellWidget(row, 0)).isChecked():
                factor = 100 if key.startswith("fraction:") else 1
                spec["variables"].append(
                    dict(
                        key=key,
                        label=label,
                        low=cast(Any, self.bounds.cellWidget(row, 3)).value() / factor,
                        high=cast(Any, self.bounds.cellWidget(row, 4)).value() / factor,
                        display_scale=factor,
                    )
                )
        spec["target"] = dict(
            kind="ca_tail"
            if spec["method"] == "chronoamperometry"
            else self.volt_target.currentData(),
            potential_v=self.target_potential.value(),
            branch=self.branch.currentData(),
            transform=self.transform.currentData(),
        )
        if spec["method"] == "chronoamperometry":
            spec["target"].update(
                kind=self.ca_target.currentData(),
                duration_s=self.ca_duration.value(),
                start_s=self.ca_start.value(),
                end_s=self.ca_end.value(),
                time_s=self.ca_end.value(),
            )
        if self.secondary.currentData():
            kind = self.secondary.currentData()
            spec["target"].update(
                secondary=dict(
                    kind=kind,
                    duration_s=self.ca_duration.value(),
                    transform="absolute"
                    if kind in {"ca_charge", "peak_current"}
                    else "negative",
                ),
                primary_scale=self.primary_scale.value(),
                secondary_scale=self.secondary_scale.value(),
                secondary_weight=self.secondary_weight.value() / 100,
            )
        return spec

    def update_ca_fields(self):
        mode = self.ca_target.currentData()
        enabled = self.ca_target.isEnabled()
        for field, visible in (
            (self.ca_target, enabled),
            (self.volt_target, not enabled),
            (
                self.ca_duration,
                enabled
                and (
                    mode in {"ca_tail", "ca_noise"}
                    or self.secondary.currentData() == "ca_noise"
                ),
            ),
            (self.ca_start, enabled and mode == "ca_window"),
            (self.ca_end, enabled and mode in {"ca_window", "ca_at_time"}),
            (
                self.target_potential,
                not enabled and self.volt_target.currentIndex() == 0,
            ),
            (
                self.branch,
                not enabled
                and (
                    self.volt_target.currentIndex() != 2
                    or self.secondary.currentData() == "peak_current"
                ),
            ),
            (self.secondary_weight, bool(self.secondary.currentData())),
            (self.primary_scale, bool(self.secondary.currentData())),
            (self.secondary_scale, bool(self.secondary.currentData())),
        ):
            self.target_form.setRowVisible(field, visible)
        cast(QLabel, self.target_form.labelForField(self.ca_end)).setText(
            "Window end" if mode == "ca_window" else "Sample time"
        )
        self.target_note.setText(
            "Times start after the conditioning pulse. "
            + (
                "Current is interpolated at the sample time."
                if mode == "ca_at_time"
                else "The average is weighted by time."
            )
            if enabled
            else "Current is evaluated at the selected potential and scan direction."
        )
        from analysis.campaigns import objective_unit

        primary = mode if enabled else self.volt_target.currentData()
        self.primary_scale.setSuffix(" " + objective_unit(primary))
        self.secondary_scale.setSuffix(
            " " + objective_unit(self.secondary.currentData())
        )
        if primary in {"peak_current", "peak_separation"}:
            self.target_note.setText(
                "Uses interior extrema on each scan branch without baseline subtraction. Inspect peaks before interpreting results."
            )
        elif primary == "ca_charge":
            self.target_note.setText(
                "Trapezoidal charge over the recorded time range, including background current."
            )
        elif primary == "ca_noise":
            self.target_note.setText(
                "Sample standard deviation over the final window. Select Minimize value for a steadier current."
            )
        if self.secondary.currentData():
            self.target_note.setText(
                self.target_note.text()
                + " Each signed objective is divided by its reference scale before weighting. Set scales to scientifically meaningful changes."
            )
        self.ca_duration.setEnabled(
            enabled
            and (
                mode in {"ca_tail", "ca_noise"}
                or self.secondary.currentData() == "ca_noise"
            )
        )
        self.ca_start.setEnabled(enabled and mode == "ca_window")
        self.ca_end.setEnabled(enabled and mode in {"ca_window", "ca_at_time"})

    def finish_and_stop(self):
        self.finishing = True
        if self.state and self.state["status"] == "paused":
            self.w.call(
                "engine",
                "run_campaign",
                {"resume": True, "finish_current": True},
                lambda _: self.finished(),
            )
        else:
            self.w.call("engine", "request_campaign_stop")
        self.status.setText(
            "Stop requested: finish the current experiment and cleanup, then end the campaign."
        )

    def estimate(self):
        try:
            spec = self.spec()
        except ValueError as exc:
            self.status.setText(str(exc))
            return

        def display(b):
            if self.stale() or spec != self.spec():
                return
            self.forecast.setText(
                f"Sampled {b['samples']} conditions · {b['minutes'][0]:.1f}–{b['minutes'][1]:.1f} min · {b['waste'][0]:.2f}–{b['waste'][1]:.2f} mL waste · maximum sampled draws "
                + ", ".join(f"{k} {v:.2f} mL" for k, v in b["draws"].items())
                + ". Estimates only. Reserve extra capacity."
            )

        self.w.call("engine", "estimate_campaign", {"spec": spec}, display)

    def start(self):
        try:
            spec = self.spec()
            self.w.complete_panel.hide()
            self.sections.setCurrentIndex(1)
            self.w.call(
                "engine",
                "run_campaign",
                {"spec": spec, "waste_space_ml": self.waste.value() or None},
                lambda _: self.finished(),
            )
        except Exception as exc:
            self.status.setText(str(exc))

    def exclude_interrupted(self):
        if (
            QMessageBox.question(
                self,
                "Exclude interrupted run",
                "After physical recovery, exclude the unfinished attempt from the model? Its saved measurements and attempted conditions remain in the campaign archive. Completed observations remain available when you resume.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.w.call(
                "engine",
                "exclude_interrupted_campaign_run",
                callback=lambda _: self.finished(),
            )

    def resume(self):
        args: dict[str, Any] = {"resume": True}
        if self.state and self.state.get("waste_blocked"):
            amount, ok = QInputDialog.getDouble(
                self,
                "Check waste",
                "Measured usable free space after margin (mL)",
                0,
                0,
                100000,
                2,
            )
            if not ok or amount <= 0:
                return
            args["waste_space_ml"] = amount
        self.sections.setCurrentIndex(1)
        self.w.call("engine", "run_campaign", args, lambda _: self.finished())

    def finished(self):
        self.waste.setValue(0)
        self.w.results_actions.refresh_results()
        self.w.reload_sources()
        self.poll()

    def poll(self):
        if self.w.client._closed:
            return
        self.w.run(
            "campaign-status",
            lambda: self.w.client.engine.campaign_status(),
            self.show_state,
        )

    def update_actions(self):
        status = self.state["status"] if self.state else None
        busy = bool(
            self.w.snapshot
            and self.w.snapshot.busy
            or "command-run_campaign" in self.w.pending
        )
        live = busy and status == "running"
        reason = self.stale() if self.base else ""
        self.change_note.setText(reason)
        self.change_note.setVisible(bool(reason))
        enabled = {
            "Start new campaign": self.base is not None
            and not reason
            and not busy
            and status not in {"paused", "running"},
            "Resume campaign": not busy
            and status in {"paused", "running", "failed", "stopped"},
            "Pause": live and not self.finishing,
            "Finish current and stop": live or status == "paused",
            "Stop immediately": live
            or status == "paused"
            or "command-run_campaign" in self.w.pending,
        }
        for name, button in self.actions_by_name.items():
            button.setEnabled(enabled[name])
            button.setVisible(
                enabled[name]
                or name == "Start new campaign"
                and not live
                or name == "Resume campaign"
                and status == "paused"
            )

    def show_state(self, state):
        self.state = state
        self.update_actions()
        if not state:
            return
        current = state.get("active")
        detail = ""
        if current:
            detail = (
                "\nNext/current "
                + current["phase"]
                + ": "
                + ", ".join(
                    f"{v['label']}={value * v.get('display_scale', 1):.4g}"
                    for v, value in zip(
                        state["spec"]["variables"], current["values"], strict=True
                    )
                )
            )
        elif state["records"]:
            from analysis.campaigns import best_group

            group = best_group(state["records"])
            unit = state["spec"]["target"].get("unit", "µA")
            conditions = ", ".join(
                f"{v['label']} {x * v.get('display_scale', 1):.4g}"
                for v, x in zip(
                    state["spec"]["variables"], group[0]["values"], strict=True
                )
            )
            detail = f"\nBest mean {sum(r['target'] for r in group) / len(group):.5g} {unit} · {conditions}"
            if group[-1].get("replicate_sd") is not None:
                detail += f" · SD {group[-1]['replicate_sd']:.3g} ({len(group)} runs)"
        if state.get("waste_remaining_ml") is not None:
            detail += f" · Waste space after reservations {state['waste_remaining_ml']:.2f} mL"
        targets = [r["target"] for r in state["records"]]
        if len(targets) > 1 and max(targets) - min(targets) < max(
            1e-9, abs(max(targets)) * 1e-6
        ):
            detail += "\nFlat response. Check the sample and target window before interpreting an optimum."
        if state["status"] in {"completed", "stopped", "failed"}:
            self.finishing = False
        if self.finishing:
            detail += "\nFinishing the current experiment and cleanup, then stopping."
        self.status.setText(
            f"Campaign {state['id']} · {state['status']} · {len(state['records'])}/{state['spec']['total_runs']} completed\n{state.get('message', '')}{detail}"
        )
        stamp = (state["id"], len(state["records"]))
        if stamp != self.stamp:
            self.stamp = stamp
            if self.axis_campaign != state["id"]:
                self.axis_campaign = state["id"]
                self.pinned_pairs.clear()
                for box in (self.axis_x, self.axis_y):
                    box.blockSignals(True)
                    box.clear()
                    for var in state["spec"]["variables"]:
                        box.addItem(var["label"], var["key"])
                    box.blockSignals(False)
                self.axis_y.setCurrentIndex(min(1, self.axis_y.count() - 1))
                count = self.axis_x.count()
                self.map_form.setRowVisible(self.axis_y, count > 1)
                self.map_form.setRowVisible(self.reference, count > 2)
                for button in self.pair_buttons:
                    button.setVisible(count > 2)
                self.pair_note.setVisible(count > 2)
            self.draw()

    def live_visible(self):
        return self.isVisible() and self.sections.currentIndex() == 1

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "setup_columns"):
            self.setup_columns.setDirection(
                QBoxLayout.Direction.LeftToRight
                if self.width() >= 880
                else QBoxLayout.Direction.TopToBottom
            )

        if hasattr(self, "live_columns"):
            self.live_columns.setDirection(
                QBoxLayout.Direction.LeftToRight
                if self.width() >= 820
                else QBoxLayout.Direction.TopToBottom
            )

    def showEvent(self, event):
        super().showEvent(event)
        self.draw()

    def pin_pair(self):
        pair = (max(0, self.axis_x.currentIndex()), max(0, self.axis_y.currentIndex()))
        if pair not in self.pinned_pairs and len(self.pinned_pairs) < 5:
            self.pinned_pairs.append(pair)
        self.draw()

    def clear_pairs(self):
        self.pinned_pairs.clear()
        self.draw()

    def draw(self):
        self.map_generation += 1
        self.map_timer.start()
        self.show_trace()

    def calculate(self):
        if not self.state or not self.live_visible() or self.map_busy:
            return
        pairs = list(
            dict.fromkeys(
                self.pinned_pairs
                + [
                    (
                        max(0, self.axis_x.currentIndex()),
                        max(0, self.axis_y.currentIndex()),
                    )
                ]
            )
        )
        key = (self.stamp, tuple(pairs), self.reference.currentIndex())
        if key == self.last_rendered:
            return
        state = self.state
        reference = self.reference.currentIndex()
        generation = self.map_generation
        self.map_busy = True
        self.map_note.setText("Updating response and uncertainty maps…")
        self.map_tasks.run(
            "maps", lambda: (generation, key, calculate_maps(state, pairs, reference))
        )

    def maps_ready(self, key, value, error):
        self.map_busy = False
        if error:
            self.map_note.setText("Could not update maps: " + error)
            return
        if self.state is None:
            return
        generation, request, result = value
        if generation != self.map_generation or not self.live_visible():
            self.map_timer.start()
            return
        render_maps(self.canvas, result)
        self.last_rendered = request
        self.pair_note.setText(
            "Pinned pairs: "
            + (
                "; ".join(
                    f"{result['state']['spec']['variables'][a]['label']} × {result['state']['spec']['variables'][b]['label']}"
                    for a, b in self.pinned_pairs
                )
                or "none"
            )
            + ". Choose X/Y to view another pair; clear pins to start over."
        )
        self.map_note.setText(
            "Fixed water · one stock balances the remaining percentage. Only feasible slices are shown."
            if self.state["spec"].get("exact_fractions")
            else "One variable · Shading shows two model standard deviations around the predicted response."
            if self.axis_x.count() == 1
            else "Conditional model slices. Held values are shown beside each pair. Dots project observations with potentially different held values. Uncertainty is model standard deviation, not measurement error."
        )

    def show_trace(self):
        if not self.live_visible() or not self.w.snapshot:
            return
        measurement = self.w.snapshot.measurement
        if self.w.plot_id != measurement.measurement_id:
            return
        stamp = (
            self.w.plot_id,
            self.w.plot_revision,
            tuple(self.w.plot_indices.items()),
        )
        self.trace_note.setText(
            f"Latest electrochemical trace · {measurement.state} · {measurement.point_count} points. The previous trace stays visible during preparation of the next experiment."
        )
        if stamp == self.trace_stamp:
            return
        self.trace_stamp = stamp
        axes = self.trace_axes
        series = list(self.w.plot_series.values())
        reuse = [s[0] for s in series] == [line.get_label() for line in axes.lines]
        if not reuse:
            axes.clear()
        for i, (label, x, y) in enumerate(series):
            x, y = display_points(x, y, limit=3000)
            if reuse:
                axes.lines[i].set_data(x, y)
            else:
                axes.plot(x, y, label=label)
        axes.set_xlabel(
            "Time (s)"
            if measurement.measurement_type == "chronoamperometry"
            else "Potential (V)"
        )
        axes.set_ylabel("Current (µA)")
        axes.set_title(
            "SIMULATED DATA"
            if self.w.client.info["simulation"]
            else "Electrochemical measurement"
        )
        axes.relim()
        axes.autoscale_view()
        if series and not reuse:
            axes.legend(fontsize=8)
        self.trace_canvas.draw_idle()
