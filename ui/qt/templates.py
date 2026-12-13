"""Versioned complete-batch templates and explicit series creation."""

import json
from dataclasses import asdict
from typing import Any

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QVBoxLayout,
)

from ui.qt.conditions import row_payload
from ui.qt.widgets import ChoiceBox as QComboBox
from ui.qt.widgets import integer, number

HANDLING = (
    "count",
    "displacement",
    "handling",
    "approach",
    "flow",
    "inlet_rpm",
    "line_rinse",
    "rinse",
    "cycles",
    "cell_rinse",
)


def read_templates(w) -> dict[str, dict[str, Any]]:
    path = w.client.root / "experiment-templates.json"
    if not path.exists():
        # Preserve complete templates saved by the earlier desktop UI.
        legacy = json.loads(str(w.settings.value("recipes", "{}")))
        return {
            name: dict(record[2], sources=record[0], rows=[[name, record[1]]])
            for name, record in legacy.items()
            if isinstance(record, list)
            and len(record) == 3
            and isinstance(record[2], dict)
            and "settings" in record[2]
        }
    data = json.loads(path.read_text())
    if data.get("version") != 1:
        raise ValueError("Unsupported template library version")
    return data["templates"]


def write_templates(w, templates):
    path = w.client.root / "experiment-templates.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"version": 1, "templates": templates}, indent=2))
    temp.replace(path)


