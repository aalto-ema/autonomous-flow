"""Read-only plumbing diagram driven by engine snapshots."""

import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from config.runze_setup import RUNZE_PLUMBING
from ui.qt.protocol_view import icon


class PlumbingDrawing(QWidget):
    def __init__(self, plumbing=RUNZE_PLUMBING, *, layout_path=None, editable=False):
        super().__init__()
        self.layout_path = layout_path
        self.editable = editable
        self.reduced_motion = False
        self.dragging = None
        self.layout_stamp = None
        self.setMinimumHeight(150)
        self.setMaximumHeight(210)
        self.setAccessibleName("Runze plumbing and EmStat electrodes")
        self.paths = {}
        self.nodes = {}
        sources = sorted(plumbing.selector_ports, key=lambda p: p.source_kind is None)
        source_count = sum(p.source_kind is not None for p in sources)
        for i, port in enumerate(sources):
            left = i < source_count
            x, y = (
                (115, 20 + i * (150 / max(1, source_count - 1)))
                if left
                else (645, 24 + (i - source_count) * 62)
            )
            self.nodes[port.key] = (x, y, f"{port.label} · {port.number}")
            self.paths[port.key] = [
                (x + 88 if left else x - 88, y),
                (260 if left else 495, y),
                (375, 100),
            ]
        self.nodes.update(
            selector=(375, 100, "Selector"),
            pump=(375, 27, "Syringe"),
            emstat=(865, 148, "EmStat"),
        )
        self.paths["pump"] = [(375, 27), (375, 100)]
        self.paths["emstat"] = [
            (self.nodes["flow_cell"][0], self.nodes["flow_cell"][1]),
            (865, 148),
        ]
        self.paths["outlet"] = [
            (430, 27),
            (500, 27),
            (500, self.nodes["waste"][1]),
            (557, self.nodes["waste"][1]),
        ]
        self.icons = {
            k: icon(a)
            for k, a in {
                "selector": "select",
                "pump": "aspirate",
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
                            max(20, min(170, point[1])),
                            self.nodes[key][2],
                        )
                self.layout_stamp = stamp
            except (ValueError, TypeError, OSError):
                pass
        self.rebuild_paths()

    def rebuild_paths(self):
        selector = self.nodes["selector"][:2]
        for key in self.nodes:
            if key not in {"selector", "pump", "emstat"}:
                self.paths[key] = [self.nodes[key][:2], selector]
        self.paths["pump"] = [self.nodes["pump"][:2], selector]
        self.paths["emstat"] = [self.nodes["flow_cell"][:2], self.nodes["emstat"][:2]]
        self.paths["outlet"] = [self.nodes["pump"][:2], self.nodes["waste"][:2]]

    def diagram_point(self, event):
        scale = min(self.width() / 950, self.height() / 190)
        return (
            (event.position().x() - (self.width() - 950 * scale) / 2) / scale,
            (event.position().y() - (self.height() - 190 * scale) / 2) / scale,
        )

    def mousePressEvent(self, event):
        if not self.editable:
            return super().mousePressEvent(event)
        x, y = self.diagram_point(event)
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
                max(20, min(170, y)),
                self.nodes[self.dragging][2],
            )
            self.rebuild_paths()
            self.update()

    def mouseReleaseEvent(self, event):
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
        scale = min(self.width() / 950, self.height() / 190)
        p.translate((self.width() - 950 * scale) / 2, (self.height() - 190 * scale) / 2)
        p.scale(scale, scale)
        p.fillRect(QRectF(1, 1, 948, 188), QColor("#eff5f5"))
        for key, points in self.paths.items():
            highlighted = key in self.active
            p.setPen(
                QPen(
                    QColor("#00796d" if highlighted else "#9aaeb5"),
                    3 if highlighted else 1.6,
                )
            )
            if key == "emstat":
                pen = p.pen()
                pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
            for a, b in zip(points, points[1:]):
                p.drawLine(QPointF(*a), QPointF(*b))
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
            w = 172 if key not in {"selector", "pump", "emstat"} else 112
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
        self.diagram.active = active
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
