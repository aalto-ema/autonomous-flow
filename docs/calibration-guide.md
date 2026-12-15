# Guided water calibration

Open **Laboratory → Calibration**. The guide stores readings in the active workspace, commands water preparation and collection, and can correct the volume-to-step conversion after a measured verification. Use **Try simulation** to rehearse with virtual cylinder readings; simulation and instrument workspaces remain separate.

The initial acceptance limit is **±5%**: a 10 mL test passes between 9.5 and 10.5 mL. Change the limit to suit the experiment. A passing result describes the tested volume, speeds, liquid and path; it does not establish accuracy for every small component addition.

For screenshots, follow [the cylinder and water-test tutorial](getting-started/README.md#05-choose-a-readable-collection). Check the active syringe conversion on **Home**. In **Laboratory → Apparatus**, select the syringe or a tube destination to reach its settings. The plumbing profile saves route volumes separately from calibration evidence, stock assignments and line states.

## 1. Prepare

1. Finish any experiment or recovery. Connect and initialize the pump in **Laboratory → Instruments**. The electrochemical instrument is not needed.
2. Enter the cylinder's **capacity**, **smallest marked division** and acceptable delivery error. Optionally enter its identification and notes. Click **Save checked cylinder details**.
3. Have sufficient clean water and waste capacity available. Preparation consumes water in addition to the measured collections. Keep source and discharge heights representative of actual use.

The default collection is 10 mL. The guide requires at least 20 marked divisions and 10% cylinder headroom. For example, 0.5 mL graduations permit a 10 mL collection in a cylinder larger than 11 mL; 1 mL graduations require at least 20 mL and 22 mL capacity. This is a readability guard, not a certificate of measurement uncertainty. Enter the actual markings rather than accepting the defaults unchecked.

Stand the cylinder level, read the bottom of the water meniscus at eye level, and allow bubbles and droplets to settle consistently. Collect directly into the cylinder. Pouring from another vessel adds retained-water error, especially for glassware marked to contain. See [BRAND's volumetric measurement guide](https://www.brand.de/brand/contentserv_data/Context/BRAND%20GMBH%20%2B%20CO%20KG/Dokumente/Produkte/Broschuere/volumetric_measurement_EN.pdf) and [NIST's volumetric calibration procedures](https://nvlpubs.nist.gov/nistpubs/ir/2019/NIST.IR.7383-2019.pdf).

## 2. Measure tube volumes

Choose each route in **Tube volumes**; the guide shows its exact endpoints and current configuration. There are two ways to enter a value:

- **Water withdrawn to fill a dry route:** with the instruments idle, isolate the route and fill it independently with water using a hand syringe. Record the cylinder decrease, excluding any water retained in the filling syringe or spilled. Reconnect correctly before operating the pump.
- **Estimate from tubing dimensions:** enter internal diameter, length and any independently known fitting or cell capacity. The app calculates the cylindrical volume and labels it as an estimate.

Click **Record this route** for each measurement. Repeated readings of the same type are averaged. Use **Clear route readings** before switching methods. **Review and apply tube volumes** shows every proposed change before writing the plumbing configuration. Unchanged bottle identities keep their stock assignments; old delivery plans are invalidated.

The complete flow-cell clearing route includes the shared common line and cell effluent, while individual source and destination entries exclude the common line. The guide explains this intentional overlap. Rinse doses, clearance margins and vessel reserve are separate operational allowances, not measured tube capacities.

A large delivery collection does not improve the readability of a small tube-volume difference. Use a finer independent measure for small tubes, or retain an explicitly labelled dimensional estimate. The pump being calibrated cannot independently measure its own displacement error; tube-capacity measurement therefore remains a manual step.

## 3. Collect water automatically

For a dosing correction:

1. Choose **Syringe delivery · correction allowed**. This uses the configured water port.
2. Set **Collection target**, **Dispense / handling speed** and **Aspiration speed**. Defaults are 10 mL, 75 rpm and 10 rpm. Use speeds representative of the intended operation.
3. Route syringe OUT and the mixing-vessel discharge to waste. Click **Prepare water path to waste…**, review the setup, and confirm. The app fills and conditions the path automatically.
4. Place the empty cylinder beneath the syringe OUT discharge tip, above the collected water. Click **Run one collection…**. The app splits the target across full and partial syringe strokes automatically.
5. Enter **Initial** and **Final** cylinder readings, then click **Save cylinder reading**. Empty the cylinder and repeat until three collections at the same target and speeds are recorded. Do not purge between these direct syringe collections: the path stays water-filled.

In simulation, **Use virtual cylinder reading** supplies a clearly simulated reading. Its independent virtual syringe delivers 4.85 mL per nominal 5 mL stroke, allowing the entire correction workflow to be exercised.

To check the complete recipe path, choose **Bottle-to-vessel delivery · validation only**, select a bottle containing water, and prepare again. Keep the original route tubing and collect at the mixing-vessel inlet instead of in the vessel. This uses the existing common-line transfer and final air chase. Route tests are reported but cannot supply a syringe correction: tube retention and air effects must not become a global pump scale factor.

## 4. Verify a correction before using it

After at least three consistent direct syringe collections:

1. Empty the cylinder and put it back under syringe OUT.
2. Click **Calculate correction and run verification…**. The app proposes an effective full-stroke volume and immediately performs a fresh collection with that temporary conversion, at the same target and speeds.
3. Read the cylinder and click **Save cylinder reading** in this step.
4. If the measured verification passes the chosen limit, click **Use verified correction for future dosing**. Otherwise inspect the apparatus, repeat the measurements, or keep the current calibration.

For example, repeated 9.7 mL collections for a 10 mL command imply an effective 4.85 mL full stroke instead of 5 mL. Future requests then use more motor steps. The verification checks whether that change actually produces the requested volume.

The most recent three to five matching baseline collections supply the estimate. Excessive variation blocks a correction. Corrections outside 4–6 mL effective capacity for the nominal 5 mL syringe are rejected for investigation. The original conversion remains active between verification runs and after an interrupted verification. A fresh passing reading is required before activation; a later failed verification blocks activation.

Activation changes the shared controller conversion used for dosing, flow calculations and planning, saves the verified capacity for reconnects/restarts, and invalidates plans prepared with the old calibration. It does not install a separate per-route correction curve. Passing at 10 mL with water still requires follow-up tests at representative small additions and with the intended liquids. See [volume definitions and error mechanisms](volume-calibration.md).

## 5. Review, finish and save files

**Review** lists commanded and measured volume, error, path and verification result. The exported file also records the original target. A completed collection with a mistaken reading can be excluded and repeated; its record remains in the history. Evidence supporting an activated correction cannot be removed this way.

Click **Finish: purge common and outlet lines to waste…** after moving the OUT tube back to waste. This automatically clears the common and syringe outlet paths with air. Source tubes can still contain calibration water. Restore the original bottles and connections, inspect line contents and use the normal maintenance/priming controls before experiments. The guide deliberately leaves source states unknown instead of declaring them ready.

Use **Stop instruments** for an immediate interruption. Interrupted motion requires the normal physical recovery workflow before calibration can continue. The unfinished calibration marker survives a restart; experiments and plumbing changes remain blocked until the guide's final purge is completed. If the app restarted, prepare the water path again before collecting.

- **Save progress** saves the cylinder details and notes. Each recorded measurement is saved immediately.
- **Export file… / Load file…** saves or restores a versioned JSON report. Save edited cylinder details first. Loading archives the current session, checks mode and port identities, and does not move instruments or apply a dosing correction. Loaded tube readings can be reviewed and applied. Historical delivery results remain visible, but fresh measurements and verification are required to activate a correction.
- **Export measurements CSV…** exports collection records for analysis.
- **New session…** archives the current session; it does not reset an already active dosing calibration.

Workspace files are `calibration.json` (readings and workflow), `calibration-history/` (archived sessions), `plumbing.json` (applied route volumes), and `instrument-profile.json` (verified dosing conversion and evidence identifiers). Simulation files cannot authorize real-instrument corrections.

## Validation performed

Automated tests cover collection, correction, passing and failed verification, interrupted movement, persistence failure, reload, tube configuration, stock-assignment preservation, file import and the Qt workflow at 1024×720. The real-device path calls the existing Runze sequencer, status checks, stop handling and recovery checkpoints. These software tests do not replace the first physical water calibration on the assembled instrument.

### Checking small doses

Choose **Bottle → mixing vessel** in the collection step. For a 0.2 mL working dose, set **Total in cylinder** to 10 mL and **Doses per cylinder** to 50. Use water and the same tubing and speeds used for delivery. Prepare the line first, then collect all 50 doses into a single cylinder. Each transfer has its own motor-step rounding and air chase. Enter one initial and final reading for the whole collection. Use a cylinder with at least 10% spare capacity and at least 20 readable divisions over the collected volume.

The reported mean dose is total measured volume divided by the number of transfers. This tests average delivery along the route. It cannot resolve variation between individual doses or identify the cause of an error. Repeat the whole collection independently. Route checks never change the syringe correction.

## Independent balance check

1. Open **Design → Review and run** and record the recipe target and pump setting. Divide the displayed µL by 1,000 to get mL. Use the actual workflow and RPM for each observation.
2. Weigh the same receiver before and after each delivery. Use the density for your liquid and conditions. Save one row per delivery in a UTF-8 CSV using the header below. The numbers are illustrative.

```csv
source,workflow,rpm,requested_ml,commanded_ml,mass_before_g,mass_after_g,density_g_ml
Water,stopped flow,100,1.5,1.5,25.000,26.497,0.998
Water,stopped flow,100,1.5,1.5,26.497,27.984,0.998
```

3. Open **Laboratory → Calibration → 5 · Review → Check delivery from balance CSV…** and select **Open**. Pick the CSV. Expand the details to compare mean delivery with both the recipe target and the rounded setting. Negative bias means less liquid arrived.
4. Find the JSON report in `delivery-validation/` in the active workspace. It includes the raw CSV, file digest, group statistics and calibration at import. That context cannot establish which calibration was in force for an older measurement. Importing a report never moves the pump or activates a correction.

For a summary without a workspace report, run `python scripts/validate_delivery.py readings.csv --output summary.csv`.
