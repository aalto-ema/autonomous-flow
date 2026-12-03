"""Desktop launcher; importing this module does not initialize instrument SDKs."""

import argparse
import multiprocessing
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Autonomous Flow laboratory workspace")
    parser.add_argument("--ui", choices=("qt", "nicegui"), default="qt")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--hardware", action="store_true", help="Open instrument control directly"
    )
    mode.add_argument(
        "--simulate",
        action="store_true",
        help="Use simulated instruments and generated measurements",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="Directory for engine state, database and measurements",
    )
    options = parser.parse_args()
    project_root = Path(__file__).resolve().parent
    base = (
        project_root
        if (project_root / "pyproject.toml").exists()
        else Path.home() / ".autonomous-flow"
    )
    root = options.data_dir or base / ("simulation" if options.simulate else ".")
    if options.ui == "nicegui":
        from gui.legacy import main as legacy

        legacy(root, simulate=options.simulate)
        return
    from PySide6.QtWidgets import QApplication, QMessageBox

    from engine.process import EngineClient
    from ui.qt.window import MainWindow

    application = QApplication.instance() or QApplication([])
    application.setApplicationName("Autonomous Flow")
    if not (options.simulate or options.hardware or options.data_dir):
        choice = QMessageBox()
        choice.setWindowTitle("Autonomous Flow")
        choice.setText("Choose a workspace")
        choice.setInformativeText(
            "Explore the full application with generated data, or open the workspace for your laboratory instruments."
        )
        sim = choice.addButton("Open simulation", QMessageBox.ButtonRole.AcceptRole)
        hardware = choice.addButton(
            "Instrument control", QMessageBox.ButtonRole.ActionRole
        )
        choice.addButton(QMessageBox.StandardButton.Cancel)
        choice.setDefaultButton(sim)
        choice.exec()
        if choice.clickedButton() not in (sim, hardware):
            return
        options.simulate = choice.clickedButton() == sim
        root = base / ("simulation" if options.simulate else ".")
    if options.simulate:
        import os

        os.environ.setdefault("AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S", "0.45")
        os.environ.setdefault("AUTONOMOUS_FLOW_SIMULATION_POINT_DELAY_S", "0.08")
    from PySide6.QtCore import QEventLoop, Qt
    from PySide6.QtWidgets import QProgressDialog
    from ui.qt.widgets import Tasks

    progress = QProgressDialog(
        "Opening simulation…" if options.simulate else "Opening instrument workspace…",
        "",
        0,
        0,
    )
    progress.setCancelButton(None)
    progress.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    progress.setMinimumDuration(0)
    progress.show()
    loop = QEventLoop()
    tasks = Tasks()
    result = []

    def ready(key, value, error):
        result.extend((value, error))
        loop.quit()

    tasks.finished.connect(ready, Qt.ConnectionType.QueuedConnection)
    tasks.run("startup", lambda: EngineClient(root, simulate=options.simulate))
    loop.exec()
    progress.close()
    client, error = result
    if error is not None:
        QMessageBox.critical(None, "Engine could not start", error)
        return
    window = MainWindow(client)
    window.show()
    application.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
