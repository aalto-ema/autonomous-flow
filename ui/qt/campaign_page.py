"""Bounded autonomous campaigns with live response and uncertainty slices."""

import json
from dataclasses import asdict
from typing import Any, cast

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from analysis.campaigns import normalize, posterior
from ui.qt.conditions import summary
from ui.qt.widgets import ChoiceBox, CurrentPageTabs, integer, number


class CampaignPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.base = None
        self.state = None
        self.stamp = None
        self.axis_campaign = None
        outer = QVBoxLayout(self)
        self.status = QLabel("No campaign started.")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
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
        load.clicked.connect(self.load_setup)
        load.setMaximumWidth(420)
        layout.addWidget(load)
        self.setup_note = QLabel("Load the setup before defining bounds.")
        self.setup_note.setWordWrap(True)
        layout.addWidget(self.setup_note)
        self.bounds = QTableWidget(0, 5)
        self.bounds.setHorizontalHeaderLabels(
            ["Vary", "Condition", "Fixed / current", "Lower limit", "Upper limit"]
        )
        self.bounds.setShowGrid(False)
        self.bounds.verticalHeader().hide()
        self.bounds.verticalHeader().setDefaultSectionSize(44)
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
        layout.addLayout(form)
        counts = QHBoxLayout()
        self.initial = integer(5, 1, 200)
        self.total = integer(20, 1, 200)
        self.seed = integer(0, 0, 1000000)
        for title, field in [
            ("Initial random runs", self.initial),
            ("Total runs", self.total),
            ("Seed", self.seed),
        ]:
            field.setMinimumWidth(80)
            field.setMaximumWidth(110)
            counts.addWidget(QLabel(title))
            counts.addWidget(field)
        form.addRow(counts)
        self.mode = ChoiceBox()
        for label, key in [
            ("Balanced · response + uncertainty", "balanced"),
            ("Hot spots · favor higher target", "hotspot"),
            ("Screening · favor uncertainty", "screening"),
        ]:
            self.mode.addItem(label, key)
        form.addRow("Selection goal", self.mode)
        self.target_potential = number(0, -10, 10, 4, " V")
        self.branch = ChoiceBox()
        self.branch.addItem("Increasing potential", "increasing")
        self.branch.addItem("Decreasing potential", "decreasing")
        self.transform = ChoiceBox()
        self.transform.addItem("Maximize signed current", "signed")
        self.transform.addItem("Maximize current magnitude", "absolute")
        self.transform.addItem("Favor more negative current", "negative")
        self.target_note = QLabel(
            "CA: time-weighted average of the final 2 s. CV/LSV: interpolated current at the chosen potential and direction, averaged across scans."
        )
        self.target_note.setWordWrap(True)
        form.addRow(self.target_note)
        form.addRow("Target potential (CV/LSV)", self.target_potential)
        form.addRow("Scan direction (CV/LSV)", self.branch)
        form.addRow("Target value", self.transform)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        for label, action in [
            ("Start new campaign", self.start),
            ("Resume campaign", self.resume),
            ("Pause", lambda: self.w.call("engine", "request_pause")),
            ("Stop instruments", lambda: self.w.call("engine", "abort")),
        ]:
            button = QPushButton(label)
            button.clicked.connect(action)
            actions.addWidget(button)
        layout.addStretch()
        layout = QVBoxLayout(live)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        controls = QFormLayout()
        layout.addLayout(controls)
        self.axis_x = ChoiceBox()
        self.axis_y = ChoiceBox()
        self.reference = ChoiceBox()
        self.reference.addItems(
            ["Best observed conditions", "Most recent conditions", "Midpoint of bounds"]
        )
        for label, box in [
            ("X variable", self.axis_x),
            ("Y variable", self.axis_y),
            ("Other variables held at", self.reference),
        ]:
            controls.addRow(label, box)
            box.currentIndexChanged.connect(lambda _: self.draw())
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
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.poll()

    def load_setup(self):
        try:
            if self.w.configuration is None or self.w.dirty:
                raise ValueError("Save source assignments first.")
            method = self.w.method.settings()
            protocol = self.w.protocol_parameters()
            protocol.pop("measurement_settings")
            protocol["cleanup_settings"] = asdict(protocol["cleanup_settings"])
            self.base = {
                "method": [
                    "chronoamperometry",
                    "cyclic_voltammetry",
                    "linear_sweep_voltammetry",
                ][self.w.method.kind.currentIndex()],
                "settings": asdict(method),
                "protocol": protocol,
                "fractions": {
                    str(e.source_stock_id): self.w.queue.cellWidget(0, c).value()
                    for c, e in enumerate(self.w.variable_stocks, 1)
                },
            }
            self.revision = self.w.configuration.revision
            labels = {
                key: title + suffix
                for key, title, _, _, _, suffix in self.w.method.definitions[
                    self.w.method.kind.currentIndex()
                ][2]
            }
            labels.update(
                conditioning_potential_v="Pre-measurement pulse potential (V)",
                conditioning_time_s="Pulse duration (s; 0 = off)",
            )
            variables: list[tuple] = [
                (
                    f"fraction:{e.source_stock_id}",
                    f"{e.source_config_key} (%)",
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
                check.setChecked(
                    is_fraction or not self.w.variable_stocks and key == "potential_v"
                )
                self.bounds.setCellWidget(row, 0, check)
                self.bounds.setItem(row, 1, QTableWidgetItem(label))
                self.bounds.setItem(row, 2, QTableWidgetItem(f"{value:g}"))
                for col, val in [(3, low), (4, high)]:
                    field = number(
                        val,
                        0 if is_fraction else -100000,
                        100 if is_fraction else 100000,
                        4,
                    )
                    self.bounds.setCellWidget(row, col, field)
                for col in (1, 2):
                    cast(QTableWidgetItem, self.bounds.item(row, col)).setFlags(
                        cast(QTableWidgetItem, self.bounds.item(row, col)).flags()
                        & ~Qt.ItemFlag.ItemIsEditable
                    )
            self.setup_note.setText(
                summary(method)
                + " · Unchecked conditions stay at the displayed fixed values. Limits are operator-defined, not chemically certified safe limits."
            )
            ca = self.base["method"] == "chronoamperometry"
            self.target_potential.setEnabled(not ca)
            self.branch.setEnabled(not ca)
        except Exception as exc:
            self.status.setText(str(exc))

    def spec(self):
        if self.base is None:
            raise ValueError("Load the setup first.")
        if self.w.dirty or self.w.configuration.revision != self.revision:
            raise ValueError(
                "Bottle configuration changed. Reload setup before starting."
            )
        spec = json.loads(json.dumps(self.base))
        spec.update(
            initial_runs=self.initial.value(),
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
            else "current_at_potential",
            potential_v=self.target_potential.value(),
            branch=self.branch.currentData(),
            transform=self.transform.currentData(),
        )
        return spec

    def start(self):
        try:
            self.sections.setCurrentIndex(1)
            self.w.call(
                "engine",
                "run_campaign",
                {"spec": self.spec()},
                lambda _: self.finished(),
            )
        except Exception as exc:
            self.status.setText(str(exc))

    def resume(self):
        self.sections.setCurrentIndex(1)
        self.w.call(
            "engine", "run_campaign", {"resume": True}, lambda _: self.finished()
        )

    def finished(self):
        self.w.refresh_results()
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

    def show_state(self, state):
        if not state:
            return
        self.state = state
        current = state.get("active")
        detail = ""
        if current:
            detail = (
                "\nNext/current "
                + current["phase"]
                + ": "
                + ", ".join(
                    f"{v['label']}={value * v.get('display_scale', 1):.4g}"
                    for v, value in zip(state["spec"]["variables"], current["values"])
                )
            )
        elif state["records"]:
            detail = f"\nBest observed target: {max(r['target'] for r in state['records']):.5g} µA"
        self.status.setText(
            f"Campaign {state['id']} · {state['status']} · {len(state['records'])}/{state['spec']['total_runs']} completed\n{state.get('message', '')}{detail}"
        )
        stamp = (state["id"], len(state["records"]))
        if stamp != self.stamp:
            self.stamp = stamp
            if self.axis_campaign != state["id"]:
                self.axis_campaign = state["id"]
                for box in (self.axis_x, self.axis_y):
                    box.blockSignals(True)
                    box.clear()
                    for var in state["spec"]["variables"]:
                        box.addItem(var["label"], var["key"])
                    box.blockSignals(False)
                self.axis_y.setCurrentIndex(min(1, self.axis_y.count() - 1))
            self.draw()

    def draw(self):
        if not self.state:
            return
        state = self.state
        variables = state["spec"]["variables"]
        records = state["records"]
        figure = self.canvas.figure
        figure.clear()
        history, mean_ax, unc_ax = figure.subplots(1, 3)
        history.set_title("Observed target / best so far")
        history.set_xlabel("Experiment")
        history.set_ylabel("Target (µA)")
        if not records:
            self.canvas.draw_idle()
            return
        y = np.array([r["target"] for r in records])
        x = np.array([r["values"] for r in records])
        n = np.arange(1, len(y) + 1)
        history.plot(n, y, "o-", label="Observed")
        history.plot(n, np.maximum.accumulate(y), label="Best")
        history.axvline(
            state["spec"]["initial_runs"] + 0.5, color="#aaa", linestyle=":"
        )
        history.legend(fontsize=8)
        a = max(0, self.axis_x.currentIndex())
        b = max(0, self.axis_y.currentIndex())
        ref = (
            x[np.argmax(y)].copy()
            if self.reference.currentIndex() == 0
            else x[-1].copy()
            if self.reference.currentIndex() == 1
            else np.array([(v["low"] + v["high"]) / 2 for v in variables])
        )
        fixed = ", ".join(
            f"{v['label']}={ref[i] * v.get('display_scale', 1):.4g}"
            for i, v in enumerate(variables)
            if i not in {a, b}
        )
        self.map_note.setText(
            "Conditional model slices. Other variables: "
            + (fixed or "none")
            + ". Dots are projected observations, which may have different held-variable values. Uncertainty is model standard deviation, not measurement error."
        )
        av = variables[a]
        bv = variables[b]
        xx = np.linspace(av["low"], av["high"], 35)
        points = np.tile(ref, (35 if a == b else 35 * 35, 1))
        gx, gy = np.meshgrid(xx, xx)
        if a == b:
            points[:, a] = xx
        else:
            yy = np.linspace(bv["low"], bv["high"], 35)
            gx, gy = np.meshgrid(xx, yy)
            points[:, a] = gx.ravel()
            points[:, b] = gy.ravel()
        means, std = posterior(normalize(x, variables), y, normalize(points, variables))
        # Do not draw impossible composition or invalid potential-window slices.
        from engine.campaign import settings_for

        for i, point in enumerate(points):
            try:
                _, fractions = settings_for(state["spec"], point)
                if (
                    sum(fractions.values()) + state["spec"].get("fixed_fraction", 0)
                    > 1 + 1e-10
                ):
                    means[i] = std[i] = np.nan
            except ValueError:
                means[i] = std[i] = np.nan
        for ax, z, title in [
            (mean_ax, means, "Predicted target (µA)"),
            (unc_ax, std, "Model uncertainty (µA)"),
        ]:
            ax.set_title(title)
            ax.set_xlabel(av["label"])
            if a == b:
                ax.plot(xx * av.get("display_scale", 1), z)
                if ax is mean_ax:
                    ax.fill_between(
                        xx * av.get("display_scale", 1),
                        means - 2 * std,
                        means + 2 * std,
                        alpha=0.2,
                    )
            else:
                image = ax.pcolormesh(
                    gx * av.get("display_scale", 1),
                    gy * bv.get("display_scale", 1),
                    z.reshape(35, 35),
                    shading="auto",
                    cmap="viridis",
                )
                figure.colorbar(image, ax=ax, shrink=0.7)
                ax.scatter(
                    x[:, a] * av.get("display_scale", 1),
                    x[:, b] * bv.get("display_scale", 1),
                    s=16,
                    facecolors="none",
                    edgecolors="white",
                )
                ax.set_ylabel(bv["label"])
        self.canvas.draw_idle()
