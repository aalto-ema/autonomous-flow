"""Local project snapshots and filters over persisted experiment metadata."""

import json
import math
from datetime import datetime
from uuid import uuid4
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from ui.qt.widgets import ChoiceBox

FIELDS = ("project", "session", "researcher", "notes")


def read(root, name):
    path = root / f"operator-{name}.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid local record file")
    return data


def write(root, name, data):
    path = root / f"operator-{name}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def attach(w, session):
    w.session = dict(session)
    title = " / ".join(session.get(k, "") for k in FIELDS[:2]) if session else ""
    w.session_button.setText(
        "Projects and sessions…" + ("   ·   " + title if title else "")
    )
    w.project_button.setText(
        (title[:24] + "…" if len(title) > 24 else title) or "Project…"
    )
    w.project_button.setToolTip(title or "Organize this design")
    w.drafts.changed()


def button(line, title, callback):
    b = QPushButton(title)
    b.clicked.connect(callback)
    line.addWidget(b)
    return b


def manage(w):
    root = w.client.root
    try:
        saved = read(root, "projects")
    except (ValueError, OSError) as exc:
        w.message.setText(str(exc))
        return
    d = QDialog(w)
    d.setWindowTitle("Projects and sessions")
    box = QVBoxLayout(d)
    picker = ChoiceBox()
    picker.addItem("Current design", "")
    for key, item in reversed(list(saved.items())):
        s = item["session"]
        picker.addItem(f"{s['project']} / {s['session']} · {item['saved']}", key)
    box.addWidget(picker)
    form = QFormLayout()
    box.addLayout(form)
    fields = {k: QLineEdit() for k in FIELDS}
    for k, f in fields.items():
        f.setMaxLength(120 if k != "notes" else 1000)
        form.addRow(k.title(), f)
    info = QLabel(
        "Save a named copy of this design, including any current campaign limits. Opening a copy replaces the draft. It never restores physical state or starts a run."
    )
    info.setWordWrap(True)
    box.addWidget(info)
    line = QHBoxLayout()
    box.addLayout(line)

    def select():
        session = (
            saved[picker.currentData()]["session"]
            if picker.currentData()
            else w.session
        )
        for k, f in fields.items():
            f.setText(session.get(k, ""))
        opening.setEnabled(bool(picker.currentData()))
        saving.setEnabled(not picker.currentData())

    def apply(opening):
        try:
            session = {k: f.text().strip() for k, f in fields.items()}
            if not session["project"] or not session["session"]:
                raise ValueError("Name both the project and the session.")
            key = picker.currentData()
            if key and opening:
                if (
                    QMessageBox.question(
                        d,
                        "Open design",
                        "Replace the current design with this snapshot?",
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                if not w.drafts.restore(saved[key]):
                    info.setText(w.message.text())
                    return
            data = w.drafts.capture()
            data["session"] = session
            data["saved"] = datetime.now().isoformat(timespec="seconds")
            saved[uuid4().hex] = data
            write(root, "projects", saved)
            attach(w, session)
            w.drafts.save()
            d.accept()
        except (ValueError, OSError, TypeError, KeyError) as exc:
            info.setText(str(exc))

    saving = button(line, "Save current as copy", lambda: apply(False))
    opening = button(line, "Open as copy", lambda: apply(True))
    button(line, "Clear labels", lambda: (attach(w, {}), d.reject()))
    button(line, "Cancel", d.reject)
    picker.currentIndexChanged.connect(select)
    select()
    d.exec()


def matches(run, f):
    plan = run.mixture_context.get("resolved_plan") or {}
    session = plan.get("session") or {}
    for key in FIELDS:
        if f.get(key, "").casefold() not in session.get(key, "").casefold():
            return False
    if f.get("date") and not any(
        m.created_at.startswith(f["date"]) for m in run.measurements
    ):
        return False
    if f.get("method") and not any(
        m.measurement_type == f["method"] for m in run.measurements
    ):
        return False
    if f.get("stock"):
        if not any(
            f["stock"].casefold()
            in " ".join(
                str(s.get(k) or "")
                for k in (
                    "source_config_key",
                    "source_stock_id",
                    "control_substance_label",
                )
            ).casefold()
            and s["fraction"] > 0
            and within(f, s["fraction"] * 100, "share")
            for s in plan.get("sources", [])
        ):
            return False
    if f.get("variable"):
        value = plan.get("measurement_settings", {}).get(f["variable"])
        if not isinstance(value, (int, float)) or not within(f, value, "value"):
            return False
    return True


def within(f, x, k):
    return float(f.get(k + "Low", "-inf")) <= x <= float(f.get(k + "High", "inf"))


def page(experiment, query, offset, filters):
    if not filters:
        return experiment.list_saved_experiment_runs(
            search=query, limit=51, offset=offset, include_protocol=True
        )
    found = []
    start = 0
    while len(found) < 51:
        batch = experiment.list_saved_experiment_runs(
            search=query, limit=100, offset=start, include_protocol=True
        )
        for run in batch:
            if matches(run, filters):
                if offset:
                    offset -= 1
                else:
                    found.append(run)
        if len(batch) < 100:
            break
        start += len(batch)
    return found[:51]


def clear_filters(w):
    w.filters = {}
    w.filter_button.setText("Filters…")
    w.filter_button.setToolTip("")


def filter_dialog(w):
    d = QDialog(w)
    d.setWindowTitle("Filter saved experiments")
    form = QFormLayout(d)
    inputs = {}
    for k in (*FIELDS, "date", "stock"):
        inputs[k] = QLineEdit(w.filters.get(k, ""))
        form.addRow(
            {
                "date": "Date (YYYY-MM-DD or prefix)",
                "stock": "Stock key, ID or substance",
            }.get(k, k.title()),
            inputs[k],
        )
    choices = {}
    for k, options in (
        (
            "method",
            ["chronoamperometry", "cyclic_voltammetry", "linear_sweep_voltammetry"],
        ),
        (
            "variable",
            [
                "potential_v",
                "run_time_s",
                "interval_time_s",
                "scan_rate_v_per_s",
                "begin_potential_v",
                "end_potential_v",
                "vertex1_potential_v",
                "vertex2_potential_v",
                "conditioning_potential_v",
                "conditioning_time_s",
            ],
        ),
    ):
        c = choices[k] = ChoiceBox()
        c.addItem("Any", "")
        for value in options:
            c.addItem(value.replace("_", " "), value)
        c.setCurrentIndex(max(0, c.findData(w.filters.get(k, ""))))
        form.addRow(k.title(), c)
    for k, title in (("share", "Stock %"), ("value", "Variable range")):
        row = QHBoxLayout()
        for suffix in ("Low", "High"):
            e = inputs[k + suffix] = QLineEdit(w.filters.get(k + suffix, ""))
            e.setPlaceholderText(suffix)
            row.addWidget(e)
        form.addRow(title, row)
    error = QLabel()
    form.addRow(error)
    line = QHBoxLayout()
    form.addRow(line)

    def apply(reset):
        f = {k: v for k, e in inputs.items() if (v := e.text().strip())}
        f.update({k: c.currentData() for k, c in choices.items() if c.currentData()})
        if reset:
            clear_filters(w)
        else:
            for k, needs in (("share", "stock"), ("value", "variable")):
                try:
                    low, high = [
                        float(f[k + s]) if k + s in f else None for s in ("Low", "High")
                    ]
                    if (
                        any(v is not None and not math.isfinite(v) for v in (low, high))
                        or low is not None
                        and high is not None
                        and low > high
                    ):
                        raise ValueError
                except ValueError:
                    error.setText("Enter finite bounds in ascending order.")
                    return
                if (low is not None or high is not None) and not f.get(needs):
                    error.setText("Choose a " + needs + " for that range.")
                    return
            w.filters = f
            w.filter_button.setText(f"Filters ({len(f)})…" if f else "Filters…")
            w.filter_button.setToolTip("\n".join(f"{k} = {v}" for k, v in f.items()))
        w.filter_results()
        d.accept()

    button(line, "Clear filters", lambda: apply(True))
    button(line, "Apply", lambda: apply(False))
    d.exec()
