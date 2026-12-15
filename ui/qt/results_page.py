"""Results master/detail layout with an always-visible plot."""

from matplotlib.backends.backend_qt import NavigationToolbar2QT
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.qt.widgets import ChoiceBox, table


def build_results(w):
    layout = w.layouts[4]
    w.search = QLineEdit()
    w.search.setClearButtonEnabled(True)
    w.search.setPlaceholderText(
        "Search all experiments by name, method, status or date"
    )
    w.search.setAccessibleName("Search saved experiments")
    w.search_timer = QTimer(w)
    w.search_timer.setSingleShot(True)
    w.search_timer.setInterval(250)
    w.search_timer.timeout.connect(w.results_actions.filter_results)
    w.search.textChanged.connect(lambda: w.search_timer.start())
    from ui.qt import projects, comparison

    tools = QHBoxLayout()
    tools.addWidget(w.search, 1)
    w.filters = {}
    w.filter_button = w.button(
        "Filters…", lambda: projects.filter_dialog(w), control=True
    )
    tools.addWidget(w.filter_button)
    tools.addWidget(w.button("Repeat with edits…", w.results_actions.repeat_result))
    tools.addWidget(
        w.button("Compare and report…", lambda: comparison.open_review(w), control=True)
    )
    layout.addLayout(tools)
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
    w.result_table.setMinimumWidth(280)
    w.result_table.verticalHeader().setSectionResizeMode(
        w.result_table.verticalHeader().ResizeMode.ResizeToContents
    )
    w.result_table.horizontalHeader().setStretchLastSection(False)
    w.result_table.horizontalHeader().setSectionResizeMode(
        2, w.result_table.horizontalHeader().ResizeMode.Stretch
    )
    w.result_table.setColumnWidth(4, 110)
    left.addWidget(w.result_table, 1)
    w.result_offset = 0
    pages = QHBoxLayout()
    left.addLayout(pages)
    w.prev_page = w.button(
        "Newer", lambda: w.results_actions.change_result_page(-1), control=True
    )
    w.next_page = w.button(
        "Older", lambda: w.results_actions.change_result_page(1), control=True
    )
    pages.addWidget(w.prev_page)
    pages.addWidget(w.next_page)
    pages.addWidget(
        w.button("Refresh", w.results_actions.refresh_results, control=True)
    )
    w.selection_timer = QTimer(w)
    w.selection_timer.setSingleShot(True)
    w.selection_timer.setInterval(120)
    w.selection_timer.timeout.connect(w.results_actions.load_selected_results)
    chart = QWidget()
    right = QVBoxLayout(chart)
    split.addWidget(chart)
    split.setSizes([280, 750])
    split.setStretchFactor(1, 1)
    controls = QHBoxLayout()
    right.addLayout(controls)
    controls.addWidget(QLabel("Plot"))
    w.result_plot_mode = ChoiceBox()
    w.result_plot_mode.addItems(
        ["Selected measurement curves", "Response vs concentration"]
    )
    controls.addWidget(w.result_plot_mode, 1)
    controls.addWidget(
        w.button(
            "Update plot",
            lambda: (
                w.results_actions.metric_plot()
                if w.result_plot_mode.currentIndex()
                else w.results_actions.load_result()
            ),
            control=True,
        )
    )
    actions_button = QPushButton("Actions…")
    menu = QMenu(actions_button)
    for title, action in (
        ("Export loaded measurement curves (CSV)…", w.results_actions.export_curve),
        ("Export figure, data and metadata bundle…", w.results_actions.export_bundle),
        (
            "Use selected measurement settings in a new draft",
            w.results_actions.reuse_method,
        ),
        ("Open a standalone measurement session…", w.results_actions.browse_sessions),
        (
            "Recompute derived metrics for completed measurements",
            lambda: w.call(
                "experiment",
                "analyze_completed_measurements",
                callback=lambda _: w.results_actions.load_objectives(),
            ),
        ),
    ):
        menu.addAction(title).triggered.connect(action)
    actions_button.setMenu(menu)
    controls.addWidget(actions_button)
    w.result_plot_hint = w.note(
        right,
        "Select one or more measurements. Their curves appear here; use Ctrl/Cmd-click for comparison.",
    )
    w.result_metric_choice = ChoiceBox()
    w.result_metric_choice.setAccessibleName("Metric and substance to plot")
    w.result_metric_choice.setToolTip(
        "Select the calculated response and substance concentration to compare."
    )
    right.addWidget(w.result_metric_choice)
    w.result_metric_choice.hide()
    w.result_metric_choice.currentIndexChanged.connect(
        lambda _: w.results_actions.draw_selected_metric()
    )

    def change_plot(index):
        w.result_metric_choice.setVisible(bool(index))
        w.mark_peaks.setEnabled(not index)
        w.result_plot_hint.setText(
            "Select measurements, then choose a response and substance below."
            if index
            else "Select measurements to show their curves here."
        )
        w.results_actions.results_selection_changed()

    w.result_plot_mode.currentIndexChanged.connect(change_plot)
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
        lambda: (
            w.results_actions.show_comparison(w.loaded_curves)
            if w._last_measurement and not w.result_plot_mode.currentIndex()
            else None
        )
    )
    right.addWidget(w.mark_peaks)
    detail_toggle = QCheckBox("Show selected conditions and calculated metrics")
    right.addWidget(detail_toggle)
    details = QWidget()
    detail = QVBoxLayout(details)
    detail.setContentsMargins(0, 0, 0, 0)
    w.loaded_note = w.note(
        detail, "Select a measurement to inspect its method and source file."
    )
    w.loaded_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    w.objective_table, w.objective_model = table(
        ["Calculated metric", "Value", "Unit", "Standard error", "Analysis version"]
    )
    w.objective_table.setMinimumHeight(100)
    detail.addWidget(w.objective_table)
    drawer = QScrollArea()
    drawer.setWidgetResizable(True)
    drawer.setWidget(details)
    drawer.setMaximumHeight(210)
    right.addWidget(drawer)
    drawer.hide()
    detail_toggle.toggled.connect(drawer.setVisible)
    w.metric_rows = []
    w.comparison_records = []
    w.loaded_curves = []
    w.result_table.selectionModel().selectionChanged.connect(
        w.results_actions.results_selection_changed
    )
    w.result_model.modelReset.connect(w.results_actions.results_selection_changed)
    w.results_actions.refresh_results()
