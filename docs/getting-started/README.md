# Autonomous Flow · From setup to first result

Start in simulation. Follow the first 14 screens to configure a water blank, verify a syringe correction and export a five-second current trace. Then use the bench checklist or pick a specific case.

[Download the printable A4 guide](first-experiment.pdf) · [Installation](../../README.md#install-and-launch) · [Bench checklist](#bench-move-to-the-instrument-workspace)

> All screenshots come from the desktop simulator. The example ports, speeds and potentials are for practice. Use the actual plumbing, independent measurements and your lab’s approved method on hardware.

## Find a step

**Setup**

[Open a practice workspace](#01-open-a-practice-workspace) · [Trace the liquid path](#02-trace-the-liquid-path) · [Match each selector port](#03-match-each-selector-port) · [Set up a water blank](#04-set-up-a-water-blank)

**Water calibration**

[Choose a readable collection](#05-choose-a-readable-collection) · [Measure what each tube holds](#06-measure-what-each-tube-holds) · [Collect three samples](#07-collect-three-samples) · [Test a correction before using it](#08-test-a-correction-before-using-it) · [Finish calibration and save evidence](#09-finish-calibration-and-save-evidence)

**First experiment**

[Load a five-second measurement](#10-load-a-five-second-measurement) · [Check the number of preparations](#11-check-the-number-of-preparations) · [Read the plan and start the run](#12-read-the-plan-and-start-the-run) · [Follow the live experiment](#13-follow-the-live-experiment) · [Check and export your first result](#14-check-and-export-your-first-result)

**At the bench**

[Move to the instrument workspace](#bench-move-to-the-instrument-workspace)

**Practical cases**

[Add a stock and set its share](#case-a-add-a-stock-and-set-its-share) · [Repeat a result or save a template](#case-b-repeat-a-result-or-save-a-template) · [Compare three mixtures at two potentials](#case-c-compare-three-mixtures-at-two-potentials) · [Check a small dose at the vessel](#case-d-check-a-small-dose-at-the-vessel) · [Run an eight-experiment search](#case-e-run-an-eight-experiment-search) · [Read the search results](#case-f-read-the-search-results) · [Recover after stopping and wash lines](#case-g-recover-after-stopping-and-wash-lines) · [Save a named session](#case-h-save-a-named-session) · [Insert a blank after every three samples](#case-i-insert-a-blank-after-every-three-samples) · [Compare traces and share the analysis](#case-j-compare-traces-and-share-the-analysis)

---

## 01. Open a practice workspace

**Home**

Start with a fresh simulation. You will calibrate a virtual syringe, run one water blank and export its current trace. No instruments are needed.

[![Home before connecting. Look for SIMULATION beside the app name and Connect simulated instruments under Workspace status.](images/start.png)](images/start.png)

*Home before connecting. Look for SIMULATION beside the app name and Connect simulated instruments under Workspace status.*

1. Open the project folder containing **app.py** in VS Code. Select a Python 3.12 or newer virtual environment with **Python: Select Interpreter** and open a new terminal. To create one first, run `python -m venv .venv` and select it.
2. Install the app once with `python -m pip install -e .`
3. Launch with `python app.py --simulate --data-dir ./simulation/tutorial`
4. Use the same folder to return to your work or a new one for a fresh calibration. Check **SIMULATION** in the top bar. Click **Connect simulated instruments**. Wait until both Pump and Measurement show **connected**. Leave **Load simulation example** for the experiment step.
5. Open **Laboratory → Simulation**. Select **Fast walkthrough** and click **Apply pacing** for calibration. You can slow it down again to watch the experiment.

> Already in the app? When idle, **Try simulation** opens its usual simulation workspace. Examples replace the current draft and simulated bottle assignments. Save work you want to keep first.

---

## 02. Trace the liquid path

**Laboratory → Apparatus**

Find the selector, the syringe and the mixing vessel. The lines show possible connections. The selector opens one port at a time.

[![The syringe valve connects to the selector by the common line. The dashed link to EmStat is electrical.](images/apparatus.png)](images/apparatus.png)

*The syringe valve connects to the selector by the common line. The dashed link to EmStat is electrical.*

1. Open **Laboratory → Apparatus**. Click a component to open its settings. Follow Water to the SV07 selector. The syringe draws liquid through the shared line, then the selector switches to the mixing vessel for delivery.
2. Follow the route back from the mixing vessel. The syringe draws the mixture, then delivers it through the selector to the flow cell. Locate cell effluent, selector waste and syringe outlet waste separately.
3. Click **Edit apparatus / add source…** below the diagram to open **Connected ports**. Scroll down if the button is below the window.

> For a real setup, trace each tube end to end before any motion. Dragging symbols or using **Edit tubing connections…** changes the drawing only. If the physical route differs from the supported path, resolve that difference before running.

---

## 03. Match each selector port

**Laboratory → Apparatus → Edit apparatus / add source…**

A port tells the app where a tube goes. The liquid inside a stock bottle is assigned separately.

[![Connected ports in the practice profile. The numbered rows correspond to positions on the selector.](images/ports.png)](images/ports.png)

*Connected ports in the practice profile. The numbered rows correspond to positions on the selector.*

1. For the tutorial, check the example rows. Port **7** supplies water and **8** supplies air. Port **5** goes to the vessel, **3** to the cell and **4** to waste. Ports **6** and **9** are available for stock bottles. Leave the defaults unchanged.
2. For your apparatus, select the actual **Connection** on each numbered row. Give each bottle a distinct label. Set unconnected rows to **Unused**. To add a source, choose **Stock bottle** on its actual row.
3. **Tube volume (mL)** is the liquid held along that route. Use measured values or document estimates. You can refine them in Calibration. Do not enter the bottle size here.
4. Use **Save draft…** and **Load draft…** for edits in progress. Choose **Cancel** for the unchanged tutorial. For a real setup, choose **Apply ports** when idle. **Save plumbing profile…** saves the applied routes. **Load profile for review…** opens them for inspection.

> Blocked while applying? Finish any prepared mixture, pending calibration purge, queue or recovery first. Idle instruments can stay connected. Recheck bottle assignments after applying.

---

## 04. Set up a water blank

**Laboratory → Bottles and stocks**

For the first run, leave just the built-in water source enabled. A blank lets you learn the workflow without creating stocks.

[![Water is checked. The two test liquids are off. Zero enabled stocks is correct for water alone.](images/bottles.png)](images/bottles.png)

*Water is checked. The two test liquids are off. Zero enabled stocks is correct for water alone.*

1. Find **Water (built in)**. Leave **Use** checked for water and unchecked for both test liquids. Open **Recipe defaults** on water and keep **Fill remaining mixture volume**.
2. Click **Save assignments** if you changed a bottle. Check the saved count below the list. Water fills the entire mixture when there are zero enabled stocks.
3. Find **inspect tube…** beside each bottle. The simulation starts with air in the tubes. On the bench, record **Air filled** or **Primed with its assigned stock** only after inspecting. If uncertain, choose **Unknown** and resolve it before use.
4. Leave **Recipe mL** at **Not tracked** for now. Later, enter the available mL after reserving liquid for priming, washing and manual work. Save assignments first, then edit the volume and press Tab.

> Recording a line condition does not move liquid. Water left in a stock tube after calibration is not proof that the tube is primed with its assigned stock.

[Back to the guide index](#find-a-step)

---

## 05. Choose a readable collection

**Laboratory → Calibration → 1 · Prepare**

A syringe test asks how much water actually arrives when the app commands a known volume. First tell the app what your cylinder can resolve.

[![The practice cylinder holds 25 mL, has 0.1 mL marks and uses a 5% delivery tolerance.](images/cylinder.png)](images/cylinder.png)

*The practice cylinder holds 25 mL, has 0.1 mL marks and uses a 5% delivery tolerance.*

1. For practice, enter **25 mL** for capacity, **0.1 mL** for the smallest marked division and **5%** for acceptable delivery error. On the bench, read the cylinder markings and choose the tolerance required for your work.
2. Check the suggested collection. The app requires at least **20 divisions** across the target and capacity of at least **1.1 times** that target. With 0.5 mL marks use at least 10 mL. With 1 mL marks use at least 20 mL and a cylinder holding at least 22 mL.
3. Add an identifier and notes if useful. Click **Save checked cylinder details**. Wait for the save to finish, then choose **2 · Tube volumes**.

> At a 10 mL target, 5% allows a difference of 0.50 mL in either direction. A reading from 9.50 to 10.50 mL passes this example. The chosen limit applies to this test.

---

## 06. Measure what each tube holds

**Laboratory → Calibration → 2 · Tube volumes**

Tube capacity determines how much liquid fills a path. Measure it independently of the syringe being calibrated.

[![The example estimate is 0.393 mL. The configured value stays unchanged until recorded readings are applied.](images/tubes.png)](images/tubes.png)

*The example estimate is 0.393 mL. The configured value stays unchanged until recorded readings are applied.*

1. Choose a route and read the endpoints underneath. For practice, preview **Estimate from tubing dimensions** with **1 mm** internal diameter, **500 mm** length and **0 mL** extra. Leave the estimate unapplied and continue to step 3.
2. At the bench, use the actual internal diameter, length and any known fitting volume. Alternatively choose **Water withdrawn to fill a dry route**. With the system idle, fill the isolated path independently, then enter cylinder levels before and after. Account for water left in the filling tool. Use a finer measure if the drop is too small to read.
3. Click **Record this route** for each bench reading. Repeats of one method are averaged. Clear old readings before switching methods. Select **Review and apply tube volumes…**, inspect each change and confirm. Restore connections before operating.

> Exclude the shared common line from individual port volumes. The complete cell clearing route includes the common line, selector-to-cell tube, cell and effluent. Check the displayed endpoints to avoid double counting.

---

## 07. Collect three samples

**Laboratory → Calibration → 3 · Collect water**

Start with direct syringe delivery. Preparation runs to waste. Only the subsequent collections belong in the measuring cylinder.

[![A completed first collection awaiting a reading. The prepared path and speeds appear above Run one collection.](images/collect.png)](images/collect.png)

*A completed first collection awaiting a reading. The prepared path and speeds appear above Run one collection.*

1. Choose **Syringe delivery · correction allowed**, the water port and **10 mL** total. Use the practice defaults of **75 rpm** dispensing and **10 rpm** aspiration. For real tests use approved, representative speeds and the target chosen for your cylinder.
2. Click **Prepare water path to waste…**. Check clean water, empty syringe, open air port and both syringe OUT and vessel discharge routed to waste. Keep the cylinder aside. Confirm and wait for **Prepared**.
3. Place an empty cylinder directly under **syringe OUT**, with the tip above the water level. Click **Run one collection…** and wait for completion. In simulation click **Use virtual cylinder reading** once. It saves the reading.
4. At the bench, let the water settle. Read the bottom of the meniscus at eye level on a level surface. Enter **Initial** and **Final**, then **Save cylinder reading**. Empty the cylinder after each reading.

> Repeat **Run one collection…** and save a reading twice more, for three collections total. Keep the same settings and leave the path water-filled. In a fresh simulation, expect 9.70 mL each time.

---

## 08. Test a correction before using it

**Laboratory → Calibration → 4 · Verify correction**

In this example, 9.70 mL is 3% below 10.00 mL. It passes the practice limit. We will still rehearse the optional correction.

[![The verification gave 10.00 mL. The active conversion is still 5.0000 mL until the operator activates the proposal.](images/verify.png)](images/verify.png)

*The verification gave 10.00 mL. The active conversion is still 5.0000 mL until the operator activates the proposal.*

1. Check the three baseline readings in **5 · Review**, then open **4 · Verify correction**. The app needs at least three consistent direct collections at matching settings.
2. Return the empty cylinder to **syringe OUT**. Click **Calculate correction and run verification…**. Confirm only when ready to collect. A fresh test starts immediately using the proposed conversion.
3. Record this fourth collection here. Click **Use virtual cylinder reading** in simulation, or enter the real cylinder readings and click **Save cylinder reading**. Check for a passing result in Review.
4. For practice, return to step 4 and click **Use verified correction for future dosing**. Confirm that the active conversion changes to **4.8500 mL per full stroke**. This changes future planning and dosing in this workspace.

> The proposal is 5.00 × 9.70 ÷ 10.00 = 4.85 mL per stroke. If results vary strongly or verification fails, keep the existing conversion. Check for bubbles, leaks and reading errors before repeating.

---

## 09. Finish calibration and save evidence

**Laboratory → Calibration → 5 · Review**

The app keeps the calibration path active until you finish the purge. Do this even if you decide to keep the previous calibration.

[![Review shows three baseline deliveries and one active verification. The Finish button appears below the measurement table.](images/finish.png)](images/finish.png)

*Review shows three baseline deliveries and one active verification. The Finish button appears below the measurement table.*

1. Check the **Target mL**, **Measured mL**, error and outcome for each row. In this example the three baseline rows show **−3.00%** and the verification shows **0.00%**.
2. Return **syringe OUT to waste**. Click **Finish: purge common and outlet lines to waste…** and confirm. Wait for completion and check that the water-path warning clears.
3. Use **Export file…** to save the calibration report as JSON. Choose **Export measurements CSV…** for a spreadsheet. **Load file…** restores compatible records for review. It does not activate a historical correction.
4. At the bench, restore bottles and inspect source tubes. The purge clears the common and outlet paths. Water may remain in individual lines. Restore the required line contents under your lab procedure before recording them in Laboratory.

> For the tutorial, stay in **SIMULATION**. If the app still says the calibration water path is active, return here and resolve the outstanding step before loading the experiment.

[Back to the guide index](#find-a-step)

---

## 10. Load a five-second measurement

**Home → Load simulation example → Design**

Chronoamperometry (CA) records current over time at a fixed potential. This exercise uses the simulated water blank.

[![The Measurement tab opens first. Applied potential, interval and duration are the three fields to check.](images/method.png)](images/method.png)

*The Measurement tab opens first. Applied potential, interval and duration are the three fields to check.*

1. In **Laboratory → Simulation**, change to **100% speed · previous pacing** and click **Apply pacing** to follow the steps. Leave **Fast walkthrough** selected if you prefer a quick run.
2. Return to **Home** and click **Load simulation example**. This prepares the simulated connections, sets the virtual source lines to air filled, enables water and creates one mixture row.
3. On **2 Measurement**, confirm **Chronoamperometry**, **0.5000 V**, **0.1000 s** sample interval and **5.0000 s** duration. Keep equilibration and pulse duration at **0 s**.
4. Choose **Stopped flow** and **1** measurement per mixture. Leave the other defaults unchanged. Stopped flow means liquid motion pauses for the reading. The pump still prepares, loads and cleans the cell.

> These are simulation settings. For a physical run use your approved cell, reference electrode, solution, method, speeds and cleaning procedure. The example cannot establish appropriate settings for your cell.

---

## 11. Check the number of preparations

**Design → 1 Recipe**

A row makes a fresh mixture. Several measurements of one mixture and several freshly prepared mixtures answer different questions.

[![One recipe row and a summary of 100% water. There is no percentage column when water is the only ingredient.](images/recipe.png)](images/recipe.png)

*One recipe row and a summary of 100% water. There is no percentage column when water is the only ingredient.*

1. Click **1 Recipe**. Read the experiment name. It should include **CA 0.5 V**, **5 s**, **water only** and **Stopped flow**. Do not click **Add mixture** for this example.
2. Read the percentages below the table. The first row should have **0% stocks** and **100% water**. If a stock column appears, check the enabled sources or reload the water-only example.
3. For a named record like the screenshots, complete Case H before reviewing. Check the total below the buttons. One fresh preparation and one reading give one measurement. To remove an accidental extra row, click its name and choose **Remove**.
4. Click **Review delivery plan** and wait for **3 Review and run**. This step calculates the deliveries. The queue starts only after the next confirmation.

> If you want three independent mixtures later, duplicate the row twice. To take three readings from a single preparation, keep one row and change **Measurements per mixture** instead.

---

## 12. Read the plan and start the run

**Design → 3 Review and run**

Look at both the small recipe table and the larger liquid budget. They answer different questions.

[![In this run about 1.49 mL goes into the mixture, while the estimated total water draw is 13.40 mL.](images/review.png)](images/review.png)

*In this run about 1.49 mL goes into the mixture, while the estimated total water draw is 13.40 mL.*

1. Check **one experiment** with CA at 0.5 V for 5 s. Verify the only recipe source is water. The table shows µL (1,000 µL = 1 mL). **Recipe target** is the calculated share for that mixture. **Pump setting** rounds it to motor steps using the active calibration.
2. Select **Show pump steps, strokes and rounding** for detail. Neither number is a cylinder reading. Look below for **Estimated draw including priming and rinses** and the waste estimate. Values depend on plumbing, calibration and line state. For a batch, **Same liquid steps as** appears when rows have the same ordered liquid transfers, step totals and stroke counts. Keep intentional repeats. Check whether a small requested change disappeared during rounding. Methods can differ.
3. For this simulation, leave **Free waste space** at **Unchecked**. At the bench verify available liquid and waste space with a margin. Enter the remaining usable waste capacity in mL. Unchecked skips this comparison.
4. Scroll through **Protocol overview**. If the route, count and estimates match, click **Start reviewed queue** once. Monitor opens automatically.

> If you edit a source, tube, method or calibration, build a fresh plan. The nominal time estimate excludes valve and communication delays. A five-second acquisition is only one part of the run.

---

## 13. Follow the live experiment

**Monitor → Live experiment**

Watch the current stage and point count. A blank plot during liquid preparation is expected.

[![The flow cell and EmStat are highlighted during acquisition. On laptops the display switches from the liquid path to the curve.](images/live.png)](images/live.png)

*The flow cell and EmStat are highlighted during acquisition. On laptops the display switches from the liquid path to the curve.*

1. Keep **Follow stage** on. Watch the route during priming, delivery and loading. Arrows indicate commanded direction. The last instrument report shows the most recently reported position. Neither measures delivered volume.
2. During acquisition, check the increasing point count. Toggle **Apparatus** or **Measurement curve** to keep your preferred view. **Previous trace** overlays the preceding trace of the same technique. Recheck conditions before comparing.
3. Open **Protocol history** to inspect a step that passed quickly. **Event log** records messages and can filter to **Failures and stops**. Return to **Live experiment** to see the plot.
4. Wait for cleaning and **Queue finished** before choosing **View results**. Nominal finish time excludes delays and simulation pacing. A finished curve alone does not mean cleanup has ended.

> **Pause** requests a pause after the current stage. Continue from **Design → 3 Review and run → Resume paused queue**. **Stop instruments** requests an immediate abort and may require recovery. Closing the window is not a stop command.

---

## 14. Check and export your first result

**Results → Actions…**

A completed row, a trace covering the requested interval and a readable file are the three checks for this tutorial.

[![The selected water blank is marked completed. The simulated current falls towards zero and the time axis ends at 5 s.](images/results.png)](images/results.png)

*The selected water blank is marked completed. The simulated current falls towards zero and the time axis ends at 5 s.*

1. Open **Results** and select the completed water-only row. If you cannot find it, clear the search box and **Filters…**, then click **Refresh**. Choose **Selected measurement curves** and click **Update plot** if needed.
2. Check **Time (s)** from 0 to 5 and **Current (µA)**. Turn on **Show selected conditions and calculated metrics** to compare the saved method with your plan.
3. Choose **Actions… → Export loaded measurement curves (CSV)…**. Save as `water-blank.csv`. Open the file and check **x**, **current_uA** and **simulation**. This example spans 51 samples including both endpoints.
4. For an archive, choose **Actions… → Export figure, data and metadata bundle…**. Save the ZIP alongside your calibration report. Keep simulated exports separate from bench records.

> First run complete. A near-zero late current is expected for this simulated blank. For a stronger signal, try the synthetic control in the examples that follow.

[Back to the guide index](#find-a-step)

---

## Bench. Move to the instrument workspace

**Laboratory → Instruments**

Install the hardware dependencies in the same environment with `python -m pip install -e ".[hardware]"` and the matching .NET runtime. Choose **Check PalmSens SDK** in the Instruments workspace before connecting. This tests software startup only.

Use this checklist for a supervised first run after the simulation. Have an approved bench method, measured tubing, clean calibration water, a suitable cylinder and waste capacity ready.

[![The same connection controls in simulation. On hardware, choose the actual serial device instead of the simulated entry.](images/connect.png)](images/connect.png)

*The same connection controls in simulation. On hardware, choose the actual serial device instead of the simulated entry.*

1. With the app idle, close the tutorial. From the project folder run `python app.py --hardware` for the default instrument workspace. If your lab has an existing workspace, use its usual **--data-dir** path. Check **INSTRUMENTS** in the top bar.
2. Recheck **Laboratory → Apparatus** and apply your actual ports before motion. Under **Instruments** click **Find ports**, select the Runze serial port and click **Connect pump**. Click **Refresh instrument status**. If there is no reply, check the device, cable, port and competing serial apps before continuing.
3. If initialization is required, follow the lab startup procedure. **Maintenance → Manual controls → Initialize syringe** and **Home selector** can move hardware. Resolve unknown status before any collection. Repeat the water calibration with actual readings and finish the purge.
4. Restore and inspect sources. Save bottle assignments and confirm tube contents. Click **Connect EmStat** under **Instruments** and verify both connections on **Home**. If the SDK fails, check the runtime setup in the project README.
5. In **Design**, enter the approved method, select **1** measurement, verify **Show handling and cleaning settings**, and keep one recipe row. Use **Add mixture** if empty. Review stocks, routes, liquid demand and waste. Run under supervision and check Results.

> Simulation records do not calibrate physical instruments. Validate delivery at the mixing-vessel inlet before relying on doses. Resolve any discrepancy in tubing or device state with the operator before running.

[Back to the guide index](#find-a-step)

---

## Case A. Add a stock and set its share

**Laboratory → Bottles and stocks**

Try this case in simulation. The goal is one variable stock plus water. You can use a ready-made stock or practice creating your own.

[![The synthetic example enables a 1 mM stock on one port. Water fills the remaining percentage.](images/stock.png)](images/stock.png)

*The synthetic example enables a 1 mM stock on one port. Water fills the remaining percentage.*

1. For the shortcut, click **Home → Try a synthetic BO campaign**. It loads a simulated stock and method. You do not have to start a campaign. Return to **Laboratory → Bottles and stocks** to inspect the assignment.
2. To create a separate practice stock, click **Create stock…**. Enter a batch label such as **Practice A**. Choose a substance or click **New substance…**, add its name and select it. Enter **0.001 mol/L** for a simulated 1 mM solution. Use **Add component** for another dissolved substance, then **Save**.
3. On the correct bottle, choose the recorded stock, check **Use** and open **Recipe defaults**. Select **Choose separately for each mixture**. Keep water as the remainder and click **Save assignments**. Confirm the saved stock count.
4. Go to **Design → 1 Recipe**. Check the stock name in the column header. Enter **60** in the percentage field for 60% stock. With no other stocks, the summary should show **40% water**.

> **Keep constant across the batch** fixes that stock in every mixture. It will not have an editable percentage column. If a variable stock is missing, verify its port, assignment, Use checkbox and saved policy.

---

## Case B. Repeat a result or save a template

**Results → Repeat with edits…  /  Design → Templates…**

Use a result to repeat a completed experiment. Save a template when you want to reuse an entire batch, including rows with different methods.

[![The loaded draft has one fresh mixture with 60% control and 40% water. Check the stock identity and percentages before repeating.](images/mixture.png)](images/mixture.png)

*The loaded draft has one fresh mixture with 60% control and 40% water. Check the stock identity and percentages before repeating.*

1. To repeat a recipe, select one completed result and choose **Repeat with edits…**. Confirm the draft and inspect the rebuilt plan. The saved source identities, ports and fixed shares must match.
2. If you only need the method, choose **Actions… → Use selected measurement settings in a new draft**. Enter the intended composition separately. Older records may support only this option.
3. To reuse only acquisition settings, choose **2 Measurement → Save method…**. To save a batch, open **Design** with saved assignments and at least one mixture. Click **Save template…**, enter a descriptive name such as **Control 60 percent CA** and confirm.
4. To load it, click **Templates…**, select your saved name, inspect the preview, click **Apply** and confirm replacing the draft. Check the row count, conditions and percentages before **Review delivery plan**.

> A template does not store current bottle levels or physical readiness. If the stock IDs changed, check the new assignments and build a new recipe instead of assuming similar names mean the same bottle.

---

## Case C. Compare three mixtures at two potentials

**Design → 1 Recipe**

Prepare six independent samples in simulation. Test 20%, 40% and 60% stock at 0.45 V, then repeat those mixtures at 0.35 V.

[![The second set of three rows is labelled new conditions. Scroll through the review table to see the actual potential for each row.](images/series.png)](images/series.png)

*The second set of three rows is labelled new conditions. Scroll through the review table to see the actual potential for each row.*

1. In **SIMULATION**, load **Home → Try a synthetic BO campaign**. Open **Design → 2 Measurement** and verify CA at **0.45 V**, **5 s**, one measurement. Open **1 Recipe**, click the example row name and **Remove** it.
2. Click **Series…**. Choose the synthetic stock. Enter **20%** for Start, **60%** for End and **3** for Number of fresh mixtures. Click **OK**. Check that the rows are 20%, 40% and 60%. Water fills the balance.
3. Choose **Repeat all with new conditions…**. Set **Applied potential** to **0.35 V**, leave duration unchanged and click **Save**. Use **Conditions for selected…** instead if editing existing rows without adding any.
4. Click **Review delivery plan**. Verify rows 1–3 at **0.45 V** and 4–6 at **0.35 V**. Start the reviewed queue if desired. In **Results**, Ctrl-click or Cmd-click two matching mixtures to compare the curves.

> Series appends rows. Seven preparations usually means the original example was left in place. Check the percentages and remove the extra row before starting.

---

## Case D. Check a small dose at the vessel

**Laboratory → Calibration → 3 · Collect water**

A direct syringe test can pass while a small addition through the selector still misses its target. Check the complete route with water.

[![Bottle to mixing vessel is validation only. The hint confirms 50 separate deliveries of 0.2 mL.](images/doses.png)](images/doses.png)

*Bottle to mixing vessel is validation only. The hint confirms 50 separate deliveries of 0.2 mL.*

1. Finish any run and complete **1 · Prepare** with suitable cylinder details. Choose **Bottle → mixing vessel · validation only**. Select the bottle route to check and confirm that the actual source contains clean calibration water.
2. Set **Total in cylinder** to **10 mL** and **Doses per cylinder** to **50**. Check that the displayed dose is **0.2 mL**. Use representative settings. Click **Prepare water path to waste…** and wait.
3. Keep the original delivery tube. Place the empty cylinder at the **mixing-vessel inlet** to catch the deliveries instead of the vessel. Click **Run one collection…**. Record a single initial and final reading for all 50 doses.
4. Divide the collected volume by 50. For example, 9.80 mL gives **0.196 mL per dose**, 2% below the target. Repeat the complete collection independently. Restore the routing, finish the purge in **5 · Review** and inspect the lines.

> This checks mean delivery along that route. It cannot reveal individual dose scatter or justify a global syringe correction. Investigate route-specific losses separately.

---

## Case E. Run an eight-experiment search

**Home → Try a synthetic BO campaign → Autonomous**

Bayesian optimization (BO) uses each new result to choose the next experiment. This example searches for high late current using two variables.

[![Three random conditions and eight total runs leave five model-selected runs. Only the stock share and potential vary.](images/bo.png)](images/bo.png)

*Three random conditions and eight total runs leave five model-selected runs. Only the stock share and potential vary.*

1. In **SIMULATION**, select **Laboratory → Simulation → Fast walkthrough → Apply pacing**. Return to **Home** and click **Try a synthetic BO campaign**. In **Design → Autonomous → Campaign setup**, keep **Recipe row 1** and **Use row method** off for the default method. After edits, click **Load current bottles and measurement settings** and recheck bounds.
2. Tick **Vary** only for **Synthetic BO control 1 mM** from **0 to 100%** and **Applied potential** from **0.225 to 0.675 V**. Keep CA at **5 s**. These bounds are for the synthetic model only.
3. Set **Random conditions 3**, **Total runs 8**, **Seed 0**, **Extra repeats 0** and **Final runs 0**. Set **Second objective** to **None**. Check that the budget shows eight runs.
4. Choose **Balanced**, **Maximize value**, **Average over final N seconds** and **2 s** for the final duration. Click **Estimate consumption**. Check sampled totals. Click **Start new campaign** once and open **Live model and progress**.

> The sampled range can be exceeded. **Usable waste space** is optional. When entered, each proposal reserves estimated waste before motion. If paused for space, check the container and click **Resume campaign** to enter a fresh usable amount.

---

## Case F. Read the search results

**Autonomous → Live model and progress**

Start with the measured outcomes, then compare them with the model. The latest curve can belong to a different experiment from the best one.

[![This example finished eight runs. The best observed mean was about 5.88 µA at 58.21% stock and 0.4673 V.](images/maps.png)](images/maps.png)

*This example finished eight runs. The best observed mean was about 5.88 µA at 58.21% stock and 0.4673 V.*

1. Check the count at the top. During preparation the previous curve stays visible. Wait until the status says **completed** and **8/8** before reading the final outcome.
2. Set **X** to stock percentage and **Y** to applied potential. Read the left plot for measured values and the best result so far. The center map predicts the target between sampled conditions. The right map shows model uncertainty.
3. Look for high predicted current near the synthetic control maximum around **60%** and **0.45 V**. Check which points were actually measured. A bright unexplored region on the uncertainty map is a candidate for more data.
4. With more variables, choose the held values, click **Pin this X–Y pair** and select another pair. Compare slices at the same held values. Open **Campaign history…** for saved outcomes and **Results** for the curves.

> Model uncertainty describes what the model has learned. It does not measure pump accuracy or repeatability. A short search can finish away from the simulated maximum.

---

## Case G. Recover after stopping and wash lines

**Maintenance → After an interruption**

Use this case after an interruption. If you only need a break during a normal queue, use Pause. In a campaign, **Finish current and stop** lets the current experiment finish.

[![After a simulated stop, After an interruption shows the last command and offers Reset stopped simulation.](images/wash.png)](images/wash.png)

*After a simulated stop, After an interruption shows the last command and offers Reset stopped simulation.*

1. **Stop instruments** requests an immediate abort. Verify the actual stop. For a stopped simulation, wait until idle and choose **Reset stopped simulation** to discard the unfinished virtual sample. You can then reload an example.
2. On hardware, follow the lab recovery procedure. Check the syringe, routing, bottles, vessel, cell and measurement state. Only after recovery is complete, choose **Record completed recovery inspection…** if requested. Acknowledging does not empty anything.
3. For a compatible water wash, read **Wash all lines to waste…** before confirming. Verify the displayed speed, empty syringe and vessel, air-filled common, vessel and outlet lines, open air path and permitted cell conditions. Secure stock ends above waste, effluents to waste and water inlet in clean rinse water.
4. Choose **Wash · water line primed** or **Prime water line and wash** according to inspection. When prompted, lift the water inlet and secure it with the stock ends above waste. Confirm the air purge or use **Continue with air purge…** later.

> If any prompt does not match the setup, cancel. Inspect the result, restore bottles and recheck line states and allowances before priming. Air alone can leave residue. Follow the cleaning procedure approved for your liquids and cell.

---

## Case H. Save a named session

**Design → Project…  /  Home → Projects and sessions…**

Use a named snapshot when you need to find an experiment later or reuse a design without changing an earlier record.

[![The project and session names will also appear in Results. The researcher and notes are optional.](images/project.png)](images/project.png)

*The project and session names will also appear in Results. The researcher and notes are optional.*

1. After preparing the blank in step 11, click **Project…**. Leave **Current design** selected. Enter **Practice** for Project and **Water blank** for Session. Add the operator name and a short note.
2. Click **Save current as copy**. Check the project name in Design. Review and run the queue as usual. The names travel with the run. Editing the draft later leaves saved results unchanged.
3. To reuse it, open **Home → Projects and sessions…**. Select the saved entry, change Session to **Day 2**, then choose **Open as copy**. Confirm replacement only if your current work is saved. Recheck the bottles, conditions and waste space.
4. Use **Clear labels** before starting unrelated work. For a quick return after restarting, choose **Home → Continue saved draft** in the same workspace. Use **Navigate** for keyboard shortcuts.

> The working draft saves after edits. A named copy preserves the design and any current campaign limits. Neither restores liquid levels, tube contents, a waste reading or a running campaign.

---

## Case I. Insert a blank after every three samples

**Design → 1 Recipe → Batch matrix…**

Start with the six fresh preparations from Case C. Add a water blank after each set of three and preview the order before replacing the draft.

[![References at rows 4 and 8 use 100% water and the default method. The controls reset after building.](images/matrix.png)](images/matrix.png)

*References at rows 4 and 8 use 100% water and the default method. The controls reset after building.*

1. Open **Batch matrix…**. Verify the three percentages at each potential. Keep **Replicates** at **1**. Enter **3** in **Reference every N** and select **Water blank**. Click **Build repeats**.
2. Check the two reference rows and the total of eight. Each blank uses the default acquisition method. To use a sample as a reference instead, start from the original rows, select that row and choose **Selected row**.
3. Click **Apply matrix**. Check all eight methods under **Review delivery plan** and read the updated liquid budget. A fixed nonzero stock share prevents a water-only blank.
4. For spreadsheet work, start with **Export CSV…** and leave headers and protocol cells intact. Edit IDs and percentages, then **Import CSV…**. Alternatively, paste IDs and stock percentages in the displayed order without headers. Those rows use the default method.

> **Combinations…** generates every combination of comma-separated values. **Randomize + build** shuffles samples before inserting references. Both replace the preview. Save the original first and export the final order for your records.

---

## Case J. Compare traces and share the analysis

**Results → Compare and report…**

Reproduce the average current used by the example campaign. Start with the five-second blank from step 14, then try independent repeats.

[![The shaded interval runs from 3 to 5 seconds. The figure and CSV identify simulated data. The mean is below the plot.](images/comparison.png)](images/comparison.png)

*The shaded interval runs from 3 to 5 seconds. The figure and CSV identify simulated data. The mean is below the plot.*

1. In **Results**, open **Filters…**. If you used Case H, enter **Practice** for Project. Choose **chronoamperometry** and click **Apply**. Select the blank and wait for its curve. Open **Compare and report…**.
2. Check **CA window** and enter **3** and **5** seconds. Read the mean below the trace. Leave **Subtract first current** off to match the original signal. For CV, check the marked peak positions and separation against the raw scan.
3. For repeats, click **Done**, Ctrl-click or Cmd-click the additional rows, then reopen the comparison. Turn on **Mean ± SD**. Bands require matching conditions, measurement positions and sample grids.
4. Choose the measurement ID before flagging or excluding a trace. Enter a reason and click **Save review**. Read the updated summary. **Excluded** removes it from the comparison. **Flagged** keeps it visible.

> **HTML report…** includes the plot, conditions, notes and analysis. **SVG…** and **PDF…** save the figure. **All selected data…** includes excluded traces and raw values. Reviews never rewrite the raw data or original campaign decisions.

[Back to the guide index](#find-a-step)

### Further reading

[Calibration details](../calibration-guide.md) · [Volume definitions](../volume-calibration.md) · [Physical validation checklist](../migration/hardware-validation.md) · [Installation and runtime setup](../../README.md#install-and-launch)
