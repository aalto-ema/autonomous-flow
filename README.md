# Autonomous Flow

A PySide6 desktop workspace for Runze fluidics and EmStat electrochemical experiments. The experiment engine runs independently of the UI; the PalmSens SDK runs in a separate worker.

**New to the app?** Follow the [illustrated first experiment](docs/getting-started/README.md) or [open the printable A4 guide](docs/getting-started/first-experiment.pdf). Practice water calibration, run a blank and export your first trace before connecting hardware.

## Install and launch

Use Python 3.12 or newer. In VS Code, select your project `.venv` with **Python: Select Interpreter**, then use its integrated terminal:

```sh
python -m pip install -e .
python app.py --simulate
```

Simulation uses a separate `simulation/` data folder and generated curves. Launch normally and use **Try simulation** in the top bar to switch workspaces when instruments are idle. In simulation, choose **Connect simulated instruments** on **Home**, then check the virtual line contents in **Laboratory → Bottles and stocks**. Simulation uses the same planning, manual controls, maintenance, acquisition, analysis and export screens. In Monitor, Follow stage switches between plumbing and acquisition on a laptop. On a wide screen both views fit together. To open instrument control directly:

```sh
python -m pip install -e ".[hardware]"
python app.py --hardware
```

The equivalent installed command is `autonomous-flow`. A regular wheel installation uses `~/.autonomous-flow/`; a source checkout uses the project directory. Choose another workspace with `--data-dir /path/to/workspace`. Back up the production `data/` and `measurements/` folders before deploying changes to an active laboratory installation.

Use **Laboratory → Instruments → Check PalmSens SDK** to check the installation without connecting a device. Real EmStat operations require the .NET runtime matching the installed PyPalmSens SDK; the currently pinned PyPalmSens 1.10 package requests .NET 9 on macOS and Linux. A virtual environment does not install .NET. The loader detects `/usr/local/share/dotnet` on macOS; for another location set `DOTNET_ROOT`. Python and the runtime must have matching architecture. Missing SDK/runtime errors appear when you request a real instrument operation; simulation and desktop startup do not load the SDK.

## First experiment

