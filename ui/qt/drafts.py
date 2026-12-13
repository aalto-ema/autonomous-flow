"""Editable designs contain no readiness flags or motion commands."""

import json
from PySide6.QtCore import QTimer
from ui.qt import templates

NUMERIC = "initial total seed replicates confirmations ca_duration ca_start ca_end target_potential primary_scale secondary_scale secondary_weight qc_current".split()
CHOICES = "mode ca_target volt_target branch transform secondary".split()


def campaign_fields(page):
    return dict(
        numbers={k: getattr(page, k).value() for k in NUMERIC},
        choices={k: getattr(page, k).currentData() for k in CHOICES},
        limits={
            v[0]: [
                page.bounds.cellWidget(i, 0).isChecked(),
                page.bounds.cellWidget(i, 3).value(),
                page.bounds.cellWidget(i, 4).value(),
            ]
            for i, v in enumerate(page.variables)
        },
        base=page.base,
        row=page.recipe_row.value(),
        use_row=page.use_row.isChecked(),
    )


def apply_fields(page, data):
    if page.base != data["base"]:
        raise ValueError(
            "Review updated method and stock limits before restoring a search."
        )
    for key in NUMERIC:
        getattr(page, key).setValue(data["numbers"][key])
    for key in CHOICES:
        widget = getattr(page, key)
        widget.setCurrentIndex(max(0, widget.findData(data["choices"][key])))
    for i, var in enumerate(page.variables):
        use, low, high = data["limits"][var[0]]
        page.bounds.cellWidget(i, 0).setChecked(use)
        page.bounds.cellWidget(i, 3).setValue(low)
        page.bounds.cellWidget(i, 4).setValue(high)


class Drafts:
    def __init__(self, w):
        self.w = w
        self.path = w.client.root / "working-design.json"
        self.timer = QTimer(w)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.save)
        self.ready = False
        self.loading = False
        self.previous = self.path.exists()
        self.timer.setInterval(500)
        w.restore_button.setVisible(self.previous)
        for signal in (
            w.campaign_page.recipe_row.valueChanged,
            w.campaign_page.use_row.toggled,
        ):
            signal.connect(self.changed)
            signal.connect(lambda *_: w.campaign_page.update_actions())
        for key in NUMERIC:
            getattr(w.campaign_page, key).valueChanged.connect(self.changed)
        for key in CHOICES:
            getattr(w.campaign_page, key).currentIndexChanged.connect(self.changed)

    def changed(self, *_):
        if self.ready and not self.loading and not self.w.dirty:
            self.w.campaign_page.forecast.clear()
            self.timer.start()

    def capture(self):
        w = self.w
        if w.dirty or not w.queue.rowCount():
            raise ValueError("Save assignments and add a recipe first.")
        data = templates.capture(w)
        data["version"] = 1
        data["session"] = dict(w.session)
        if w.campaign_page.base and not w.campaign_page.stale():
            data["campaign"] = campaign_fields(w.campaign_page)
        return data

    def save(self):
        self.timer.stop()
        w = self.w
        if not self.ready or self.loading or w.dirty or not w.queue.rowCount():
            return
        try:
            data = self.capture()
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, allow_nan=False))
            if self.previous:
                self.path.with_suffix(".previous").write_bytes(self.path.read_bytes())
                self.previous = False
            tmp.replace(self.path)
            w.restore_button.show()
            w.draft_info.setText(
                "Draft saved · " + str(len(data["rows"])) + " mixtures"
            )
        except (ValueError, TypeError, OSError) as exc:
            w.draft_info.setText("Draft not saved · " + str(exc))

    def restore(self, data=None):
        w = self.w
        try:
            if data is None:
                data = json.loads(self.path.read_text())
            if data["version"] != 1:
                raise ValueError("Unsupported design format")
            self.loading = True
            templates.restore(w, data)
            from ui.qt.projects import attach

            attach(w, data.get("session", {}))
            if not data.get("campaign"):
                w.campaign_page.base = None
                w.campaign_page.bounds.setRowCount(0)
                w.campaign_page.setup_note.setText(
                    "Load the setup before defining bounds."
                )
                w.campaign_page.update_actions()
            w.free_waste.setValue(0)
            w.campaign_page.waste.setValue(0)
            w.campaign_page.forecast.clear()
            if data.get("campaign"):
                page = w.campaign_page
                page.recipe_row.setValue(data["campaign"].get("row", 1))
                page.use_row.setChecked(data["campaign"].get("use_row", False))
                page.load_setup()
                apply_fields(page, data["campaign"])
                w.go(8)
                page.sections.setCurrentIndex(0)
            w.message.setText(
                "Draft loaded. Recheck bottles, limits and waste before running."
            )
            return True
        except (KeyError, ValueError, IndexError, TypeError, OSError) as exc:
            w.message.setText("Cannot restore draft · " + str(exc))
        finally:
            self.loading = False
