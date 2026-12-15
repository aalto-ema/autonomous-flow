"""Edit physical selector assignments as a validated workspace profile."""

import json
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from config.plumbing_profile import parse_plumbing
from ui.qt.volume_help import TUBE_VOLUME_HELP, show_volume_guide
from ui.qt.widgets import ChoiceBox as QComboBox
from ui.qt.widgets import NumericInput as QDoubleSpinBox


class SetupEditor(QDialog):
    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connected ports")
        self.resize(760, 550)
        self.payload = asdict(profile)
        layout = QVBoxLayout(self)
        note = QLabel(
            "Add the bottle here, then assign its recorded stock and enable it in Laboratory. Apply changes with the instruments idle. Finish any prepared mixture or outstanding recovery first. Save a draft at any time."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        help_button = QPushButton("How to measure tube volume…")
        help_button.clicked.connect(lambda: show_volume_guide(self))
        layout.addWidget(help_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.table = QTableWidget(10, 4)
        self.table.setHorizontalHeaderLabels(
            ["Port", "Connection", "Label", "Tube volume (mL)"]
        )
        self.rows = []
        self._populate(profile)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Fixed
        )
        self.table.setColumnWidth(0, 55)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        add = QPushButton("Add source on next free port")

        def add_source():
            for row, (role, label, _volume, _) in enumerate(self.rows):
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
        layout.addWidget(add, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.table)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        for label, action in (
            ("Save draft…", self.export_draft),
            ("Load draft…", self.import_draft),
        ):
            buttons.addButton(
                label, QDialogButtonBox.ButtonRole.ActionRole
            ).clicked.connect(action)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Apply ports")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _populate(self, profile):
        self.payload = asdict(profile)
        self.rows.clear()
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
            volume.setToolTip(TUBE_VOLUME_HELP)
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

    def export_draft(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save connected ports draft", "connected-ports.json", "JSON (*.json)"
        )
        if path:
            try:
                draft = {
                    "profile": self.payload,
                    "rows": [
                        [r.currentText(), n.text(), v.value()]
                        for r, n, v, _ in self.rows
                    ],
                }
                Path(path).write_text(json.dumps(draft, indent=2), encoding="utf-8")
                self.error.setText("Draft saved.")
            except OSError as error:
                self.error.setText(str(error))

    def import_draft(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load connected ports draft", "", "JSON (*.json)"
        )
        if path:
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
                profile = parse_plumbing(data.get("profile", data))
                rows = data.get("rows")
                if rows is not None:
                    allowed = [
                        self.rows[0][0].itemText(i)
                        for i in range(self.rows[0][0].count())
                    ]
                    if len(rows) != 10 or any(
                        role not in allowed
                        or not isinstance(label, str)
                        or not isinstance(volume, (int, float))
                        or not 0 <= volume <= 100
                        for role, label, volume in rows
                    ):
                        raise ValueError("Invalid connected ports draft rows.")
                self._populate(profile)
                for (role, label, volume, _), (kind, name, amount) in zip(
                    self.rows, rows or [], strict=False
                ):
                    role.setCurrentText(kind)
                    label.setText(name)
                    volume.setValue(amount)
                self.error.setText("Draft loaded. Review it and choose Apply ports.")
            except (OSError, AttributeError, KeyError, TypeError, ValueError) as error:
                self.error.setText(str(error))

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
            if previous and (
                p.get("destination_kind")
                and previous.destination_kind == p["destination_kind"]
                or kind == "Air"
                and previous.source_kind == "air"
            ):
                p["key"] = previous.key
            # Preserve the calibrated precision when the displayed value was untouched.
            if previous:
                for field in (
                    "source_line_dead_volume_ml",
                    "destination_route_dead_volume_ml",
                ):
                    original = getattr(previous, field)
                    if (
                        field in p
                        and original is not None
                        and round(original, volume.decimals()) == volume.value()
                    ):
                        p[field] = original
            ports.append(p)
        order: dict[int, int] = {
            p["number"]: i for i, p in enumerate(self.payload["selector_ports"])
        }
        ports.sort(
            key=lambda port: (
                order[port["number"]]
                if port["number"] in order
                else 10 + port["number"]
            )
        )
        payload = dict(self.payload, selector_ports=ports)
        try:
            parse_plumbing(payload)
        except (ValueError, TypeError) as error:
            self.error.setText(str(error))
            return
        self.payload = payload
        self.accept()
