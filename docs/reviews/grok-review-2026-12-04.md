# Assessment of the Grok review — 4 December 2026

> Historical assessment from 4 December 2026. The table status was checked on 15 December. The [operating reference](../operations.md) describes the current app. The guided balance CSV check is available under Laboratory → Calibration. Physical accuracy remains unverified.

Checked against commit `d5e4a77` and the follow-up changes described below. This review is useful as a roadmap, but several recommendations describe functionality already present. Module size, concurrency complexity and a low database schema version do not by themselves establish defects.

## Confirmed issues fixed

**PalmSens worker fault state.** While investigating the process-failure concern, code inspection found concrete gaps: an idle worker could exit while its cached connection still reported connected; the no-reply/process-exit branch raised an error without setting `faulted`; failed abort replies and control-pipe failures could also leave the worker marked healthy. The adapter now detects a dead connected worker, checks liveness before sending a normal command, marks these failures as faults, and rejects subsequent normal commands until explicit recovery. A broken or timed-out abort channel remains unconfirmed. Ordinary SDK operation errors, such as a missing runtime reported by a live worker, do not automatically fault the process. This does not certify that the physical instrument stopped.

**Optional browser-test dependency.** The review correctly identified that full test discovery required NiceGUI, even for a desktop development installation. Two legacy UI checks now skip when `nicegui` itself is absent. The persistence test module no longer imports the browser UI at module load, so its backend tests still run. Missing unrelated dependencies and actual test failures are not suppressed. Installing the `[web]` extra still runs the legacy checks.

**Stale plumbing documentation.** The README still instructed users to disconnect instruments before editing plumbing, although the implementation permits connected, idle devices. The instructions now match the engine: active workflows must finish or stop, prepared mixtures must be cleared, and required recovery/cleanup must be completed. This documentation correction does not change the hardware admission rules.

## Main claims

| Review claim | Assessment and decision | Status on 15 Dec |
| --- | --- | --- |
| Physical validation is still pending | Valid and the highest experimental priority. The repository has a checklist and gravimetric analysis script, not certification. Follow [physical validation](../migration/hardware-validation.md) and [volume calibration](../volume-calibration.md). Collect actual measurements before claiming validated volume accuracy, carryover or stopping performance. No software-only fix can complete this. | Bench check |
| Large controller and window modules are risky | Valid maintainability concern: approximately 4,381 and 2,998 lines at the checked revision. Extract pure planning and volume accounting first, followed by recovery transitions and UI presenters, in separate behavior-preserving changes. Module size alone does not justify a large emergency rewrite. | Partial |
| PalmSens/.NET installation is fragile | A real deployment dependency. SDK loading is already deferred and isolated; simulation and desktop startup do not require it. A user-triggered environment diagnostic would improve installation support. Do not force SDK initialization at startup. The fault-state defect above is fixed; hardware/runtime compatibility still needs validation on each supported lab platform. | Partial |
| Abort and UI disconnect are only controlled pauses | Incorrect conflation. `request_pause` and interface loss request a stage-boundary pause. `abort` calls the experiment controller's emergency-stop path, which requests device stops immediately. Neither is a physical interlock or proof of stopping. Manual physical inspection after uncertainty is intentional. | Clarified |
| Recovery needs clearer guidance | Valid UX direction. The application already routes recovery-required states toward Maintenance and has recovery inspection, worker recovery, wash/empty, re-prime and interrupted-campaign exclusion actions. A unified guided recovery flow would improve discoverability, but it must preserve the physical-state checks. | Partial |
| Legacy NiceGUI should be removed | Optional product decision, not a confirmed runtime defect. It is not imported on the normal Qt launch path. The unnecessary test dependency has been fixed without deleting a supported optional interface. | Declined |
| Engine concurrency is complex | Valid review priority, not a specific bug report. Existing tests cover ownership, reconnection, command deduplication, stop/pause behavior and status starvation. The worker-failure tests added here cover additional concrete cases. Fault injection cannot prove absence of all races. | Partial |
| 0.05 mL minimum stroke is provisional | Valid, already documented. Keep it identified as provisional and establish an apparatus-specific minimum from repeated delivery measurements. No unsupported threshold change was made. | Bench check |
| The database is on an early schema version | Version 3 is an identifier, not a maturity score. Sequential migrations and rejection of unsupported future versions already exist. The review identifies no migration defect. | Schema 3 |
| Simulation/hardware separation is easy to misuse | The concern is generic; mode markers, separate workspaces and tests already prevent reopening the same workspace in the opposite mode. No specific bypass was demonstrated. | Partial |
| Commanded volumes differ from delivered volumes | Correct physical distinction. New records distinguish requested and step-rounded nominal values; neither is an independent delivery measurement. The review demonstrates no new volume-arithmetic defect. | Clarified |

