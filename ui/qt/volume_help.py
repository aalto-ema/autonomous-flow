"""Operator guidance for measured capacities and chosen protocol volumes."""

TUBE_VOLUME_HELP = (
    "Measure the internal liquid capacity of this tube and its fittings. "
    "For a stock or water source, measure from the submerged tube tip to its selector port. "
    "For a destination, measure from the selector port to the configured delivery boundary. "
    "The common line from the selector to the syringe inlet is configured separately. "
    "Estimate a straight tube using V (mL) = π × inner diameter² (mm) × length (mm) / 4000, "
    "then verify the assembled route experimentally. Recheck after changing tubing or fittings."
)

VOLUME_GUIDE = (
    "Tube volume is the capacity of a physical fluid path and needs measurement. "
    "Use the tube's inner diameter and length for an initial estimate. A 1 mm inner-diameter "
    "tube 500 mm long holds about 0.393 mL before fittings. Verify with a measured fill "
    "or by weighing water held in a detachable, fully filled section, using V = mass / density. "
    "Use consistent endpoints and include fittings. Record separate capacities for stock tubes, "
    "the common line, vessel route, cell route and syringe outlet. The cell loading boundary "
    "and the full route through the cell to its outlet are separate quantities.\n\n"
    "Usable for recipes is your bottle allowance after reserving liquid for priming, rinsing "
    "and manual operations. Recheck the bottle after interrupted operations. Recipe target "
    "is the planned component addition. Pump setting is its whole-step nominal equivalent. "
    "Syringe position alone cannot verify liquid delivery.\n\n"
    "Rinse volumes are chosen cleaning doses. Validate them using a blank or carryover test. "
    "Fresh mixture between measurements is a chosen displacement that must replace enough "
    "of the cell contents. Reserve and chase margins need validation on the assembled apparatus. "
    "Default tubing values and margins are provisional.\n\n"
    "Check delivery at the mixing vessel using repeated weighed water additions at the actual "
    "working speeds and volumes. Compare first and later doses on each source route. Divide "
    "mass gain by water density at the measured temperature. Record the mean error and spread, "
    "then repeat the full mixture-preparation sequence. Small additions and air-driven transfers "
    "need particular attention. See docs/volume-calibration.md for definitions and evidence."
)

HANDLING_VOLUME_HELP = {
    "Fresh mixture between measurements": "Chosen mixture displacement between stopped-flow measurements. Verify that this amount replaces the liquid at the electrodes, including dispersion and intervening tubing.",
    "Additional source line rinse": "Extra water per source line beyond the configured line capacity and clearing allowance. Choose and validate it with a carryover test.",
    "Mixing vessel rinse volume": "Water delivered to the mixing vessel in each rinse cycle. Choose enough to wash wetted surfaces and validate with a blank.",
    "Flow cell rinse volume": "Additional water passed through the cell during cleanup. The procedure also accounts for the configured route volumes. Validate cleaning with a blank.",
}


def show_volume_guide(parent):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

    dialog = QDialog(parent)
    dialog.setWindowTitle("Volumes and calibration")
    available = parent.screen().availableGeometry()
    dialog.resize(min(700, available.width() - 40), min(520, available.height() - 80))
    layout = QVBoxLayout(dialog)
    text = QTextBrowser()
    text.setPlainText(TUBE_VOLUME_HELP + "\n\n" + VOLUME_GUIDE)
    layout.addWidget(text)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
