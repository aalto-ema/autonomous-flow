import threading

from PySide6.QtCore import QAbstractTableModel, QObject, QSize, Qt, Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLayout,
    QListView,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from palmsens.emstat4s import (
    ChronoamperometrySettings,
    CyclicVoltammetrySettings,
    LinearSweepVoltammetrySettings,
)


def stock_display_name(stock):
    return f"{stock.batch_name} · {stock.label}" if stock.batch_name else stock.label


class TaskFailure(str):
    """Keep the original message usable by Qt labels and carry the engine code."""

    code: str
    detail: str

    def __new__(cls, error):
        result = super().__new__(cls, str(error))
        result.code = getattr(error, "code", type(error).__name__)
        result.detail = getattr(error, "detail", str(error))
        return result


class Tasks(QObject):
    finished = Signal(str, object, object)

    def run(self, key, function):
        def work():
            try:
                self.finished.emit(key, function(), None)
            except BaseException as error:
                self.finished.emit(key, None, TaskFailure(error))

        threading.Thread(target=work, name=f"ui-{key}", daemon=True).start()


class ChoiceBox(QComboBox):
    """Readable popup width without forcing the closed form to expand."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setView(QListView())
        self.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.setMinimumContentsLength(12)
        self.currentTextChanged.connect(self.setToolTip)

    def showPopup(self):
        metrics = self.fontMetrics()
        width = (
            max(
                (
                    metrics.horizontalAdvance(self.itemText(i))
                    for i in range(self.count())
                ),
                default=120,
            )
            + 60
        )
        screen = self.screen()
        self.view().setMinimumWidth(
            min(max(self.width(), width), screen.availableGeometry().width() - 40)
        )
        super().showPopup()


class NumericInput(QDoubleSpinBox):
    """Direct numeric entry with a stable text area under native Qt styles."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.lineEdit().setGeometry(self.rect().adjusted(10, 4, -10, -4))

    def showEvent(self, event):
        super().showEvent(event)
        self.lineEdit().setGeometry(self.rect().adjusted(10, 4, -10, -4))


