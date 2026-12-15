"""Review archived experiments without changing any live campaign state."""

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QMessageBox,
)

from controllers.experiment_controller import _experiment_plan_from_payload
from ui.qt.conditions import payload, summary


def archives(root):
    for path in sorted((Path(root) / "campaigns").glob("*.json"), reverse=True):
        try:
            state = json.loads(path.read_text())
            if (
                isinstance(state, dict)
                and {"spec", "records", "id", "status"} <= state.keys()
            ):
                yield state
        except (OSError, ValueError):
            continue


def provenance(root, records):
    result = []
    ids = {run.mixture_id for run, _ in records}
    decisions = {}
    events = []
    if ids:
        for state in archives(root):
            for record in state["records"]:
                if record.get("mixture_id") in ids:
                    decisions[record["mixture_id"]] = dict(
                        campaign_id=state["id"],
                        specification=state["spec"],
                        observation=record,
                        exclusions=state.get("excluded", []),
                    )
        log = Path(root) / "workflow-events.jsonl"
        if log.exists():
            with log.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("mixture_id") in ids:
                        events.append(event)
    for run, m in records:
        result.append(
            dict(
                mixture_id=run.mixture_id,
                measurement_id=m.measurement_id,
                name=m.measurement_name,
                method=m.measurement_type,
                created=m.created_at,
                settings=m.settings,
                status=m.status,
                measurement=m.context,
                mixture=run.mixture_context,
                protocol=run.protocol_snapshot,
                decision=decisions.get(run.mixture_id),
                events=[e for e in events if e["mixture_id"] == run.mixture_id],
            )
        )
    return result


