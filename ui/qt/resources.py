from PySide6.QtWidgets import QProgressBar, QHBoxLayout, QLabel, QWidget, QVBoxLayout


class Budget(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.hide()

    def display(self, plans, budget):
        while self.box.count():
            item = self.box.takeAt(0)
            if item and (widget := item.widget()):
                widget.deleteLater()
        recipes = {}
        for p in plans:
            for t in p.mixture_transfers:
                recipes[t.source_config_key] = (
                    recipes.get(t.source_config_key, 0) + t.nominal_volume_ml
                )
        total = sum(budget["draws"].values())
        readings = sum(p.measurement_count for p in plans)
        text = QLabel(
            f"{len(plans)} mixture{'s' if len(plans) != 1 else ''}   /   {readings} reading{'s' if readings != 1 else ''}   /   {budget['seconds'] / 60:.1f} min nominal   /   {budget['waste_ml']:.2f} mL waste + margin"
        )
        text.setWordWrap(True)
        self.box.addWidget(text)
        self.w.budget = budget
        self.box.addWidget(
            QLabel(
                f"Recipe {sum(recipes.values()):.2f} mL · Other draws including rinses {total - sum(recipes.values()):.2f} mL · Longest pump move {budget['longest_move_s']:.1f} s"
            )
        )
        for source in plans[0].sources:
            key = source.source_config_key
            used = recipes.get(key, 0)
            allowance = self.w.allowances.get(source.source_stock_id)
            title = self.w.assigned_stock_name(source)
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            label = QLabel(
                f"{title} · total draw {budget['draws'].get(key, 0):.2f} mL · recipe {used:.2f} mL"
            )
            label.setWordWrap(True)
            line.addWidget(label, 1)
            if allowance is not None:
                bar = QProgressBar()
                bar.setAccessibleName(title + " recipe allowance used")
                bar.setValue(
                    min(100, round(100 * used / allowance)) if allowance > 0 else 100
                )
                bar.setMaximumWidth(110)
                line.addWidget(bar)
            line.addWidget(
                self.w.button(
                    f"{allowance - used:.2f} of {allowance:g} mL left"
                    if allowance is not None
                    else "Set allowance…",
                    lambda checked=False: self.w.lab(0),
                    control=True,
                )
            )
            self.box.addWidget(row)
        self.show()
