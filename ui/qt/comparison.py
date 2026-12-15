"""Non-destructive analysis of selected measurements and a portable HTML report."""

from common.atomic_write import atomic_open, write_text
import base64, csv, io, json
from html import escape
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QCheckBox,
    QPlainTextEdit,
)
from analysis.campaigns import target_value
from storage.provenance import provenance
from ui.qt.plot_data import display_points
from ui.qt.projects import read, write, button
from ui.qt.widgets import ChoiceBox, number


def arrays(series, baseline):
    x, y = (
        np.asarray(series.x_values, dtype=float),
        np.asarray(series.currents_ua, dtype=float),
    )
    if len(x) < 2 or len(y) != len(x) or not np.isfinite([x, y]).all():
        raise ValueError("Incomplete or non-finite curve.")
    if baseline:
        y = y - y[0]
    return SimpleNamespace(x_values=x, currents_ua=y)


def report(path, figure, text, records, quality):
    stream = io.BytesIO()
    figure.savefig(stream, format="png", dpi=180)
    png = base64.b64encode(stream.getvalue()).decode()
    metadata = json.dumps(records, indent=2, default=str, ensure_ascii=False)
    write_text(
        path,
        f"""<!doctype html><meta charset="utf-8"><title>Experiment comparison</title>
<style>body{{margin:3% auto;max-width:980px;font:16px system-ui;color:#122943}}img{{width:100%}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}@media print{{details>*{{display:block}}}}</style>
<h1>Experiment comparison</h1><p>Autonomous Flow · Selected measurements</p>
<img alt="Current traces" src="data:image/png;base64,{png}">
<pre>{escape(text)}</pre><h2>Quality review</h2><pre>{escape(json.dumps(quality, indent=2, ensure_ascii=False))}</pre>
<h2>Conditions and provenance</h2><pre>{escape(metadata)}</pre>""",
        encoding="utf-8",
    )


def analyze(
    ax, records, loaded, quality, baseline, window, average, *, simulation=False
):
    ax.clear()
    ca = records[0][1].measurement_type == "chronoamperometry"
    ax.set_xlabel("Time (s)" if ca else "Potential (V)")
    ax.set_ylabel("Current change (µA)" if baseline else "Current (µA)")
    if ca and window:
        ax.axvspan(*window, color="#36aa96", alpha=0.14)
    groups = {}
    lines = [
        "First current subtracted from each series" if baseline else "Original current"
    ]
    if simulation:
        ax.set_title("SIMULATED DATA", color="#935b08", fontsize=10)
        lines.insert(0, "SIMULATED DATA")
    if window:
        lines.append(f"Time-weighted mean over {window[0]:g}–{window[1]:g} s")
    if average:
        lines.append(
            "Bands show mean ± sample SD for matching conditions and sample grids."
        )
    for (run, m), data in zip(records, loaded, strict=True):
        key = str(m.measurement_id)
        review = quality.get(key, {})
        if review:
            lines.append(f"#{key} {review['status']} · {review['reason']}")
        if review.get("status") == "Excluded" or m.status != "completed":
            lines.append(
                f"#{key} omitted ({m.status}, {review.get('status', 'no review')})"
            )
            continue
        plan = run.mixture_context.get("resolved_plan")
        identity = json.dumps(
            {k: v for k, v in plan.items() if k not in ("measurement_name", "session")}
            if plan
            else key,
            sort_keys=True,
        )
        for i, s in enumerate(data.series):
            label = f"#{key} · {s.label}"
            curve = arrays(s, baseline)
            x, y = curve.x_values, curve.currents_ua
            (line,) = ax.plot(*display_points(x, y), label=label, linewidth=1.2)
            groups.setdefault((identity, i, m.sequence_number), []).append((key, x, y))
            try:

                def metric(kind, curve=curve, plan=plan, m=m, **opts):
                    return target_value(
                        [curve],
                        SimpleNamespace(**plan["measurement_settings"])
                        if plan
                        else SimpleNamespace(**m.settings),
                        dict(kind=kind, **opts),
                    )

                if ca and window:
                    value = metric("ca_window", start_s=window[0], end_s=window[1])
                    lines.append(f"{label} · {value:.5g} µA")
                elif m.measurement_type == "cyclic_voltammetry":
                    separation = metric("peak_separation")
                    points = []
                    for sign, branch in ((1, "increasing"), (-1, "decreasing")):
                        peak = metric("peak_current", branch=branch)
                        indices = (
                            np.flatnonzero(
                                (np.diff(x)[:-1] * sign > 0)
                                & (np.diff(x)[1:] * sign > 0)
                            )
                            + 1
                        )
                        pos = indices[np.argmax(sign * y[indices])]
                        ax.scatter(x[pos], peak, color=line.get_color(), s=21)
                        points.append(f"{peak:.5g} µA at {x[pos]:.5g} V")
                    lines.append(
                        f"{label} · ΔEp {separation:.5g} V · " + ", ".join(points)
                    )
                else:
                    lines.append(f"{label} · {len(x)} points")
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                lines.append(f"{label} · unavailable ({exc})")
    if average:
        count = 0
        for group in groups.values():
            if len(group) < 2:
                continue
            x = group[0][1]
            if not all(np.array_equal(x, c[1]) for c in group):
                lines.append("Skipped band for different X grids.")
                continue
            ys = np.array([c[2] for c in group])
            mean, sd = ys.mean(axis=0), ys.std(axis=0, ddof=1)
            (line,) = ax.plot(x, mean, linewidth=2, label=f"Mean (n={len(group)})")
            ax.fill_between(x, mean - sd, mean + sd, color=line.get_color(), alpha=0.18)
            lines.append("Mean ± SD for " + ", ".join("#" + c[0] for c in group))
            count += 1
        if not count:
            lines.append("No matching complete repeats.")
    if 0 < len(ax.lines) <= 12:
        ax.legend(fontsize=8)
    ax.grid(alpha=0.18)
    return "\n".join(lines)


