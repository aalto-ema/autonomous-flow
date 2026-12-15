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

## Further reading

- [Operating reference](docs/operations.md) covers stock allowances, plumbing, campaign settings, analysis and stopping a run.
- [Water calibration and independent balance checks](docs/calibration-guide.md)
- [Physical validation checklist](docs/migration/hardware-validation.md)
- [Documentation index](docs/README.md) and [contributor checks](CONTRIBUTING.md)
