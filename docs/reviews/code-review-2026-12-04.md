# Review assessment — 4 December 2026

> Historical assessment from 4 December 2026. The table status was checked on 15 December. The [operating reference](../operations.md) describes the current app. The guided balance CSV check is available under Laboratory → Calibration. Physical accuracy remains unverified.

The supplied review identifies several real reliability and provenance gaps. It does not establish the cause of the laboratory's volume discrepancy. This assessment checks the implementation at `8f154ac` and describes the changes made in response. Physical instruments were not operated.

## Fixed in this follow-up

| Finding | Assessment and change | Status on 15 Dec |
| --- | --- | --- |
| A tolerated one-step position discrepancy is silent | Confirmed. Completed blocking absolute moves now log start, target, reported final position, discrepancy and elapsed time. Any discrepancy produces a warning. A move ending at zero now requires zero, preventing an accepted residual from being carried into the next component. The existing one-step tolerance remains for other moves of at least 100 steps; small moves remain exact. No automatic corrective motion was added. These are firmware-reported positions, not independently measured delivery. | Done |
| Model input and concentration provenance use requested fractions | Confirmed. New campaign observations train on nominal step-rounded fractions and retain `requested_values`. Saved measurement/mixture contexts also include `commanded_substance_concentrations`; requested recipe concentrations remain available. Neither is a measured concentration. Legacy contexts without transfer diagnostics report the nominal concentration as unavailable. Historical campaign records are not silently rewritten. | Done |
| Repeated water aliquots in campaign metadata | Additional defect found: the dictionary kept only the last transfer for a repeated source. It now sums all transfers per source. | Done |
| The minimum-stroke check hard-codes 6000 | Confirmed. It now uses `SY01B_MAX_STEPS`. The existing 0.05 mL floor is unchanged and remains provisional. | Done |
| Failed/stopped campaigns cannot continue | Confirmed. A cleanly stopped campaign can resume using completed observations. Interrupted attempts can be explicitly excluded after workflow recovery, then the campaign can resume. Excluded attempts and raw results remain available. New attempt names are unique, preventing old partial measurements from being matched to a replacement run. Source revision checks and physical recovery checks remain enforced. | Done |
| Previous observations are discarded after a stop | Overstated: the campaign archive and measurement files already persisted. The missing continuation workflow was the defect. Starting a new campaign still intentionally starts fresh. | Done |
| Saved hardware curves cannot be browsed while the worker is acquiring | Confirmed for uncached native sessions. New saves also create atomic `.curves.npz` sidecars. Browsing these curves does not call the PalmSens worker. Missing, stale or corrupt caches fall back to the raw session and rebuild on successful load. Old native sessions need one successful SDK load while the worker is available. Cache-write failure does not invalidate the raw save. | Done |
| Four slow reads can block status polling | Confirmed. Engine snapshots have a separate single-worker executor. A regression test blocks all four ordinary read workers and checks that a snapshot still returns. This isolates queue congestion; it does not eliminate all possible lock contention. | Done |
| Three errors from the dynamically assigned results timer | Confirmed. The window now declares the timer populated by the results page. Four additional application typing errors were also addressed: measurement metadata now declares its actual supported types, and commanded-volume persistence rejects missing source keys explicitly. | Done |

## Fluidics recommendations that need evidence or a larger design change

