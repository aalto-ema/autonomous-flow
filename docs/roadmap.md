# Experiment design roadmap

Status on 15 December 2026. The original [literature review](autonomous-experimentation.md) explains the research goals.

| Priority | Available now | Next check |
|---|---|---|
| 1. Qualify observations | Batch references, blanks, post-run current flags and review notes | Define control roles and acceptance rules before automatic holds can govern a queue. |
| 2. Confirm a candidate | Fresh preparations, repeats and final confirmations | Compare a randomized baseline and candidate block with a predeclared effect size. |
| 3. Choose a response | CA windows, charge, stability and voltammetric targets | Validate the chosen objective on representative noisy traces and retain units and versions. |
| 4. Benchmark selection | Seeded synthetic campaigns with a known control optimum | Compare modes with equal budgets across seeds, drift and carryover. |
| 5. Bound adaptive runs | Engine-owned campaigns, checkpoints, resource limits and recovery checks | Verify interruptions and recovery on the actual apparatus under supervision. |

The first physical pilot can use one established reference system, two compositions and one flow mode. Predeclare acceptable blank signal, reference drift and the smallest meaningful response difference. Compare the candidate and baseline using fresh preparations and report how much liquid and time confirmation costs. These measurements decide whether a longer search on this instrument is worth running. [Existing physical validation protocol](migration/hardware-validation.md)

## Independent concepts from the apparatus and operator workflow

These are design hypotheses devised for this workspace. Their originality is relative to this review. A worldwide novelty or patent search would answer a different question.

| Concept | How a scientist would use it | Smallest informative prototype |
|---|---|---|
| **Draw the curve you remember** | A researcher remembers a shoulder on the reverse CV sweep but has forgotten the sample name. Sketch a potential interval, direction and rough shape to retrieve similar segments from saved curves. Highlight the matched segment on each raw trace so the scientist can judge it. | Index existing CV branches locally. Rank a set containing a shoulder, a single peak and a reversed sweep. Test whether a blinded user retrieves the intended trace faster than browsing filenames. |
| **Show which recipes the pump sees as identical** | The delivery review flags repeated step patterns. A future editor could shade intervals of requested fractions that compile to the same per-source stroke commands at the selected volume. A scientist can move a point by the smallest command-changing increment or mark two rows as deliberate physical replicates. | Compile a one-stock series across a rounding boundary with the existing planner. Display both recipes, the shared command vector and the first distinguishable step. Gravimetry can then determine which command differences are physically resolvable. |
| **Reconstruct the last certain location of a sample** | After a power loss, select a mixture and ask where it could still be. Combine the last confirmed transfer, an interrupted command and the plumbing graph to highlight possible locations in the syringe, vessel and lines. Record the operator's inspection alongside the checkpoint. | Interrupt a simulated transfer between aspiration and confirmed dispense. The diagram should show both plausible locations and narrow them after an inspection entry, without issuing a device command. |
| **Record a prediction directly on the next plot** | Before acquiring a held-back recipe, draw the potential window, peak position range or late-time band where a discriminating feature is expected. Lock and timestamp it. Overlay the prediction on the first acquired trace and keep later reinterpretations as separate annotations. | Two lab members make different predictions for the same queued recipe. A blinded reviewer can see which prediction the acquired data support and recover both original annotations after export. |
