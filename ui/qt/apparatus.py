"""Read-only plumbing diagram driven by engine snapshots."""

import json
import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from config.runze_setup import RUNZE_PLUMBING
from ui.qt.connections import commanded_route, load_connections
from ui.qt.protocol_view import icon


class PlumbingDrawing(QWidget):
    def __init__(self, plumbing=RUNZE_PLUMBING, *, layout_path=None, editable=False):
        super().__init__()
        self.layout_path = (
            layout_path.with_name("apparatus-layout-v2.json") if layout_path else None
        )
        self.editable = editable
        self.reduced_motion = False
        self.inspect: Callable[[str], None] | None = None
        self.dragging = None
        self.layout_stamp = None
        self.setMinimumWidth(740)
        self.setAccessibleName("Runze plumbing and EmStat electrodes")
        self.plumbing = plumbing
        self.connection_path = (
            layout_path.with_name("apparatus-connections.json") if layout_path else None
        )
        self.connections = []
        self.paths = {}
        self.nodes = {}
        sources = [p for p in plumbing.selector_ports if p.source_kind]
        self.diagram_height = max(370, 44 * len(sources) + 100)
        self.setMinimumHeight(self.diagram_height)
        self.setMaximumHeight(self.diagram_height + 20)
        for i, port in enumerate(sources):
            self.nodes[port.key] = (95, 22 + i * 44, f"{port.label} · {port.number}")
        for port in plumbing.selector_ports:
            if port.destination_kind:
                position = {
                    "mixing_vessel": (600, 60),
                    "flow_cell": (600, 150),
                    "waste": (600, 260),
                }[port.destination_kind]
                self.nodes[port.key] = (*position, f"{port.label} · {port.number}")
        self.nodes.update(
            selector=(350, 150, "SV07 selector"),
            pump_valve=(350, 260, "Syringe valve"),
            pump=(130, 260, "SY01B syringe"),
            outlet_waste=(350, 340, "Outlet waste"),
            cell_waste=(830, 150, "Cell effluent"),
            emstat=(830, 60, "EmStat"),
        )
        self.icons = {
            k: icon(a)
            for k, a in {
                "selector": "select",
                "pump": "aspirate",
                "pump_valve": "select",
                "outlet_waste": "drain",
                "cell_waste": "drain",
                "emstat": "measure",
                "flow_cell": "load_cell",
                "mixing": "prepare",
                "waste": "drain",
                "water": "chase_water",
                "air": "chase_air",
                "test_liquid_1": "prime",
                "test_liquid_2": "prime",
            }.items()
        }
        self.reload_layout()
        self.active = set()
        self.moving = {}
        self.phase = 0
        self.clock = QTimer(self)
        self.clock.setInterval(90)
        self.clock.timeout.connect(self.advance)

    def reload_layout(self):
        try:
            self.connections = load_connections(
                self.connection_path, self.plumbing, self.nodes
            )
        except (ValueError, OSError, KeyError, TypeError):
            from ui.qt.connections import default_connections

            self.connections = default_connections(self.plumbing)
        self.rebuild_paths()
        if self.layout_path and self.layout_path.exists():
            stamp = self.layout_path.stat().st_mtime_ns
            if stamp == self.layout_stamp:
                return
            try:
                positions = json.loads(self.layout_path.read_text())
                for key, point in positions.items():
                    if (
                        key in self.nodes
                        and len(point) == 2
                        and all(
                            isinstance(v, (int, float)) and math.isfinite(v)
                            for v in point
                        )
                    ):
                        self.nodes[key] = (
                            max(90, min(860, point[0])),
                            max(20, min(self.diagram_height - 20, point[1])),
                            self.nodes[key][2],
                        )
                self.layout_stamp = stamp
            except (ValueError, TypeError, OSError):
                pass
        self.rebuild_paths()

    def rebuild_paths(self):
        self.paths = {
            str(i): [self.nodes[e["source"]][:2], self.nodes[e["target"]][:2]]
            for i, e in enumerate(self.connections)
        }

    def diagram_point(self, event):
        scale = min(self.width() / 950, self.height() / self.diagram_height)
        return (
            (event.position().x() - (self.width() - 950 * scale) / 2) / scale,
            (event.position().y() - (self.height() - self.diagram_height * scale) / 2)
            / scale,
        )

    def mousePressEvent(self, event):
        if not self.editable:
            return super().mousePressEvent(event)
        x, y = self.diagram_point(event)
        self.press = event.position()
        self.dragging = next(
            (
                key
                for key, (a, b, _) in self.nodes.items()
                if abs(a - x) < 80 and abs(b - y) < 18
            ),
            None,
        )

    def mouseMoveEvent(self, event):
        if self.dragging:
            x, y = self.diagram_point(event)
            self.nodes[self.dragging] = (
                max(90, min(860, x)),
                max(20, min(self.diagram_height - 20, y)),
                self.nodes[self.dragging][2],
            )
            self.rebuild_paths()
            self.update()

    def mouseReleaseEvent(self, event):
        if (
            self.dragging
            and self.inspect
            and (event.position() - self.press).manhattanLength() < 4
        ):
            key = self.dragging
            self.dragging = None
            self.inspect(key)
            return
        if self.dragging and self.layout_path:
            try:
                temp = self.layout_path.with_suffix(".tmp")
                temp.write_text(
                    json.dumps({key: value[:2] for key, value in self.nodes.items()})
                )
                temp.replace(self.layout_path)
            except OSError:
                self.setToolTip(
                    "Could not save diagram positions. Physical routing is unchanged."
                )
        self.dragging = None

    def advance(self):
        self.phase = (self.phase + 0.07) % 1
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / 950, self.height() / self.diagram_height)
        p.translate(
            (self.width() - 950 * scale) / 2,
            (self.height() - self.diagram_height * scale) / 2,
        )
        p.scale(scale, scale)
        p.fillRect(QRectF(1, 1, 948, self.diagram_height - 2), QColor("#eff5f5"))
        for key, points in self.paths.items():
            highlighted = key in self.active
            p.setPen(
                QPen(
                    QColor("#00796d" if highlighted else "#9aaeb5"),
                    3 if highlighted else 1.6,
                )
            )
            if self.connections[int(key)]["kind"] == "electrical":
                pen = p.pen()
                pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
            for a, b in zip(points, points[1:], strict=False):
                p.drawLine(QPointF(*a), QPointF(*b))
            edge = self.connections[int(key)]
            if {edge["source"], edge["target"]} == {"selector", "pump_valve"}:
                a, b = points[0], points[-1]
                p.setPen(QColor("#526579"))
                p.drawText(
                    QRectF((a[0] + b[0]) / 2 + 10, (a[1] + b[1]) / 2 - 12, 160, 24),
                    "Common line / inlet",
                )
            elif {edge["source"], edge["target"]} == {"pump_valve", "outlet_waste"}:
                a, b = points[0], points[-1]
                p.setPen(QColor("#526579"))
                p.drawText(
                    QRectF((a[0] + b[0]) / 2 + 10, (a[1] + b[1]) / 2 - 12, 150, 24),
                    "Syringe outlet",
                )
            if key in self.moving:
                a, b = points[0], points[-1]
                if not self.moving[key]:
                    a, b = b, a
                dx, dy = b[0] - a[0], b[1] - a[1]
                length = math.hypot(dx, dy) or 1
                ux, uy = dx / length, dy / length
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                p.setBrush(QColor("#00796d"))
                p.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(mid[0] + ux * 9, mid[1] + uy * 9),
                            QPointF(mid[0] - ux * 6 - uy * 5, mid[1] - uy * 6 + ux * 5),
                            QPointF(mid[0] - ux * 6 + uy * 5, mid[1] - uy * 6 - ux * 5),
                        ]
                    )
                )
            if key in self.moving and not self.reduced_motion:
                t = self.phase if self.moving[key] else 1 - self.phase
                t = min(t, 0.999) * (len(points) - 1)
                i = int(t)
                a, b = points[i : i + 2]
                f = t - i
                p.setBrush(QColor("#00796d"))
                p.drawEllipse(
                    QPointF(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])), 4, 4
                )
        for key, (x, y, label) in self.nodes.items():
            active = key in self.active
            w = 170
            box = QRectF(x - w / 2, y - 17, w, 34)
            p.setBrush(QColor("#d2f3e8" if active else "#ffffff"))
            p.setPen(
                QPen(QColor("#00796d" if active else "#a5b8bf"), 2 if active else 1)
            )
            p.drawRoundedRect(box, 8, 8)
            self.icons.get(key, icon("prime")).paint(
                p, int(box.left() + 6), int(y - 12), 24, 24
            )
            p.setPen(QColor("#163942"))
            p.drawText(box.adjusted(32, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter, label)
        p.end()


class ApparatusView(QWidget):
    def __init__(self, plumbing=RUNZE_PLUMBING, *, layout_path=None, editable=False):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.plumbing = plumbing
        self.diagram = PlumbingDrawing(
            plumbing, layout_path=layout_path, editable=editable
        )
        self.caption = QLabel("Waiting for instrument status…")
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        layout.addWidget(self.diagram)
        detail = QHBoxLayout()
        self.symbol = QLabel()
        self.symbol.setFixedSize(32, 32)
        detail.addWidget(self.symbol)
        detail.addWidget(self.caption, 1)
        layout.addLayout(detail)
        self.telemetry = QLabel()
        layout.addWidget(self.telemetry)
        self.setToolTip(
            "Lines show configured plumbing. Moving dots follow a running command; liquid delivery is not sensed."
        )

    def set_plumbing(self, profile):
        old = self.diagram
        self.plumbing = profile
        self.diagram = PlumbingDrawing(
            profile, layout_path=old.layout_path, editable=old.editable
        )
        self.diagram.inspect = old.inspect
        self.diagram.reduced_motion = old.reduced_motion
        layout = self.layout()
        assert layout is not None
        layout.replaceWidget(old, self.diagram)
        old.clock.stop()
        old.hide()
        old.deleteLater()

    def show_snapshot(self, s):
        self.diagram.reload_layout()
        running = [step for step in s.protocol_steps if step.status == "running"]
        step = running[-1] if running else next(iter(s.protocol_steps[-1:]), None)
        active = set()
        moving = {}
        state = s.experiment
        caption = "Waiting for a protocol step"
        self.symbol.setPixmap(icon(step.action if step else "wait").pixmap(30, 30))
        if s.runze_connected and s.runze is not None:
            port = s.runze.selector.current_port
            volume = s.runze.syringe.volume_ml
            reading = f"{volume:.3f} mL" if volume is not None else "unknown"
            self.telemetry.setText(
                f"Last instrument report   ·   Selector port {port if port is not None else 'unknown'}   ·   Syringe {reading}"
            )
        else:
            self.telemetry.setText("Pump disconnected")
        if step:
            caption = f"{step.title} · {step.status.capitalize()}   |   {step.liquid}   |   {step.route}"
            dest = step.route.split("→")[-1].strip().lower()
            if step.action == "select":
                dest = step.detail.lower().removeprefix("select ")
            port = next(
                (
                    p.key
                    for p in self.plumbing.selector_ports
                    if dest.startswith(p.label.lower())
                ),
                None,
            )
            if step.status == "running":
                if step.action == "measure":
                    active.update(("flow_cell", "emstat"))
                elif step.action in {"wait", "pause", "stop", "failed", "complete"}:
                    pass
                elif step.action == "select":
                    active.update(("selector", port))
                elif "syringe outlet" in dest:
                    active.update(("pump", "outlet", "waste"))
                    if step.action == "drain":
                        moving["outlet"] = True
                else:
                    active.update(("pump", "selector", port))
                    if port and step.action in {
                        "aspirate",
                        "dispense",
                        "drain",
                        "transfer",
                    }:
                        inward = step.action == "aspirate"
                        moving.update({port: inward, "pump": not inward})
        if s.measurement.busy:
            active.update(("flow_cell", "emstat"))
            caption += f"   |   EmStat: {s.measurement.state}"
        if state.workflow_kind:
            caption += "   |   " + state.workflow_kind.replace("_", " ").capitalize()
        if (
            state.workflow_phase == "recovery_required"
            or state.manual_play_state == "paused"
        ):
            caption = (
                state.workflow_phase.replace("_", " ").capitalize() + " · " + caption
                if state.workflow_phase == "recovery_required"
                else "Queue paused · " + caption
            )
            moving.clear()

        moving = (
            dict(commanded_route(self.diagram.connections, self.plumbing, step))
            if step
            else {}
        )
        if (
            state.workflow_phase == "recovery_required"
            or state.manual_play_state == "paused"
        ):
            moving.clear()
        self.diagram.active = active | set(moving)
        self.diagram.moving = moving
        if moving and self.isVisible() and not self.diagram.reduced_motion:
            if not self.diagram.clock.isActive():
                self.diagram.clock.start()
        else:
            self.diagram.clock.stop()
        self.diagram.update()
        if not running and not s.busy and step and step.status == "completed":
            caption = "Idle · last operation completed. No liquid movement commanded."
        self.caption.setText(caption)

    def hideEvent(self, event):
        self.diagram.clock.stop()
        super().hideEvent(event)