def open_review(w):
    records = getattr(w, "comparison_records", [])
    loaded = getattr(w, "loaded_curves", [])
    if (
        not records
        or len(loaded) != len(records)
        or w.result_plot_mode.currentIndex() != 0
    ):
        w.result_plot_hint.setText(
            "Choose measurement curves and wait for the selected traces to load."
        )
        return
    root = w.client.root
    simulation = bool(w.client.info["simulation"])
    try:
        quality = read(root, "quality")
    except (ValueError, OSError) as exc:
        w.message.setText(str(exc))
        return
    d = QDialog(w)
    d.setWindowTitle("Compare and report")
    d.resize(min(910, w.width() - 50), min(645, w.height() - 60))
    layout = QVBoxLayout(d)
    row = QHBoxLayout()
    layout.addLayout(row)
    baseline = QCheckBox("Subtract first current")
    average = QCheckBox("Mean ± SD")
    row.addWidget(baseline)
    row.addWidget(average)
    ca = records[0][1].measurement_type == "chronoamperometry"
    window = QCheckBox("CA window")
    start = number(0, 0, 1e7, 4, " s")
    stop = number(
        min(
            (s.x_values[-1] for data in loaded for s in data.series if len(s.x_values)),
            default=0,
        ),
        0,
        1e7,
        4,
        " s",
    )
    for item in (window, start, stop):
        if ca:
            row.addWidget(item)
        else:
            item.setParent(d)
            item.hide()
    fig = Figure(figsize=(7, 3), tight_layout=True)
    canvas = FigureCanvasQTAgg(fig)
    ax = fig.add_subplot()
    layout.addWidget(canvas, 1)
    summary = QPlainTextEdit()
    summary.setReadOnly(True)
    summary.setMaximumHeight(100)
    layout.addWidget(summary)
    row = QHBoxLayout()
    layout.addLayout(row)
    picker = ChoiceBox()
    for _r, m in records:
        picker.addItem(f"#{m.measurement_id}", str(m.measurement_id))
    row.addWidget(picker)
    status = ChoiceBox()
    status.addItems(["Included", "Flagged", "Excluded"])
    row.addWidget(status)
    reason = QLineEdit()
    reason.setPlaceholderText("Reason for flag or exclusion")
    row.addWidget(reason, 1)
    note = QLabel(
        "Review applies only to comparisons. Raw data and campaign decisions are unchanged."
    )
    note.setWordWrap(True)

    def refresh():
        try:
            span = (start.value(), stop.value()) if window.isChecked() else None
            if span and span[1] <= span[0]:
                raise ValueError("End time must be after start.")
            summary.setPlainText(
                analyze(
                    ax,
                    records,
                    loaded,
                    quality,
                    baseline.isChecked(),
                    span,
                    average.isChecked(),
                    simulation=simulation,
                )
            )
            canvas.draw_idle()
            for b in exports:
                b.setEnabled(True)
        except (ValueError, KeyError, TypeError) as exc:
            ax.clear()
            canvas.draw_idle()
            summary.setPlainText(str(exc))
            for b in exports:
                b.setEnabled(False)

    def select():
        saved = quality.get(picker.currentData(), {})
        status.setCurrentText(saved.get("status", "Included"))
        reason.setText(saved.get("reason", ""))

    def save():
        if status.currentIndex() and not reason.text().strip():
            note.setText("Enter a reason before saving.")
            return
        updated = {
            **quality,
            picker.currentData(): dict(
                status=status.currentText(), reason=reason.text().strip()
            ),
        }
        try:
            write(root, "quality", updated)
        except OSError as exc:
            note.setText(str(exc))
            return
        quality.update(updated)
        note.setText(
            "Saved for comparisons only. Raw data and campaign decisions remain unchanged."
        )
        refresh()

    button(row, "Save review", save)
    layout.addWidget(note)

    def export(extension):
        name, _ = QFileDialog.getSaveFileName(
            d, "Export comparison", "comparison." + extension, f"File (*.{extension})"
        )
        if not name:
            return
        try:
            path = Path(name)
            if extension == "html":
                subset = {
                    str(m.measurement_id): quality.get(str(m.measurement_id), {})
                    for _, m in records
                }
                report(
                    path, fig, summary.toPlainText(), provenance(root, records), subset
                )
            elif extension == "csv":
                with atomic_open(path) as file:
                    out = csv.writer(file)
                    out.writerow(
                        [
                            "measurement_id",
                            "series",
                            "seconds" if ca else "potential_V",
                            "raw_current_uA",
                            "display_current_uA",
                            "review",
                            "status",
                            "simulation",
                        ]
                    )
                    for (_, m), data in zip(records, loaded, strict=True):
                        for i, s in enumerate(data.series):
                            for x, y in zip(s.x_values, s.currents_ua, strict=True):
                                out.writerow(
                                    [
                                        m.measurement_id,
                                        i + 1,
                                        x,
                                        y,
                                        y - s.currents_ua[0]
                                        if baseline.isChecked()
                                        else y,
                                        quality.get(str(m.measurement_id), {}).get(
                                            "status", ""
                                        ),
                                        m.status,
                                        simulation,
                                    ]
                                )
            else:
                with atomic_open(path, binary=True) as stream:
                    fig.savefig(stream, format=extension, dpi=300, bbox_inches="tight")
            note.setText(f"Saved {path.name}")
        except (OSError, ValueError, TypeError) as exc:
            note.setText(str(exc))

    row = QHBoxLayout()
    layout.addLayout(row)
    exports = [
        button(row, title, lambda _, ext=ext: export(ext))
        for title, ext in [
            ("HTML report…", "html"),
            ("All selected data…", "csv"),
            ("SVG…", "svg"),
            ("PDF…", "pdf"),
        ]
    ]
    button(row, "Done", d.accept)
    for signal in (
        baseline.toggled,
        average.toggled,
        window.toggled,
        start.valueChanged,
        stop.valueChanged,
    ):
        signal.connect(refresh)
    picker.currentIndexChanged.connect(select)
    select()
    refresh()
    d.exec()
