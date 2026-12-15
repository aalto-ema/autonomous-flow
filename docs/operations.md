# Operating reference

## Stock allowances, proposals, and analysis

In **Laboratory → Bottles and stocks**, enter a bottle’s usable recipe volume after setting aside liquid for priming, rinses, dead volume, and manual operations. The review identifies the first experiment that exceeds a recorded allowance. Each recorded mixture charges its full nominal transfers, including preparations that subsequently fail. Reconcile the allowance after interruption, refill, or manual use. Bottles without a recorded allowance have no volume check. Back up the workspace before upgrading. Existing databases migrate to [schema 3](architecture/database_erd.md) on opening.

In **Design**, review a plan with variable stocks and choose **Suggest from past results (manual)…**. Set bounds for each stock and choose what you want to learn. **Find higher mean scan maximum current** balances predicted current and model uncertainty. **Explore poorly sampled compositions** chooses the candidate with the greatest model uncertainty across the allowed stock fractions. Both start near the center of the bounds when there is no compatible history. The review shows how many completed mixtures informed the suggestion, up to 250, matched by stock identities, fixed fractions, method settings and flow mode. Accept to append the mixture to the draft for delivery review. Acquire it before requesting another suggestion if you want its result to inform the model. Each session allows up to 20 accepted suggestions.

In **Results**, select multiple measurements with compatible x-axis units and choose **Selected measurement curves**. Enable current extrema labels, compare objectives against concentration, or export the displayed analysis as a ZIP with a figure, CSV and metadata. The Monitor page also exports its received samples directly. During a run, **Ctrl+Shift+F12** requests an instrument stop and displays the reported outcomes.

## Connected ports and templates

The connected-port editor in **Laboratory → Apparatus** maps ports 1–10 to stock bottles, water, air, mixing vessel, flow cell and waste. Devices may remain connected while idle. Finish any active queue/campaign, clear prepared mixtures, and complete required recovery/cleanup before changing this profile. Saving preserves stock assignments for unchanged source identities and requires checking the new line configuration. Tube volumes must match the apparatus. Click components to reach their settings. **Save plumbing profile…** exports the applied port and tubing configuration. **Load profile for review…** opens the editor. Diagram connections are visual annotations. Editing those lines cannot reroute the controller.

Experiment templates retain the method, handling and cleaning settings, source identities and a recipe. Existing stock records remain available between launches. Starting-method presets provide CA, CV and LSV entry points.

## Water calibration

Use **Laboratory → Calibration** to record tube volumes, run automatic water collections (10 mL by default), and verify an optional dosing correction. The initial acceptance limit is editable and defaults to ±5%. The guide supports different measuring-cylinder graduations, exports/imports calibration reports, and works in simulation. A new measured verification must pass before a correction can affect future dosing. See the [step-by-step guide](calibration-guide.md).

## Campaigns and reviewed runs

Open **Design → Autonomous** for a fresh campaign. Select **Recipe row** and optionally **Use row method**. The default uses row 1 and the shared method. Reload the setup after edits and verify retained limits. [Follow the campaign walkthrough](autonomous-campaigns/index.html) for a worked example. Check the displayed bounds, including pulse settings. Paused campaigns own the execution queue until resumed or deliberately stopped. Immediate stop cancels pending steps. Verify actual motion and inspect lines in Maintenance before recovery.

Use **Home → Try a synthetic BO campaign** in simulation. The illustrative 1 mM control has a CA maximum near 60% stock and 0.45 V. Water alone is a blank. Laboratory → Simulation offers nominal motion and acquisition timing, partial pump travel and interrupted acquisition. Valve delays, exact device timing, real chemistry and delivery accuracy require separate checks.

