"""Named acquisition protocols are independent of stock assignments."""

import json
from PySide6.QtWidgets import QInputDialog
from ui.qt.conditions import payload


def protocol_tools(w, layout):
    path = w.client.root / "operator-methods.json"

    def use(save):
        try:
            methods = json.loads(path.read_text()) if path.exists() else {}
            if save:
                name, ok = QInputDialog.getText(
                    w, "Save acquisition method", "New method name"
                )
                if not ok or not name.strip():
                    return
                if name.strip() in methods:
                    raise ValueError("Choose a new method name.")
                methods[name.strip()] = payload(w.method.settings())
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(methods))
                temp.replace(path)
            elif methods:
                name, ok = QInputDialog.getItem(
                    w, "Load default method", "Saved methods", sorted(methods), 0, False
                )
                if not ok:
                    return
                m = methods[name]
                w.method.adopt(w.method.definitions[m["method"]][1](**m["settings"]))
                w.invalidate_plan()
            else:
                raise ValueError("Save your first method before loading.")
            w.message.setText(("Saved " if save else "Default method loaded · ") + name)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            w.message.setText(str(exc))

    layout.addWidget(w.button("Save method…", lambda: use(True)))
    layout.addWidget(w.button("Load method…", lambda: use(False)))
