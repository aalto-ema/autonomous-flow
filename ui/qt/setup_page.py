"""Task-focused setup surfaces; commands remain owned by MainWindow/engine."""

from common.atomic_write import write_json
from common.sdk_check import check_palmsens
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from storage.experiment_repository import SourceConfigurationEntry
from ui.qt.apparatus import ApparatusView
from ui.qt.widgets import stock_display_name
from ui.qt.widgets import ChoiceBox as QComboBox
from ui.qt.widgets import CurrentPageTabs, FractionInput, number


class BottleRow(QGroupBox):
    def __init__(self, title):
        super().__init__(title)
        self.fields = QHBoxLayout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fields.setDirection(
            QBoxLayout.Direction.LeftToRight
            if self.width() >= 870
            else QBoxLayout.Direction.TopToBottom
        )


def build_setup(w):
    layout = w.layouts[1]
    tabs = w.lab_tabs = CurrentPageTabs()
    layout.addWidget(tabs, 1)
    sources = QWidget()
    source_layout = QVBoxLayout(sources)
    tabs.addTab(sources, "Bottles and stocks")
    w.note(
        source_layout,
        "Assign a stock to each bottle. Usable volume is an operator-entered recipe allowance after reserving priming and cleaning liquid; it is shared by bottles using the same stock.",
    )
    actions = QHBoxLayout()
    source_layout.addLayout(actions)
    actions.addWidget(w.button("Create stock…", w.new_stock))
    actions.addWidget(w.button("Save assignments", w.save_sources, primary=True))
    actions.addWidget(w.button("Reload", w.reload_sources, control=True))
    actions.addStretch()
    scroll = w.stock_scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setMinimumHeight(280)
    w.sources = QWidget()
    w.sources.setObjectName("pageSurface")
    w.source_rows = QVBoxLayout(w.sources)
    scroll.setWidget(w.sources)
    source_layout.addWidget(scroll, 1)
    w.source_hint = w.note(source_layout, "Loading bottles…")
    connections = QWidget()
    connection = QVBoxLayout(connections)
    tabs.addTab(connections, "Instruments")
    w.note(
        connection,
        "Simulation uses the same controls and workflow with generated data. Hardware connections are used only in Instruments mode.",
    )
    for title in ("Pump and selector", "Electrochemical instrument"):
        group = w.group(title, connection)
        if title == "Pump and selector":
            w.port = QComboBox()
            w.port.setEditable(True)
            w.port.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            w.port.setMinimumContentsLength(18)
            w.discover_ports()
            group.addWidget(w.port)
            row = QHBoxLayout()
            group.addLayout(row)
            w.pump_connect = w.button(
                "Connect pump",
                lambda: w.call(
                    "runze", "connect", {"port": w.port.currentText()}, w.after_connect
                ),
                primary=True,
            )
            row.addWidget(w.pump_connect)
            row.addWidget(w.button("Disconnect", lambda: w.call("runze", "disconnect")))
            row.addWidget(w.button("Find ports", w.discover_ports, control=True))
            row.addStretch()
        else:
            row = QHBoxLayout()
            group.addLayout(row)
            w.palm_connect = w.button(
                "Connect EmStat",
                lambda: w.call("emstat", "connect", callback=w.after_connect),
                primary=True,
            )
            row.addWidget(w.palm_connect)
            row.addWidget(
                w.button("Disconnect", lambda: w.call("emstat", "disconnect"))
            )
            if not w.client.info["simulation"]:
                row.addWidget(
                    w.button(
                        "Check PalmSens SDK",
                        lambda: w.run(
                            "sdk-check",
                            check_palmsens,
                            lambda message: QMessageBox.information(
                                w, "PalmSens SDK", message
                            ),
                        ),
                    )
                )
            row.addStretch()
    connection.addWidget(
        w.button("Refresh instrument status", lambda: w.call("runze", "refresh_status"))
    )
    connection.addStretch()
    apparatus = QWidget()
    apparatus_layout = QVBoxLayout(apparatus)
    tabs.addTab(apparatus, "Apparatus")
    w.note(
        apparatus_layout,
        "Code-derived plumbing: the syringe inlet connects to the selector common line. Bottles, mixing vessel, flow cell and selector waste each occupy their own selector port. The syringe outlet and cell effluent discharge separately to waste. Dashed links are electrical.",
    )
    w.lab_view = ApparatusView(
        w.plumbing, layout_path=w.client.root / "apparatus-layout.json", editable=True
    )
    apparatus_layout.addWidget(w.lab_view)

    def inspect(key):
        port = next((p for p in w.plumbing.liquid_sources if p.key == key), None)
        if port and port.number in w.source_widgets:
            w.lab(0)
            field = w.source_widgets[port.number][1 if port.key != "water" else 2]
            w.stock_scroll.ensureWidgetVisible(field)
            field.setFocus()
        elif key in ("selector", "air"):
            w.configure_ports()
        elif key == "emstat":
            w.lab(1)
        elif key in ("waste", "cell_waste", "outlet_waste"):
            w.go(2)
            w.experiment_tabs.setCurrentIndex(2)
            w.free_waste.setFocus()
        else:
            w.lab(3)
            c = w.calibration_page
            c.steps.setCurrentIndex(0 if key in ("pump", "pump_valve") else 1)
            for i, t in enumerate((c.data or {}).get("targets", [])):
                if key in t["key"] or key.replace("_", " ") in t["label"].lower():
                    c.route.setCurrentIndex(i)
                    break

    w.lab_view.diagram.inspect = inspect
    w.note(
        apparatus_layout,
        "Click a component to inspect it. Drag to arrange. The drawing shows tubing, not simultaneous open paths: the selector connects one port at a time. Editing this map does not change device commands.",
    )

    def edit_connections():
        from ui.qt.connections import ConnectionEditor

        diagram = apparatus.findChildren(ApparatusView)[0].diagram
        dialog = ConnectionEditor(
            w.client.root / "apparatus-connections.json", w.plumbing, diagram.nodes, w
        )
        if dialog.exec():
            diagram.reload_layout()
            diagram.update()
            w.apparatus.diagram.reload_layout()
            w.apparatus.diagram.update()

    apparatus_layout.addWidget(
        w.button("Edit tubing connections…", edit_connections, control=True)
    )
    used = len(w.plumbing.selector_ports)
    w.port_count_note = w.note(
        apparatus_layout,
        f"{used} of 10 selector ports assigned · {10 - used} available. Add a stock bottle on an unused port in the editor.",
    )
    apparatus_layout.addWidget(
        w.button("Edit apparatus / add source…", w.configure_ports, primary=True)
    )
    profiles = QHBoxLayout()
    apparatus_layout.addLayout(profiles)

    def save_profile():
        from PySide6.QtWidgets import QFileDialog
        from dataclasses import asdict

        path, _ = QFileDialog.getSaveFileName(
            w, "Save laboratory profile", "plumbing-profile.json", "JSON (*.json)"
        )
        if path:
            try:
                write_json(path, asdict(w.plumbing))
            except OSError as exc:
                w.message.setText(str(exc))
            else:
                w.message.setText(
                    "Plumbing and route volumes saved. Stock and line states are separate."
                )

    profiles.addWidget(w.button("Save plumbing profile…", save_profile, control=True))
    profiles.addWidget(
        w.button("Load profile for review…", lambda: w.configure_ports(load=True))
    )
    profiles.addStretch()
    apparatus_layout.addStretch()
    from ui.qt.calibration_page import CalibrationPage

    w.calibration_page = CalibrationPage(w)
    tabs.addTab(w.calibration_page, "Calibration")
    if w.client.info["simulation"]:
        simulation = QWidget()
        sim = QVBoxLayout(simulation)
        tabs.addTab(simulation, "Simulation")
        w.note(
            sim,
            "All normal controls use simulated devices in this workspace. Generated results are kept separate from instrument data.",
        )
        pace = QComboBox()
        pace.addItem("10% speed · slow walkthrough", "slow")
        pace.addItem("5% speed · very slow walkthrough", "very_slow")
        pace.addItem("100% speed · previous pacing", "realistic")
        pace.addItem("Nominal pump and measurement timing", "nominal")
        pace.addItem("Fast walkthrough", "fast")
        pace.setCurrentIndex(max(0, pace.findData(w.client.engine.simulation_speed)))
        sim.addWidget(pace)
        sim.addWidget(
            w.button(
                "Apply pacing",
                lambda: w.call(
                    "engine", "configure_simulation", {"speed": pace.currentData()}
                ),
            )
        )
        w.note(
            sim,
            "Failure scenario: interrupt the next syringe movement after partial travel. The next commanded transfer will fail and require recovery.",
        )
        sim.addWidget(
            w.button(
                "Arm partial-transfer failure",
                lambda: w.call(
                    "engine",
                    "configure_simulation",
                    {"speed": pace.currentData(), "fail_next_transfer": True},
                ),
            )
        )
        sim.addWidget(
            w.button("Load water-only example", lambda: w.simulation_example())
        )
        sim.addWidget(
            w.button(
                "Arm interrupted measurement",
                lambda: w.call(
                    "engine",
                    "configure_simulation",
                    {"speed": pace.currentData(), "fail_next_measurement": True},
                ),
            )
        )
        sim.addWidget(
            w.button(
                "Load synthetic optimization example",
                lambda: w.simulation_example(control=True),
            )
        )
        sim.addStretch()
    layout.addWidget(w.button("Continue to design", lambda: w.go(2), control=True))


