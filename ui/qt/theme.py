"""Shared desktop design tokens and native Qt styles."""

from pathlib import Path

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
QSpinBox, QDoubleSpinBox { color: #18283b; background: white; min-height: 32px; border: 1px solid #c5d1e0; border-radius: 6px; padding: 2px 8px; }
QTableView { background: white; color: #18283b; alternate-background-color: #f3f6fb; gridline-color: #e5ebf3; selection-background-color: #d8e7fc; selection-color: #18283b; }
QHeaderView::section { background: #eaf0f8; color: #284463; padding: 7px; border: none; }
QListWidget#navigation { background: #172e49; color: #e7eef9; border: none; padding: 8px; }
QListWidget#navigation::item { padding: 13px 10px; border-radius: 5px; }
QListWidget#navigation::item:selected { background: #2c527f; color: #ffffff; }
QPlainTextEdit { background: white; color: #284463; border: 1px solid #dce3ed; border-radius: 6px; }
QCheckBox { color: #18283b; spacing: 7px; }
"""


def stylesheet(dark=False):
    colors = {
        "#f4f6fa": "#18232e",
        "#18283b": "#edf3fa",
        "#526579": "#b6cadd",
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
    result = (
        STYLE
        + """
QTabWidget::pane { border: none; background: transparent; padding-top: 12px; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: #526579; border: none; border-bottom: 3px solid transparent; padding: 10px 16px; margin-right: 4px; }
QTabBar::tab:hover { background: #eaf1fc; color: #18283b; border-radius: 5px; }
QTabBar::tab:selected { color: #235fba; border-bottom: 3px solid #235fba; font-weight: 600; }
QTableView, QTreeView, QListView { background: white; color: #18283b; border: 1px solid #dce3ed; border-radius: 7px; alternate-background-color: #f3f6fb; selection-background-color: #d8e7fc; selection-color: #18283b; outline: none; }
QTableView::item, QTreeView::item, QListView::item { padding: 7px 9px; border: none; }
QTableView::item:hover, QTreeView::item:hover, QListView::item:hover { background: #eaf1fc; }
QTableCornerButton::section { background: #eaf0f8; border: none; }
QHeaderView::section { font-weight: 600; border-bottom: 1px solid #dce3ed; }
QComboBox { padding-right: 28px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 26px; border: none; }
QComboBox QAbstractItemView { padding: 5px; border: 1px solid #c5d1e0; background: white; selection-background-color: #d8e7fc; selection-color: #18283b; outline: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #c5d1e0; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #c5d1e0; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QSplitter::handle { background: #dce3ed; width: 2px; height: 2px; }
QToolTip { background: white; color: #18283b; border: 1px solid #c5d1e0; padding: 6px; }
"""
    )
    chevron = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()
    result += f'\nQComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 8px; }}\n'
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

QPushButton:focus, QLineEdit:focus, QComboBox:focus { border: 2px solid #467ac5; }
QToolBar { spacing: 4px; border: none; background: white; }
QProgressBar { max-height: 18px; border: 0; text-align: center; }
QProgressBar::chunk { background: #467ac5; }
"""
    )
