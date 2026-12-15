"""Stage bulk changes off the live draft until every row validates."""

from common.atomic_write import write_text
import csv
import io
import itertools
import json
import math
import random
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QInputDialog,
)
from PySide6.QtCore import Qt
from ui.qt.widgets import integer, ChoiceBox, MethodEditor
from ui.qt.conditions import summary, payload
from ui.qt.templates import capture


def validate(shares, fixed, water):
    if any(not 0 <= v <= 100 for v in shares):
        raise ValueError("Enter stock percentages between 0 and 100.")
    balance = 100 - fixed - sum(shares)
    if balance < -1e-8:
        raise ValueError("Stock shares exceed 100%.")
    if water is not None and abs(balance - 100 * water) > 1e-8:
        raise ValueError("The fixed water share does not balance.")
    return max(0, balance)


def expand(rows, repeats, period, reference, shuffle=False):
    if not rows:
        raise ValueError("Add at least one mixture.")
    if len(rows) * repeats > 1000:
        raise ValueError("Use smaller batches (up to 1000 rows).")
    result = []
    samples = [
        (name + (f" R{i + 1}" if repeats > 1 else ""), v, m)
        for name, v, m in rows
        for i in range(repeats)
    ]
    if shuffle:
        random.shuffle(samples)
    for i, r in enumerate(samples, 1):
        result.append(r)
        if period and i % period == 0:
            result.append((f"Reference {i // period}", reference[1], reference[2]))
    if len(result) > 1000:
        raise ValueError("Reduce repeats or references to stay within 1000 rows.")
    return result


def replace_rows(w, rows):
    w.bulk = True
    try:
        w.queue.setRowCount(0)
        for row in rows:
            w.append_recipe(*row)
    finally:
        w.bulk = False
        w.invalidate_plan()
    w.queue.scrollToTop()