1. In simulation, choose **Home → Load simulation example** for one water-only mixture. For a physical run, first follow the [instrument checklist](docs/getting-started/README.md#bench-move-to-the-instrument-workspace) and complete water calibration.
2. In **Design → Measurement**, check the method, flow and number of readings. Open **Recipe** to check the mixture count. Enter variable stock shares as percentages. Water fills the remainder by default.
3. Click **Review delivery plan**. Verify the method, volume rounding, liquid requirements and waste capacity. Choose **Start reviewed queue** when ready.
4. Follow **Monitor → Live experiment** and **Protocol history**. **Pause** requests a pause after the current stage. **Stop instruments** requests an immediate abort and may require recovery.
5. In **Results**, select the completed row and open **Actions…** to export the curves or the analysis bundle.

Closing the UI during an operation requests a stage-boundary pause and detaches. Launch again with the same mode and data directory to reconnect. An engine crash or restart does not silently continue physical operations; inspect the restored checkpoint and recover. Only one UI controls a workspace, and physical device leases prevent separate engines from sharing the same serial path or default PalmSens instrument.

## Returning to the lab

- **Home** shows connections, unfinished work, line status and calibration. **Continue saved draft** restores the last working design in this data folder. Review physical conditions before use.
- **Design → Project…** saves named snapshots with researcher and notes. [Save and reopen a session](docs/getting-started/README.md#case-h-save-a-named-session) to find its runs later. The session name is recorded when the reviewed queue or campaign starts.
- **Design → Recipe → Batch matrix…** previews spreadsheet imports, combinations, randomized repeats and periodic blanks. [Build an eight-row batch](docs/getting-started/README.md#case-i-insert-a-blank-after-every-three-samples) and verify the calculated water column before applying.
- **Results → Filters…** searches saved conditions by project, date, method, stock and variable bounds. [Compare and report](docs/getting-started/README.md#case-j-compare-traces-and-share-the-analysis) covers current windows, repeat variability, review flags and export. Reports include notes and instrument metadata. Review their contents before sharing.
- **Navigate** lists shortcuts. Use Ctrl on Windows/Linux or Command on macOS with 1–6 for sidebar pages, 7 for Autonomous, 8 for Manual controls, B to toggle the sidebar, F to find results and S to save the draft. The sidebar collapses automatically on narrow windows. **F1** opens Help.

## Stock allowances, proposals, and analysis

In **Laboratory → Bottles and stocks**, enter a bottle’s usable recipe volume after setting aside liquid for priming, rinses, dead volume, and manual operations. The review identifies the first experiment that exceeds a recorded allowance. Each recorded mixture charges its full nominal transfers, including preparations that subsequently fail. Reconcile the allowance after interruption, refill, or manual use. Bottles without a recorded allowance have no volume check. This release upgrades existing version 1 databases to version 2 on opening. Back up the workspace before upgrading.

In **Design**, review a plan with variable stocks and choose **Suggest from past results (manual)…**. Set bounds for each stock and choose what you want to learn. **Find higher mean scan maximum current** balances predicted current and model uncertainty. **Explore poorly sampled compositions** chooses the candidate with the greatest model uncertainty across the allowed stock fractions. Both start near the center of the bounds when there is no compatible history. The review shows how many completed mixtures informed the suggestion, up to 250, matched by stock identities, fixed fractions, method settings and flow mode. Accept to append the mixture to the draft for delivery review. Acquire it before requesting another suggestion if you want its result to inform the model. Each session allows up to 20 accepted suggestions.

In **Results**, select multiple measurements with compatible x-axis units and choose **Selected measurement curves**. Enable current extrema labels, compare objectives against concentration, or export the displayed analysis as a ZIP with a figure, CSV and metadata. The Monitor page also exports its received samples directly. During a run, **Ctrl+Shift+F12** requests an instrument stop and displays the reported outcomes.

## Legacy browser UI

```sh
python -m pip install -e '.[web]'
python app.py --ui nicegui --simulate
```

NiceGUI remains available for transition and sends workflow commands through the same engine. The Qt UI is the default. NiceGUI is an optional dependency.

## Development checks

```sh
python -m pip install -e '.[dev]'
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -q
pyright --pythonpath .venv/bin/python engine adapters ui app.py
```

Tests include an isolated simulated engine, Qt planning/run/results, pause/resume, exclusive ownership, reconnect, command deduplication, interrupted motion, and step rounding. They use local loopback IPC, not external services. Without the optional `[web]` extra, only the legacy NiceGUI panel tests are skipped; backend, persistence and Qt tests still run. Install `python -m pip install -e '.[web]'` to include the legacy browser tests.

See [migration and architecture](docs/migration/README.md) and [physical validation](docs/migration/hardware-validation.md). Software checks do not establish physical delivery accuracy.


The connected-port editor in **Laboratory → Apparatus** maps ports 1–10 to stock bottles, water, air, mixing vessel, flow cell and waste. Devices may remain connected while idle. Finish any active queue/campaign, clear prepared mixtures, and complete required recovery/cleanup before changing this profile. Saving preserves stock assignments for unchanged source identities and requires checking the new line configuration. Tube volumes must match the apparatus. Click components to reach their settings. **Save plumbing profile…** exports the applied port and tubing configuration. **Load profile for review…** opens the editor. Diagram connections are visual annotations. Editing those lines cannot reroute the controller.

Experiment templates retain the method, handling and cleaning settings, source identities and a recipe. Existing stock records remain available between launches. Starting-method presets provide CA, CV and LSV entry points.

## Water calibration

Use **Laboratory → Calibration** to record tube volumes, run automatic water collections (10 mL by default), and verify an optional dosing correction. The initial acceptance limit is editable and defaults to ±5%. The guide supports different measuring-cylinder graduations, exports/imports calibration reports, and works in simulation. A new measured verification must pass before a correction can affect future dosing. See the [step-by-step guide](docs/calibration-guide.md).

## Campaigns and reviewed runs

Open **Design → Autonomous** for a fresh campaign. Select **Recipe row** and optionally **Use row method**. The default uses row 1 and the shared method. Reload the setup after edits and verify retained limits. [Follow the campaign walkthrough](docs/autonomous-campaigns/index.html) for a worked example. Check the displayed bounds, including pulse settings. Paused campaigns own the execution queue until resumed or deliberately stopped. Immediate stop cancels pending steps. Verify actual motion and inspect lines in Maintenance before recovery.

Use **Home → Try a synthetic BO campaign** in simulation. The illustrative 1 mM control has a CA maximum near 60% stock and 0.45 V. Water alone is a blank. Laboratory → Simulation offers nominal motion and acquisition timing, partial pump travel and interrupted acquisition. Valve delays, exact device timing, real chemistry and delivery accuracy require separate checks.

- **Estimate consumption** samples feasible conditions. Allow for draws above the sampled range. A positive **Usable waste space** enables a check before each proposed run. If it pauses for space, check the container, then click **Resume campaign** and enter measured free capacity after a margin. **Unchecked** skips this check. For regular queues use **Free waste space** during review.
- **Random conditions** counts distinct initial proposals. Each extra repeat is a fresh preparation. Final confirmations repeat the highest mean observed condition, frozen before the confirmation block. All count toward the total. For 3 random conditions, 1 repeat each, 2 adaptive conditions and 2 final checks, set 12 total.
- Bounds apply to requested and nominal step-rounded fractions. Fixed water constrains the sum of the other components. Model uncertainty describes the fitted model. Repeat SD describes variability between preparations.
- CA charge integrates the sampled trace in µC without baseline correction. Stability uses the sample SD of the final window. Select **Minimize value** to favor stability. Peak current uses the interior extremum in the selected scan direction. CV peak separation is the absolute potential difference in volts between branch extrema. Inspect raw traces for noise or multiple peaks. These are simple screening metrics.
- An optional second objective uses a weighted score. Each utility is the raw, negative or absolute value as selected, divided by its positive reference scale. The displayed second weight applies to the second utility and the remaining weight to the first. The acquisition model optimizes that scalar score. Campaign history also identifies non-dominated measured pairs. Invalid targets interrupt the run before the observation enters the model.
- **Campaign history** opens archived outcomes. **Results → Repeat with edits…** requires matching stock IDs, ports and fixed fractions. Review the rebuilt plan using current tubing and calibration. Older measurements without resolved recipes support method reuse only. Export the analysis ZIP for curve data, settings, stock details, commands, calibration, recorded workflow events and applicable campaign decisions.

## Fluidics checks before unattended use

Review rehearses automatic fluid handling on isolated virtual devices. The time estimate excludes valve, polling and communication delays. Draw estimates include priming and cleaning. Stock allowances still represent usable recipe volumes after reserving maintenance liquid. Waste space is an optional operator check. Reserve extra capacity for residual liquid and confirm physically.

The **complete flow-cell route** includes the common line, selector-to-cell tube, cell and effluent. The default is an estimate. Older profiles with inconsistent overlapping volumes need measured values before washing. The wash conditions the common line separately and uses downstream volume plus clearance for the cell purge. Confirm the effluent endpoint on the installed apparatus. Air-filled states are inferred. Verify calibration with independent cylinder readings and validate representative small doses on the intended delivery route.

After a verified stop, open **Maintenance**. Complete the recovery inspection if requested. For a water wash, use **Wash all lines to waste** and follow the prompt to move the water inlet before the final purge. For air only, use **Air purge only to external waste** after moving all liquid intakes and the mixing-vessel tube above external waste and confirming the apparatus allows air. Air displacement does not remove films or replace chemical cleaning.

The optional **Flag measured |I| above** field is a post-acquisition quality check. It keeps an out-of-range trace and pauses model updates for inspection. It does not impose a current limit on the instrument.
