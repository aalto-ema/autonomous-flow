"""Guided desktop workspace. All instrument actions go through the engine."""

from common.atomic_write import atomic_open
from typing import Any, cast
from dataclasses import replace
from ui.qt import workflow, monitor, projects

from matplotlib.axes import Axes
from matplotlib.backends.backend_qt import NavigationToolbar2QT
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QSettings, QSize, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config.plumbing_profile import load_plumbing
from controllers.experiment_controller import (
    ExperimentCleanupSettings,
    ManualExperimentPlanRequest,
)
from runze.sy01b import SY01B_MAX_DYNAMIC_SPEED_RPM, SY01B_MIN_DYNAMIC_SPEED_RPM
from storage.experiment_repository import (
    SourceConfigurationEntry,
    SourceStockComponentInput,
)
from ui.qt.apparatus import ApparatusView
from ui.qt.conditions import ROLE as CONDITIONS_ROLE
from ui.qt.conditions import edit_conditions, row_payload, row_settings
from ui.qt.conditions import summary as condition_summary
from ui.qt.plot_data import display_points
from ui.qt.protocol_view import ProtocolLegend, ProtocolView, icon
from ui.qt.theme import STYLE, stylesheet
from ui.qt.calibration_page import CalibrationPage
from ui.qt.widgets import ChoiceBox as QComboBox
from ui.qt.volume_help import HANDLING_VOLUME_HELP, VOLUME_GUIDE
from ui.qt.widgets import (
    stock_display_name,
    FractionInput,
    MethodEditor,
    RowsModel,
    Tasks,
    integer,
    number,
    table,
)


_POLL_TASKS = frozenset({"snapshot", "events", "live-points", "campaign-status"})