def repeat(w, run):
    from controllers.experiment_controller import _saved_protocol_from_snapshot

    if not w.configuration or w.dirty or w.snapshot and w.snapshot.busy:
        raise ValueError(
            "Save the current source assignments and wait for idle before repeating"
        )
    raw = run.mixture_context.get("resolved_plan")
    if not raw:
        raise ValueError(
            "This older result lacks a complete recipe. Use its measurement settings instead."
        )
    plan = _experiment_plan_from_payload(raw)
    original = {
        (s.selector_port, s.source_config_key, s.source_stock_id, s.locked_fraction)
        for s in plan.sources
    }
    current = {
        (e.selector_port, e.source_config_key, e.source_stock_id, e.locked_fraction)
        for e in w.configuration.enabled_entries
    }
    if original != current:
        raise ValueError(
            "Restore the original stock IDs, ports and fixed fractions before repeating"
        )
    protocol = _saved_protocol_from_snapshot(run.protocol_snapshot)
    fractions = {s.source_stock_id: s.fraction for s in plan.sources}
    values = [fractions[e.source_stock_id] for e in w.variable_stocks]
    if (
        QMessageBox.question(
            w,
            "Review a repeat",
            f"Replace the draft with mixture {run.mixture_id} · {summary(plan.measurement_settings)}? "
            "Current plumbing and calibration will be used. Review rounding and volumes before starting.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    w.adopt_protocol(protocol)
    w.queue.setRowCount(0)
    w.append_recipe(
        f"Repeat of mixture {run.mixture_id}",
        values,
        payload(plan.measurement_settings),
    )
    w.experiment_tabs.setCurrentIndex(0)
    w.build_plan()


def browse(w):
    def show(items):
        if not items:
            w.message.setText("No campaigns saved in this workspace.")
            return
        dialog = QDialog(w)
        dialog.setWindowTitle("Campaign history")
        dialog.resize(860, 510)
        layout = QVBoxLayout(dialog)
        picker = QComboBox()
        layout.addWidget(picker)
        note = QLabel()
        note.setWordWrap(True)
        layout.addWidget(note)
        table = QTableWidget()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        layout.addWidget(table, 1)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        for label in ("View measurement", "Review repeat…"):
            button = QPushButton(label)
            actions.addWidget(button)
            replay = label.startswith("Review")
            button.clicked.connect(lambda checked=False, replay=replay: select(replay))

        def select(replay):
            state = items[picker.currentIndex()]
            if table.currentRow() < 0:
                return
            record = state["records"][table.currentRow()]
            dialog.accept()
            if replay:

                def ready(runs):
                    run = next(
                        (r for r in runs if r.mixture_id == record["mixture_id"]), None
                    )
                    if run is None:
                        raise ValueError("The archived measurement is unavailable")
                    repeat(w, run)

                w.run(
                    "history-result",
                    lambda: w.client.experiment.list_saved_experiment_runs(
                        search=record["name"]
                    ),
                    ready,
                )
            else:
                w.go(4)
                w.history_measurement_id = record["measurement_ids"][0]
                w.search.setText(record["name"])
                w.search_timer.stop()
                w.filter_results()

        def display(i):
            state = items[i]
            variables = state["spec"]["variables"]
            unit = state["spec"]["target"].get("unit", "µA")
            records = state["records"]
            from analysis.campaigns import best_group, pareto_rows

            multi = bool(state["spec"]["target"].get("secondary"))
            front = pareto_rows(records) if multi else set()
            columns = (
                [
                    "Mixture",
                    "Phase",
                    f"Target ({unit})",
                    "Predicted",
                    "Model SD",
                    "Repeat SD",
                ]
                + (["First utility", "Second utility", "Pareto"] if multi else [])
                + [v["label"] for v in variables]
            )
            table.setColumnCount(len(columns))
            table.setHorizontalHeaderLabels(columns)
            table.setRowCount(len(records))
            for row, record in enumerate(records):
                values = (
                    [
                        record["mixture_id"],
                        record["phase"],
                        record["target"],
                        record["predicted"],
                        record["uncertainty"],
                        record.get("replicate_sd"),
                    ]
                    + (
                        record["objectives"] + ["Yes" if row in front else "—"]
                        if multi
                        else []
                    )
                    + [
                        x * v.get("display_scale", 1)
                        for x, v in zip(record["values"], variables, strict=True)
                    ]
                )
                for col, value in enumerate(values):
                    table.setItem(
                        row,
                        col,
                        QTableWidgetItem(
                            f"{value:.5g}"
                            if isinstance(value, float)
                            else ("—" if value is None else str(value))
                        ),
                    )
            target = state["spec"]["target"]
            description = (
                target["kind"].replace("_", " ")
                + " · "
                + target.get("transform", "signed")
            )
            if multi:
                description += (
                    " + "
                    + target["secondary"]["kind"].replace("_", " ")
                    + f" ({target['secondary_weight']:.0%}). Pareto marks non-dominated observations."
                )
            note.setText(
                f"{description} · {len(records)} observed · "
                f"{len(state.get('excluded', []))} excluded. Best mean condition selected."
            )
            if records:
                table.selectRow(records.index(best_group(records)[0]))

        for item in items:
            picker.addItem(
                f"{item.get('updated', '')[:16].replace('T', ' ')} UTC · {item['id']} · {item['status']}"
            )
        picker.currentIndexChanged.connect(display)
        display(0)
        dialog.exec()

    w.run(
        "history",
        lambda: sorted(
            archives(w.client.root), key=lambda s: s.get("updated", ""), reverse=True
        ),
        show,
    )


def result_label(run, measurement, date):
    raw = run.mixture_context.get("resolved_plan")
    name = measurement.measurement_name or measurement.measurement_type.replace(
        "_", " "
    )
    if not raw:
        return f"{name} · {date}"
    try:
        plan = _experiment_plan_from_payload(raw)
    except (ValueError, KeyError, TypeError):
        return f"{name} · {date}"
    recipe = (
        ", ".join(
            f"{s.control_substance_label or s.source_config_key} {s.fraction:.1%}"
            for s in plan.sources
            if s.source_stock_id is not None
        )
        or "Water"
    )
    method = summary(plan.measurement_settings)
    if name.startswith("BO "):
        name = f"{method} · {recipe}\n{name}"
    elif method not in name:
        name += f" · {method} · {recipe}"
    if plan.session:
        name = (
            " / ".join(plan.session.get(k, "") for k in ("project", "session"))
            + "\n"
            + name
        )
    return f"{name} · {date}"
