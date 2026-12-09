# Autonomous Flow

A PySide6 desktop workspace for Runze fluidics and EmStat electrochemical experiments. The experiment engine runs independently of the UI; the PalmSens SDK runs in a separate worker.

## Install and launch

Use Python 3.12 or newer. In VS Code, select your project `.venv` with **Python: Select Interpreter**, then use its integrated terminal:

```sh
python -m pip install -e .
python app.py --simulate
```

Simulation uses a separate `simulation/` data folder and generated curves. Launch normally and use **Try simulation** in the top bar to switch workspaces when instruments are idle. In simulation, choose **Connect simulated instruments** on Start here, then confirm the virtual line contents on Instruments and sources. Simulation uses the same planning, manual controls, maintenance, acquisition, analysis and export screens. Live measurement shows the commanded plumbing route above the curve, history and event tabs. To open instrument control directly:

```sh
python app.py --hardware
```

The equivalent installed command is `autonomous-flow`. A regular wheel installation uses `~/.autonomous-flow/`; a source checkout uses the project directory. Choose another workspace with `--data-dir /path/to/workspace`. Back up the production `data/` and `measurements/` folders before deploying changes to an active laboratory installation.

Real EmStat operations require the .NET runtime matching the installed PyPalmSens SDK; the currently pinned PyPalmSens 1.10 package requests .NET 9 on macOS and Linux. A virtual environment does not install .NET. The loader detects `/usr/local/share/dotnet` on macOS; for another location set `DOTNET_ROOT`. Python and the runtime must have matching architecture. Missing SDK/runtime errors appear when you request a real instrument operation; simulation and desktop startup do not load the SDK.

## First experiment

1. Open **Instruments and sources**, choose a serial device path, and connect the pump and EmStat. Initialize hardware if its status requires it.
2. Record your prepared stock solutions, assign bottles to selector ports, and save the source assignments. Confirm tube contents after inspecting the real apparatus.
3. Open **Plan experiments**. Choose CA, CV, or LSV and stopped or continuous flow. Add experiment rows and enter stock fractions from 0 to 1; water balances the recipe.
4. Review the delivery plan, including requested volume, rounded nominal volume, syringe steps, and stroke count. Start the reviewed queue.
5. Monitor live curves and the icon-based protocol timeline. Each step shows its liquid, route and status; brief steps remain in the history. The reviewed recipe has a graphical overview, and Help includes the full icon key. **Pause after this stage** preserves a resumable queue. **Stop instruments** requests an immediate abort and may require recovery.
6. Inspect saved results, objective metrics and raw curves. Reuse a measurement protocol or export a loaded curve as CSV. Follow ordered source maintenance when needed.

Closing the UI during an operation requests a stage-boundary pause and detaches. Launch again with the same mode and data directory to reconnect. An engine crash or restart does not silently continue physical operations; inspect the restored checkpoint and recover. Only one UI controls a workspace, and physical device leases prevent separate engines from sharing the same serial path or default PalmSens instrument.

## Stock allowances, proposals, and analysis

In **Instruments and sources**, enter a bottle’s usable recipe volume after setting aside liquid for priming, rinses, dead volume, and manual operations. The review identifies the first experiment that exceeds a recorded allowance. Each recorded mixture charges its full nominal transfers, including preparations that subsequently fail. Reconcile the allowance after interruption, refill, or manual use. Bottles without a recorded allowance have no volume check. This release upgrades existing version 1 databases to version 2 on opening. Back up the workspace before upgrading.

In **Experiments**, review a plan with variable stocks and choose **Suggest next mixture…**. Set bounds for each stock and choose what you want to learn. **Find higher mean scan maximum current** balances predicted current and model uncertainty. **Explore poorly sampled compositions** chooses the candidate with the greatest model uncertainty across the allowed stock fractions. Both start near the center of the bounds when there is no compatible history. The review shows how many completed mixtures informed the suggestion, up to 250, matched by stock identities, fixed fractions, method settings and flow mode. Accept to append the mixture to the draft for delivery review. Acquire it before requesting another suggestion if you want its result to inform the model. Each session allows up to 20 accepted suggestions.

In **Saved results**, select multiple measurements with compatible x-axis units and choose **Plot selected curves**. Enable current extrema labels, compare objectives against concentration, or export the displayed analysis as a ZIP with a figure, CSV and metadata. The Live page also exports its received samples directly. During a run, **Ctrl+Shift+F12** requests an instrument stop and displays the reported outcomes.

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


The connected-port editor on Instruments and sources maps ports 1–10 to stock bottles, water, air, mixing vessel, flow cell and waste. Devices may remain connected while idle. Finish any active queue/campaign, clear prepared mixtures, and complete required recovery/cleanup before changing this profile. Saving preserves stock assignments for unchanged source identities and requires checking the new line configuration. Tube volumes must match the apparatus. The diagram and execution engine load the same workspace profile.

Experiment templates retain the method, handling and cleaning settings, source identities and a recipe. Existing stock records remain available between launches. Starting-method presets provide CA, CV and LSV entry points.

## Water calibration

Use **Setup → Calibration** to record tube volumes, run automatic water collections (10 mL by default), and verify an optional dosing correction. The initial acceptance limit is editable and defaults to ±5%. The guide supports different measuring-cylinder graduations, exports/imports calibration reports, and works in simulation. A new measured verification must pass before a correction can affect future dosing. See the [step-by-step guide](docs/calibration-guide.md).
