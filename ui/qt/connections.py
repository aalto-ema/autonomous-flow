"""Editable apparatus-map connections, separate from calibrated device commands."""

import json
from collections import deque
from typing import cast

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
)

from ui.qt.widgets import ChoiceBox


def default_connections(plumbing):
    """Fluid paths assumed by RunzeFluidics; waste ends are separate terminals."""
    cell = next(
        p.key for p in plumbing.selector_ports if p.destination_kind == "flow_cell"
    )
    return [
        dict(source="selector", target=p.key, kind="liquid")
        for p in plumbing.selector_ports
    ] + [
        dict(source="selector", target="pump_valve", kind="liquid"),
        dict(source="pump_valve", target="pump", kind="liquid"),
        dict(source="pump_valve", target="outlet_waste", kind="liquid"),
        dict(source=cell, target="cell_waste", kind="liquid"),
        dict(source=cell, target="emstat", kind="electrical"),
    ]


def commanded_route(edges, plumbing, step):
    """Animate the current stroke, not an imaginary source-to-destination bypass."""

    def resolve(text):
        text = text.lower()
        if "outlet" in text:
            return "outlet_waste"
        if "syringe" in text:
            return "pump"
        if "common line" in text:
            return "pump_valve"
        for port in plumbing.selector_ports:
            if port.label.lower() in text or f"port {port.number}" in text:
                return port.key
        return None

    if step.status != "running":
        return []
    parts = step.route.split("→")
    if step.action in {"aspirate", "prime", "condition"}:
        start = resolve("outlet" if "from outlet" in step.detail.lower() else parts[0])
        return route_edges(edges, start, "pump") if start else []
    if step.action == "flow":
        return route_edges(edges, "pump", "cell_waste")
    if step.action in {
        "dispense",
        "drain",
        "transfer",
        "load_cell",
        "displace",
        "chase_air",
        "chase_water",
    }:
        end = resolve(parts[-1])
        return route_edges(edges, "pump", end) if end else []
    return []


def load_connections(path, plumbing, nodes):
    defaults = default_connections(plumbing)
    if path is None or not path.exists():
        return defaults
    data = json.loads(path.read_text())
    # Version 1 drawings encoded the superseded vessel-through-flow topology.
    # Keep the original file available, but display code-derived paths until resaved.
    if data.get("version", 1) < 2:
        return defaults
    edges = validate_connections(data["connections"], nodes)
    # Newly configured source ports become visible without discarding edited links.
    old_nodes = set(data.get("nodes", nodes))
    edges += [
        e for e in defaults if e["target"] not in old_nodes and e["target"] in nodes
    ]
    return edges


def validate_connections(edges, nodes):
    found = set()
    result = []
    for edge in edges:
        a, b, kind = edge["source"], edge["target"], edge["kind"]
        if a not in nodes or b not in nodes:
            continue  # Port removed from the physical profile.
        if a == b or kind not in {"liquid", "electrical"}:
            raise ValueError(
                "Connections need two different components and a valid type."
            )
        key = (tuple(sorted((a, b))), kind)
        if key in found:
            raise ValueError("Remove duplicate connections.")
        found.add(key)
        result.append(dict(source=a, target=b, kind=kind))
    return result


def route_edges(edges, start, end):
    """Return directed traversal of a liquid path; no path means no flow animation."""
    queue = deque([(start, [])])
    visited = {start}
    while queue:
        node, route = queue.popleft()
        if node == end:
            return route
        for i, edge in enumerate(edges):
            if edge["kind"] != "liquid":
                continue
            a, b = edge["source"], edge["target"]
            nxt = b if a == node else a if b == node else None
            if nxt is not None and nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, route + [(str(i), a == node)]))
    return []


class ConnectionEditor(QDialog):
    def __init__(self, path, plumbing, nodes, parent=None):
        super().__init__(parent)
        self.path, self.plumbing, self.nodes = path, plumbing, nodes
        self.setWindowTitle("Apparatus connections")
        self.resize(820, 650)
        layout = QVBoxLayout(self)
        text = QLabel(
            "Describe actual tubing and electrical connections. The syringe inlet connects to the selector common line; its outlet connects to waste. Vessel, cell and selector waste are separate selector branches. This map controls the drawing and flow arrows; device transfer routines and calibrated port assignments are unchanged."
        )
        text.setWordWrap(True)
        layout.addWidget(text)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            ["From component", "To component", "Connection type"]
        )
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setShowGrid(False)
        layout.addWidget(self.table)
        for edge in load_connections(path, plumbing, nodes):
            self.add(edge)
        row = QHBoxLayout()
        layout.addLayout(row)
        add = QPushButton("Add connection")
        add.clicked.connect(lambda: self.add())
        remove = QPushButton("Remove selected")
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch()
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

    def add(self, edge=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, field in enumerate(("source", "target")):
            box = ChoiceBox()
            for key, value in self.nodes.items():
                box.addItem(value[2], key)
            if edge:
                box.setCurrentIndex(box.findData(edge[field]))
            self.table.setCellWidget(row, col, box)
        kind = ChoiceBox()
        kind.addItem("Liquid tubing", "liquid")
        kind.addItem("Electrical", "electrical")
        if edge:
            kind.setCurrentIndex(kind.findData(edge["kind"]))
        self.table.setCellWidget(row, 2, kind)

    def save(self):
        try:
            edges = validate_connections(
                [
                    dict(
                        source=cast(
                            ChoiceBox, self.table.cellWidget(row, 0)
                        ).currentData(),
                        target=cast(
                            ChoiceBox, self.table.cellWidget(row, 1)
                        ).currentData(),
                        kind=cast(
                            ChoiceBox, self.table.cellWidget(row, 2)
                        ).currentData(),
                    )
                    for row in range(self.table.rowCount())
                ],
                self.nodes,
            )
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(
                    {"version": 2, "nodes": list(self.nodes), "connections": edges},
                    indent=2,
                )
            )
            temporary.replace(self.path)
        except (ValueError, OSError) as error:
            self.error.setText(str(error))
            return
        self.accept()