class IntegerInput(QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.lineEdit().setGeometry(self.rect().adjusted(10, 4, -10, -4))

    def showEvent(self, event):
        super().showEvent(event)
        self.lineEdit().setGeometry(self.rect().adjusted(10, 4, -10, -4))


def number(value, minimum: float = 0, maximum: float = 10000, decimals=4, suffix=""):
    widget = NumericInput()
    widget.setRange(minimum, maximum)
    widget.setDecimals(decimals)
    widget.setValue(value)
    widget.setSuffix(suffix)
    widget.setKeyboardTracking(False)
    widget.setMinimumWidth(120)
    widget.setMaximumWidth(210)
    widget.lineEdit().setStyleSheet(
        "border: none; padding: 0px; min-height: 0px; background: transparent;"
    )
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    return widget


def integer(value, minimum=1, maximum=1000):
    widget = IntegerInput()
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    widget.setKeyboardTracking(False)
    widget.setMinimumWidth(120)
    widget.setMaximumWidth(210)
    widget.lineEdit().setStyleSheet(
        "border: none; padding: 0px; min-height: 0px; background: transparent;"
    )
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    return widget


class CurrentPageTabs(QTabWidget):
    """Let short pages shrink instead of inheriting the longest tab's height."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(lambda _: self.updateGeometry())
        layout = self.layout()
        if layout:
            layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        stack = self.findChild(QStackedWidget)
        if stack:
            stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def sizeHint(self):
        page = self.currentWidget()
        size = page.sizeHint() if page else QSize(0, 0)
        return QSize(
            max(size.width(), self.tabBar().sizeHint().width()),
            size.height() + self.tabBar().sizeHint().height() + 8,
        )

    def minimumSizeHint(self):
        page = self.currentWidget()
        size = page.minimumSizeHint() if page else QSize(0, 0)
        return QSize(
            size.width() + 12, size.height() + self.tabBar().sizeHint().height() + 8
        )


class CurrentPageStack(QStackedWidget):
    """Use the selected method's natural height, including theme metrics."""

    def sizeHint(self):
        page = self.currentWidget()
        return page.sizeHint() if page else super().sizeHint()

    def minimumSizeHint(self):
        page = self.currentWidget()
        return page.minimumSizeHint() if page else super().minimumSizeHint()


class MethodEditor(QWidget):
    changed = Signal()
    definitions = (
        (
            "Chronoamperometry",
            ChronoamperometrySettings,
            [
                ("potential_v", "Applied potential", 0.5, -10, 10, " V"),
                ("interval_time_s", "Sample interval", 0.1, 0.0001, 1000, " s"),
                ("run_time_s", "Measurement duration", 5, 0.01, 86400, " s"),
                (
                    "equilibration_time_s",
                    "Equilibration before measurement",
                    0,
                    0,
                    86400,
                    " s",
                ),
            ],
        ),
        (
            "Cyclic voltammetry",
            CyclicVoltammetrySettings,
            [
                ("begin_potential_v", "Starting potential", 0, -10, 10, " V"),
                ("vertex1_potential_v", "First turning potential", 0.5, -10, 10, " V"),
                (
                    "vertex2_potential_v",
                    "Second turning potential",
                    -0.5,
                    -10,
                    10,
                    " V",
                ),
                ("step_potential_v", "Potential step", 0.01, 0.0001, 10, " V"),
                ("scan_rate_v_per_s", "Scan rate", 0.1, 0.0001, 100, " V/s"),
                ("scan_count", "Number of scans", 3, 1, 1000, ""),
                ("equilibration_time_s", "Equilibration", 0, 0, 86400, " s"),
            ],
        ),
        (
            "Linear sweep voltammetry",
            LinearSweepVoltammetrySettings,
            [
                ("begin_potential_v", "Starting potential", 0, -10, 10, " V"),
                ("end_potential_v", "Ending potential", 1, -10, 10, " V"),
                ("step_potential_v", "Potential step", 0.01, 0.0001, 10, " V"),
                ("scan_rate_v_per_s", "Scan rate", 0.1, 0.0001, 100, " V/s"),
                ("sweep_count", "Number of sweeps", 1, 1, 1000, ""),
                ("equilibration_time_s", "Equilibration", 0, 0, 86400, " s"),
            ],
        ),
    )

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.kind = ChoiceBox()
        self.kind.addItems([d[0] for d in self.definitions])
        layout.addWidget(self.kind)
        self.pages = CurrentPageStack()
        self.pages.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self.inputs = []
        layout.addWidget(self.pages)
        for _label, _cls, fields in self.definitions:
            page = QWidget()
            form = QFormLayout(page)
            form.setVerticalSpacing(10)
            form.setFieldGrowthPolicy(
                QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint
            )
            values = {}
            for key, title, value, minimum, maximum, suffix in fields + [
                (
                    "conditioning_potential_v",
                    "Pre-measurement pulse potential",
                    0,
                    -10,
                    10,
                    " V",
                ),
                ("conditioning_time_s", "Pulse duration (0 = off)", 0, 0, 3600, " s"),
            ]:
                widget = (
                    integer(value, minimum, maximum)
                    if key.endswith("_count")
                    else number(value, minimum, maximum, 4, suffix)
                )
                widget.setObjectName(key)
                widget.setAccessibleName(title + suffix)
                widget.setToolTip(title + suffix)
                widget.valueChanged.connect(lambda _: self.changed.emit())
                values[key] = widget
                form.addRow(title, widget)
            self.inputs.append(values)
            self.pages.addWidget(page)
        self.kind.currentIndexChanged.connect(self.pages.setCurrentIndex)
        self.kind.currentIndexChanged.connect(lambda _: self.changed.emit())

        self.kind.currentIndexChanged.connect(self.pages.updateGeometry)

    def settings(self):
        index = self.kind.currentIndex()
        return self.definitions[index][1](
            **{key: w.value() for key, w in self.inputs[index].items()}
        )

    def adopt(self, settings):
        for index, (_, cls, _) in enumerate(self.definitions):
            if isinstance(settings, cls):
                self.kind.setCurrentIndex(index)
                for key, w in self.inputs[index].items():
                    w.setValue(getattr(settings, key))
                return


class RowsModel(QAbstractTableModel):
    def __init__(self, headers):
        super().__init__()
        self.headers = headers
        self.rows = []

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(self.headers)

    def data(self, index, role: int = Qt.ItemDataRole.DisplayRole):
        if (
            role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole)
            and index.isValid()
        ):
            return str(self.rows[index.row()][index.column()])

    def headerData(self, section, orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                self.headers[section]
                if orientation == Qt.Orientation.Horizontal
                else str(section + 1)
            )

    def replace(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()


def table(headers):
    view = QTableView()
    model = RowsModel(headers)
    view.setModel(model)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setWordWrap(True)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(36)
    view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
    view.horizontalHeader().setStretchLastSection(True)
    return view, model


class FractionInput(NumericInput):
    """Store fractions without changing engine precision; edit percentages."""

    def __init__(self, value=0.1):
        super().__init__()
        self.setRange(0, 1)
        # BO repeats may have an exact sum constraint with fixed water.
        # Keep full precision internally even when displayed percentages are short.
        self.setDecimals(14)
        self.setSingleStep(0.01)
        self.setValue(value)
        self.setKeyboardTracking(False)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

    def textFromValue(self, value):
        return f"{value * 100:.4f}".rstrip("0").rstrip(".") + " %"

    def valueFromText(self, text):
        return float(text.replace("%", "").strip()) / 100

    def validate(self, text, position):
        cleaned = text.replace("%", "").strip()
        if cleaned in {"", "."}:
            return QValidator.State.Intermediate, text, position
        try:
            value = float(cleaned)
            valid = 0 <= value <= 100
        except ValueError:
            valid = False
        return (
            (QValidator.State.Acceptable if valid else QValidator.State.Invalid),
            text,
            position,
        )