- **Estimate consumption** samples feasible conditions. Allow for draws above the sampled range. A positive **Usable waste space** enables a check before each proposed run. If it pauses for space, check the container, then click **Resume campaign** and enter measured free capacity after a margin. **Unchecked** skips this check. For regular queues use **Free waste space** during review.
- **Random conditions** counts distinct initial proposals. Each extra repeat is a fresh preparation. Final confirmations repeat the highest mean observed condition, frozen before the confirmation block. All count toward the total. For 3 random conditions, 1 repeat each, 2 adaptive conditions and 2 final checks, set 12 total.
- Bounds apply to requested and nominal step-rounded fractions. Fixed water constrains the sum of the other components. Model uncertainty describes the fitted model. Repeat SD describes variability between preparations.
- CA charge integrates the sampled trace in µC without baseline correction. Stability uses the sample SD of the final window. Select **Minimize value** to favor stability. Peak current uses the interior extremum in the selected scan direction. CV peak separation is the absolute potential difference in volts between branch extrema. Inspect raw traces for noise or multiple peaks. These are simple screening metrics.
- An optional second objective uses a weighted score. Each utility is the raw, negative or absolute value as selected, divided by its positive reference scale. The displayed second weight applies to the second utility and the remaining weight to the first. The acquisition model optimizes that scalar score. Campaign history also identifies non-dominated measured pairs. Invalid targets interrupt the run before the observation enters the model.
- **Campaign history** opens archived outcomes. **Results → Repeat with edits…** requires matching stock IDs, ports and fixed fractions. Review the rebuilt plan using current tubing and calibration. Older measurements without resolved recipes support method reuse only. Export the analysis ZIP for curve data, settings, stock details, commands, calibration, recorded workflow events and applicable campaign decisions.

### Model versions and repeats

New campaigns store model version 2. Manual suggestions and campaigns use the same Gaussian process with a radial basis kernel of length scale 0.25. Campaign inputs use the selected ranges. Manual proposals use stock fractions on the 0–1 scale. Candidate recipes are sampled uniformly within the fraction bounds and remaining budget before rounding and feasibility checks. The final choices also depend on screening, score, acquisition mode and the pump limits.

Exact repeat inputs contribute a pooled within-setting variance, with a floor of 0.0001 in standardized target units. Repeated preparations can include drift as well as measurement noise. The maps show model uncertainty, not a delivery tolerance. Checkpoints without a model version keep the original generator and fixed noise when resumed and plotted. Manual proposals use compatible historical data. Autonomous campaigns use only their own observations.

## Fluidics checks before unattended use

Review rehearses automatic fluid handling on isolated virtual devices. The time estimate excludes valve, polling and communication delays. Draw estimates include priming and cleaning. Stock allowances still represent usable recipe volumes after reserving maintenance liquid. Waste space is an optional operator check. Reserve extra capacity for residual liquid and confirm physically.

The **complete flow-cell route** includes the common line, selector-to-cell tube, cell and effluent. The default is an estimate. Older profiles with inconsistent overlapping volumes need measured values before washing. The wash conditions the common line separately and uses downstream volume plus clearance for the cell purge. Confirm the effluent endpoint on the installed apparatus. Air-filled states are inferred. Verify calibration with independent cylinder readings and validate representative small doses on the intended delivery route.

After a verified stop, open **Maintenance**. Complete the recovery inspection if requested. For a water wash, use **Wash all lines to waste** and follow the prompt to move the water inlet before the final purge. For air only, use **Air purge only to external waste** after moving all liquid intakes and the mixing-vessel tube above external waste and confirming the apparatus allows air. Air displacement does not remove films or replace chemical cleaning.

The optional **Flag measured |I| above** field is a post-acquisition quality check. It keeps an out-of-range trace and pauses model updates for inspection. It does not impose a current limit on the instrument.

## Current desktop workflows

For a fresh, closed-loop experiment use **Design → Autonomous**. Select the starting recipe, method and bounds, estimate consumption and review the total run budget. See [the eight-run simulation](getting-started/README.md#case-e-run-an-eight-experiment-search) and [campaign controls and maps](autonomous-campaigns/index.html). Each campaign learns from its own results.

For an ordered or randomized study with reference samples, use **Design → Recipe → Batch matrix…**. [The worked example](getting-started/README.md#case-i-insert-a-blank-after-every-three-samples) inserts two water blanks.

## Manual suggestion from saved results

In the desktop **Design** page, open **Suggest from past results (manual)…** after reviewing a plan with variable stocks. A scientist seeking a strong signal can retain **Find higher mean scan maximum current**. Someone characterizing an unfamiliar mixture can choose **Explore poorly sampled compositions**. This mode chooses the candidate with the greatest posterior standard deviation under the existing fixed-kernel Gaussian process. For example, when measurements cluster at low stock fractions, it can select the high-fraction end even when the strongest observed current occurred at a low fraction.

The review shows the goal, the proposed fractions and the number of completed mixtures used. With no compatible data, it identifies the starting recipe explicitly. Both goals use bounded candidates and the existing delivery review. Exploration ranks spatial coverage conditional on the kernel and the most recent 250 compatible mixture summaries. Its score has no interpretation as an experimental error bar. Draft rows supply no evidence until acquired. [Proposal calculation](../analysis/proposals.py) · [Desktop workflow](../ui/qt/window.py)