def matrix(w):
    if not w.configuration or w.dirty:
        w.message.setText("Save bottle assignments before editing a batch.")
        return
    d = QDialog(w)
    d.setWindowTitle("Batch matrix · preview before replacing the draft")
    d.resize(min(1080, w.width()), min(660, w.height()))
    box = QVBoxLayout(d)
    stocks = [
        f"{w.assigned_stock_name(e)} · port {e.selector_port} (%)"
        for e in w.variable_stocks
    ]
    fixed = sum(
        100 * (e.locked_fraction or 0)
        for e in w.configuration.enabled_entries
        if e.source_config_key != "water"
    )
    water = next(
        (
            e.locked_fraction
            for e in w.configuration.enabled_entries
            if e.source_config_key == "water"
        ),
        None,
    )
    methods = {"Default": None}

    def label(m):
        if not m:
            return "Default"
        i = m["method"]
        if i not in (0, 1, 2):
            raise ValueError("Unknown method")
        values = m["settings"]
        if not isinstance(values, dict):
            raise ValueError("Invalid protocol values")
        for k, v in values.items():
            if k.endswith("_count"):
                if (
                    not isinstance(v, (int, float))
                    or not math.isfinite(v)
                    or not float(v).is_integer()
                ):
                    raise ValueError("Use whole scan or sweep counts.")
                values[k] = int(v)
        expected = w.method.inputs[i]
        if set(values) != set(expected) or any(
            not f.minimum() <= values[k] <= f.maximum() for k, f in expected.items()
        ):
            raise ValueError("Invalid protocol values")
        title = summary(MethodEditor.definitions[i][1](**values))
        key = title
        n = 1
        while key in methods and methods[key] != m:
            n += 1
            key = f"{title} ({n})"
        methods[key] = m
        return key

    note = QLabel(
        f"Enter percentages. Fixed stocks {fixed:g}% · Default = {summary(w.method.settings())}. Paste sample ID and variable stock columns from Excel, or copy with headers for a round trip."
    )
    note.setWordWrap(True)
    box.addWidget(note)
    tools = QHBoxLayout()
    box.addLayout(tools)
    header = ["Sample ID", *stocks, "Protocol"]
    table = QTableWidget(0, len(header) + 1)
    table.setHorizontalHeaderLabels([*header, "Water %"])
    table.setAccessibleName("Batch samples and mixture percentages")
    box.addWidget(table, 1)
    info = QLabel()
    info.setWordWrap(True)

    def cell(r, c):
        item = table.item(r, c)
        if item is None:
            raise ValueError("Missing cell")
        return item

    def read(r):
        name = cell(r, 0).text().strip()
        if not name or name[0] in "=+@-":
            raise ValueError("Enter a sample ID without a leading formula character.")
        vals = [
            float(cell(r, c).text().strip().rstrip("%"))
            for c in range(1, len(stocks) + 1)
        ]
        validate(vals, fixed, water)
        return (name, [v / 100 for v in vals], methods[cell(r, len(header) - 1).text()])

    def check():
        table.blockSignals(True)
        errors = []
        try:
            for r in range(table.rowCount()):
                try:
                    _, vs, _ = read(r)
                    text = f"{validate([x * 100 for x in vs], fixed, water):.5g}"
                except (ValueError, KeyError) as err:
                    errors.append(f"Row {r + 1} · {err}")
                    text = "Check row"
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                table.setItem(r, len(header), item)
        finally:
            table.blockSignals(False)
        info.setText(
            errors[0]
            if errors
            else f"{table.rowCount()} fresh preparations · {table.rowCount() * (w.count.value() if w.workflow.currentIndex() == 0 else 1)} measurements · Apply replaces the draft"
        )

    def display(rows):
        if not rows or len(rows) > 1000:
            raise ValueError("Use 1 to 1000 rows in the batch editor.")
        entries = [
            [name, *[str(x * 100) for x in vals], label(m)] for name, vals, m in rows
        ]
        table.blockSignals(True)
        table.setRowCount(len(rows))
        for r, fields in enumerate(entries):
            for c, text in enumerate(fields):
                item = QTableWidgetItem(text)
                if c == len(header) - 1:
                    item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    )
                table.setItem(r, c, item)
        table.blockSignals(False)
        table.resizeColumnsToContents()
        table.horizontalHeader().setMinimumSectionSize(112)
        check()

    def read_all():
        rows = []
        for r in range(table.rowCount()):
            try:
                rows.append(read(r))
            except (ValueError, KeyError) as exc:
                raise ValueError(f"Row {r + 1} · {exc}") from exc
        return rows

    def load(file):
        if file:
            path = QFileDialog.getOpenFileName(d, "Import batch", "", "CSV (*.csv)")[0]
            if not path:
                return
            text = Path(path).read_text(encoding="utf-8-sig")
        else:
            text = QApplication.clipboard().text()
        records = list(
            csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text else ",")
        )
        full = bool(records and records[0] == header)
        if full or (records and records[0] == header[:-1]):
            records.pop(0)
        elif file:
            raise ValueError(
                "Column names must match the current bottles. Export an example first."
            )
        rows = []
        for i, rec in enumerate(records, 1):
            if len(rec) != len(stocks) + 1 + int(full):
                raise ValueError(f"Row {i} · check column count and stock order.")
            m = json.loads(rec.pop()) if full else None
            if m is not None and not isinstance(m, dict):
                raise ValueError("Invalid method.")
            vs = [float(v.strip().rstrip("%")) for v in rec[1:]]
            validate(vs, fixed, water)
            rows.append((rec[0], [v / 100 for v in vs], m))
        display(rows)

    def export(file):
        buf = io.StringIO()
        out = csv.writer(buf, delimiter="," if file else "\t")
        out.writerow(header)
        for name, vs, m in read_all():
            out.writerow([name, *[v * 100 for v in vs], json.dumps(m)])
        if file:
            path = QFileDialog.getSaveFileName(
                d, "Export batch", "batch.csv", "CSV (*.csv)"
            )[0]
            if path:
                write_text(path, buf.getvalue(), encoding="utf-8-sig")
        else:
            QApplication.clipboard().setText(buf.getvalue())

    def action(layout, title, fn):
        def run():
            try:
                fn()
            except (
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                OSError,
                csv.Error,
            ) as exc:
                info.setText(str(exc))

        btn = QPushButton(title)
        btn.setAutoDefault(False)
        layout.addWidget(btn)
        btn.clicked.connect(run)

    for title, fn in [
        ("Paste", lambda: load(False)),
        ("Copy all", lambda: export(False)),
        ("Import CSV…", lambda: load(True)),
        ("Export CSV…", lambda: export(True)),
    ]:
        action(tools, title, fn)

    def fill():
        col, ok = QInputDialog.getItem(
            d, "Fill selected rows", "Field", [*stocks, "Protocol"], 0, False
        )
        if not ok:
            return
        if col == "Protocol":
            value, ok = QInputDialog.getItem(
                d, "Apply protocol", "Method", list(methods), 0, False
            )
        else:
            value, ok = QInputDialog.getText(
                d, "Fill percentage", "Enter one percentage"
            )
        if ok:
            for r in {idx.row() for idx in table.selectedIndexes()}:
                cell(r, header.index(col)).setText(value)

    action(tools, "Fill selected…", fill)

    def combinations():
        dialog = QDialog(d)
        dialog.setWindowTitle("All combinations · replace matrix preview")
        form = QFormLayout(dialog)
        form.addRow(
            QLabel("Enter comma-separated values. Other fields use the default method.")
        )
        fields = {}
        for name in stocks + list(w.method.inputs[w.method.kind.currentIndex()]):
            fields[name] = QLineEdit(
                "0" if name in stocks else str(getattr(w.method.settings(), name))
            )
            fields[name].setAccessibleName(name.replace("_", " "))
            form.addRow(name.replace("_", " "), fields[name])
        btn = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        form.addRow(btn)
        btn.accepted.connect(dialog.accept)
        btn.rejected.connect(dialog.reject)
        if not dialog.exec():
            return
        options = [
            [float(x) for x in field.text().split(",")] for field in fields.values()
        ]
        if math.prod(map(len, options)) > 1000:
            raise ValueError("Too many combinations. Narrow your list.")
        rows = []
        for i, values in enumerate(itertools.product(*options), 1):
            vs = list(values[: len(stocks)])
            validate(vs, fixed, water)
            m = payload(w.method.settings())
            m["settings"].update(
                dict(
                    zip(list(fields)[len(stocks) :], values[len(stocks) :], strict=True)
                )
            )
            rows.append((f"S{i:03}", [v / 100 for v in vs], m))
        display(rows)

    action(tools, "Combinations…", combinations)
    opts = QHBoxLayout()
    box.addLayout(opts)
    times = integer(1, 1, 100)
    interval = integer(0, 0, 1000)
    ref = ChoiceBox()
    ref.addItems(["Water blank", "Selected row"])
    for title, widget in [
        ("Replicates", times),
        ("Reference every N (0 off)", interval),
        ("Use", ref),
    ]:
        widget.setAccessibleName(title)
        opts.addWidget(QLabel(title))
        opts.addWidget(widget)

    def generate(mix):
        rows = read_all()
        reference = ("Blank", [0] * len(stocks), None)
        if interval.value():
            if ref.currentIndex():
                if table.currentRow() < 0:
                    raise ValueError("Select the reference row.")
                reference = rows[table.currentRow()]
            elif fixed or water not in (None, 1):
                raise ValueError("A water blank conflicts with fixed shares.")
        display(expand(rows, times.value(), interval.value(), reference, mix))
        times.setValue(1)
        interval.setValue(0)

    box.addWidget(info)
    footer = QHBoxLayout()
    box.addLayout(footer)
    action(footer, "Build repeats", lambda: generate(False))
    action(footer, "Randomize + build", lambda: generate(True))
    footer.addStretch()
    action(footer, "Cancel", d.reject)

    def apply():
        if times.value() != 1 or interval.value():
            raise ValueError("Build repeats to preview your changes first.")
        replace_rows(w, read_all())
        d.accept()

    action(footer, "Apply matrix", apply)
    table.itemChanged.connect(check)
    try:
        display(capture(w)["rows"] or [("S001", [0] * len(stocks), None)])
    except (ValueError, TypeError) as exc:
        w.message.setText(str(exc))
        return
    d.exec()