def populate_sources(w, assignments, states, allowances, stocks):
    while w.source_rows.count():
        item = w.source_rows.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
    w.source_widgets = {}
    for p in w.plumbing.liquid_sources:
        entry = assignments.get(
            p.number, SourceConfigurationEntry(p.number, p.key, None, False)
        )
        box = BottleRow(f"{p.label} · port {p.number}")
        layout = QVBoxLayout(box)
        first = QHBoxLayout()
        layout.addLayout(box.fields)
        box.fields.addLayout(first, 1)
        enabled = QCheckBox("Use")
        enabled.setChecked(entry.enabled)
        enabled.setEnabled(p.key != "water")
        first.addWidget(enabled)
        stock = QComboBox()
        stock.setMinimumContentsLength(16)
        stock.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        stock.addItem(
            "Water (built in)" if p.key == "water" else "Choose recorded stock…", None
        )
        if p.key != "water":
            for item in stocks:
                stock.addItem(stock_display_name(item), item.id)
            stock.setCurrentIndex(max(0, stock.findData(entry.source_stock_id)))
        else:
            stock.setEnabled(False)
        stock.setAccessibleName(f"Stock for {p.label}")
        first.addWidget(stock, 1)
        second = QHBoxLayout()
        box.fields.addLayout(second)
        second.addWidget(QLabel("Recipe mL"))
        volume = number(0, -1, 100000, 2, " mL")
        volume.setSpecialValueText("Not tracked")
        remaining = (
            allowances.get(entry.source_stock_id)
            if p.key == "water" or entry.source_stock_id is not None
            else None
        )
        volume.setValue(max(0, remaining) if remaining is not None else -1)
        volume.setAccessibleName(f"Usable volume for {p.label}")
        volume.setToolTip(
            "Measure or estimate the liquid available in the bottle, then subtract reserves for priming, washing and manual use. This allowance tracks recipe use. Recheck after interruption. Zero means empty; −1 means not tracked. Save source assignments before editing."
        )
        volume.setProperty("edited", False)
        volume.valueChanged.connect(
            lambda _, field=volume: field.setProperty("edited", True)
        )

        def save_volume(field=volume, stock_id=entry.source_stock_id):
            if not field.property("edited"):
                return
            if w.dirty:
                w.message.setText(
                    "Save source assignments before updating usable volume."
                )
                return
            amount = field.value()

            def saved(_):
                field.setProperty("edited", False)
                w.invalidate_plan()
                w.message.setText(
                    "Usable recipe volume saved."
                    if amount >= 0
                    else "Volume tracking disabled for this stock."
                )

            w.call(
                "repository",
                "record_recipe_allowance" if amount >= 0 else "clear_recipe_allowance",
                {
                    "stock_id": stock_id,
                    **({"volume_ml": amount} if amount >= 0 else {}),
                },
                saved,
            )

        volume.editingFinished.connect(save_volume)
        volume.setEnabled(
            entry.enabled and (entry.source_stock_id is not None or p.key == "water")
        )
        second.addWidget(volume)
        second.addStretch()
        condition = w.button(
            states.get(p.number, "unknown").replace("_", " ").capitalize()
            + " · inspect tube…",
            lambda checked=False, port=p.number: w.confirm_line(port),
            control=True,
        )
        second.addWidget(condition)
        if remaining is not None and remaining < 0:
            w.note(
                layout,
                f"Allowance exceeded by {-remaining:.2f} mL. Recheck the bottle before running.",
            )
        policy = QComboBox()
        policy.addItems(
            [
                "Fill remaining mixture volume"
                if p.key == "water"
                else "Choose separately for each mixture",
                "Keep constant across the batch",
            ]
        )
        policy.setCurrentIndex(entry.locked_fraction is not None)
        fraction = FractionInput(entry.locked_fraction or 0)
        fraction.setEnabled(policy.currentIndex() == 1)
        details = QWidget()
        form = QFormLayout(details)
        form.addRow("Recipe use", policy)
        form.addRow("Constant percentage", fraction)
        explanation = QLabel()
        explanation.setWordWrap(True)
        form.addRow(explanation)

        def explain(
            _, choice=policy, amount=fraction, label=explanation, water=p.key == "water"
        ):
            label.setText(
                f"This liquid stays at {amount.value():.1%} in every mixture. Other variable liquids may change; water fills the remainder."
                if choice.currentIndex()
                else "Water automatically fills the remaining percentage."
                if water
                else "Choose this liquid's percentage separately in each experiment row."
            )

        policy.currentIndexChanged.connect(explain)
        fraction.valueChanged.connect(explain)
        explain(0)
        toggle = QCheckBox("Recipe defaults")
        toggle.setAccessibleName("Recipe defaults for " + p.label)
        enabled.setAccessibleName("Enable " + p.label)
        condition.setAccessibleName(f"Inspect {p.label} tube")
        toggle.toggled.connect(details.setVisible)
        layout.addWidget(toggle)
        layout.addWidget(details)
        details.hide()
        policy.currentIndexChanged.connect(
            lambda i, field=fraction: field.setEnabled(i == 1)
        )
        for field in (enabled, stock, policy, fraction):
            signal = (
                field.toggled
                if isinstance(field, QCheckBox)
                else field.currentIndexChanged
                if isinstance(field, QComboBox)
                else field.valueChanged
            )
            signal.connect(w.source_changed)
        w.source_widgets[p.number] = (enabled, stock, policy, fraction)
        w.source_rows.addWidget(box)
    w.source_rows.addStretch()
