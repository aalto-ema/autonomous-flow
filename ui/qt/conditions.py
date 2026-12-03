"""Per-row methods, including repeat blocks without changing earlier mixtures."""

from dataclasses import asdict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from ui.qt.widgets import MethodEditor

ROLE = int(Qt.ItemDataRole.UserRole) + 1


def row_payload(w, row):
    return w.queue.item(row, 0).data(ROLE)


def payload(settings):
    return {
        "method": next(
            i
            for i, (_, cls, _) in enumerate(MethodEditor.definitions)
            if isinstance(settings, cls)
        ),
        "settings": asdict(settings),
    }


def row_settings(w, row):
    data = row_payload(w, row)
    return (
        MethodEditor.definitions[data["method"]][1](**data["settings"])
        if data
        else w.method.settings()
    )


def summary(settings):
    if hasattr(settings, "run_time_s"):
        text = f"CA {settings.potential_v:g} V · {settings.run_time_s:g} s"
    elif hasattr(settings, "vertex1_potential_v"):
        text = f"CV {settings.vertex1_potential_v:g} ↔ {settings.vertex2_potential_v:g} V · {settings.scan_rate_v_per_s:g} V/s"
    else:
        text = f"LSV {settings.begin_potential_v:g} → {settings.end_potential_v:g} V · {settings.scan_rate_v_per_s:g} V/s"
    if settings.conditioning_time_s:
        text += f" · pulse {settings.conditioning_potential_v:g} V/{settings.conditioning_time_s:g} s"
    return text


def edit_conditions(w, repeat=False):
    rows = sorted({i.row() for i in w.queue.selectedIndexes()})
    if repeat:
        rows = list(range(w.queue.rowCount()))
    if not rows:
        w.message.setText("Select one or more mixtures to edit their conditions.")
        return
    dialog = QDialog(w)
    dialog.setWindowTitle(
        "Repeat all mixtures with new conditions"
        if repeat
        else "Conditions for selected mixtures"
    )
    layout = QVBoxLayout(dialog)
    note = QLabel(
        "Earlier rows retain their current conditions. A new copy of every mixture is appended."
        if repeat
        else f"Apply these electrochemical conditions to {len(rows)} selected mixture(s)."
    )
    note.setWordWrap(True)
    layout.addWidget(note)
    editor = MethodEditor()
    editor.adopt(row_settings(w, rows[0]))
    layout.addWidget(editor)
    error = QLabel()
    error.setWordWrap(True)
    layout.addWidget(error)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
    )
    layout.addWidget(buttons)
    buttons.rejected.connect(dialog.reject)

    def save():
        try:
            data = payload(editor.settings())
            if repeat:
                originals = [
                    (
                        w.queue.item(r, 0).text(),
                        [
                            w.queue.cellWidget(r, c).value()
                            for c in range(1, w.queue.columnCount())
                        ],
                    )
                    for r in rows
                ]
                for r in rows:
                    w.queue.item(r, 0).setData(ROLE, payload(row_settings(w, r)))
                for name, fractions in originals:
                    w.append_recipe(name + " · new conditions", fractions, data)
            else:
                for r in rows:
                    w.queue.item(r, 0).setData(ROLE, data)
            w.invalidate_plan()
            dialog.accept()
        except ValueError as exc:
            error.setText(str(exc))

    buttons.accepted.connect(save)
    dialog.exec()
