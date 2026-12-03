"""Results master/detail layout with an always-visible plot."""

from matplotlib.backends.backend_qt import NavigationToolbar2QT
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, QSortFilterProxyModel, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui.qt.widgets import table


def build_results(w):
    layout = w.layouts[4]
    w.search = QLineEdit()
    w.search.setPlaceholderText(
        "Search all experiments by name, method, status or date"
    )
    w.search.setAccessibleName("Search saved experiments")
    w.search_timer = QTimer(w)
    w.search_timer.setSingleShot(True)
    w.search_timer.setInterval(250)
    w.search_timer.timeout.connect(w.filter_results)
    w.search.textChanged.connect(lambda: w.search_timer.start())
    layout.addWidget(w.search)
    split = QSplitter()
    layout.addWidget(split, 1)
    master = QWidget()
    left = QVBoxLayout(master)
    left.setContentsMargins(0, 0, 8, 0)
    split.addWidget(master)
    w.result_table, w.result_model = table(
        ["Mixture", "Measurement", "Name", "Method", "Status", "Created"]
    )
    w.results_filter = QSortFilterProxyModel(w)
    w.results_filter.setSourceModel(w.result_model)
    w.result_table.setModel(w.results_filter)
    for col in (0, 1, 3, 5):
        w.result_table.setColumnHidden(col, True)
    w.result_table.setMinimumWidth(240)
    w.result_table.horizontalHeader().setStretchLastSection(False)
    w.result_table.horizontalHeader().setSectionResizeMode(
        2, w.result_table.horizontalHeader().ResizeMode.Stretch
    )
    w.result_table.setColumnWidth(4, 85)
    left.addWidget(w.result_table, 1)
    w.result_offset = 0
    pages = QHBoxLayout()
    left.addLayout(pages)
    w.prev_page = w.button("Newer", lambda: w.change_result_page(-1), control=True)
    w.next_page = w.button("Older", lambda: w.change_result_page(1), control=True)
    pages.addWidget(w.prev_page)
    pages.addWidget(w.next_page)
    pages.addWidget(w.button("Refresh", w.refresh_results, control=True))
    w.selection_timer = QTimer(w)
    w.selection_timer.setSingleShot(True)
    w.selection_timer.setInterval(120)
    w.selection_timer.timeout.connect(w.load_result)
    w.result_table.selectionModel().selectionChanged.connect(
        lambda *_: w.selection_timer.start()
    )
    w.result_table.selectionModel().selectionChanged.connect(w.load_objectives)
    tabs = QTabWidget()
    split.addWidget(tabs)
    split.setSizes([330, 700])
    split.setStretchFactor(1, 1)
    chart = QWidget()
    right = QVBoxLayout(chart)
    tabs.addTab(chart, "Curve")
    w.saved_canvas = FigureCanvasQTAgg(Figure(figsize=(7, 4), tight_layout=True))
    w.saved_canvas.setMinimumHeight(190)
    w.saved_canvas.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
    )
    w.saved_axes = w.saved_canvas.figure.add_subplot(111)
    toolbar = NavigationToolbar2QT(w.saved_canvas, w)
    toolbar.setIconSize(QSize(18, 18))
    right.addWidget(toolbar)
    right.addWidget(w.saved_canvas, 1)
    w.mark_peaks = QCheckBox("Label current minimum and maximum")
    w.mark_peaks.toggled.connect(
        lambda: w.show_comparison(w.loaded_curves) if w._last_measurement else None
    )
    right.addWidget(w.mark_peaks)
    actions = QHBoxLayout()
    right.addLayout(actions)
    actions.addWidget(w.button("Compare selection", w.load_result, control=True))
    actions.addWidget(w.button("Export CSV…", w.export_curve, control=True))
    actions.addWidget(w.button("Export bundle…", w.export_bundle, control=True))
    details = QWidget()
    detail = QVBoxLayout(details)
    tabs.addTab(details, "Conditions and analysis")
    w.loaded_note = w.note(
        detail,
        "Select a measurement to view its curve. Multi-select rows to compare compatible measurements.",
    )
    w.objective_table, w.objective_model = table(
        ["Objective", "Value", "Unit", "Standard error", "Analysis version"]
    )
    detail.addWidget(w.objective_table)
    detail.addWidget(
        w.button("Use measurement settings in new draft", w.reuse_method, control=True)
    )
    detail.addWidget(w.button("Metric vs concentration…", w.metric_plot, control=True))
    detail.addWidget(
        w.button(
            "Reanalyze completed measurements",
            lambda: w.call(
                "experiment",
                "analyze_completed_measurements",
                callback=lambda _: w.refresh_results(),
            ),
        )
    )
    detail.addWidget(w.button("Standalone sessions…", w.browse_sessions, control=True))
    detail.addStretch()
    w.metric_rows = []
    w.refresh_results()