class MainWindow(QMainWindow):
    # Constructed by the setup/results page builders.
    complete_panel: QWidget
    outcome: QLabel
    auto_view: QCheckBox
    overlay: QCheckBox
    filters: dict[str, str]
    filter_button: QPushButton
    lab_tabs: QTabWidget
    lab_view: ApparatusView
    calibration_page: CalibrationPage
    selection_timer: QTimer
    port_count_note: QLabel
    port: QComboBox
    source_hint: QLabel
    search: QLineEdit
    prev_page: QPushButton
    next_page: QPushButton
    result_table: QTableView
    result_model: RowsModel
    objective_model: RowsModel
    results_filter: QSortFilterProxyModel
    saved_canvas: FigureCanvasQTAgg
    saved_axes: Axes
    mark_peaks: QCheckBox
    loaded_note: QLabel
    result_plot_mode: QComboBox
    metric_groups: dict[str, list]
    result_metric_choice: QComboBox
    result_plot_hint: QLabel

    page_names = [
        "Home",
        "Laboratory",
        "Design",
        "Monitor",
        "Results",
        "Maintenance",
        "Manual controls",
        "Help",
        "Autonomous",
    ]

    def __init__(self, client):
        super().__init__()
        self.replacement = None
        self.plumbing = load_plumbing(client.root)
        self.client = client
        self._closed_ready = False
        self.setWindowTitle("Autonomous Flow — laboratory workspace")
        available = self.screen().availableGeometry()
        self.resize(min(1380, available.width()), min(920, available.height() - 48))
        self.setMinimumSize(740, 420)
        self.setStyleSheet(STYLE)
        self.settings = QSettings("AutonomousFlow", "Desktop")
        self.tasks = Tasks(self)
        self.tasks.finished.connect(self._finished)
        self.callbacks = {}
        self.pending = set()
        self.action_buttons = []
        self.snapshot = None
        self.plans = ()
        self.draft_revision = getattr(self, "draft_revision", 0) + 1
        self.stroke_context = None
        self.configuration = None
        self.stocks = ()
        self.substances = ()
        self.source_widgets = {}
        self.variable_stocks = []
        self.dirty = False
        self.plot_id = None
        self.plot_revision = None
        self.plot_indices = {}
        self.plot_series = {}
        self.metric_label = ""
        self.history_measurement_id: int | None = None
        self.result_records = []
        self.session_records = []
        self.event_cursor = 0
        self._queue_timing = None
        self._last_measurement = None
        base = QWidget()
        self.setCentralWidget(base)
        outer = QVBoxLayout(base)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        top = QWidget()
        top.setObjectName("topBar")
        top.setStyleSheet("QWidget#topBar {background:white;}")
        bar = QHBoxLayout(top)
        bar.setContentsMargins(10, 4, 10, 4)
        title = QLabel("AUTONOMOUS FLOW")
        title.setStyleSheet("font-weight:700; font-size:18px; letter-spacing:1px;")
        self.sidebar_toggle = self.button(
            "Hide sidebar", self.toggle_sidebar, control=True
        )
        self.sidebar_toggle.setShortcut(QKeySequence("Ctrl+B"))
        bar.addWidget(self.sidebar_toggle)
        bar.addWidget(title)
        self.brand = title
        self.mode = QLabel("SIMULATION" if client.info["simulation"] else "INSTRUMENTS")
        self.mode.setStyleSheet(
            "color:#9c6500;" if client.info["simulation"] else "color:#235fba;"
        )
        bar.addWidget(self.mode)
        self.mode_switch = self.button(
            "Switch to instruments" if client.info["simulation"] else "Try simulation",
            self.switch_mode,
            control=True,
        )
        bar.addWidget(self.mode_switch)
        bar.addStretch(1)
        self.status = QLabel("Starting engine…")
        self.status.setWordWrap(True)
        self.pause = self.button(
            "Pause", lambda: self.call("engine", "request_pause"), control=True
        )
        bar.addWidget(self.pause)
        self.stop = self.button("Stop instruments", self.stop_instruments, control=True)
        self.stop.setShortcut(QKeySequence("Ctrl+Shift+F12"))
        self.stop.setProperty("danger", True)
        self.stop.style().unpolish(self.stop)
        self.stop.style().polish(self.stop)
        self.stop.setToolTip(
            "Request an immediate device stop (Ctrl+Shift+F12). This may require manual recovery."
        )
        bar.addWidget(self.stop)
        outer.addWidget(top)
        self.status.setContentsMargins(10, 0, 10, 2)
        outer.addWidget(self.status)
        self.stop_notice = QLabel()
        self.stop_notice.setWordWrap(True)
        self.stop_notice.setStyleSheet("background:#8c2727;color:white;padding:8px")
        self.stop_notice.hide()
        outer.addWidget(self.stop_notice)
        self.reconnect_button = self.button(
            "Engine unavailable · Reconnect", self.reconnect, control=True
        )
        self.reconnect_button.hide()
        outer.addWidget(self.reconnect_button)
        split = QSplitter()
        outer.addWidget(split, 1)
        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")
        for page in (0, 2, 3, 4, 1, 5):
            self.navigation.addItem(self.page_names[page])
            self.navigation.item(self.navigation.count() - 1).setData(
                Qt.ItemDataRole.UserRole, page
            )
        for row, symbol in enumerate(
            ("complete", "prepare", "measure", "flow", "select", "rinse_cell")
        ):
            self.navigation.item(row).setIcon(icon(symbol))
        self.navigation.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.navigation.setAccessibleName("Workspace navigation")
        self.navigation.setFixedWidth(
            max(164, self.navigation.sizeHintForColumn(0) + 24)
        )
        split.addWidget(self.navigation)
        self.pages = QStackedWidget()
        split.addWidget(self.pages)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([self.navigation.width(), 1200])
        self.layouts: list[QVBoxLayout] = []
        for title in self.page_names:
            content = QWidget()
            content.setObjectName("pageSurface")
            layout = QVBoxLayout(content)
            self.layouts.append(layout)
            layout.setContentsMargins(9, 6, 9, 6)
            layout.setSpacing(5)
            heading = QLabel(title)
            heading.setStyleSheet("font-size:20px; font-weight:650;")
            if title == "Design":
                self.experiment_header = QHBoxLayout()
                self.experiment_header.addWidget(heading)
                self.experiment_header.addStretch()
                layout.addLayout(self.experiment_header)
            else:
                heading_row = QHBoxLayout()
                heading_row.addWidget(heading)
                heading_row.addStretch()
                for target, label in {
                    8: [(2, "Back to design"), (3, "Monitor")],
                    3: [(8, "Campaign progress")],
                    5: [(6, "Manual controls")],
                    6: [(5, "Back to maintenance")],
                }.get(len(self.layouts) - 1, []):
                    heading_row.addWidget(
                        self.button(
                            label,
                            lambda checked=False, n=target: self.go(n),
                            control=True,
                        )
                    )
                layout.addLayout(heading_row)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setWidget(content)
            self.pages.addWidget(scroll)
        self.navigation.currentRowChanged.connect(
            lambda row: self.pages.setCurrentIndex(
                self.navigation.item(row).data(Qt.ItemDataRole.UserRole)
            )
        )
        self.navigation.itemClicked.connect(
            lambda item: self.pages.setCurrentIndex(item.data(Qt.ItemDataRole.UserRole))
        )
        self.navigation.setCurrentRow(0)
        self.activity = QWidget()
        activity_row = QHBoxLayout(self.activity)
        activity_row.setContentsMargins(8, 1, 8, 1)
        self.activity_meter = QProgressBar()
        self.activity_meter.setRange(0, 0)
        self.activity_meter.setTextVisible(False)
        self.activity_meter.setFixedWidth(85)
        self.activity_label = QLabel()
        self.activity_label.setWordWrap(True)
        activity_row.addWidget(self.activity_meter)
        activity_row.addWidget(self.activity_label, 1)
        outer.addWidget(self.activity)
        self.activity.hide()
        self.activity_delay = QTimer(self)
        self.activity_delay.setSingleShot(True)
        self.activity_delay.setInterval(450)
        self.activity_delay.timeout.connect(self.show_slow_activity)
        self._overview()
        self._sources()
        self._experiments()
        self._live()
        self._results()
        self._maintenance()
        self._manual()
        self._help()
        self.message = QLabel("Connect instruments or explore with simulation.")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("padding:10px 20px;background:#e8eff8;")
        outer.addWidget(self.message)
        refresh = QAction("Refresh status", self)
        refresh.setShortcut(QKeySequence("Ctrl+R"))
        refresh.triggered.connect(
            lambda: self.run(
                "refresh-status",
                lambda: self.client.engine.snapshot(),
                self.show_snapshot,
            )
        )
        self.addAction(refresh)
        help_action = self.menuBar().addAction("Help")
        help_action.setShortcut(QKeySequence("F1"))
        help_action.triggered.connect(lambda: self.go(7))
        theme = self.menuBar().addMenu("View")
        dark = QAction("Dark appearance", self)
        dark.setCheckable(True)
        dark.setChecked(bool(self.settings.value("darkAppearance", False, type=bool)))
        dark.toggled.connect(self.apply_theme)
        theme.addAction(dark)
        reduced = QAction("Reduce apparatus animation", self)
        reduced.setCheckable(True)
        reduced.setChecked(bool(self.settings.value("reducedMotion", False, type=bool)))

        def motion(value):
            self.settings.setValue("reducedMotion", value)
            self.apparatus.diagram.reduced_motion = value

        reduced.toggled.connect(motion)
        motion(reduced.isChecked())
        theme.addAction(reduced)
        larger = QAction("Larger interface text", self)
        larger.setCheckable(True)
        larger.setChecked(bool(self.settings.value("largeText", False, type=bool)))

        def text_size(value):
            self.settings.setValue("largeText", value)
            font = self.font()
            font.setPointSize(12 if value else 10)
            self.setFont(font)

        larger.toggled.connect(text_size)
        text_size(larger.isChecked())
        theme.addAction(larger)
        self.apply_theme(dark.isChecked())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(300)
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self.navigation.setVisible(
            bool(self.settings.value("sidebarVisible", True, type=bool))
        )
        self.sidebar_toggle.setText(
            "Hide sidebar" if not self.navigation.isHidden() else "Show sidebar"
        )
        from ui.qt.drafts import Drafts

        self.drafts = Drafts(self)
        self.install_navigation()
        self.reload_sources()
        self.poll()

    def install_navigation(self):
        menu = self.menuBar().addMenu("Navigate")

        def shortcut(title, key, action):
            entry = menu.addAction(title)
            entry.setShortcut(QKeySequence(key))
            entry.triggered.connect(action)

        for n, i in enumerate((0, 2, 3, 4, 1, 5, 8, 6), 1):
            shortcut(
                self.page_names[i],
                f"Ctrl+{n}",
                lambda checked=False, page=i: self.go(page),
            )

        def find():
            self.go(4)
            self.search.setFocus()
            self.search.selectAll()

        shortcut("Find results", "Ctrl+F", find)
        shortcut("Save working draft", "Ctrl+S", self.save_working_draft)
        shortcut("Toggle sidebar", "Ctrl+B", self.toggle_sidebar)
        self.sidebar_toggle.setShortcut(QKeySequence())
        self.sidebar_toggle.setToolTip("Show or hide navigation · Ctrl+B")
        for form in self.findChildren(QFormLayout):
            for i in range(form.rowCount()):
                cell = form.itemAt(i, QFormLayout.ItemRole.FieldRole)
                field = cell.widget() if cell else None
                if field and not field.accessibleName():
                    label = form.labelForField(field)
                    if isinstance(label, QLabel):
                        field.setAccessibleName(label.text())
                        label.setBuddy(field)
        self.mode.setAccessibleName(self.mode.text() + " workspace")
        self.status.setAccessibleName("Current operation")
        self.stop.setAccessibleDescription(self.stop.toolTip())

    def save_working_draft(self):
        if not self.queue.rowCount() or self.dirty or not self.drafts.ready:
            self.message.setText(
                "Save bottle assignments and add a mixture before saving the draft."
            )
            return
        self.drafts.save()
        self.message.setText(self.draft_info.text())

    def apply_theme(self, dark):
        self.settings.setValue("darkAppearance", dark)
        # Native labels with custom foregrounds also need the corresponding palette.
        self.setStyleSheet(stylesheet(dark))
        for label in self.findChildren(QLabel):
            original = label.property("dayStyle")
            if original is None:
                original = label.styleSheet()
                label.setProperty("dayStyle", original)
            if original:
                style = original
                if dark:
                    style = (
                        style.replace("#526579", "#b6cadd")
                        .replace("#e8eff8", "#26394e")
                        .replace("#e5efff", "#26394e")
                        .replace("#9c6500", "#ffce70")
                    )
                label.setStyleSheet(style)
        top = self.findChild(QWidget, "topBar")
        if top:
            top.setStyleSheet(
                "QWidget#topBar {background:" + ("#25313d" if dark else "white") + ";}"
            )

    def button(self, text, action, *, primary=False, control=False):
        b = QPushButton(text)
        b.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        b.clicked.connect(action)
        b.setProperty("primary", primary)
        b.setAccessibleName(text)
        b.setToolTip(text)
        if not control:
            self.action_buttons.append(b)
        return b

    def group(self, title, layout):
        box = QGroupBox(title)
        inner = QVBoxLayout(box)
        layout.addWidget(box)
        return inner

    def note(self, layout, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color:#526579;")
        layout.addWidget(label)
        return label

    def run(self, key, fn, callback=None):
        if (
            self._closed_ready
            or key in self.pending
            or ("close" in self.pending and key in _POLL_TASKS)
        ):
            return
        self.pending.add(key)
        self.update_activity()
        self.callbacks[key] = callback
        self.tasks.run(key, fn)
        if hasattr(self, "start"):
            self.update_buttons()

    def update_activity(self):
        names = {
            "estimate-plan": "Estimating liquid delivery",
            "command-plan": "Checking recipes",
            "results": "Loading saved results",
            "sources": "Reading source assignments",
            "proposal": "Computing recipe suggestion",
            "close": "Closing workspace",
            "command-run_queue": "Running experiment queue",
            "command-abort": "Stopping instruments",
            "reconnect": "Reconnecting to engine",
            "load-result": "Loading measurement data",
            "refresh-status": "Reading instrument status",
        }
        active: list[str] = sorted(self.pending - _POLL_TASKS)
        self.activity_label.setText(
            " · ".join(
                names.get(
                    k,
                    k.removeprefix("command-")
                    .replace("_", " ")
                    .replace("-", " ")
                    .capitalize(),
                )
                for k in active
            )
        )
        if not active:
            self.activity_delay.stop()
            self.activity.hide()
        elif any(k.startswith("command-") for k in active):
            self.activity_delay.stop()
            self.activity.show()
        elif not self.activity.isVisible() and not self.activity_delay.isActive():
            self.activity_delay.start()

    def show_slow_activity(self):
        if self.pending - _POLL_TASKS:
            self.activity.show()

    def toggle_sidebar(self):
        visible = not self.navigation.isVisible()
        self.navigation.setVisible(visible)
        self.sidebar_toggle.setText("Hide sidebar" if visible else "Show sidebar")
        self.settings.setValue("sidebarVisible", visible)

    def call(self, target, name, kwargs=None, callback=None):
        self.message.setText(name.replace("_", " ").capitalize() + "…")
        self.run(
            "command-" + name,
            lambda: self.client.request(
                "call", target, name, kwargs=kwargs or {}
            ).result(),
            callback,
        )

    def _finished(self, key, value, error):
        if key == "switch-workspace" and error is not None:
            self.timer.start()
        self.pending.discard(key)
        self.update_activity()
        callback = self.callbacks.pop(key, None)
        if self._closed_ready or ("close" in self.pending and key in _POLL_TASKS):
            return
        if key == "close" and error is not None:
            self.timer.start()
            self.campaign_page.timer.start()
        if error is not None:
            if key in {"snapshot", "reconnect"} or (
                key == "close" and self.client.disconnected
            ):
                self.reconnect_button.show()
            self.message.setToolTip(str(error))
            self.message.setText(
                workflow.message(error or "Engine response timed out.")
            )
            if key == "command-abort":
                self.stop_notice.setText(
                    "Stop unconfirmed: " + (error or "engine timed out")
                )
                self.stop_notice.show()
        else:
            if key.startswith("command-"):
                self.message.setText("Action completed.")
            if callback:
                try:
                    callback(value)
                except Exception as error:
                    self.message.setText(str(error))

            elif key.startswith("command-"):
                self.message.setText(
                    "Action completed. Check the current status before continuing."
                )
        if key.startswith("command-"):
            self.poll()
        self.update_buttons()

    def go(self, index):
        parent = {8: 2, 6: 5, 7: 0}.get(index, index)
        for row in range(self.navigation.count()):
            if self.navigation.item(row).data(Qt.ItemDataRole.UserRole) == parent:
                self.navigation.setCurrentRow(row)
                break
        self.pages.setCurrentIndex(index)

    def lab(self, index):
        self.go(1)
        self.lab_tabs.setCurrentIndex(index)
        area = cast(QScrollArea, self.pages.currentWidget())
        area.verticalScrollBar().setValue(0)

    def proceed(self):
        if self.next_page_index == 1:
            self.lab(self.next_tab)
        elif self.next_page_index == -1:
            self.simulation_example()
        else:
            self.go(self.next_page_index)

    def _overview(self):
        layout = self.layouts[0]
        self.session: dict[str, str] = {}
        workspace = self.group("Workspace status", layout)
        self.next_step = QLabel("Checking instrument connections…")
        self.next_step.setWordWrap(True)
        workspace.addWidget(self.next_step)
        self.continue_button = self.button(
            "Set up instruments", self.proceed, primary=True, control=True
        )
        self.next_tab = 1
        self.next_page_index = 1
        workspace.addWidget(self.continue_button)
        if self.client.info["simulation"]:
            self.connect_demo = self.button(
                "Connect simulated instruments", self.connect_simulated
            )
            workspace.addWidget(self.connect_demo)

        self.restore_button = self.button(
            "Continue saved draft", lambda: self.drafts.restore()
        )
        workspace.addWidget(self.restore_button)
        self.session_button = self.button(
            "Projects and sessions…", lambda: projects.manage(self)
        )
        workspace.addWidget(self.session_button)
        self.draft_info = self.note(workspace, "")
        self.state_details = QLabel()
        self.state_details.setWordWrap(True)
        workspace.addWidget(self.state_details)
        lab = self.group("Laboratory readiness", layout)
        self.health = self.note(lab, "Checking sources…")
        links = QHBoxLayout()
        lab.addLayout(links)
        for idx, name in enumerate(
            ("Bottles", "Connections", "Plumbing", "Calibration")
        ):
            links.addWidget(
                self.button(
                    name, lambda checked=False, i=idx: self.lab(i), control=True
                )
            )
        links.addStretch()
        shortcuts = self.group("Start with a saved experiment", layout)
        self.note(
            shortcuts,
            "Templates retain recipes, measurement settings and cleaning. Check the attached bottles and tube contents before running.",
        )
        shortcuts.addWidget(
            self.button("Browse templates…", self.recall_recipe, control=True)
        )
        shortcuts.addWidget(
            self.button("Open results", lambda: self.go(4), control=True)
        )
        if self.client.info["simulation"]:
            example = self.group("Explore without instruments", layout)
            self.examples = cast(QWidget, example.parentWidget())
            self.note(
                example,
                "Load a water-only example, review it and watch the same protocol used by the instruments. Generated data stays in this simulation workspace.",
            )
            example.addWidget(
                self.button(
                    "Try a synthetic BO campaign",
                    lambda: self.simulation_example(control=True),
                )
            )
            example.addWidget(
                self.button(
                    "Load simulation example",
                    lambda: self.simulation_example(),
                    primary=True,
                )
            )
        layout.addStretch()

    def switch_mode(self):
        if self.pending - _POLL_TASKS or self.snapshot and self.snapshot.busy:
            self.message.setText(
                "Finish or stop the current operation before switching workspace."
            )
            return
        from engine.process import EngineClient

        client = self.client
        simulate = not client.info["simulation"]
        base = (
            (
                client.root.parent
                if client.root.name == "simulation"
                else client.root.with_name(client.root.name + "-instruments")
            )
            if client.info["simulation"]
            else client.root
        )
        root = base / "simulation" if simulate else base
        self.timer.stop()

        def switch():
            client.close()
            new_client = EngineClient(root, simulate=simulate)
            if simulate:
                new_client.engine.configure_simulation(speed="slow")
            return new_client

        def ready(new_client):
            self.replacement = MainWindow(new_client)
            self.replacement.show()
            self._closed_ready = True
            self.close()

        if self.drafts.timer.isActive():
            self.drafts.save()
        self.run("switch-workspace", switch, ready)

    def connect_simulated(self):
        client = self.client
        if not client.info["simulation"]:
            return

        def connect():
            snapshot = client.engine.snapshot()
            if not snapshot.runze_connected:
                client.runze.connect(port="simulation")
            if not snapshot.emstat_connected:
                client.emstat.connect()
            for source in client.engine.snapshot().experiment.priming:
                if source.status == "unknown":
                    client.experiment.set_source_line_state(
                        selector_port=source.selector_port, status="air_filled"
                    )

        def connected(_):
            self.go(1)
            self.reload_sources()
            self.message.setText(
                "Simulated instruments connected; new simulated tubes start air-filled. Assign stocks, enable bottles, then save assignments."
            )
            self.poll()

        self.run("connect-simulated-instruments", connect, connected)

    def configure_ports(self, *, load=False):
        from ui.qt.setup_editor import SetupEditor

        from config.plumbing_profile import parse_plumbing

        draft = getattr(self, "_port_draft", None)
        dialog = SetupEditor(parse_plumbing(draft) if draft else self.plumbing, self)
        if load:
            dialog.import_draft()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self._port_draft = dialog.payload

        def saved(_):
            self._port_draft = None
            self.refresh_plumbing()
            self.invalidate_plan()
            self.reload_sources()
            self.message.setText(
                "Ports applied. Review stock assignments in Laboratory."
            )

        self.call("engine", "configure_plumbing", {"payload": dialog.payload}, saved)

    def refresh_plumbing(self):
        self.plumbing = load_plumbing(self.client.root)
        for view in self.findChildren(ApparatusView):
            view.set_plumbing(self.plumbing)
        self.selector_port.clear()
        for port in self.plumbing.selector_ports:
            self.selector_port.addItem(
                f"{port.label} (port {port.number})", port.number
            )
        used = len(self.plumbing.selector_ports)
        self.port_count_note.setText(
            f"{used} of 10 selector ports assigned · {10 - used} available."
        )
        if hasattr(self, "calibration_page"):
            self.calibration_page.update_sources()
            self.calibration_page.reload()

    def _sources(self):
        from ui.qt.setup_page import build_setup

        build_setup(self)

    def discover_ports(self):
        if not hasattr(self, "port"):
            return
        previous = self.port.currentText()
        self.port.clear()
        from serial.tools.list_ports import comports

        ports = (
            ["simulation"]
            if self.client.info["simulation"]
            else [p.device for p in comports()]
        )
        self.port.addItems(ports)
        if previous:
            self.port.setEditText(previous)

    def after_connect(self, value):
        self.message.setText(
            "Connected. Check source assignments and line conditions next."
        )
        self.poll()

    def reload_sources(self):
        def fetch():
            return (
                self.client.experiment.source_configuration,
                self.client.repository.list_source_stocks(),
                self.client.repository.list_substances(),
                self.client.experiment.snapshot,
                self.client.repository.current_recipe_allowances(),
            )

        self.run("sources", fetch, self.show_sources)

    def show_sources(self, data):
        config, stocks, substances, snapshot, allowances = data
        changed_revision = (
            self.configuration is not None
            and self.configuration.revision != config.revision
        )
        previous_sources = self.recipe_sources()
        self.configuration = config
        self.allowances = allowances
        self.stocks = stocks
        self.substances = substances
        states = {p.selector_port: p.status for p in snapshot.priming}
        assignments = {e.selector_port: e for e in config.entries}
        from ui.qt.setup_page import populate_sources

        populate_sources(self, assignments, states, allowances, stocks)
        self.dirty = False
        enabled_count = sum(
            e.enabled and e.source_stock_id is not None for e in config.entries
        )
        self.source_hint.setText(
            f"Saved · {enabled_count} enabled stock(s) available in Design. Water fills the remaining mixture volume."
        )
        self.drafts.loading = True
        self.update_queue_columns()
        self.drafts.loading = False
        self.drafts.ready = True
        if changed_revision:
            self.drafts.changed()
        if getattr(self, "_control_demo", False) and self.variable_stocks:
            self._control_demo = False
            cast(QDoubleSpinBox, self.queue.cellWidget(0, 1)).setValue(0.6)
            self.method.inputs[0]["potential_v"].setValue(0.45)
            self.campaign_page.load_setup()
            for row, variable in enumerate(self.campaign_page.variables):
                if variable[0] == "potential_v":
                    cast(
                        QCheckBox, self.campaign_page.bounds.cellWidget(row, 0)
                    ).setChecked(True)
            self.campaign_page.sections.setCurrentIndex(0)
            self.go(8)
            self.message.setText(
                "Synthetic CA control loaded. Expected maximum near 60% stock at 0.45 V."
            )
        elif changed_revision and previous_sources != self.recipe_sources():
            self.message.setText(
                "Sources changed. Check every recipe before running. "
                "New stock assignments start at zero."
            )
        self.update_buttons()

    def source_changed(self, *args):
        self.dirty = True
        self.invalidate_plan()
        self.source_hint.setText(
            "Unsaved source assignments. Save them before planning."
        )
        self.update_buttons()

    def save_sources(self):
        if self.configuration is None:
            return
        for port in self.plumbing.liquid_sources:
            widgets = self.source_widgets[port.number]
            if (
                port.key != "water"
                and widgets[0].isChecked()
                and widgets[1].currentData() is None
            ):
                self.source_hint.setText(
                    f"Choose or create a stock for {port.label} (port {port.number}) before saving. Only assigned, enabled stocks appear in recipes."
                )
                return
        entries = tuple(
            SourceConfigurationEntry(
                p.number,
                p.key,
                w[1].currentData(),
                w[0].isChecked(),
                w[3].value() if w[2].currentIndex() == 1 else None,
            )
            for p in self.plumbing.liquid_sources
            for w in [self.source_widgets[p.number]]
        )
        self.call(
            "experiment",
            "replace_source_configuration",
            {"entries": entries, "expected_revision": self.configuration.revision},
            lambda _: self.reload_sources(),
        )

    def set_allowance(self):
        if self.configuration is None or self.dirty:
            self.message.setText("Save source assignments first.")
            return
        entries = [e for e in self.configuration.entries if e.enabled]
        labels = [f"{e.source_config_key} · port {e.selector_port}" for e in entries]
        label, ok = QInputDialog.getItem(
            self, "Stock allowance", "Choose bottle", labels, 0, False
        )
        if ok:
            amount, ok = QInputDialog.getDouble(
                self,
                "Usable volume for recipes",
                "Enter mL available for mixture delivery after reserving liquid for priming, rinses, manual use and dead volume. Recheck after changing a bottle or interrupting a transfer.",
                0,
                0,
                100000,
                3,
            )
            if ok:
                self.call(
                    "repository",
                    "record_recipe_allowance",
                    {
                        "stock_id": entries[labels.index(label)].source_stock_id,
                        "volume_ml": amount,
                    },
                    lambda _: self.invalidate_plan(),
                )

    def confirm_line(self, port):
        state, ok = QInputDialog.getItem(
            self,
            "Confirm physical line condition",
            "Tube contents determine whether the app must prime it. Inspect the tube from the bottle to the selector. What is inside?",
            ["Air filled", "Primed with its assigned stock", "Unknown"],
            0,
            False,
        )
        if not ok:
            return
        status = {
            "Air filled": "air_filled",
            "Primed with its assigned stock": "primed",
            "Unknown": "unknown",
        }[state]
        if (
            QMessageBox.question(
                self,
                "Confirm line inspection",
                f"Confirm you inspected port {port} and its assigned bottle.\n\nThis records a physical condition; it does not prime or empty the tube.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.call(
            "experiment",
            "set_source_line_state",
            {"selector_port": port, "status": status},
            lambda _: self.reload_sources(),
        )

    def new_stock(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Record a prepared stock solution")
        dialog.resize(650, 380)
        layout = QVBoxLayout(dialog)
        self.note(
            layout,
            "Record the solution already in your bottle. Concentrations are in mol/L; include every dissolved component.",
        )
        batch = QLineEdit()
        batch.setPlaceholderText("Bottle / batch label")
        layout.addWidget(batch)
        grid = QTableWidget(0, 2)
        grid.setHorizontalHeaderLabels(["Substance", "Concentration (mol/L)"])
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(grid)

        def add():
            row = grid.rowCount()
            grid.insertRow(row)
            combo = QComboBox()
            for s in self.substances:
                combo.addItem(s.label, s.id)
            grid.setCellWidget(row, 0, combo)
            grid.setCellWidget(row, 1, number(0.1, 0.000001, 100, 6))

        row = QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(self.button("Add component", add, control=True))
        row.addWidget(
            self.button(
                "Remove selected component",
                lambda: grid.removeRow(grid.currentRow()),
                control=True,
            )
        )

        def substance():
            label, ok = QInputDialog.getText(dialog, "New substance", "Substance name:")
            if not ok or not label.strip():
                return
            key = label.strip().lower().replace(" ", "_")

            def created(result):
                def refreshed(items):
                    self.substances = items
                    for r in range(grid.rowCount()):
                        combo = cast(QComboBox, grid.cellWidget(r, 0))
                        for item in items:
                            if combo.findData(item.id) < 0:
                                combo.addItem(item.label, item.id)

                self.run(
                    "stock-substances",
                    lambda: self.client.repository.list_substances(),
                    refreshed,
                )

            self.call(
                "repository",
                "find_or_create_substance",
                {"key": key, "label": label.strip()},
                created,
            )

        row.addWidget(self.button("New substance…", substance, control=True))
        add()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def save():
            try:
                components = tuple(
                    SourceStockComponentInput(
                        cast(QComboBox, grid.cellWidget(r, 0)).currentData(),
                        cast(QDoubleSpinBox, grid.cellWidget(r, 1)).value(),
                    )
                    for r in range(grid.rowCount())
                )
                if not components or any(c.substance_id is None for c in components):
                    raise ValueError("Add a substance before recording a stock")
                label = batch.text().strip() or None
                self.call(
                    "repository",
                    "create_source_stock",
                    {"components": components, "batch_name": label},
                    lambda _: (dialog.accept(), self.reload_sources()),
                )
            except Exception as error:
                QMessageBox.warning(dialog, "Check stock details", str(error))

        buttons.accepted.connect(save)
        dialog.exec()

    def _experiments(self):
        outer = self.layouts[2]
        toolbar = self.experiment_header
        menu = QMenu(self)
        new = self.button("New experiment", lambda: None, control=True)
        new.setMenu(menu)
        toolbar.addWidget(new)
        self.project_button = self.button("Project…", lambda: projects.manage(self))
        toolbar.addWidget(self.project_button)
        for label, action in (
            ("Single experiment", lambda: self.new_design(False)),
            ("Experimental series", lambda: self.new_design(True)),
            ("Autonomous campaign", lambda: self.go(8)),
            (
                "Measurement only",
                lambda: (self.go(6), self.manual_tabs.setCurrentIndex(1)),
            ),
        ):
            menu.addAction(label).triggered.connect(action)
        toolbar.addWidget(self.button("Templates…", self.recall_recipe, control=True))
        toolbar.addWidget(self.button("Save template…", self.save_recipe))
        from ui.qt.widgets import CurrentPageTabs

        self.experiment_tabs = CurrentPageTabs()
        outer.addWidget(self.experiment_tabs, 1)
        sections = []
        for title in ("1  Recipe", "2  Measurement", "3  Review and run"):
            page = QWidget()
            section = QVBoxLayout(page)
            self.experiment_tabs.addTab(page, title)
            sections.append(section)
        layout = sections[1]
        self.note(
            layout,
            "Choose a method, enter stock fractions, then review the delivered volumes before starting. Water fills the remaining fraction.",
        )
        presets = QHBoxLayout()
        layout.addLayout(presets)
        self.preset = QComboBox()
        self.preset.addItems(
            [
                "Choose a starting method…",
                "Quick current measurement (CA)",
                "Cyclic voltammetry (CV)",
                "Linear sweep (LSV)",
            ]
        )
        presets.addWidget(self.preset)
        presets.addWidget(self.button("Apply starting method", self.apply_preset))
        presets.addStretch()
        group = self.group("Measurement method", layout)
        self.method = MethodEditor()
        from ui.qt.protocols import protocol_tools

        protocol_tools(self, presets)
        protocol_row = QHBoxLayout()
        self.protocol_columns = protocol_row
        group.addLayout(protocol_row)
        protocol_row.addWidget(self.method, 1, Qt.AlignmentFlag.AlignTop)
        self.method.changed.connect(self.invalidate_plan)
        handling_panel = QWidget()
        form = QFormLayout(handling_panel)
        protocol_row.addWidget(handling_panel, 1)
        self.workflow = QComboBox()
        self.workflow.addItems(["Stopped flow", "Continuous flow"])
        self.count = integer(1)
        self.displacement = number(0.25, 0.001, 100, 4, " mL")
        self.handling = integer(
            10, SY01B_MIN_DYNAMIC_SPEED_RPM, SY01B_MAX_DYNAMIC_SPEED_RPM
        )
        self.approach = integer(
            8, SY01B_MIN_DYNAMIC_SPEED_RPM, SY01B_MAX_DYNAMIC_SPEED_RPM
        )
        self.flow = integer(1, SY01B_MIN_DYNAMIC_SPEED_RPM, SY01B_MAX_DYNAMIC_SPEED_RPM)
        self.inlet_rpm = integer(
            10, SY01B_MIN_DYNAMIC_SPEED_RPM, SY01B_MAX_DYNAMIC_SPEED_RPM
        )
        self.line_rinse = number(0.1, 0, 100, 3, " mL")
        self.water = QComboBox()
        self.water.addItem("One water addition", "single")
        self.water.addItem("Water between components", "between_components")
        self.rinse = number(1, 0.01, 100, 3, " mL")
        self.cycles = integer(1)
        self.cell_rinse = number(1, 0.01, 100, 3, " mL")
        advanced_panel = QWidget()
        advanced_form = QFormLayout(advanced_panel)
        advanced_toggle = QCheckBox("Show handling and cleaning settings")
        advanced_toggle.toggled.connect(advanced_panel.setVisible)
        advanced_panel.setVisible(False)
        for label, w in [
            ("Workflow", self.workflow),
            ("Measurements per mixture", self.count),
            ("Fresh mixture between measurements", self.displacement),
            ("Transfer speed (RPM)", self.handling),
            ("Inlet aspiration speed (RPM)", self.inlet_rpm),
            ("Additional source line rinse", self.line_rinse),
            ("Cell loading speed (RPM)", self.approach),
            ("Continuous measurement flow (RPM)", self.flow),
            ("Water distribution", self.water),
            ("Mixing vessel rinse volume", self.rinse),
            ("Rinse cycles", self.cycles),
            ("Flow cell rinse volume", self.cell_rinse),
        ]:
            (
                form
                if w in (self.workflow, self.count, self.displacement)
                else advanced_form
            ).addRow(label, w)
            w.setAccessibleName(label)
            w.setToolTip(
                HANDLING_VOLUME_HELP.get(
                    label,
                    label
                    + (w.suffix() if isinstance(w, (QSpinBox, QDoubleSpinBox)) else ""),
                )
            )
            (
                w.currentIndexChanged if isinstance(w, QComboBox) else w.valueChanged
            ).connect(self.invalidate_plan)
        form.addRow(advanced_toggle)
        form.addRow(advanced_panel)
        self.workflow.currentIndexChanged.connect(self.protocol_controls)
        self.count.valueChanged.connect(self.protocol_controls)
        self.protocol_controls()
        layout.addStretch()
        layout = sections[0]
        group = self.group("Mixtures to prepare", layout)
        self.note(
            group,
            "Each row prepares one mixture. Rows use the default Measurement settings unless you assign their own conditions. Repeat all mixtures with new conditions appends a new block and preserves the earlier methods.",
        )
        self.queue = QTableWidget(0, 1)
        self.queue.setShowGrid(False)
        self.queue.verticalHeader().hide()
        self.queue.verticalHeader().setDefaultSectionSize(36)
        self.queue.setHorizontalHeaderLabels(["Experiment name"])
        self.queue.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.queue.setMinimumHeight(160)
        group.addWidget(self.queue)
        row = QHBoxLayout()
        group.addLayout(row)
        row.addWidget(self.button("Add mixture", self.add_queue))
        row.addWidget(self.button("Duplicate", self.duplicate_queue))
        row.addWidget(self.button("Series…", self.create_series))
        from ui.qt.matrix import matrix

        row.addWidget(self.button("Batch matrix…", lambda: matrix(self)))
        row.addWidget(self.button("Remove", self.remove_queue))
        row.addWidget(self.button("Undo", self.undo_queue))
        row.addStretch()
        conditions_row = QHBoxLayout()
        group.addLayout(conditions_row)
        conditions_row.addWidget(
            self.button("Conditions for selected…", lambda: edit_conditions(self))
        )
        conditions_row.addWidget(
            self.button(
                "Repeat all with new conditions…",
                lambda: edit_conditions(self, repeat=True),
            )
        )
        conditions_row.addStretch()
        self.queue.itemChanged.connect(self.invalidate_plan)
        self.queue.setAccessibleName("Experiment recipe queue")
        self.plan_button = self.button(
            "Review delivery plan", self.build_plan, primary=True
        )
        review_row = QHBoxLayout()
        layout.addLayout(review_row)
        review_row.addWidget(self.plan_button)
        review_row.addWidget(
            self.button("Suggest from past results (manual)…", self.suggest_recipe)
        )

        review_row.addStretch()
        from ui.qt.campaign_page import CampaignPage

        self.campaign_page = CampaignPage(self)
        self.layouts[8].addWidget(self.campaign_page, 1)
        toolbar.addWidget(self.button("Autonomous →", lambda: self.go(8), control=True))

        self.proposal_count = 0
        self.fraction_note = self.note(group, "")
        self.batch_summary = self.note(layout, "One row prepares one fresh mixture.")
        layout.addStretch()
        layout = sections[2]
        from ui.qt.resources import Budget

        self.resources = Budget(self)
        layout.addWidget(self.resources)
        self.budget = None
        self.preview, self.preview_model = table(
            [
                "Experiment",
                "Source",
                "Recipe target (mL)",
                "Pump setting (mL)",
                "Steps",
                "Strokes",
                "Rounding %",
            ]
        )
        self.review_methods, self.review_methods_model = table(
            ["Experiment", "Electrochemical conditions"]
        )
        self.review_methods.setFixedHeight(68)
        layout.addWidget(self.review_methods)
        self.preview.setFixedHeight(104)
        self.note(
            layout,
            "Recipe target is the volume calculated from your recipe. Pump setting is that target rounded to whole syringe motor steps. Neither is a measured delivered volume; tubing, calibration and bubbles affect actual delivery.",
        )
        layout.addWidget(self.preview)
        details = QCheckBox("Show pump steps, strokes and rounding")
        details.toggled.connect(
            lambda visible: [
                self.preview.setColumnHidden(col, not visible) for col in (4, 5, 6)
            ]
        )
        layout.addWidget(details)
        self.plan_summary = self.note(
            layout, "Review a plan to see exact step rounding and total liquid usage."
        )
        row = QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(QLabel("Free waste space"))
        self.free_waste = number(0, 0, 100000, 1, " mL")
        self.free_waste.setMaximumWidth(130)
        self.free_waste.setSpecialValueText("Unchecked")
        self.free_waste.setAccessibleName("Free waste capacity in millilitres")
        self.free_waste.setToolTip(
            "Optional. Measure remaining usable space after reserving a safety margin."
        )
        row.addWidget(self.free_waste)
        self.start = self.button(
            "Start reviewed queue", lambda: self.start_queue(False), primary=True
        )
        row.addWidget(self.start)
        row.addStretch()
        row = QHBoxLayout()
        layout.addLayout(row)
        self.resume = self.button("Resume paused queue", lambda: self.start_queue(True))
        row.addWidget(self.resume)
        self.discard = self.button(
            "Discard paused queue",
            lambda: self.call("experiment", "discard_manual_play"),
        )
        row.addWidget(self.discard)
        row.addStretch()
        self.protocol_preview = ProtocolView()
        layout.addWidget(self.protocol_preview)
        stages = self.group("Individual stages from reviewed recipe", self.layouts[6])
        self.note(
            stages,
            "These actions use the selected reviewed recipe. Prime, prepare, measure, then clean. The engine checks prerequisites.",
        )
        self.stage_index = integer(1)
        stages.addWidget(self.stage_index)
        for title, name in [
            ("Prime required sources", "prime_required_sources"),
            ("Prepare selected mixture", "prepare_mixture"),
            ("Measure prepared mixture", "run_flow_cell_measurement"),
            ("Clean prepared mixture", "clean_after_experiment"),
        ]:
            stages.addWidget(
                self.button(title, lambda checked=False, n=name: self.single_stage(n))
            )
        layout.addStretch()

    def single_stage(self, name):
        if name == "prime_required_sources":
            kwargs = {"rpm": self.handling.value()}
        elif name == "prepare_mixture":
            if not self.plans or self.stage_index.value() > len(self.plans):
                self.message.setText(
                    "Review a recipe and choose an existing queue index first."
                )
                return
            kwargs = {"plan": self.plans[self.stage_index.value() - 1]}
        else:
            self.run(
                "prepared-mixture",
                lambda: self.client.experiment.prepared_mixture,
                lambda prepared: (
                    self.call(
                        "experiment",
                        name,
                        {"prepared_mixture": prepared},
                        lambda _: self.refresh_results(),
                    )
                    if prepared
                    else self.message.setText("Prepare a mixture first.")
                ),
            )
            return
        self.call("experiment", name, kwargs)

    def protocol_controls(self, *args):
        stopped = self.workflow.currentIndex() == 0
        self.count.setEnabled(stopped)
        self.flow.setEnabled(not stopped)
        self.displacement.setEnabled(stopped and self.count.value() > 1)

    def invalidate_plan(self, *args):
        if getattr(self, "bulk", False):
            return
        if hasattr(self, "drafts"):
            self.drafts.changed()
            self.campaign_page.update_actions()
        self.plans = ()
        self.draft_revision = getattr(self, "draft_revision", 0) + 1
        if hasattr(self, "plan_summary"):
            self.resources.hide()
            self.budget = None
            self.plan_summary.setText(
                "Inputs changed. Review the delivery plan again before starting."
            )
        self.update_fraction_note()
        if hasattr(self, "start"):
            self.start.setEnabled(False)

    def update_fraction_note(self):
        if hasattr(self, "fraction_note") and self.configuration is not None:
            fixed = sum(
                e.locked_fraction or 0
                for e in self.configuration.entries
                if e.enabled and e.source_config_key != "water"
            )
            lines = []
            for r in range(self.queue.rowCount()):
                total = fixed + sum(
                    w.value()
                    for c in range(1, self.queue.columnCount())
                    if isinstance(w := self.queue.cellWidget(r, c), QDoubleSpinBox)
                )
                lines.append(
                    f"{r + 1}: stocks {total:.1%} · "
                    + (
                        f"water {max(0, 1 - total):.1%}"
                        if total <= 1 + 1e-9
                        else "fractions exceed 100%"
                    )
                )
                item = self.queue.item(r, 0)
                if item:
                    parts = [
                        f"{self.assigned_stock_name(e)} {e.locked_fraction:.1%} fixed"
                        for e in self.configuration.entries
                        if e.enabled
                        and e.source_config_key != "water"
                        and e.locked_fraction is not None
                    ]
                    for col, entry in enumerate(self.variable_stocks, 1):
                        widget = self.queue.cellWidget(r, col)
                        if isinstance(widget, QDoubleSpinBox):
                            parts.append(
                                f"{self.assigned_stock_name(entry)} {widget.value():.1%}"
                            )
                    if parts and total < 1:
                        parts.append(f"Water {1 - total:.1%}")
                    composition = ", ".join(parts) or "water only"
                    description = f"{condition_summary(row_settings(self, r))} · {composition} · {self.workflow.currentText()} · {self.count.value() if self.workflow.currentIndex() == 0 else 1} measurements"
                    item.setToolTip(description)
                    if item.text() == item.data(Qt.ItemDataRole.UserRole):
                        blocked = self.queue.blockSignals(True)
                        item.setData(Qt.ItemDataRole.UserRole, description)
                        item.setText(description)
                        self.queue.blockSignals(blocked)
                context = getattr(self, "stroke_context", None)
                if (
                    context
                    and self.protocol_parameters() == context[0]
                    and row_settings(self, r) == context[0]["measurement_settings"]
                    and total <= 1 + 1e-9
                    and self.queue.columnCount() == 1 + len(self.variable_stocks)
                ):
                    from fluidics.runze_fluidics import (
                        build_mixture_transfer_diagnostics,
                        validate_minimum_strokes,
                    )

                    fractions = {
                        e.source_config_key: e.locked_fraction
                        for e in self.configuration.entries
                        if e.enabled and e.locked_fraction is not None
                    }
                    for col, e in enumerate(self.variable_stocks, 1):
                        widget = self.queue.cellWidget(r, col)
                        if isinstance(widget, QDoubleSpinBox):
                            fractions[e.source_config_key] = widget.value()
                    fractions["water"] = max(0, 1 - total)
                    try:
                        transfers = build_mixture_transfer_diagnostics(
                            plumbing=self.plumbing,
                            syringe_volume_ml=context[2],
                            source_fractions=fractions,
                            total_volume_ml=context[1],
                            water_distribution=self.water.currentData(),
                            use_common_line_strokes=self.workflow.currentIndex() == 0,
                        )
                        validate_minimum_strokes(transfers, context[2], context[3])
                    except (ValueError, RuntimeError) as error:
                        lines.append(str(error))
            if len(lines) > 5:
                issues = [line for line in lines if "water " not in line]
                lines = issues[:3] or [
                    "All shares balance · Open Batch matrix to inspect water percentages."
                ]
            self.fraction_note.setText("\n".join(lines))
            if hasattr(self, "batch_summary"):
                count = self.count.value() if self.workflow.currentIndex() == 0 else 1
                self.batch_summary.setText(
                    f"{self.queue.rowCount()} fresh preparations × {count} measurements = {self.queue.rowCount() * count} measurements. Per-row methods shown in names/tooltips · {self.workflow.currentText()}."
                )

    def assigned_stock_name(self, entry):
        stock = next((s for s in self.stocks if s.id == entry.source_stock_id), None)
        if stock is not None:
            return stock_display_name(stock)
        return (
            "Water" if entry.source_config_key == "water" else entry.source_config_key
        )

    def update_queue_columns(self):
        if self.configuration is None:
            return
        old = [(e.selector_port, e.source_stock_id) for e in self.variable_stocks]
        self.variable_stocks = [
            e
            for e in self.configuration.entries
            if e.enabled
            and e.source_config_key != "water"
            and e.locked_fraction is None
        ]
        current = [(e.selector_port, e.source_stock_id) for e in self.variable_stocks]
        saved = {}
        if current != old:
            for row in range(self.queue.rowCount()):
                for col, key in enumerate(old, 1):
                    widget = self.queue.cellWidget(row, col)
                    if isinstance(widget, QDoubleSpinBox):
                        saved[row, key] = widget.value()
                        self.queue.removeCellWidget(row, col)
        self.queue.setColumnCount(1 + len(self.variable_stocks))
        self.queue.setHorizontalHeaderLabels(
            ["Experiment name"]
            + [f"{self.assigned_stock_name(e)} (%)" for e in self.variable_stocks]
        )
        for r in range(self.queue.rowCount()):
            self.fill_queue(r)
            if current != old:
                for col, key in enumerate(current, 1):
                    field = cast(QDoubleSpinBox, self.queue.cellWidget(r, col))
                    field.blockSignals(True)
                    field.setValue(saved.get((r, key), 0.0))
                    field.blockSignals(False)
        if not self.queue.rowCount():
            self.add_queue()
        self.invalidate_plan()

    def fill_queue(self, row):
        for col in range(1, self.queue.columnCount()):
            if self.queue.cellWidget(row, col) is None:
                w = FractionInput()
                w.valueChanged.connect(self.invalidate_plan)
                self.queue.setCellWidget(row, col, w)

    def add_queue(self):
        row = self.queue.rowCount()
        self.queue.insertRow(row)
        self.queue.setItem(
            row,
            0,
            QTableWidgetItem(
                f"{self.method.kind.currentText()} · {self.workflow.currentText()} · sample {row + 1}"
            ),
        )
        item = self.queue.item(row, 0)
        if item:
            item.setData(Qt.ItemDataRole.UserRole, item.text())
        self.fill_queue(row)
        self.invalidate_plan()

    def remove_queue(self):
        if self.queue.currentRow() >= 0:
            row = self.queue.currentRow()
            self.removed_sources = self.recipe_sources()
            self.removed_recipe = (
                cast(QTableWidgetItem, self.queue.item(row, 0)).text(),
                [
                    cast(QDoubleSpinBox, self.queue.cellWidget(row, c)).value()
                    for c in range(1, self.queue.columnCount())
                ],
                row_payload(self, row),
            )
            self.queue.removeRow(row)
            self.invalidate_plan()

    def recipe_sources(self):
        if self.configuration is None:
            return ()
        return tuple(
            (e.selector_port, e.source_stock_id, e.locked_fraction)
            for e in self.configuration.entries
            if e.enabled
        )

    def apply_preset(self):
        index = self.preset.currentIndex() - 1
        if index < 0:
            return
        self.method.kind.setCurrentIndex(index)
        self.workflow.setCurrentIndex(0)
        self.count.setValue(1)
        self.invalidate_plan()
        self.message.setText(
            "Starting method selected. Existing stock records remain available in Laboratory."
        )

    def save_recipe(self):
        from ui.qt.templates import save_template

        save_template(self)

    def recall_recipe(self):
        from ui.qt.templates import browse_templates

        browse_templates(self)

    def duplicate_queue(self):
        row = self.queue.currentRow()
        if row < 0:
            self.message.setText(
                "Select a mixture to duplicate as a fresh preparation."
            )
            return
        self.append_recipe(
            cast(QTableWidgetItem, self.queue.item(row, 0)).text() + " · replicate",
            [
                cast(QDoubleSpinBox, self.queue.cellWidget(row, c)).value()
                for c in range(1, self.queue.columnCount())
            ],
            row_payload(self, row),
        )

    def undo_queue(self):
        removed = getattr(self, "removed_recipe", None)
        if removed and self.removed_sources != self.recipe_sources():
            self.message.setText(
                "Cannot undo this removal. Stock assignments or fixed fractions changed."
            )
            return
        if removed and len(removed[1]) == len(self.variable_stocks):
            self.append_recipe(*removed)
            self.removed_recipe = None

    def new_design(self, series):
        from ui.qt.matrix import matrix, replace_rows

        if series:
            matrix(self)
        elif (
            QMessageBox.question(
                self,
                "Single experiment",
                "Replace the current draft with one row using the current default method? Save a template first to keep this batch.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            replace_rows(self, [("S001", [0.0] * len(self.variable_stocks), None)])
            self.experiment_tabs.setCurrentIndex(1)

    def create_series(self):
        from ui.qt.templates import create_series

        create_series(self)

    def simulation_example(self, method=0, *, control=False):
        if not self.client.info["simulation"]:
            self.message.setText("Switch to Simulation to load example bottles.")
            return

        def ready(_):
            self._control_demo = control
            self.campaign_page.recipe_row.setValue(1)
            self.campaign_page.use_row.setChecked(False)
            self.campaign_page.waste.setValue(0)
            self.free_waste.setValue(0)
            self.campaign_page.base = None
            self.campaign_page.bounds.setRowCount(0)
            self.campaign_page.setup_note.setText(
                "Load the setup before defining bounds."
            )
            self.campaign_page.forecast.clear()
            if method == 0:
                from palmsens.emstat4s import ChronoamperometrySettings

                self.method.adopt(
                    ChronoamperometrySettings(0.1, 0.45 if control else 0.5, 5)
                )
            self.reload_sources()
            self.method.kind.setCurrentIndex(method)
            self.workflow.setCurrentIndex(0)
            self.count.setValue(1)
            self.queue.setRowCount(0)
            self.add_queue()
            self.go(2)
            self.experiment_tabs.setCurrentIndex(1)
            self.message.setText(
                "Water-only simulation example loaded. Review the method, then choose Review delivery plan on Recipe."
            )

        if (
            self.snapshot
            and self.snapshot.experiment.workflow_phase == "recovery_required"
        ):
            if (
                QMessageBox.question(
                    self,
                    "Recover interrupted simulation",
                    "An earlier simulated experiment was interrupted. Clear its recovery "
                    "checkpoint and load the example? Saved measurements are kept. "
                    "No physical instruments are affected.",
                )
                == QMessageBox.StandardButton.Yes
            ):
                self.call(
                    "engine",
                    "reset_stopped_simulation",
                    callback=lambda _: self.call(
                        "engine",
                        "prepare_simulation_example",
                        {"control": control},
                        callback=ready,
                    ),
                )
            return

        self.call(
            "engine", "prepare_simulation_example", {"control": control}, callback=ready
        )

    def append_recipe(self, name, values, conditions=None):
        self.add_queue()
        r = self.queue.rowCount() - 1
        cast(QTableWidgetItem, self.queue.item(r, 0)).setText(name)
        for c, value in enumerate(values, 1):
            cast(QDoubleSpinBox, self.queue.cellWidget(r, c)).setValue(float(value))
        cast(QTableWidgetItem, self.queue.item(r, 0)).setData(
            CONDITIONS_ROLE, conditions
        )
        if not getattr(self, "bulk", False):
            self.queue.selectRow(r)

    def suggest_recipe(self):
        if not self.plans or not self.variable_stocks or self.configuration is None:
            self.message.setText(
                "Review a plan with variable stocks before requesting a suggestion."
            )
            return
        if self.proposal_count >= 20:
            self.message.setText("This session has reached its limit of 20 proposals.")
            return
        from dataclasses import asdict

        from analysis.proposals import propose
        from storage.experiment_repository import ExperimentRepository

        plan = self.plans[0]
        revision = self.draft_revision
        bounds = []
        ids = [e.source_stock_id for e in self.variable_stocks]
        dialog = QDialog(self)
        dialog.setWindowTitle("Suggest next mixture")
        layout = QVBoxLayout(dialog)
        self.note(
            layout,
            "Suggestions use completed experiments with matching stocks, fixed fractions, method settings and flow mode.",
        )
        form = QFormLayout()
        layout.addLayout(form)
        goal = QComboBox()
        goal.addItem("Find higher mean scan maximum current", "maximize")
        goal.addItem("Explore poorly sampled compositions", "explore")
        form.addRow("Experiment goal", goal)
        fields = []
        for entry in self.variable_stocks:
            row = QHBoxLayout()
            low = number(0, 0, 100, 2, " %")
            high = number(100, 0, 100, 2, " %")
            row.addWidget(QLabel("Min"))
            row.addWidget(low)
            row.addWidget(QLabel("Max"))
            row.addWidget(high)
            form.addRow(entry.source_config_key, row)
            fields.append((low, high))
        error = self.note(layout, "")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def accept_bounds():
            if any(low.value() > high.value() for low, high in fields):
                error.setText("Each minimum must be no greater than its maximum.")
            else:
                dialog.accept()

        buttons.accepted.connect(accept_bounds)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        strategy = goal.currentData()
        goal_label = goal.currentText()
        bounds = [(low.value() / 100, high.value() / 100) for low, high in fields]
        fixed = {
            e.source_stock_id: e.locked_fraction
            for e in self.configuration.entries
            if e.enabled
            and e.locked_fraction is not None
            and e.source_config_key != "water"
        }

        def calculate():
            rows = self.client.experiment.objective_experiment_summaries(
                measurement_type=plan.measurement_type,
                source_scope="current_stocks",
                settings_fingerprint=ExperimentRepository.settings_fingerprint(
                    asdict(plan.measurement_settings)
                ),
                protocol_key="stopped_flow_stationary"
                if plan.workflow_kind == "stopped_flow"
                else "liquid_filled_flow_cell",
            )
            observations = []
            for row in rows:
                fractions = {f.source_stock_id: f.fraction for f in row.fractions}
                if all(abs(fractions.get(k, 0) - v) < 1e-6 for k, v in fixed.items()):
                    observations.append(([fractions.get(k, 0) for k in ids], row.value))
            training = observations[-250:]
            values = propose(
                bounds,
                1 - sum(fixed.values()),
                training,
                seed=self.proposal_count,
                strategy=strategy,
            )
            return values, len(training)

        def ready(result):
            values, count = result
            if revision != self.draft_revision:
                self.message.setText("Recipe changed. Request a fresh suggestion.")
                return
            fractions = ", ".join(
                f"{e.source_config_key} {v:.4%}"
                for e, v in zip(self.variable_stocks, values, strict=True)
            )
            evidence = (
                f"Model used {count} compatible completed mixture(s)."
                if count
                else "Starting recipe near the center of the bounds. No matching results yet."
            )
            if (
                QMessageBox.question(
                    self,
                    "Review proposed recipe",
                    f"{goal_label}\n{evidence}\n\n{fractions}\n\nAdd this proposal to the draft queue for delivery review?",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            self.proposal_count += 1
            self.append_recipe(f"Proposal {self.proposal_count} · {goal_label}", values)
            self.build_plan()

        self.run("proposal", calculate, ready)

    def protocol_parameters(self):
        return dict(
            measurement_settings=self.method.settings(),
            handling_rpm=self.handling.value(),
            inlet_aspiration_rpm=self.inlet_rpm.value(),
            approach_rpm=self.approach.value(),
            flow_rpm=None if self.workflow.currentIndex() == 0 else self.flow.value(),
            workflow_kind="stopped_flow"
            if self.workflow.currentIndex() == 0
            else "continuous_flow",
            measurement_count=self.count.value()
            if self.workflow.currentIndex() == 0
            else 1,
            between_measurement_displacement_volume_ml=self.displacement.value()
            if self.workflow.currentIndex() == 0 and self.count.value() > 1
            else None,
            water_distribution=self.water.currentData(),
            cleanup_settings=ExperimentCleanupSettings(
                self.rinse.value(),
                self.cycles.value(),
                self.cell_rinse.value(),
                self.line_rinse.value(),
            ),
        )

    def build_plan(self):
        if self.dirty:
            QMessageBox.information(
                self,
                "Save sources first",
                "Save your source assignments on Instruments and sources.",
            )
            return
        kwargs = self.protocol_parameters()
        requests = tuple(
            ManualExperimentPlanRequest(
                {
                    e.source_stock_id: cast(
                        QDoubleSpinBox, self.queue.cellWidget(r, c)
                    ).value()
                    for c, e in enumerate(self.variable_stocks, 1)
                },
                cast(QTableWidgetItem, self.queue.item(r, 0)).text(),
                row_settings(self, r),
            )
            for r in range(self.queue.rowCount())
        )

        revision = self.draft_revision

        def estimate():
            protocol = self.client.experiment.estimate_experiment_protocol(**kwargs)
            return (
                protocol,
                self.client.runze.syringe_capacity_ml,
                self.client.engine.minimum_stroke_ml,
            )

        def estimated(result):
            if revision != self.draft_revision:
                return
            protocol, capacity, minimum = result
            self.stroke_context = (
                kwargs,
                protocol.total_mixture_volume_ml,
                capacity,
                minimum,
            )
            self.update_fraction_note()
            self.run(
                "command-plan",
                lambda: self.client.experiment.build_manual_experiment_plans(
                    requests=requests, protocol=protocol
                ),
                lambda plans: (
                    self.review_budget(plans, revision)
                    if revision == self.draft_revision
                    else self.message.setText("Inputs changed. Review again.")
                ),
            )

        self.run("estimate-plan", estimate, estimated)

    def review_budget(self, plans, revision):
        self.run(
            "command-preflight",
            lambda: self.client.engine.preflight(plans=plans),
            lambda budget: (
                self.show_plan(plans, budget)
                if revision == self.draft_revision
                else None
            ),
        )

    def show_plan(self, plans, budget=None):
        self.go(2)
        self.experiment_tabs.setCurrentIndex(2)
        self.plans = plans
        rows = []
        for i, p in enumerate(plans, 1):
            names = {
                source.source_config_key: self.assigned_stock_name(source)
                for source in p.sources
            }
            for t in p.mixture_transfers:
                rows.append(
                    [
                        i,
                        names.get(t.source_config_key, t.source_config_key),
                        f"{t.requested_volume_ml:.6f}",
                        f"{t.nominal_volume_ml:.6f}",
                        t.syringe_steps,
                        t.liquid_stroke_count,
                        f"{t.rounding_error_percent:+.4f}",
                    ]
                )
        self.review_methods_model.replace(
            [
                [i, condition_summary(p.measurement_settings)]
                for i, p in enumerate(plans, 1)
            ]
        )
        self.preview_model.replace(rows)
        for view, count, limit in (
            (self.preview, len(rows), 7),
            (self.review_methods, len(plans), 4),
        ):
            view.setFixedHeight(
                view.horizontalHeader().sizeHint().height()
                + view.verticalHeader().defaultSectionSize() * min(count, limit)
                + 22
            )
        self.preview.resizeColumnsToContents()
        for col in (4, 5, 6):
            self.preview.setColumnHidden(col, True)
        self.plan_summary.setText(
            f"{len(plans)} experiment(s), {sum(p.total_mixture_volume_ml for p in plans):.3f} mL requested mixture total. Commanded volumes are nominal step conversions; delivery requires physical calibration. Priming and cleanup use additional liquid."
        )
        if budget:
            self.resources.display(plans, budget)
            names = {
                s.source_config_key: self.assigned_stock_name(s)
                for s in plans[0].sources
            }
            sources = " · ".join(
                f"{names.get(k, k)} {v:.2f} mL" for k, v in budget["draws"].items()
            )
            calibration = budget["calibration"].get(
                "verified_at", "Nominal syringe, no verification recorded"
            )
            notice = (
                f"Inspect unknown source lines on ports {budget['unknown']} before priming."
                if budget["unknown"]
                else "Stroke and route checks passed."
            )
            self.plan_summary.setText(
                f"{len(plans)} experiment{'s' if len(plans) != 1 else ''} · {budget['moves']} moves · {budget['seconds'] / 60:.1f} min nominal, excluding valve and communication delays\n"
                f"Estimated draw including priming and rinses · {sources}\n"
                f"Allow at least {budget['waste_ml']:.2f} mL waste capacity plus margin. "
                f"Peak syringe fill {budget['peak_ml']:.3f} / {budget['capacity_ml']:.3f} mL.\n"
                f"{calibration} · {notice}"
            )
        self.stage_index.setMaximum(max(1, len(plans)))
        if plans:
            self.protocol_preview.show_plan(plans[0])
        self.update_buttons()

    def start_queue(self, resume):
        kwargs = (
            {"resume": True}
            if resume
            else {
                "plans": tuple(
                    replace(p, session=dict(self.session) or None) for p in self.plans
                ),
                "waste_space_ml": self.free_waste.value() or None,
            }
        )
        if not resume:
            self.run_budget = self.budget
            self.run_recipes = [
                ", ".join(
                    f"{self.assigned_stock_name(s)} {s.fraction:.2%}" for s in p.sources
                )
                for p in self.plans
            ]
        self.complete_panel.hide()
        self._stage_key = None
        self.go(3)

        def done(e):
            if e.workflow_phase == "ready" and e.manual_play_state == "inactive":
                self.outcome.setText("Queue finished · Cleanup complete")
                self.complete_panel.show()
                self.free_waste.setValue(0)
                projects.clear_filters(self)
                self.search.clear()
                self.result_offset = 0
                self.result_table.clearSelection()
            self.invalidate_plan()
            self.refresh_results()
            self.reload_sources()

        self.call("engine", "run_queue", kwargs, done)

    def _live(self):
        layout = self.layouts[3]
        self.live_status = self.note(layout, "No measurement yet.")
        monitor.controls(self, layout)
        self.apparatus = ApparatusView(
            self.plumbing, layout_path=self.client.root / "apparatus-layout.json"
        )
        self.queue_progress = QProgressBar()
        self.queue_progress.hide()
        layout.addWidget(self.queue_progress)
        from ui.qt.widgets import CurrentPageTabs

        tabs = CurrentPageTabs()
        layout.addWidget(tabs, 1)
        dashboard = QWidget()
        dashboard_layout = QVBoxLayout(dashboard)
        choices = QHBoxLayout()
        dashboard_layout.addLayout(choices)
        self.live_split = QSplitter()
        dashboard_layout.addWidget(self.live_split, 1)
        chart = QWidget()
        chart_layout = QVBoxLayout(chart)
        chart.setMinimumWidth(350)
        self.live_split.addWidget(self.apparatus)
        self.live_split.addWidget(chart)
        self.live_split.setChildrenCollapsible(False)
        self.live_split.setOrientation(
            Qt.Orientation.Horizontal
            if self.width() >= 1340
            else Qt.Orientation.Vertical
        )
        monitor.options(self, choices)
        for title, panel in (
            ("Apparatus", self.apparatus),
            ("Measurement curve", chart),
        ):
            toggle = QCheckBox(title)
            toggle.setChecked(True)
            toggle.toggled.connect(panel.setVisible)
            toggle.clicked.connect(lambda _: self.auto_view.setChecked(False))
            if panel is chart:
                self.curve_check = toggle
            else:
                self.routes_check = toggle
            choices.addWidget(toggle)
        choices.addStretch()
        tabs.addTab(dashboard, "Live experiment")
        self.protocol_live = ProtocolView(live=True)
        tabs.addTab(self.protocol_live, "Protocol history")
        log = QWidget()
        log_layout = QVBoxLayout(log)
        tabs.addTab(log, "Event log")
        self.figure = Figure(figsize=(8, 4), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.axes = self.figure.add_subplot(111)
        toolbar = NavigationToolbar2QT(self.canvas, self)
        toolbar.setIconSize(QSize(18, 18))
        chart_layout.addWidget(toolbar)
        self.canvas.setMinimumHeight(260)
        self.canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        chart_layout.addWidget(self.canvas, 1)
        chart_layout.addWidget(
            self.button("Export live curve as CSV…", self.export_live, control=True)
        )
        self.event_filter = QComboBox()
        self.event_filter.setAccessibleName("Event severity")
        self.event_filter.addItems(["All events", "Failures and stops"])
        self.event_filter.currentIndexChanged.connect(self.filter_events)
        self.event_history = []
        log_layout.addWidget(self.event_filter)
        self.event_log = QPlainTextEdit()
        self.event_log.document().setMaximumBlockCount(500)
        self.event_log.setReadOnly(True)
        self.event_log.setMinimumHeight(100)
        log_layout.addWidget(self.event_log)

    def draw_series(
        self, series, kind="chronoamperometry", *, update=False, saved=False
    ):
        axes, canvas = (
            (self.saved_axes, self.saved_canvas) if saved else (self.axes, self.canvas)
        )
        labels = [label for label, _, _ in series]
        reuse = update and labels == [line.get_label() for line in axes.lines]
        if not reuse:
            axes.clear()
        for index, (label, x, y) in enumerate(series):
            x, y = display_points(x, y)
            if reuse:
                axes.lines[index].set_data(x, y)
            else:
                axes.plot(x, y, label=label)
        if reuse:
            axes.relim()
            axes.autoscale_view()
            canvas.draw_idle()
            return
        axes.set_xlabel("Time (s)" if kind == "chronoamperometry" else "Potential (V)")
        axes.set_ylabel("Current (µA)")
        axes.grid(alpha=0.2)
        if self.client.info["simulation"]:
            axes.text(
                0.99,
                0.98,
                "SIMULATED DATA",
                transform=axes.transAxes,
                ha="right",
                va="top",
                fontsize=8,
                color="#986000",
            )
        if series:
            axes.legend(fontsize=8, loc="upper left")
        canvas.draw_idle()

    def show_points(self, data):
        reset = (
            data.measurement_id != self.plot_id
            or data.data_revision != self.plot_revision
        )
        if reset:
            if (
                self.plot_id
                and self.plot_id != data.measurement_id
                and self.plot_series
            ):
                self.last_trace = (
                    getattr(self, "trace_kind", None),
                    list(self.plot_series.values()),
                )
            self.trace_kind = (
                self.snapshot.measurement.measurement_type if self.snapshot else None
            )
            self.plot_series = {}
            self.plot_indices = {}
        self.plot_id = data.measurement_id
        self.plot_revision = data.data_revision
        for s in data.series:
            label, x, y = self.plot_series.setdefault(s.series_id, (s.label, [], []))
            x.extend(s.x_values)
            y.extend(s.currents_ua)
            self.plot_indices[s.series_id] = s.next_index
        render_stamp = (
            self.plot_id,
            self.plot_revision,
            tuple(self.plot_indices.items()),
        )
        if self.pages.currentIndex() == 3 and render_stamp != getattr(
            self, "_run_rendered_stamp", None
        ):
            self._run_rendered_stamp = render_stamp
            current = list(self.plot_series.values())
            if (
                self.overlay.isChecked()
                and self.last_trace
                and self.last_trace[0] == getattr(self, "trace_kind", None)
            ):
                current += [("Previous · " + k, x, y) for k, x, y in self.last_trace[1]]
            self.draw_series(
                current,
                self.snapshot.measurement.measurement_type
                if self.snapshot
                else "chronoamperometry",
                update=not reset,
            )
        self.campaign_page.show_trace()

    def _results(self):
        from ui.qt.results_page import build_results

        build_results(self)

    def change_result_page(self, direction):
        if "results" not in self.pending:
            self.result_offset = max(0, self.result_offset + direction * 50)
            self.refresh_results()

    def refresh_results(self):
        query = self.search.text().strip()
        offset = self.result_offset
        filters = dict(self.filters)

        def ready(runs):
            if (
                query != self.search.text().strip()
                or offset != self.result_offset
                or filters != self.filters
            ):
                self.refresh_results()
                return
            self.show_results(runs)

        self.run(
            "results",
            lambda: projects.page(self.client.experiment, query, offset, filters),
            ready,
        )

    def show_results(self, runs):
        self.next_page.setEnabled(len(runs) > 50)
        self.prev_page.setEnabled(self.result_offset > 0)
        previous = {
            self.result_for_index(i)[1].measurement_id
            for i in self.result_table.selectionModel().selectedRows()
        }
        if getattr(self, "history_measurement_id", None) is not None:
            previous = {self.history_measurement_id}
            self.history_measurement_id = None
        self.result_records = [(run, m) for run in runs[:50] for m in run.measurements]
        from ui.qt.history import result_label

        self.result_model.replace(
            [
                [
                    run.mixture_id,
                    m.measurement_id,
                    result_label(run, m, self.display_date(m.created_at)),
                    m.measurement_type,
                    m.status,
                    self.display_date(m.created_at),
                ]
                for run, m in self.result_records
            ]
        )

        if self.result_records:
            row = next(
                (
                    i
                    for i, (_, m) in enumerate(self.result_records)
                    if m.measurement_id in previous
                ),
                next(
                    (
                        i
                        for i, (_, m) in enumerate(self.result_records)
                        if m.status == "completed"
                    ),
                    0,
                ),
            )
            self.result_table.selectRow(
                self.results_filter.mapFromSource(self.result_model.index(row, 2)).row()
            )

    @staticmethod
    def display_date(value):
        from datetime import datetime

        try:
            return datetime.fromisoformat(value).astimezone().strftime("%d %b %Y %H:%M")
        except ValueError:
            return value

    def filter_results(self, *args):
        self.result_offset = 0
        self.refresh_results()

    def result_for_index(self, index):
        source = self.results_filter.mapToSource(index)
        if not source.isValid():
            raise ValueError("Select a saved measurement first.")
        return self.result_records[source.row()]

    def selected_result(self):
        selection = self.result_table.selectionModel()
        current = selection.currentIndex()
        if selection.isSelected(current):
            return self.result_for_index(current)
        rows = selection.selectedRows()
        if not rows:
            raise ValueError("Select a saved measurement first.")
        return self.result_for_index(rows[0])

    def results_selection_changed(self, *args):
        self.selection_timer.stop()
        self._last_measurement = None
        self.loaded_curves = []
        self.metric_rows = []
        self.metric_groups = {}
        self.result_metric_choice.clear()
        self.objective_model.replace([])
        self.loaded_note.clear()
        self.saved_axes.clear()
        self.saved_axes.set_axis_off()
        self.saved_canvas.draw_idle()
        if self.result_table.selectionModel().hasSelection():
            hint = "Select measurements with compatible axes to compare their curves."
            if self.result_plot_mode.currentIndex() == 1:
                hint = "Select a response and substance to compare."
            self.selection_timer.start()
        elif self.result_records:
            hint = "Select one or more measurements to plot."
        elif self.search.text().strip():
            hint = "No matching measurements. Clear or change the search."
        else:
            hint = "No saved experiment measurements in this workspace."
        self.result_plot_hint.setText(hint)

    def load_selected_results(self):
        self.load_objectives()
        if self.result_plot_mode.currentIndex() == 0:
            self.load_result()
        else:
            self.metric_plot()

    def load_result(self, *args):
        try:
            run, m = self.selected_result()
        except ValueError as error:
            self.message.setText(str(error))
            return
        records = [
            self.result_for_index(index)
            for index in self.result_table.selectionModel().selectedRows()
        ] or [(run, m)]
        if (
            len({item.measurement_type == "chronoamperometry" for _, item in records})
            > 1
        ):
            self.result_plot_hint.setText("Choose curves with the same x-axis units.")
            return
        selection = tuple(item.measurement_id for _, item in records)

        def loaded(values):
            if self.result_plot_mode.currentIndex() != 0:
                return
            current = tuple(
                self.result_for_index(i)[1].measurement_id
                for i in self.result_table.selectionModel().selectedRows()
            )
            if current != selection:
                if current:
                    self.load_result()
                return
            self.show_comparison(values)
            self.comparison_records = records

        self.run(
            "load-result",
            lambda: [
                self.client.experiment.load_saved_experiment_measurement(
                    run=r, measurement=item
                )
                for r, item in records
            ],
            loaded,
        )

    def show_loaded(self, measurement):
        self.result_table.clearSelection()
        self.selection_timer.stop()
        self.show_comparison([measurement])

    def show_comparison(self, measurements):
        self.comparison_records = []
        self.result_plot_mode.setCurrentIndex(0)
        self.mark_peaks.setEnabled(True)
        self._last_measurement = measurements[0]
        self.metric_rows = []
        self.loaded_curves = measurements
        self.result_plot_hint.setText(
            "Showing one measurement. Ctrl/Cmd-click another row to compare."
            if len(measurements) == 1
            else f"Comparing {len(measurements)} measurements."
        )
        series = [
            (f"Curve {i + 1} · {s.label}", s.x_values, s.currents_ua)
            for i, m in enumerate(measurements)
            for s in m.series
        ]
        self.draw_series(series, measurements[0].measurement_type, saved=True)
        self.saved_axes.set_axis_on()
        if self.mark_peaks.isChecked():
            for _, x, y in series:
                if len(y):
                    for i in {
                        max(range(len(y)), key=y.__getitem__),
                        min(range(len(y)), key=y.__getitem__),
                    }:
                        self.saved_axes.annotate(f"{y[i]:.3g} µA", (x[i], y[i]))
            self.saved_canvas.draw_idle()
        conditions = []
        for index in self.result_table.selectionModel().selectedRows():
            _, record = self.result_for_index(index)
            conditions.append(
                f"{record.measurement_name or record.measurement_type} · {self.display_date(record.created_at)}\n"
                + ", ".join(
                    f"{key.replace('_', ' ')}: {value}"
                    for key, value in record.settings.items()
                )
            )
        self.loaded_note.setText(
            "\n\n".join(conditions)
            + "\n\nSource files:\n"
            + "\n".join(
                f"Curve {i + 1}: {m.file_name}" for i, m in enumerate(measurements)
            )
        )

    def metric_plot(self):
        records = [
            self.result_for_index(i)
            for i in self.result_table.selectionModel().selectedRows()
        ]
        if not records:
            self.message.setText("Select the measurement rows to compare.")
            return

        def fetch():
            rows = []
            for run, m in records:
                metrics = self.client.experiment.current_measurement_objectives(
                    measurement_id=m.measurement_id
                )
                concentrations = (
                    self.client.repository.mixture_substance_concentrations(
                        run.mixture_id
                    )
                )
                for c in concentrations:
                    for metric in metrics:
                        rows.append(
                            (
                                c.substance_label,
                                metric.metric_name,
                                metric.unit,
                                metric.analysis_version,
                                c.concentration_mol_l,
                                metric.value,
                                m.measurement_id,
                            )
                        )
            return rows

        def draw(rows):
            if self.result_plot_mode.currentIndex() != 1:
                return
            current = [
                self.result_for_index(i)
                for i in self.result_table.selectionModel().selectedRows()
            ]
            if current != records:
                if current:
                    self.metric_plot()
                return
            groups = {}
            for substance, metric, unit, version, x, y, identifier in rows:
                groups.setdefault(
                    f"{metric} ({unit}, v{version}) vs {substance}", []
                ).append((x, y, identifier))
            if not groups:
                self.result_metric_choice.clear()
                self.metric_groups = {}
                self.metric_rows = []
                self.saved_axes.clear()
                self.saved_axes.set_axis_off()
                self.saved_canvas.draw_idle()
                self.result_plot_hint.setText(
                    "No paired concentrations and objectives for these rows."
                )
                return
            previous = self.result_metric_choice.currentText()
            self.metric_groups = groups
            self.result_metric_choice.blockSignals(True)
            self.result_metric_choice.clear()
            self.result_metric_choice.addItems(sorted(groups))
            self.result_metric_choice.setCurrentIndex(
                max(0, self.result_metric_choice.findText(previous))
            )
            self.result_metric_choice.blockSignals(False)
            self.draw_selected_metric()

        self.run("metric-plot", fetch, draw)

    def draw_selected_metric(self):
        key = self.result_metric_choice.currentText()
        groups = getattr(self, "metric_groups", {})
        if key not in groups:
            return
        self.mark_peaks.setEnabled(False)
        self.result_plot_hint.setText(
            "Showing "
            + key
            + ". Switch Plot to measurement curves to restore the original data."
        )
        self.saved_axes.clear()
        self.saved_axes.set_axis_on()
        self.metric_rows = groups[key]
        self.metric_label = key
        x, y, _ = zip(*self.metric_rows, strict=True)
        self.saved_axes.scatter(x, y)
        self.saved_axes.set_xlabel("Concentration (mol/L)")
        self.saved_axes.set_ylabel(key.split(" vs ")[0])
        self.saved_canvas.draw_idle()
        self.loaded_note.setText(f"{len(x)} selected measurement(s)")

    def export_bundle(self):
        import csv
        import io
        import json
        import os
        import tempfile
        import zipfile
        from pathlib import Path

        metric_view = self.result_plot_mode.currentIndex() == 1
        if (metric_view and not self.metric_rows) or (
            not metric_view and not self._last_measurement
        ):
            self.message.setText("Load curves or plot a concentration series first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export analysis bundle", "analysis.zip", "ZIP (*.zip)"
        )
        if not path:
            return
        destination = Path(path)
        try:
            with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
                archive = Path(temp) / "bundle.zip"
                with zipfile.ZipFile(
                    archive, "w", compression=zipfile.ZIP_DEFLATED
                ) as out:
                    image = io.BytesIO()
                    self.saved_canvas.figure.savefig(image, format="png", dpi=150)
                    out.writestr("figure.png", image.getvalue())
                    stream = io.StringIO(newline="")
                    writer = csv.writer(stream)
                    if metric_view:
                        writer.writerow(
                            ["concentration_mol_l", self.metric_label, "measurement_id"]
                        )
                        writer.writerows(self.metric_rows)
                        metadata: dict[str, Any] = {"analysis": self.metric_label}
                    else:
                        writer.writerow(["session", "series", "x", "current_uA"])
                        metadata = {
                            "sessions": [
                                {
                                    "file": m.file_name,
                                    "method": m.measurement_type,
                                    "points": m.point_count,
                                }
                                for m in self.loaded_curves
                            ]
                        }
                        for m in self.loaded_curves:
                            for series in m.series:
                                writer.writerows(
                                    (m.file_name, series.label, x, y)
                                    for x, y in zip(
                                        series.x_values, series.currents_ua, strict=True
                                    )
                                )
                    out.writestr("data.csv", stream.getvalue())
                    from storage.provenance import provenance

                    selected = [
                        self.result_for_index(i)
                        for i in self.result_table.selectionModel().selectedRows()
                    ]
                    if metric_view:
                        ids = {row[2] for row in self.metric_rows}
                        selected = [
                            (r, m) for r, m in selected if m.measurement_id in ids
                        ]
                    metadata["experiments"] = provenance(self.client.root, selected)
                    metadata["simulation"] = self.client.info["simulation"]
                    metadata["volume_provenance"] = (
                        "Commanded values are not measured delivery"
                    )
                    out.writestr("metadata.json", json.dumps(metadata, indent=2))
                os.replace(archive, destination)
            self.message.setText("Exported analysis bundle.")
        except (OSError, ValueError) as error:
            self.message.setText(str(error))

    def repeat_result(self):
        from ui.qt.history import repeat

        try:
            run, _ = self.selected_result()
            repeat(self, run)
        except (KeyError, ValueError, RuntimeError) as error:
            self.message.setText(str(error))

    def reuse_method(self):
        try:
            run, _ = self.selected_result()
        except ValueError as error:
            self.message.setText(str(error))
            return
        self.run(
            "reuse",
            lambda: self.client.experiment.saved_protocol_for_run(run),
            self.adopt_protocol,
        )

    def adopt_protocol(self, p):
        self.method.adopt(p.measurement_settings)
        self.workflow.setCurrentIndex(p.workflow_kind == "continuous_flow")
        self.count.setValue(p.measurement_count)
        self.inlet_rpm.setValue(p.inlet_aspiration_rpm or p.handling_rpm)
        self.line_rinse.setValue(p.source_line_additional_rinse_volume_ml)
        self.handling.setValue(p.handling_rpm)
        self.approach.setValue(p.approach_rpm)
        self.flow.setValue(p.flow_rpm or 1)
        self.water.setCurrentIndex(self.water.findData(p.water_distribution))
        self.rinse.setValue(p.mixing_rinse_volume_ml)
        self.cycles.setValue(p.mixing_rinse_cycles)
        self.cell_rinse.setValue(p.flow_cell_rinse_through_volume_ml)
        if p.between_measurement_displacement_volume_ml:
            self.displacement.setValue(p.between_measurement_displacement_volume_ml)
        self.invalidate_plan()
        self.go(2)

    def load_objectives(self, *args):
        try:
            _, m = self.selected_result()
        except ValueError:
            return

        def display(items):
            try:
                _, current = self.selected_result()
            except ValueError:
                return
            if current.measurement_id != m.measurement_id:
                self.load_objectives()
                return
            self.objective_model.replace(
                [
                    [
                        i.metric_name,
                        i.value,
                        i.unit,
                        i.standard_error,
                        i.analysis_version,
                    ]
                    for i in items
                ]
            )

        self.run(
            "objectives",
            lambda: self.client.experiment.current_measurement_objectives(
                measurement_id=m.measurement_id
            ),
            display,
        )

    def browse_sessions(self):
        def choose(items):
            if not items:
                self.message.setText("No standalone measurements saved yet.")
                return
            labels = [f"{item.file_name}" for item in items]
            label, ok = QInputDialog.getItem(
                self, "Saved sessions", "Choose a measurement:", labels, 0, False
            )
            if ok:
                self.run(
                    "load-session",
                    lambda: self.client.emstat.load_saved_measurement(file_name=label),
                    self.show_loaded,
                )

        self.run(
            "sessions", lambda: self.client.emstat.list_saved_measurements(), choose
        )

    def export_live(self):
        if not any(len(x) for _, x, _ in self.plot_series.values()):
            self.message.setText("No live points to export.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export displayed live data", "live.csv", "CSV (*.csv)"
        )
        if path:
            series = [
                (label, tuple(x), tuple(y)) for label, x, y in self.plot_series.values()
            ]
            self.write_curve_csv(path, series)

    def export_curve(self):
        if self._last_measurement is None:
            self.message.setText("Load a saved curve before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export loaded curve", "measurement.csv", "CSV (*.csv)"
        )
        if path:
            series = [
                (f"{m.file_name} · {s.label}", s.x_values, s.currents_ua)
                for m in self.loaded_curves
                for s in m.series
            ]
            self.write_curve_csv(path, series)

    def write_curve_csv(self, path, series):
        import csv

        simulation = self.client.info["simulation"]

        def write():
            with atomic_open(path) as stream:
                writer = csv.writer(stream)
                writer.writerow(["series", "x", "current_uA", "simulation"])
                for label, x, y in series:
                    writer.writerows(
                        (label, a, b, simulation) for a, b in zip(x, y, strict=True)
                    )

        self.run(
            "export-csv",
            write,
            lambda _: self.message.setText("Curve exported to " + path),
        )

    def _maintenance(self):
        layout = self.layouts[5]
        self.recovery_note = self.note(layout, "Checking workflow state…")
        wash = self.group("Wash all lines and leave them air-filled", layout)
        self.note(
            wash,
            "After a stop, complete any required recovery inspection. The pump washes the mixing vessel, cell, waste routes and every stock line, then waits for you to move the water inlet.",
        )
        wash.addWidget(self.button("Wash all lines to waste…", self.wash_all_lines))
        wash.addWidget(
            self.button("Air purge only to external waste…", self.purge_only)
        )
        self.purge_button = self.button(
            "Continue with air purge…", self.confirm_air_purge
        )
        self.maintenance_prerequisites = [(self.purge_button, "sources_rinsed")]
        self.purge_button.setEnabled(False)
        wash.addWidget(self.purge_button)
        procedures = (
            (
                "1  Recover liquid",
                "Return recoverable source liquid and clear the cell. Review a plan first: it supplies the maintenance volumes.",
                "Recover source lines",
                self.recover_lines,
                None,
            ),
            (
                "2  Rinse recovered lines",
                "Wash the recovered source tubing with water. Available only after source recovery; the engine checks the required state.",
                "Rinse lines",
                lambda: self.call("experiment", "rinse_recovered_source_lines"),
                "sources_recovered",
            ),
            (
                "3  Empty with air",
                "Clear liquid from maintained lines using air after rinsing. Inspect the apparatus before its next use.",
                "Empty maintained lines",
                self.confirm_air_purge,
                "sources_rinsed",
            ),
        )
        for title, description, action, callback, prerequisite in procedures:
            group = self.group(title, layout)
            self.note(group, description)
            button = self.button(action, callback)
            group.addWidget(button)
            if prerequisite:
                button.setEnabled(False)
                self.maintenance_prerequisites.append((button, prerequisite))
        recovery = self.group("After an interruption", layout)
        self.recovery_group = cast(QWidget, recovery.parentWidget())
        layout.insertWidget(2, self.recovery_group)
        self.recovery_detail = self.note(recovery, "")
        if self.client.info["simulation"]:
            recovery.addWidget(
                self.button(
                    "Reset stopped simulation", self.reset_simulation, primary=True
                )
            )
        else:
            recovery.addWidget(
                self.button(
                    "Record completed recovery inspection…",
                    self.acknowledge_recovery,
                    primary=True,
                )
            )
            recovery.addWidget(
                self.button(
                    "Restart measurement worker…", self.recover_worker, control=True
                )
            )
        layout.addWidget(self.button("Re-prime sources", self.reprime_sources))
        layout.addStretch()

    def recovery_done(self, _):
        self.stop_notice.hide()
        self.invalidate_plan()
        self.reload_sources()
        self.poll()
        self.message.setText(
            "Check the source lines and review a new plan before running."
        )

    def reset_simulation(self):
        if (
            QMessageBox.question(
                self,
                "Reset simulation",
                "Discard the unfinished simulated sample and reset virtual lines to air? Saved measurements stay available.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.call("engine", "reset_stopped_simulation", callback=self.recovery_done)

    def purge_only(self):
        rpm = self.handling.value()
        if (
            QMessageBox.question(
                self,
                "Confirm air purge without washing",
                f"Air only at {rpm} RPM. Inspect the stopped devices and empty the syringe. "
                "Remove ALL stock, water and mixing-vessel tube ends from their containers and secure them above external waste. "
                "Route cell effluent and pump outlets to waste. Verify every route permits air, pressure and the selected speed. "
                "Residue may remain. Start only after these checks?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.call(
                "experiment",
                "wash_all_lines",
                {
                    "rpm": rpm,
                    "water_primed": False,
                    "air_only": True,
                    "all_tips_over_waste": True,
                },
                callback=lambda _: self.reload_sources(),
            )

    def wash_all_lines(self):
        ports = (
            ", ".join(
                f"{p.number} ({p.label})"
                for p in self.plumbing.liquid_sources
                if p != self.plumbing.water
            )
            or "none"
        )
        prompt = QMessageBox(self)
        rpm = self.handling.value()
        from fluidics.runze_fluidics import cell_wash_volume_ml

        try:
            displacement = cell_wash_volume_ml(self.plumbing)
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        prompt.setWindowTitle("Prepare all lines for washing")
        prompt.setText(
            f"Wash and final air purge: {rpm} RPM. Cell air purge after common line conditioning {displacement:.3f} mL. Check the effluent for residual water. Secure stock tube ends above waste: {ports}. Place the water inlet in clean rinse water."
        )
        prompt.setInformativeText(
            "Confirm the mixing vessel and syringe are empty, the common line, vessel line and syringe outlet are air-filled, the outlet can draw air, and the cell permits air. Route all effluents to waste. Select the inspected water line condition to start."
        )
        wet = prompt.addButton(
            "Wash · water line primed", QMessageBox.ButtonRole.AcceptRole
        )
        dry = prompt.addButton(
            "Prime water line and wash", QMessageBox.ButtonRole.AcceptRole
        )
        cancel = prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.setDefaultButton(cancel)
        prompt.exec()
        if prompt.clickedButton() in (wet, dry):
            self.call(
                "experiment",
                "wash_all_lines",
                {"water_primed": prompt.clickedButton() == wet, "rpm": rpm},
                callback=lambda _: self.confirm_air_purge(),
            )

    def confirm_air_purge(self):
        if (
            QMessageBox.question(
                self,
                "Move the water inlet before purging",
                "Remove the water inlet from the rinse water. Secure it and all stock tube ends above waste. Start the automatic air purge? You can resume this step from Maintenance.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.call("experiment", "air_empty_maintained_source_lines")

    def reprime_sources(self):
        self.run(
            "maintenance-plan",
            lambda: self.client.experiment.maintenance_plan,
            lambda plan: (
                self.call(
                    "experiment", "prime_required_sources", {"rpm": plan.handling_rpm}
                )
                if plan
                else self.message.setText(
                    "Load/review an experiment and run its normal priming stage first. After an interrupted physical transfer, complete recovery and verify source-line states before re-priming."
                )
            ),
        )

    def recover_lines(self):
        self.run(
            "active-plan",
            lambda: self.client.experiment.maintenance_plan,
            lambda plan: (
                self.call(
                    "experiment",
                    "recover_source_lines_and_clear_flow_cell",
                    {"plan": plan},
                )
                if plan
                else self.message.setText(
                    "Review a plan first to specify maintenance volumes."
                )
            ),
        )

    def acknowledge_recovery(self):
        if (
            QMessageBox.question(
                self,
                "Verify recovery",
                "Have you inspected the syringe, selector routing, source lines, vessel and cell, and completed the required recovery?",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.call(
                "experiment",
                "acknowledge_experiment_recovery",
                callback=self.recovery_done,
            )

    def recover_worker(self):
        if (
            QMessageBox.question(
                self,
                "Verify measurement device stopped",
                "Verify the measurement device has stopped physically. Restarting its software worker cannot guarantee the instrument is stopped. Continue?",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.call("engine", "recover_instrument", {"verified_stopped": True})

    def _manual(self):
        outer = self.layouts[6]
        # The reviewed-stage controls are constructed by the experiment builder.
        stage_item = outer.takeAt(1)
        stages = stage_item.widget() if stage_item else None
        tabs = self.manual_tabs = QTabWidget()
        outer.addWidget(tabs, 1)
        pump_page = QWidget()
        layout = QVBoxLayout(pump_page)
        tabs.addTab(pump_page, "Pump and valve")
        stage_page = QWidget()
        stage_layout = QVBoxLayout(stage_page)
        if stages:
            stage_layout.addWidget(stages)
        stage_layout.addStretch()
        self.note(
            layout,
            "Manual actions can invalidate the prepared mixture and source line state. Use these controls for commissioning and troubleshooting.",
        )
        group = self.group("Syringe controls", layout)
        pump_group = group
        form = QFormLayout()
        group.addLayout(form)
        self.manual_report = self.note(group, "Checking pump status…")
        group.addWidget(
            self.button(
                "Refresh pump report", lambda: self.call("runze", "refresh_status")
            )
        )
        self.manual_volume = number(0.5, 0.001, 5, 4, " mL")
        self.manual_rpm = integer(
            10, SY01B_MIN_DYNAMIC_SPEED_RPM, SY01B_MAX_DYNAMIC_SPEED_RPM
        )
        self.manual_port = QComboBox()
        self.manual_port.addItems(["inlet", "outlet"])
        form.addRow("Volume", self.manual_volume)
        form.addRow("Speed (RPM)", self.manual_rpm)
        form.addRow("Syringe valve route", self.manual_port)
        group.addWidget(
            self.button(
                "Aspirate into syringe",
                lambda: self.call(
                    "runze",
                    "aspirate",
                    {
                        "volume_ml": self.manual_volume.value(),
                        "rpm": self.manual_rpm.value(),
                        "source": self.manual_port.currentText(),
                    },
                ),
            )
        )
        group.addWidget(
            self.button(
                "Dispense from syringe",
                lambda: self.call(
                    "runze",
                    "dispense",
                    {
                        "volume_ml": self.manual_volume.value(),
                        "rpm": self.manual_rpm.value(),
                        "destination": self.manual_port.currentText(),
                    },
                ),
            )
        )
        group.addWidget(
            self.button(
                "Empty syringe to selected route",
                lambda: self.call(
                    "runze",
                    "empty_syringe",
                    {
                        "rpm": self.manual_rpm.value(),
                        "destination": self.manual_port.currentText(),
                    },
                ),
            )
        )
        self.selector_port = QComboBox()
        for p in self.plumbing.selector_ports:
            self.selector_port.addItem(f"{p.label} (port {p.number})", p.number)
        form.addRow("Selector destination", self.selector_port)
        group.addWidget(
            self.button(
                "Move selector to chosen port",
                lambda: self.call(
                    "runze",
                    "move_selector_to_port",
                    {"port": self.selector_port.currentData()},
                ),
            )
        )
        group.addWidget(
            self.button(
                "Initialize syringe", lambda: self.call("runze", "reset_syringe")
            )
        )
        group.addWidget(
            self.button(
                "Home selector", lambda: self.call("runze", "reset_selector_to_home")
            )
        )
        self.manual_preview = self.note(layout, "")

        def preview():
            self.manual_preview.setText(
                f"Command preview: {self.manual_volume.value():g} mL through syringe {self.manual_port.currentText()} at {self.manual_rpm.value()} RPM. Selector choice: {self.selector_port.currentText()}. Move the selector explicitly before transferring; this selection alone does not move it."
            )

        for field in (self.manual_volume, self.manual_rpm):
            field.valueChanged.connect(preview)
        self.manual_port.currentIndexChanged.connect(preview)
        self.selector_port.currentIndexChanged.connect(preview)
        preview()
        controls = []
        for i in reversed(range(pump_group.count())):
            item = pump_group.itemAt(i)
            if item and isinstance(item.widget(), QPushButton):
                widget = item.widget()
                pump_group.removeItem(item)
                controls.insert(0, widget)
        grid = QGridLayout()
        pump_group.addLayout(grid)
        for i, button in enumerate(controls):
            grid.addWidget(button, i // 2, i % 2)
        layout.addStretch()
        measure_page = QWidget()
        layout = QVBoxLayout(measure_page)
        tabs.addTab(measure_page, "Measurement")
        tabs.addTab(stage_page, "Reviewed stages")
        group = self.group("Standalone electrochemical measurement", layout)
        self.manual_method = MethodEditor()
        group.addWidget(self.manual_method)
        group.addWidget(
            self.button("Measure without experiment fluidics", self.manual_measure)
        )
        layout.addStretch()

    def manual_measure(self):
        settings = self.manual_method.settings()
        index = self.manual_method.kind.currentIndex()
        name = [
            "measure_chronoamperometry",
            "measure_cyclic_voltammetry",
            "measure_linear_sweep_voltammetry",
        ][index]
        self.go(3)
        self.call(
            "emstat", name, {"settings": settings}, lambda _: self.refresh_results()
        )

    def _help(self):
        layout = self.layouts[7]
        search = QLineEdit()
        search.setPlaceholderText("Search help: tubes, templates, pause, volume…")
        search.setAccessibleName("Search help")
        layout.addWidget(search)
        topics = []
        for title, text in [
            (
                "First experiment",
                "Connect both instruments. Record stock concentrations and assign bottles to ports. Inspect and confirm line contents. Save sources. Choose a method and recipe fractions. Review the plan, then start the queue. The engine primes, prepares, measures and cleans automatically.",
            ),
            (
                "Pause and stop",
                "Pause finishes the current experiment stage and preserves a resumable queue. Stop requests an immediate hardware abort; it can leave liquid partway through a transfer. Inspect and recover before continuing. Closing during a run detaches the UI and requests a stage-boundary pause.",
            ),
            (
                "Keyboard navigation",
                "Open Navigate for shortcuts. Use Ctrl (Command on Mac) with 1–6 for the sidebar pages, 7 for Autonomous, 8 for Manual controls, F for Results search, S for the current design and B for the sidebar. F1 opens Help.",
            ),
            (
                "Projects, drafts and methods",
                "Design saves a working draft after edits. Use Project to save named snapshots with researcher and notes. A template reuses a complete batch. A saved method reuses only acquisition conditions. Check bottle assignments and waste capacity each time.",
            ),
            (
                "Review and report",
                "Select measurements together in Results, wait for the curves, then choose Compare and report. Exclusions affect comparisons only. CSV includes all selected raw curves. The HTML report contains notes and experimental metadata.",
            ),
            ("Volume definitions and calibration", VOLUME_GUIDE),
            (
                "Volume accuracy",
                "Requested volumes describe the recipe. Commanded volumes describe rounded syringe steps, not measured delivery. Tubing dead volume, bubbles, leaks, viscosity, valve condition and calibration still affect delivered amounts. The provisional 0.05 mL minimum stroke is a configuration safeguard, not a verified accuracy limit.",
            ),
            (
                "Simulation",
                "Simulation exercises the production workflow with synthetic curves and no hardware. Its sessions are generated data. Use a separate data folder; never treat simulated results as experimental measurements.",
            ),
            (
                "Connection troubleshooting",
                "Choose the serial device path, such as /dev/cu.usbserial…, rather than a Windows COM number on macOS. Real PalmSens measurements require the compatible .NET runtime. The SDK runs in an isolated worker, so startup and UI operation do not require loading .NET.",
            ),
            (
                "Optimization",
                "Review a recipe with variable stocks, then choose Suggest next mixture. Search for higher mean scan maximum current or explore poorly sampled compositions. Accept a suggestion to add it to the draft for delivery review.",
            ),
        ]:
            group = self.group(title, layout)
            self.note(group, text)
            topics.append((group.parentWidget(), (title + " " + text).lower()))
        self.note(
            layout,
            "Protocol icon key — hover over an icon for its meaning. Only applicable steps appear in a reviewed recipe; the live timeline records actual substeps.",
        )
        layout.addWidget(ProtocolLegend())
        for title, text in (
            (
                "Recipe percentages and tubes",
                "Fill remaining mixture volume means water supplies the remaining percentage. Set percentage per mixture lets each queue row differ. Tube contents means what is inside the bottle-to-selector tube; inspection records state without moving any liquid.",
            ),
            (
                "Templates and repeats",
                "Templates save a complete batch and its method/cleaning settings. Physical readiness and bottle volumes are not copied. Duplicate makes a fresh preparation; measurements per preparation reuse the same prepared mixture.",
            ),
            (
                "Transfer and cleaning settings",
                "Transfer speed controls liquid movement outside measurement. Cell loading speed controls approach to the cell. Fresh mixture between measurements replaces cell contents between stopped-flow acquisitions. RPM is a pump setting, not a sensor-measured flow rate. Extra source rinse and vessel/cell rinses consume additional water.",
            ),
        ):
            group = self.group(title, layout)
            self.note(group, text)
            topics.append((group.parentWidget(), (title + " " + text).lower()))
        search.textChanged.connect(
            lambda value: [
                widget.setVisible(value.lower() in text) for widget, text in topics
            ]
        )
        self.note(layout, "Data folder: " + str(self.client.root))
        layout.addStretch()

    def reconnect(self):
        from engine.process import EngineClient

        client = self.client

        def connect():
            client.detach()
            return EngineClient(client.root, simulate=client.info["simulation"])

        def connected(client):
            self.client = client
            self.plans = ()
            self.event_cursor = 0
            self.event_history.clear()
            self.event_log.clear()
            self.stroke_context = None
            self.plot_id = None
            self.plot_revision = None
            self.plot_indices.clear()
            self.plot_series.clear()
            self.draw_series([])
            self.reload_sources()
            self.refresh_results()
            self.poll()

        self.run("reconnect", connect, connected)

    def poll(self):
        if self.client._closed:
            return
        self.run("snapshot", lambda: self.client.engine.snapshot(), self.show_snapshot)

    def show_snapshot(self, s):
        self.reconnect_button.hide()
        self.snapshot = s
        monitor.update(self, s)
        if self.pages.currentIndex() == 3:
            self.apparatus.show_snapshot(s)
            self.protocol_live.show_steps(s.protocol_steps)
        e = s.experiment
        self.status.setText(workflow.status(s))
        self.state_details.setText(
            f"Pump: {'connected' if s.runze_connected else 'disconnected'} • Measurement: {'connected' if s.emstat_connected else 'disconnected'}\nWorkflow: {e.workflow_phase} • Queue: {e.manual_play_state} • Stage: {e.manual_play_next_stage or 'none'}"
        )
        if e.workflow_phase == "recovery_required":
            page, action, hint = (
                5,
                "Inspect recovery",
                "Check the instruments and liquid state before continuing.",
            )
        elif s.busy or e.manual_play_state == "paused":
            page, action, hint = (
                (8, "Review paused campaign", "Resume or finish the campaign.")
                if self.campaign_page.state
                and self.campaign_page.state["status"] == "paused"
                else (2, "Review paused queue", "Resume the queue when ready.")
                if e.manual_play_state == "paused"
                else (
                    3,
                    "Watch experiment",
                    "Follow instrument commands and the live measurement.",
                )
            )
        elif not (s.runze_connected and s.emstat_connected):
            page, action, hint = (
                1,
                "Set up instruments",
                "Connect the pump and EmStat and check the source assignments.",
            )
        else:
            page, action, hint = (
                2,
                "Plan an experiment",
                "Choose a measurement and review the liquid delivery plan.",
            )
        self.next_tab = 1
        data = self.calibration_page.data or {}
        enabled = (
            [x for x in self.configuration.entries if x.enabled]
            if self.configuration
            else []
        )
        unknown = [
            str(p.selector_port)
            for p in e.priming
            if p.status == "unknown"
            and any(x.selector_port == p.selector_port for x in enabled)
        ]
        amounts = getattr(self, "allowances", {})
        inventory = " · ".join(
            f"Port {x.selector_port} "
            + (
                f"{amounts[x.source_stock_id]:g} mL"
                if x.source_stock_id in amounts
                else "untracked"
            )
            for x in enabled
        )
        evidence = data.get("active_evidence") or {}
        self.health.setText(
            f"{len(self.plumbing.selector_ports)} ports assigned · "
            + (
                "Inspect lines " + ", ".join(unknown)
                if unknown
                else "No unknown enabled lines"
            )
            + " · "
            + (
                "Waste space unchecked"
                if not self.free_waste.value()
                else f"Waste space entered {self.free_waste.value():g} mL"
            )
            + "\nSyringe "
            + str(data.get("active_capacity_ml", "—"))
            + " mL · "
            + (
                "Verified " + str(evidence["verified_at"])[:10]
                if evidence.get("verified_at")
                else "No verification recorded"
            )
            + "\nRecipe allowances · "
            + inventory
        )
        if s.simulation:
            self.connect_demo.setVisible(not (s.runze_connected and s.emstat_connected))
            self.examples.setVisible(
                not s.busy
                and e.workflow_phase in {"ready", "complete", "inactive"}
                and not data.get("restore_required")
            )
        if (
            not s.busy
            and e.manual_play_state == "inactive"
            and e.workflow_phase != "recovery_required"
        ):
            if data.get("restore_required"):
                page, action, hint, self.next_tab = (
                    1,
                    "Continue calibration",
                    "Finish the water path before planning.",
                    3,
                )
            elif (
                page == 1
                and s.simulation
                and not s.runze_connected
                and not s.emstat_connected
            ):
                page, action, hint = (
                    -1,
                    "Run a practice experiment",
                    "Load the water blank and review it before starting.",
                )
            elif page == 2 and (self.dirty or unknown):
                page, action, hint, self.next_tab = (
                    1,
                    "Check bottles",
                    "Save assignments and inspect unknown lines.",
                    0,
                )
            elif page == 2 and e.workflow_phase not in {
                "ready",
                "complete",
                "inactive",
            }:
                page, action, hint = (
                    5,
                    "Review maintenance",
                    "Finish the current operation before starting another.",
                )
        self.next_page_index = page
        self.continue_button.setText(action)
        self.continue_button.setAccessibleName(action)
        self.next_step.setText(hint)
        self.recovery_group.setVisible(
            e.workflow_phase == "recovery_required"
            or bool(s.error)
            or self.stop_notice.isVisible()
        )
        last = s.protocol_steps[-1] if s.protocol_steps else None
        self.recovery_detail.setText(
            "Last command · "
            + str(getattr(last, "title", None) or getattr(last, "stage", "Unknown"))
            + " · Check Results for saved data. "
            + (
                "Reset to discard the unfinished virtual sample."
                if s.simulation
                else "Liquid locations are uncertain. Verify the actual stop, syringe, selector, lines, vessel and cell before acknowledging recovery."
            )
        )
        self.recovery_note.setText(
            f"{e.workflow_phase.replace('_', ' ').capitalize()} · Line maintenance {e.line_maintenance_phase.replace('_', ' ')}. "
            + (e.error_message or s.error or "")
        )
        self.live_status.setText(
            "Recovery required · Measurement history in Results"
            if e.workflow_phase == "recovery_required"
            else f"{e.operation or s.operation or 'Ready'} · "
            + (
                f"{s.measurement.state.capitalize()} · {s.measurement.point_count} points"
                if s.measurement.point_count
                else "Waiting for measurement"
                if s.busy
                else "No trace yet"
            )
        )
        self.update_buttons()
        if self.pages.currentIndex() == 1 and self.lab_tabs.currentIndex() == 2:
            self.lab_view.show_snapshot(s)
        if s.measurement.measurement_id and (
            self.pages.currentIndex() == 3 or self.campaign_page.live_visible()
        ):
            kwargs = dict(
                measurement_id=self.plot_id,
                data_revision=self.plot_revision,
                start_indices=dict(self.plot_indices),
            )
            self.run(
                "live-points",
                lambda: self.client.emstat.data_since(**kwargs),
                self.show_points,
            )
        self.queue_progress.setVisible(e.manual_play_plan_index is not None)
        if e.manual_play_plan_index is not None:
            self.queue_progress.setRange(0, e.manual_play_plan_count)
            self.queue_progress.setValue(e.manual_play_plan_index - 1)
            self.queue_progress.setFormat(
                f"{e.manual_play_plan_index - 1} of {e.manual_play_plan_count} experiments completed"
            )

        import time

        index = e.manual_play_plan_index
        now = time.monotonic()
        if (
            index is None
            or e.manual_play_state != "running"
            or e.workflow_phase == "recovery_required"
        ):
            self._queue_timing = None
        elif self._queue_timing is None or index < self._queue_timing[0]:
            self._queue_timing = (index, now, index, now)
        elif index > self._queue_timing[0]:
            first, started, previous, boundary = self._queue_timing
            if index != previous:
                boundary = now
                self._queue_timing = (first, started, index, boundary)
            estimate = (
                (boundary - started)
                / (index - first)
                * (e.manual_play_plan_count - index + 1)
            )
            self.status.setText(
                self.status.text()
                + f" · about {max(1, round(estimate / 60))} min left at observed pace"
            )
        self.timer.setInterval(300 if s.busy else 1000)
        self.run(
            "events",
            lambda: self.client.engine.events_since(self.event_cursor),
            self.show_events,
        )

    def visible_events(self, batch):
        return [
            f"{kind}: {message}"
            for kind, message in batch
            if not self.event_filter.currentIndex()
            or kind in {"failed", "abort", "error"}
        ]

    def filter_events(self):
        self.event_log.setPlainText("\n".join(self.visible_events(self.event_history)))

    def show_events(self, events):
        self.event_cursor, batch = events
        if batch:
            bar = self.event_log.verticalScrollBar()
            position = bar.value()
            follow = position == bar.maximum()
            self.event_history = (self.event_history + list(batch))[-500:]
            lines = self.visible_events(batch)
            if lines:
                self.event_log.appendPlainText("\n".join(lines))
            if not follow:
                bar.setValue(position)

    def update_buttons(self):
        if hasattr(self, "calibration_page"):
            self.calibration_page.update_controls()
        if self.snapshot is None:
            return
        s = self.snapshot
        e = s.experiment
        pending_command = any(
            k.startswith("command-") or k in {"estimate-plan", "switch-workspace"}
            for k in self.pending
        )
        for b in self.action_buttons:
            b.setEnabled(not s.busy and not pending_command)
        for button, phase in self.maintenance_prerequisites:
            button.setEnabled(
                not s.busy
                and not pending_command
                and s.runze_connected
                and e.workflow_phase != "recovery_required"
                and e.line_maintenance_phase == phase
            )
        self.resume.setVisible(e.manual_play_state == "paused")
        self.discard.setVisible(e.manual_play_state == "paused")
        self.pause.setEnabled(s.busy and e.manual_play_state != "pause_requested")
        self.pause.setText(
            "Pause requested" if e.manual_play_state == "pause_requested" else "Pause"
        )
        self.pause.setToolTip(
            "Finish the current stage, then preserve the queue for resuming."
        )
        self.stop.setEnabled(s.busy or s.runze_connected or s.emstat_connected)
        self.start.setEnabled(
            bool(self.plans)
            and not pending_command
            and not self.dirty
            and not s.busy
            and s.runze_connected
            and s.emstat_connected
            and e.workflow_phase != "recovery_required"
            and e.manual_play_state == "inactive"
        )
        campaign = self.campaign_page.state
        paused_bo = bool(campaign and campaign["status"] == "paused")
        self.resume.setEnabled(
            not s.busy and e.manual_play_state == "paused" and not paused_bo
        )
        self.discard.setEnabled(
            not s.busy and e.manual_play_state == "paused" and not paused_bo
        )
        self.plan_button.setEnabled(
            e.workflow_phase != "recovery_required"
            and e.manual_play_state == "inactive"
            and not s.busy
            and not pending_command
            and not self.dirty
            and s.runze_connected
            and s.emstat_connected
        )

    def stop_instruments(self):
        self.stop_notice.setText("Waiting for instrument stop responses…")
        self.stop_notice.show()

        def stopped(result):
            details = list(result.errors)
            if result.runze_stop_requested:
                details.append("Runze cancellation requested")
            if result.emstat_abort_requested:
                details.append("EmStat abort requested")
            self.stop_notice.setText(
                ". ".join(details or ["Stop latched. No device motion acknowledged"])
                + ". Verify physical stop and inspect lines before recovery."
            )
            if self.client.info["simulation"]:
                self.stop_notice.setText(
                    "Simulation interrupted · Reset the virtual sample in Maintenance."
                    if not result.errors
                    else ". ".join(result.errors)
                )
            self.invalidate_plan()
            self.complete_panel.hide()
            self.refresh_results()
            self.go(5)

        self.run(
            "command-abort",
            lambda: self.client.request("call", "engine", "abort").result(timeout=8),
            stopped,
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "brand"):
            self.brand.setVisible(self.width() >= 955)
        if hasattr(self, "navigation"):
            narrow = self.width() < 990
            if narrow != getattr(self, "narrow", None):
                self.narrow = narrow
                visible = not narrow and bool(
                    self.settings.value("sidebarVisible", True, type=bool)
                )
                self.navigation.setVisible(visible)
                self.sidebar_toggle.setText(
                    "Hide sidebar" if visible else "Show sidebar"
                )
        if hasattr(self, "live_split"):
            self.live_split.setOrientation(
                Qt.Orientation.Horizontal
                if self.width() >= 1340
                else Qt.Orientation.Vertical
            )
        if hasattr(self, "protocol_columns"):
            self.protocol_columns.setDirection(
                QBoxLayout.Direction.TopToBottom
                if self.width() < 1200
                else QBoxLayout.Direction.LeftToRight
            )

    def closeEvent(self, event):
        if getattr(self, "_closed_ready", False):
            event.accept()
            return
        event.ignore()
        if "close" in self.pending:
            return
        if self.snapshot and self.snapshot.busy:
            if (
                QMessageBox.question(
                    self,
                    "Pause and detach",
                    "Request a pause after the current stage and close this window? The engine stays running so you can reconnect.",
                )
                != QMessageBox.StandardButton.Yes
            ):
                return

            def close():
                self.client.engine.request_pause()
                self.client.detach()
        else:
            close = self.client.close
        self.timer.stop()
        self.campaign_page.timer.stop()
        self.reconnect_button.hide()
        if self.drafts.timer.isActive():
            self.drafts.save()
        self.settings.setValue("geometry", self.saveGeometry())

        def done(_):
            self._closed_ready = True
            self.close()

        self.run("close", close, done)
