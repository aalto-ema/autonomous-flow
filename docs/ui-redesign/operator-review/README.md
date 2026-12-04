# Operator workflow review

4 December 2026 · Qt desktop · 1140 × 800 · isolated simulation workspace

The most consequential issue was in Results. A search could remove every row while leaving a plausible-looking curve on screen. Switching to the response plot and exporting then produced a ZIP containing the previous session's raw current. The revision clears the previous selection's data and metrics, rejects stale successful reads, and requires data for the active plot before exporting a bundle. The other correction makes rinse and air-purge availability follow the engine's maintenance phase.

## Walkthrough

### 1. Assign a bottle in Setup — clear labels, vulnerable edits

The port number and stock selector are grouped on each bottle card. I toggled an unused bottle on and invoked Reload. The screen returned to its saved configuration and cleared the unsaved indication. Keep edited fields during background refreshes, and label an intentional revert **Discard assignment edits** while a draft exists. Verify this with a stock reassignment followed by a tube inspection, which also triggers a refresh. [Source reload and reconciliation](../../../ui/qt/window.py)

![Setup shows individual bottle cards and adjacent Save assignments and Reload controls](00-setup.png)

### 2. Choose a manual route — target visible, actual position hard to establish

The command preview identifies the requested volume, speed and port. The same panel asks the operator to move the selector explicitly. Display the last reported port beside the requested destination, with a timestamp and an unknown state after disconnection. Put available aspirate and dispense volumes beside the volume field. A keyboard-only operator should be able to read the reported state before reaching the transfer buttons. The controller already exposes both syringe and selector status. [Runze snapshot](../../../controllers/runze_controller.py)

![Pump and valve controls with a chosen selector destination and a separate Move button](01-manual.png)

### 3. Continue maintenance — corrected button availability

Both air-purge entry points were enabled while the displayed maintenance phase was `not_started`. The engine still checked the prerequisite. The UI now enables rinse after recovery and the purge controls after rinse, with a connected, idle pump and no pending command. As a follow-up, present the next available step in plain language beside the disabled actions. This would help people who cannot distinguish button states by contrast alone.

| Before | Revised |
|---|---|
| ![Rinse and air purge appear available before maintenance starts](02-maintenance.png) | ![Rinse and air purge disabled in the same initial phase](05-maintenance-fixed.png) |

### 4. Inspect a saved measurement — readable plot, weak identity cues

The simulated CA plot includes units and a simulation label. The results list exposes only Name and Status, and the legend identifies the trace as “Curve 1 · Current”. Two preparations with the same name are hard to distinguish. Show the acquisition time or measurement ID beneath the name and reuse that short identifier in the comparison legend and export. Keep the single-row layout compact until multiple traces are selected. [Results table and plot controls](../../../ui/qt/results_page.py)

![Selected saved measurement with named axes, a simulation label and a generic curve legend](03-results.png)

### 5. Filter and export — corrected result identity

A zero-match search originally left one curve on screen. In the revised walkthrough the same query left zero curves, explained the empty state, and offered a clear-search control. A bundle request in the empty response plot produced no file. These checks cover an especially misleading case because the stale export was valid CSV and readable by downstream tools.

| Before | Revised |
|---|---|
| ![Zero search results with the previous measurement still plotted](04-results-search.png) | ![Zero search results with an empty plot and a recovery instruction](06-results-search-fixed.png) |

## Further code fixes

| Priority | Suggested change | Verification |
|---|---|---|
| High | Preserve unsaved stock assignments across source refreshes. Separate persistent stock edits from the device and line status updated by inspection. | Change a bottle, refresh its status, save, and reopen. Only explicitly discarded edits should disappear. |
| High | Write curve CSV exports to a temporary file beside the destination, then replace the destination on success. The ZIP exporter already does this. Direct CSV export opens the target in write mode before all rows have been serialized. | Interrupt a replacement export mid-write. The prior CSV should remain byte-identical. [Export implementations](../../../ui/qt/window.py) |
| Medium | Move result-selection and export behavior into the Results module. The page currently creates the timers, menu and model while the main window owns their asynchronous callbacks and plot data. | Keep behavior tests for rapid row changes, mode switches, cleared searches, unreadable sessions and standalone files. |

## Proposed features for everyday lab work

| Feature | First usable version | Benefit |
|---|---|---|
| **Shift handover** | Save a timestamped note with the workspace, last wash, reported line states and unresolved items. Show its author and let the next operator acknowledge it. | A colleague can distinguish what the instrument last reported from what someone inspected at the bench. |
| **Bottle labels and scanning** | Print a short stock ID or QR label linked to the existing stock and batch record. Scanning at Setup previews the bottle before the operator saves the assignment. | Stocks with similar names become easier to identify during bottle changes. |
| **Instrument service history** | Track syringe, valve, tubing and electrode replacements with service date, operator, component ID and optional notes. Link results to the configuration in service at acquisition time. | A change in the trace can be checked against a specific maintenance event. |
| **Annotated curve comparisons** | Pin a small set of measurements across searches. Label traces by sample and time, attach a note to a point or potential interval, and include the annotations with the figure export. | A scientist can prepare a trace comparison for a lab meeting without losing context between searches. |

The walkthrough used generated measurements and offscreen Qt rendering. Hardware motion, physical stopping, screen-reader announcements and low-vision usability require separate testing.
