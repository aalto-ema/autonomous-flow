"""Edit physical selector assignments as a validated workspace profile."""

from dataclasses import asdict

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from config.plumbing_profile import parse_plumbing
from ui.qt.widgets import ChoiceBox as QComboBox
from ui.qt.widgets import NumericInput as QDoubleSpinBox


class SetupEditor(QDialog):
    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connected ports")
        self.resize(900, 720)
        self.payload = asdict(profile)
        layout = QVBoxLayout(self)
        note = QLabel(
            "Add the bottle here, then assign its recorded stock and enable it in Setup. Simulation reconnects automatically after saving. For real instruments, disconnect first and inspect changed tubing before use."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(10, 4)
        self.table.setHorizontalHeaderLabels(
            ["Port", "Connection", "Label", "Tube volume (mL)"]
        )
        self.rows = []
        existing = {p.number: p for p in profile.selector_ports}
        for row in range(10):
            port = existing.get(row + 1)
            role = QComboBox()
            role.addItems(
                [
                    "Unused",
                    "Stock bottle",
                    "Water",
                    "Air",
                    "Mixing vessel",
                    "Flow cell",
                    "Waste",
                ]
            )
            role.setCurrentText(
                "Water"
                if port and port.key == "water"
                else {
                    "liquid": "Stock bottle",
                    "air": "Air",
                    "mixing_vessel": "Mixing vessel",
                    "flow_cell": "Flow cell",
                    "waste": "Waste",
                }.get(
                    (port.source_kind or port.destination_kind) if port else "",
                    "Unused",
                )
            )
            name = QLineEdit(port.label if port else "")
            volume = QDoubleSpinBox()
            volume.setDecimals(4)
            volume.setRange(0, 100)
            volume.setValue(
                (
                    port.source_line_dead_volume_ml
                    or port.destination_route_dead_volume_ml
                    or 0
                )
                if port
                else 0
            )
            self.table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            for col, w in enumerate((role, name, volume), 1):
                self.table.setCellWidget(row, col, w)
            self.rows.append((role, name, volume, port))
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Fixed
        )
        self.table.setColumnWidth(0, 55)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        add = QPushButton("Add source on next free port")

        def add_source():
            for row, (role, label, volume, _) in enumerate(self.rows):
                if role.currentText() == "Unused":
                    role.setCurrentText("Stock bottle")
                    label.setText(f"Stock bottle {row + 1}")
                    self.table.setCurrentCell(row, 2)
                    label.setFocus()
                    return
            self.error.setText(
                "All 10 ports are assigned. Free a compatible port first."
            )

        add.clicked.connect(add_source)
        layout.addWidget(add)
        layout.addWidget(self.table)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self):
        ports = []
        for i, (role, label, volume, previous) in enumerate(self.rows, 1):
            kind = role.currentText()
            if kind == "Unused":
                continue
            key = {
                "Water": "water",
                "Air": "air",
                "Mixing vessel": "mixing",
                "Flow cell": "flow_cell",
                "Waste": "waste",
            }.get(
                kind,
                previous.key
                if previous
                and previous.source_kind == "liquid"
                and previous.key != "water"
                else f"stock_{i}",
            )
            p = dict(key=key, label=label.text().strip() or kind, number=i)
            if kind in {"Water", "Stock bottle", "Air"}:
                p["source_kind"] = "air" if kind == "Air" else "liquid"
                if kind != "Air":
                    p["source_line_dead_volume_ml"] = volume.value()
            else:
                p["destination_kind"] = {
                    "Mixing vessel": "mixing_vessel",
                    "Flow cell": "flow_cell",
                    "Waste": "waste",
                }[kind]
                p["destination_route_dead_volume_ml"] = volume.value()
            ports.append(p)
        payload = dict(self.payload, selector_ports=ports)
        try:
            parse_plumbing(payload)
        except (ValueError, TypeError) as error:
            self.error.setText(str(error))
            return
        self.payload = payload
        self.accept()