| Proposal | Assessment and next step | Status on 15 Dec |
| --- | --- | --- |
| Largest-remainder rounding / put the error in water | A possible future allocation policy, not a proven fix for the reported discrepancy. A requested total may itself be unrepresentable in integer steps. Independent water aliquots, fixed fractions, absent balance water, minimum strokes and safe bounds must all be handled consistently by preview and execution. Keep requested and nominal totals visible; compare constrained rounding policies before changing the planner. | Deferred |
| Replace the 0.05 mL floor with the paper's 0.2 mL floor | The current limit needs validation, but another apparatus's limit cannot establish this apparatus's accuracy. Measure repeatability at the intended smallest doses and then set an operating limit. See [the existing calibration protocol](../volume-calibration.md). | Declined |
| Show a worst-case physical volume error band | Useful only when supported by calibration. Step rounding can be calculated; it is not a bound on liquid delivery. Do not invent a physical ± value from motor resolution or a full-stroke specification. | Deferred |
| Calibrate provisional tube volumes, gain and intercept | High priority. Measure assembled route capacities, then delivered mass at several doses and speeds. Separate first-after-prime from subsequent doses. Fit slope and offset only when observations support that model. A common multiplicative gain can cancel in composition ratios under restrictive assumptions; offsets and source-dependent effects do not. | Partial |
| Add dwell or backlash compensation | Air compression, compliance and direction changes are plausible mechanisms. First compare measured dose and settling behavior across speeds and dwell times. Adding unvalidated compensation can make delivery worse. | Deferred |
| Add homogenization | A real experimental limitation. The software does not establish vessel homogeneity. Validate mixing with a tracer; then specify a stirrer or a validated aspirate/dispense mixing sequence and dwell. A delay by itself does not prove mixing. | Deferred |
| Speed commands might be ineffective | Hardware behavior needs measurement. The current driver's speed docstring does not contain the claimed requirement for a preceding 0x43 move. The [manufacturer's V1.0 manual](https://www.runzefluid.com/uploads/file/sy-01b-user%27s-manual-v1-0.pdf) lists distinct speed and motion commands, but that does not verify installed firmware behavior. Actual blocking-move times are now logged; compare them at several selected RPM values against the correct hardware-revision manual. Do not add an unsolicited motion command to set speed. | Bench check |
| Detect an empty bottle | Confirmed limitation. Recipe allowance is an operator-entered budget, not a liquid sensor, and does not debit all priming, rinsing or manual use. Full fluid inventory accounting is useful; physical empty-bottle detection requires appropriate sensing. | Open |
| Retry one lost status query | Potentially useful, but not safe as a generic retry patch. Idempotence alone does not prevent a late serial reply from being mistaken for a new response. Keep fail-closed behavior until resynchronization, reply matching and late-reply fault tests are designed and validated. Never replay a movement because its reply was lost. | Deferred |

## Other recommendations

| Proposal | Decision | Status on 15 Dec |
| --- | --- | --- |
| Mark planning methods read-only | Do not do this directly. `build_manual_experiment_plans` changes queue/workspace state; protocol estimation also enters controller operation state. First extract pure planning functions using immutable inputs, then permit concurrent previews. | Declined |
| Improve BO sampling, kernel and noise | Valid scientific/modeling follow-up. The fixed kernel, tiny assumed noise and finite random candidate set limit coverage and uncertainty quality, especially at high dimension. Use repeat measurements to estimate noise, compare space-filling initial designs and fitted kernels, and benchmark candidate coverage and constraint handling. A fitted noise model from very few observations is not automatically more reliable. No BO algorithm change was made here. | Partial |
| Cache source stocks during candidate selection | Reasonable optimization after profiling. Use a decision-local immutable snapshot with revision checks. Do not add a persistent cache that can make source assignments stale. | Deferred |
| Switch long traces to blitting or pyqtgraph | Possible optimization. Existing display decimation already preserves scan order and narrow extrema. Profile rendering before replacing the plotting backend; preserve full-resolution export and analysis. | Deferred |
| Break up the large window and page-builder coupling | Valid maintainability work, best done separately with UI regression coverage. The timer declaration fixes the concrete typing issue without claiming to complete that refactor. | Partial |
| Add lint/type and Windows/macOS CI | Sensible generally, but GitHub Actions remain disabled as requested. Validation here is local. No workflow was enabled or expanded. | Disabled |
| Clipped top-bar status, sparse review page, below-fold actions | Plausible UX findings from the supplied review's screenshots. They are not independently revalidated on a Windows laptop in this pass. Check current UI at representative resolution and display scaling before treating old screenshots as current evidence. | Partial |
| Six-decimal mL display implies excessive accuracy | Valid presentation concern. Distinguish nominal command resolution from measured accuracy. µL display and explicit calibration status are useful; a physical uncertainty band requires measurements. | Done in review |
| Water-only recipe starts without warning | A water blank is a legitimate experiment. A clear blank label or confirmation is preferable to rejecting it. This remains a UX follow-up. | Open |
| Plot toolbar and schematic compete with the trace | Worth a current-screen audit and responsive-layout check; not changed in this reliability pass. | Partial |
| Continue / exclude / start from previous data | Continue and explicit interrupted-run exclusion are implemented. An arbitrary “start from this data” workflow remains separate: it needs compatibility checks for stocks, measurement settings, target definition and source setup. | Partial |

## Using campaign recovery

- After **Finish current and stop**, use **Resume campaign**. Completed observations remain in the campaign.
- After an interrupted physical run, inspect and complete recovery/cleanup and clear any paused workflow. In the campaign's maintenance menu choose **Exclude interrupted campaign run…**, review the confirmation, then **Resume campaign**.
- Exclusion removes that attempt from training; it does not erase its measurements. It is not a physical recovery action.
- If source assignments changed, start a new campaign. Resuming does not bypass the source revision check.

## Validation and limits

All 150 regression tests passed locally. The suite covers campaign continuation/exclusion, exact emptying verification, nominal model inputs, native-session cache fallback and failure handling, and status responsiveness under saturated ordinary reads. Hardware-mode contract tests use fake devices and native-session tokens; they do not prove physical delivery or PalmSens SDK compatibility on the laboratory laptop.

Local application type checking passed with zero errors for `adapters controllers engine fluidics runze storage ui`. Targeted Ruff checks (`E9,F`) passed for the changed Python files. The broader repository includes legacy/test typing and formatting issues; no claim is made that repository-wide Pyright or Ruff is clean.

The review's 15.5k-recipe statistics were not independently reproduced from its unspecified sampling procedure. Existing integer-step preview/execution tests and new nominal-provenance tests were used instead. The priority for the reported dose discrepancy remains independent gravimetry and a mixture/tracer check on the assembled apparatus.