def save_template(w):
    if w.configuration is None or w.dirty or not w.queue.rowCount():
        w.message.setText(
            "Save source assignments and add a mixture before saving a template."
        )
        return
    name, ok = QInputDialog.getText(w, "Save complete experiment", "Template name")
    if not ok or not name.strip():
        return
    try:
        templates = read_templates(w)
        if (
            name.strip() in templates
            and QMessageBox.question(
                w,
                "Replace template?",
                f"Replace {name.strip()}? The current template will be overwritten.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        templates[name.strip()] = capture(w)
        write_templates(w, templates)
        w.message.setText(
            "Complete batch template saved. Physical readiness and bottle volumes are not stored."
        )
    except (ValueError, OSError) as error:
        w.message.setText(str(error))


def browse_templates(w):
    try:
        templates = read_templates(w)
    except (ValueError, OSError) as error:
        w.message.setText(str(error))
        return
    dialog = QDialog(w)
    dialog.setWindowTitle("Experiment templates")
    dialog.resize(640, 480)
    layout = QVBoxLayout(dialog)
    listing = QListWidget()
    layout.addWidget(listing)
    labels = [
        "Example · water-only CA",
        "Example · water-only CV",
        "Example · water-only LSV",
    ] + sorted(templates)
    listing.addItems(labels)
    preview = QLabel()
    preview.setWordWrap(True)
    layout.addWidget(preview)

    def describe():
        i = listing.currentRow()
        if i < 3:
            preview.setText(
                "Simulation example: water-only fresh mixture, one measurement, standard cleaning. Loads simulated connections and tube state only in Simulation mode."
            )
        else:
            t = templates[labels[i]]
            preview.setText(
                f"{len(t['rows'])} fresh mixtures · {w.method.definitions[t['method']][0]} · {t['handling']['count']} measurements per mixture. Required sources: {t['sources']}. Tube state and usable volumes must be checked separately."
            )

    listing.currentRowChanged.connect(describe)
    listing.setCurrentRow(0)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close
    )
    layout.addWidget(buttons)
    buttons.rejected.connect(dialog.reject)

    def apply():
        i = listing.currentRow()
        if i < 3:
            dialog.accept()
            w.simulation_example(i)
            return
        t = templates[labels[i]]
        if tuple(map(tuple, t["sources"])) != w.recipe_sources():
            preview.setText(
                "Source assignments do not match this template. Assign its recorded stocks in Setup before applying. Your draft has not changed."
            )
            return
        if (
            QMessageBox.question(
                dialog,
                "Replace current draft?",
                "Apply this complete template in place of the current draft? Recorded results will remain unchanged.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        restore(w, t)
        dialog.accept()

    buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(apply)

    def remove():
        i = listing.currentRow()
        if i < 3:
            return
        name = labels[i]
        if (
            QMessageBox.question(dialog, "Remove template?", f"Remove {name}?")
            == QMessageBox.StandardButton.Yes
        ):
            del templates[name]
            write_templates(w, templates)
            labels.pop(i)
            listing.takeItem(i)

    layout.addWidget(w.button("Remove selected saved template", remove, control=True))
    dialog.exec()


def create_series(w):
    if not w.variable_stocks:
        w.message.setText(
            "Enable a variable stock in Setup before creating a composition series."
        )
        return
    dialog = QDialog(w)
    dialog.setWindowTitle("Create composition series")
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    layout.addLayout(form)
    stock = QComboBox()
    stock.addItems([w.assigned_stock_name(e) for e in w.variable_stocks])
    low = number(10, 0, 100, 2, " %")
    high = number(50, 0, 100, 2, " %")
    count = integer(5, 2, 100)
    for label, field in (
        ("Variable stock", stock),
        ("Start", low),
        ("End", high),
        ("Number of fresh mixtures", count),
    ):
        form.addRow(label, field)
    summary = QLabel()
    summary.setWordWrap(True)
    layout.addWidget(summary)
    fixed = sum(
        e.locked_fraction or 0
        for e in w.configuration.entries
        if e.enabled and e.source_config_key != "water"
    )

    def update():
        summary.setText(
            f"Adds {count.value()} fresh mixtures. Other variable stocks are 0%; water fills the remainder. Fixed stock shares total {fixed:.1%}."
        )

    count.valueChanged.connect(update)
    update()
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    layout.addWidget(buttons)
    buttons.rejected.connect(dialog.reject)

    def apply():
        if max(low.value(), high.value()) / 100 + fixed > 1:
            summary.setText("Stock percentages plus fixed shares exceed 100%.")
            return
        for i in range(count.value()):
            fraction = (
                low.value() + (high.value() - low.value()) * i / (count.value() - 1)
            ) / 100
            values = [0.0] * len(w.variable_stocks)
            values[stock.currentIndex()] = fraction
            w.append_recipe(
                f"{stock.currentText()} {fraction:.1%} · {w.method.kind.currentText()}",
                values,
            )
        dialog.accept()

    buttons.accepted.connect(apply)
    dialog.exec()


def capture(w):
    return {
        "sources": w.recipe_sources(),
        "method": w.method.kind.currentIndex(),
        "settings": asdict(w.method.settings()),
        "workflow": w.workflow.currentIndex(),
        "handling": {key: getattr(w, key).value() for key in HANDLING},
        "water": w.water.currentIndex(),
        "rows": [
            [
                w.queue.item(r, 0).text(),
                [
                    w.queue.cellWidget(r, c).value()
                    for c in range(1, w.queue.columnCount())
                ],
                row_payload(w, r),
            ]
            for r in range(w.queue.rowCount())
        ],
    }


def restore(w, t):
    if w.dirty or tuple(map(tuple, t["sources"])) != w.recipe_sources():
        raise ValueError("Restore the saved ports, stocks and fixed shares first.")
    if any(
        len(r[1]) != len(w.variable_stocks) or any(not 0 <= v <= 1 for v in r[1])
        for r in t["rows"]
    ):
        raise ValueError("Invalid saved shares")
    w.method.adopt(w.method.definitions[t["method"]][1](**t["settings"]))
    w.workflow.setCurrentIndex(t["workflow"])
    for key in HANDLING:
        getattr(w, key).setValue(t["handling"][key])
    w.water.setCurrentIndex(t["water"])
    w.queue.setRowCount(0)
    for row in t["rows"]:
        w.append_recipe(*row)
    w.invalidate_plan()
    w.go(2)
    w.experiment_tabs.setCurrentIndex(0)
