"""Shared desktop design tokens and native Qt styles."""

STYLE = """
QMainWindow, QDialog { background: #f4f6fa; color: #18283b; }
QLabel { color: #18283b; }
QGroupBox { background: white; border: 1px solid #dce3ed; border-radius: 9px; margin-top: 16px; padding: 16px 12px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 4px; }
QPushButton { background: white; color: #213650; border: 1px solid #c5d1e0; border-radius: 6px; padding: 8px 14px; min-height: 19px; }
QPushButton:hover { background: #eaf1fc; border-color: #8bafe0; }
QPushButton:disabled { color: #7d8999; background: #edf0f5; border-color: #dde3eb; }
QPushButton[primary="true"] { background: #235fba; color: white; border-color: #235fba; }
QPushButton[primary="true"]:disabled { background: #a0b8da; border-color: #a0b8da; }
QPushButton[danger="true"] { background: #bd3434; color: white; border-color: #bd3434; font-weight: 700; }
QPushButton[danger="true"]:disabled { background: #d2a0a0; border-color: #d2a0a0; }
QLineEdit, QComboBox { background: white; color: #18283b; border: 1px solid #c5d1e0; border-radius: 5px; padding: 5px; min-height: 22px; }
QSpinBox, QDoubleSpinBox { color: #18283b; background: white; min-height: 32px; }
QTableView { background: white; color: #18283b; alternate-background-color: #f3f6fb; gridline-color: #e5ebf3; selection-background-color: #d8e7fc; selection-color: #18283b; }
QHeaderView::section { background: #eaf0f8; color: #284463; padding: 7px; border: none; }
QListWidget { background: #172e49; color: #e7eef9; border: none; padding: 8px; }
QListWidget::item { padding: 13px 10px; border-radius: 5px; }
QListWidget::item:selected { background: #2c527f; }
QPlainTextEdit { background: white; color: #284463; border: 1px solid #dce3ed; border-radius: 6px; }
QCheckBox { color: #18283b; spacing: 7px; }
"""


def stylesheet(dark=False):
    colors = {
        "#f4f6fa": "#18232e",
        "#18283b": "#edf3fa",
        "white": "#253442",
        "#213650": "#edf3fa",
        "#eaf1fc": "#354b62",
        "#f3f6fb": "#20303e",
        "#eaf0f8": "#2c4156",
        "#284463": "#dbe8f6",
        "#edf0f5": "#25313d",
        "#c5d1e0": "#577087",
        "#dce3ed": "#42596e",
        "#e5ebf3": "#394f63",
        "#d8e7fc": "#31577e",
    }
    result = STYLE
    if dark:
        # Replace background white only; primary buttons retain white text.
        result = result.replace("background: white", "background: #253442")
        for source, target in colors.items():
            if source != "white":
                result = result.replace(source, target)
    return (
        result
        + """
QWidget#pageSurface { background: transparent; }
QScrollArea { border: none; background: transparent; }
QTabWidget::pane { border: 0; }
QTabBar::tab { padding: 9px 16px; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus { border: 2px solid #467ac5; }
QToolBar { spacing: 4px; border: none; background: white; }
QProgressBar { max-height: 18px; border: 0; text-align: center; }
QProgressBar::chunk { background: #467ac5; }
"""
    )