## UI and performance recommendations

| Recommendation | Current state and decision | Status on 15 Dec |
| --- | --- | --- |
| Workflow stepper / state display | Phase, stage, apparatus route and protocol timeline already exist. A clearer overview of transitions could help; this is a design improvement rather than missing workflow state. | Partial |
| Onboarding and contextual disabled-state explanations | Worth prioritizing alongside a recovery guide. Existing next-action guidance and tooltips are a starting point. Validate the first-run and interrupted-run journeys before adding more UI. No new tour was implemented in this pass. | Partial |
| Better queue progress, time and volumes | Queue count, stage and an elapsed-run-based remaining-time estimate already exist. A unified campaign resource/ETA summary could improve usability; predictions should show their uncertainty and basis. | Partial |
| Saved analysis views and overlay controls | Useful additions. Existing analysis, result filtering and comparison remain in place. These are new features, not fixes established by the review. | Partial |
| Keyboard access to custom diagrams | Worth a focused accessibility audit. Keyboard-navigable controls exist, but that does not establish full accessibility of custom-painted diagrams. No claim of full accessibility is made. | Open |
| Adaptive polling | Already implemented: 300 ms while busy and 1,000 ms when idle, with duplicate pending-task suppression. Engine snapshots also have a separate read executor. | Done |
| Faster plotting | Display decimation already preserves scan order and narrow extrema. Ring buffers must not discard scientific data needed for analysis/export. Profile representative long traces before choosing blitting, QtQuick, WebGL or another backend. | Partial |
| Batch status, events and live points | Potential optimization, not automatically faster. A single combined response can also make status wait behind expensive data processing. Measure serialization cost, message count and latency first. | Deferred |
| Lazy startup imports | SDK loading is already lazy. Matplotlib and the desktop modules still have startup cost; measure cold startup before changing imports. Splitting a file alone does not reduce work if all resulting modules are still imported. | Partial |
| Fast simulation by default | Fast pacing already exists. The slow walkthrough default is intentional and follows the user's earlier request to make individual steps visible. Preserve that preference; use Fast or explicit delay overrides for development. “Realistic” pacing is not hardware timing validation. | Declined |
| SQLite WAL and indexes | Already implemented, including measurement/settings and lookup indexes, plus thread-local read connection reuse. Further index changes should follow actual query plans and workload measurements. | Done |

## Proposed new features

1. **Closed-loop BO campaigns:** already implemented independently of “Suggest next mixture…”. Campaigns choose initial conditions, run experiments, extract targets, update the model and select subsequent runs; records include conditions, targets, predictions and uncertainty. Limits cover mixtures and electrochemical settings. Stop/resume and explicit interrupted-attempt exclusion also exist. Automatic holds for scientifically unexpected results and richer model/acquisition provenance would be additional work; define those criteria before automating them.
2. **Guided physical validation:** worthwhile next feature. Start by importing independent balance measurements and producing a workspace-linked report with apparatus configuration, dates, routes and operator-defined acceptance criteria. Balance integration and automated test execution can follow once the measurement procedure and actual hardware interfaces are known. Such a tool documents evidence; it does not manufacture validation.
3. **Headless/remote operation:** the engine already runs independently of Qt and has authenticated loopback IPC usable by local Python clients. It currently allows one controlling client, rather than a multi-user monitoring service. A stable scripting interface, read-only observers and an authenticated remote service are separate additions. Do not expose the existing trusted local Python-object transport directly to a network.

## Validation

- Complete suite with the optional browser dependency: 155 tests passed.
- Full discovery with NiceGUI deliberately blocked at import: 153 tests passed and only the two legacy browser checks skipped. This checks optional-dependency handling without uninstalling the developer environment.
- Application type checking (`adapters controllers engine fluidics runze storage ui`): zero errors.
- Targeted Ruff (`E9,F`) and diff whitespace checks: passed.
- The new worker-failure tests use mocked process and pipe failures. No physical instruments were operated, and no new hardware/runtime compatibility claim is made.

GitHub Actions remain disabled. The changes do not alter pump speeds, fluid-transfer commands, simulation pacing defaults or BO selection policy.
