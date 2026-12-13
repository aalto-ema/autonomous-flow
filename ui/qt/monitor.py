"""Presentation of live state, including nominal timing and previous traces."""

import time
from datetime import datetime, timedelta
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QWidget


def controls(w, layout):
    w.live_clock = w.note(layout, "")
    w.live_clock.hide()
    w.last_trace = None
    w.run_budget = None
    w.complete_panel = QWidget()
    line = QHBoxLayout(w.complete_panel)
    line.setContentsMargins(0, 0, 0, 0)
    w.outcome = w.note(line, "")
    for title, fn in [
        ("View results", lambda: w.go(4)),
        ("Edit design", lambda: w.go(2)),
        ("Wash lines…", lambda: w.go(5)),
    ]:
        line.addWidget(w.button(title, fn, control=True))
    layout.addWidget(w.complete_panel)
    w.complete_panel.hide()


def options(w, line):
    w.auto_view = QCheckBox("Follow stage")
    w.auto_view.setChecked(True)
    w.overlay = QCheckBox("Previous trace")
    w.overlay.setToolTip("Show the preceding acquired trace of the same technique")
    w.overlay.toggled.connect(lambda _: setattr(w, "_run_rendered_stamp", None))
    line.addWidget(w.auto_view)
    line.addWidget(w.overlay)


def update(w, s):
    e = s.experiment
    if w.pages.currentIndex() == 6:
        r = s.runze
        if r and s.runze_connected:
            port = r.selector.current_port
            vol = r.syringe.volume_ml
            cap = (getattr(w.calibration_page, "data", None) or {}).get(
                "active_capacity_ml"
            )
            selected = w.selector_port.currentData()
            age = getattr(r, "reported_at", None)
            stamp = f"{max(0, int(time.time() - age))} s ago" if age else "age unknown"
            text = f"Reported {stamp} · selector {port or 'unknown'} · requested {selected}"
            if port != selected:
                text += " · Selection differs. Move explicitly before transferring."
            if vol is not None and cap:
                text += f"\nSyringe estimate {vol:.3f} mL · available draw {max(0, cap - vol):.3f} mL"
            else:
                text += " · Volume unknown"
        else:
            text = "No pump report. Connect or refresh status."
        w.manual_report.setText(text)
    if w.pages.currentIndex() != 3:
        return
    state = w.campaign_page.state
    campaign = (
        state
        and state["status"] in ("running", "paused")
        and "command-run_queue" not in w.pending
    )
    if w.auto_view.isChecked():
        plot = s.measurement.busy or (not s.busy and bool(s.measurement.point_count))
        w.curve_check.setChecked(plot or w.width() >= 1340)
        w.routes_check.setChecked(not plot or w.width() >= 1340)
    stage = getattr(s, "running_stage", None)
    current = e.manual_play_plan_index
    if e.workflow_phase == "recovery_required":
        w.complete_panel.hide()
    if not s.busy or not current or not stage:
        w.live_clock.hide()
        return
    key = (stage, current, e.mixture_id if stage == "measure" else None)
    if getattr(w, "_stage_key", None) != key:
        w._stage_key = key
        w.stage_start = time.monotonic()
    elapsed = time.monotonic() - w.stage_start
    active = state.get("active") if campaign else None
    data = active if campaign else w.run_budget
    timing = (data or {}).get("stage_seconds", [])
    text = f"{stage.capitalize()} · {elapsed:.0f} s observed"
    if 0 < current <= len(timing) and stage in timing[current - 1]:
        phases = ("prime", "prepare", "measure", "clean")
        row = timing[current - 1]
        left = max(0, row[stage] - elapsed)
        rest = sum(row[k] for k in phases[phases.index(stage) + 1 :])
        total = left + rest + sum(sum(t.values()) for t in timing[current:])
        if campaign:
            total += sum(row.values()) * max(
                0, state["spec"]["total_runs"] - len(state["records"]) - 1
            )
        if total < 86400 * 365:
            end = (datetime.now() + timedelta(seconds=total)).strftime("%a %H:%M")
            text += f" · Stage estimate {row[stage]:.0f} s ({left:.0f} s left) · Nominal finish {end}"
        text += " · Timing excludes delays and simulation pacing"
    if campaign:
        text += "\n" + w.campaign_page.status.text()
    elif current <= len(getattr(w, "run_recipes", [])):
        text += "\n" + w.run_recipes[current - 1]
    w.live_clock.setText(text)
    w.live_clock.show()
