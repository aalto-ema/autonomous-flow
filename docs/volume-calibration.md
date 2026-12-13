# Volumes and delivery calibration

The app predicts delivery from syringe motion and configured fluid paths. Delivered liquid and resulting concentration require measurement on the assembled apparatus. This review covers the current recipe preparation, step conversion and line-clearing code.

## Which values to measure

| App quantity | Meaning and how to obtain it |
| --- | --- |
| Source tube volume | Internal capacity from the bottle intake tip to its selector port, including fittings. Measure each route after assembly. |
| Destination tube volume | Internal capacity from the selector port to the destination boundary. For the cell, this is the loading boundary used to place sample at the cell. |
| Common-line volume | Selector common port to syringe inlet. Configured separately in the workspace plumbing profile. Measure this route separately. |
| Syringe outlet volume | Syringe outlet to its waste discharge. Used to clear that path. |
| Full flow-cell route volume | Complete route through the common line and cell to its outlet, as defined by the controller. Used for full-route clearing. |
| Usable for recipes | Operator-entered bottle allowance after reserving liquid for priming, cleanup and manual handling. Verify bottle contents and revise after interruptions. |
| Recipe target | Calculated addition of a component to the mixture. |
| Pump setting | Recipe target rounded to integer syringe steps. This is a nominal command. |
| Total mixture volume | Planned amount covering route conditioning, cell loading, measurement consumption or repeat displacements, and vessel reserve. |
| Fresh mixture between measurements | Chosen displacement between stopped-flow measurements. Verify replacement at the electrodes experimentally. |
| Rinse volumes | Chosen cleaning doses. Validate with blanks or carryover measurements. The source-line rinse field adds extra water to the route allowance. |
| Reserve and chase margins | Operational allowances for residual vessel liquid and clearing boundaries. Establish by testing the physical apparatus. |

For a straight cylindrical tube, estimate V(mL) = π × ID(mm)² × length(mm) / 4000. A 1 mm internal diameter and 500 mm length give 0.393 mL. Internal diameter tolerances matter because volume depends on its square.

Verify a detachable route by filling it completely without bubbles and determining the retained water mass relative to its dry mass. Keep the outside dry and use water density at the measured temperature. Alternatively, meter a fill independently and observe the liquid front at defined endpoints. A fill inferred solely from the pump under investigation cannot independently establish its calibration. Include fittings and valve cavities in the applicable route without counting the shared line twice.

## Code findings

1. **Several shipped values are provisional.** config/runze_setup.py assigns 2/3 mL to multiple tubes based on equal cut lengths. The 0.325 mL selector-to-cell value is marked approximate. The 0.2 mL vessel reserve has a calibration TODO. The full cell route defaults to 0.650 mL. A workspace's plumbing.json may override these values. Incorrect boundaries can leave sample upstream, consume too much sample during loading or leave rinse water at the electrodes.

2. **Step rounding is real and explicitly represented.** runze/sy01b.py uses 6000 steps for a nominal 5 mL syringe. One step is 0.8333 µL and nearest-step rounding contributes up to about 0.4167 µL per independently requested addition. For a requested 50.4 µL, the nominal command is 50.0 µL, an error of about −0.79%. Exact multiples can have zero rounding error. Separately requested water aliquots round separately. Common-line transfer strokes partition an integer step total, preserving that nominal total.

3. **The driver allows a positioning discrepancy.** move_plunger_to_position accepts a final position within one step for moves of at least 100 steps. Smaller moves and all moves ending at zero require the exact reported position. Completed blocking absolute moves log their start, target, reported final position and elapsed time; discrepancies also produce warnings. A nonzero residual after emptying now fails verification before the next component. A nearby comment records an empirically observed one-step difference. Thus a successful move can include a 0.8333 µL nominal position discrepancy. Its net effect across aspiration and dispense depends on both endpoints.

4. **Calibration defaults to nominal, with verified correction available.** The controller starts with a 5 mL capacity unless a verified effective capacity is saved in the instrument profile. **Laboratory → Calibration** collects repeated water deliveries, proposes a global volume-to-step correction, and requires a fresh passing measured verification before activation. It preserves the previous conversion during ordinary operation until that activation. There is no measured per-route correction curve. See the [guided calibration instructions](calibration-guide.md).

5. **Air and line condition are model assumptions.** The common-line method repeatedly aspirates from a primed source into an air-filled common line and dispenses toward the vessel, followed by an air chase. Air compression, residual films, retained drops, leaks, source-line de-priming and pressure-dependent transients can make actual transfer differ from plunger displacement. Their contribution on this apparatus remains unmeasured.

6. **Concentration provenance matters.** Recipe concentrations use requested proportions. New saved protocol contexts additionally record nominal step-rounded delivery information and nominal substance concentrations. New autonomous campaign observations use the nominal commanded fractions for model training and retain the requested values separately; older records keep their original basis. Neither determines the concentration of liquid actually delivered. Existing preview/execution boundary tests verify matching integer-step totals.

These findings identify plausible error mechanisms. They do not establish which mechanism caused the previously reported shift. Empirical compensation requires measurements.

## A practical calibration experiment

Use the same tubing, source positions and transfer sequence as experiments. Test water delivery into a tared mixing vessel at several representative addition volumes, including the smallest intended addition and volumes on both sides of a transfer-stroke boundary.

Repeat each condition at least five times. Compare the first dose after priming with later doses and test the actual aspiration and dispense speeds. Record requested volume, nominal volume, delivered mass, temperature, port, speed, initial line condition and whether drops arrive after motion stops. Account for evaporation and use a balance suitable for the smallest addition.

Calculate delivered volume from mass divided by density. Report mean bias and standard deviation. Compare direct syringe discharge with complete source-to-vessel transfers to locate where additional error appears. Then test complete mixtures with an independent concentration measurement, such as a suitable optical tracer.

An approximately constant missing amount suggests retained drops or route/priming effects. A constant percentage suggests a scale/calibration issue. Dependence on speed, direction, dwell time or stroke count suggests mechanical or fluidic dynamics. These are diagnostic clues, not unique diagnoses.

## Published evidence

The closely related eLab platform used a Runze SV-07 and SY-08 with a 5 mL syringe. Water gravimetry found mean relative errors below 2% for targets above 50 µL. Electrochemical outliers were concentrated among analyte additions below 200 µL, leading the authors to use 200 µL as their subsequent minimum. Their operating limit needs independent validation for this SY01B apparatus. [Automated electrochemistry study, Digital Discovery](https://pubs.rsc.org/en/content/articlehtml/2024/dd/d4dd00186a)

A microflow metrology study calibrated delivery gravimetrically and found greater error with polypropylene syringes than glass syringes due to compliance. [Batista and colleagues, Flow Measurement and Instrumentation](https://doi.org/10.1016/j.flowmeasinst.2020.101691)

Mechanical maintenance also affects flow. Experiments on syringe-pump guide rods found considerably greater flow fluctuations after lubricant removal. This demonstrates a mechanism in the tested pump design and does not specify maintenance for the enclosed Runze unit. [Leuthner and Hayden, Lab on a Chip](https://pubs.rsc.org/en/content/articlehtml/2024/lc/d3lc00698k)

The SY-01B V1.0 manual lists 6000 steps and accuracy ≤1% at the full rated stroke. A full-stroke specification does not establish accuracy for every small aliquot. Match the manual to the installed hardware revision. [Runze manual](https://es.runzefluid.com/uploads/file/sy-01b-user%27s-manual-v1-0.pdf)
