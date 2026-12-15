"""Durable, campaign-local adaptive experiments executed by the existing engine."""

from common.atomic_write import write_text
import json
import math
from dataclasses import asdict, fields, replace
from datetime import UTC, datetime
from uuid import uuid4

from analysis.gaussian import MODEL_VERSION
from analysis.campaigns import (
    TARGET_VERSION,
    best_group,
    objective_unit,
    rank_candidates,
    score_trace,
)
from controllers.plans import (
    ExperimentCleanupSettings,
    experiment_plan_from_payload,
    experiment_plan_to_payload,
)
from palmsens.emstat4s import (
    ChronoamperometrySettings,
    CyclicVoltammetrySettings,
    LinearSweepVoltammetrySettings,
)

METHODS = {
    "chronoamperometry": ChronoamperometrySettings,
    "cyclic_voltammetry": CyclicVoltammetrySettings,
    "linear_sweep_voltammetry": LinearSweepVoltammetrySettings,
}


def load(engine):
    path = engine.root / "campaign.json"
    return json.loads(path.read_text()) if path.exists() else None


def save(engine, state):
    state["updated"] = datetime.now(UTC).isoformat()
    path = engine.root / "campaign.json"
    encoded = json.dumps(state, indent=2, allow_nan=False)
    write_text(path, encoded)
    archive_checkpoint(engine, state, encoded)


def archive_checkpoint(engine, state, encoded):
    if not isinstance(state["id"], str) or not state["id"].isalnum():
        raise ValueError("Invalid campaign identifier")
    archive = engine.root / "campaigns"
    archive.mkdir(exist_ok=True)
    destination = archive / (state["id"] + ".json")
    write_text(destination, encoded)


def validate(engine, spec):
    spec = json.loads(json.dumps(spec, allow_nan=False))
    if spec["mode"] not in {"hotspot", "screening", "balanced"}:
        raise ValueError("Unknown campaign acquisition mode.")
    if not 1 <= spec["initial_runs"] <= spec["total_runs"] <= 200:
        raise ValueError(
            "Choose 1–200 total runs, with at least one initial run and initial ≤ total."
        )
    if not all(
        isinstance(spec[k], int) for k in ("initial_runs", "total_runs", "seed")
    ):
        raise ValueError("Run counts and random seed must be integers.")
    for key in ("replicates", "confirmations"):
        if type(spec.get(key, 0)) is not int or not 0 <= spec.get(key, 0) <= 199:
            raise ValueError("Use whole numbers for repeats and confirmation runs")
    group = 1 + spec.get("replicates", 0)
    available = spec["total_runs"] - spec.get("confirmations", 0)
    if available < group * spec["initial_runs"] or available % group:
        raise ValueError(
            "After reserving confirmation runs, allow complete replicate groups for all initial conditions and adaptive runs"
        )
    ceiling = spec.get("qc_current_ua", 0)
    if not math.isfinite(ceiling) or ceiling < 0:
        raise ValueError(
            "Enter a nonnegative current threshold for data quality review"
        )
    method = METHODS[spec["method"]](**spec["settings"])
    configuration = engine.experiment.source_configuration
    variable_stocks = {
        str(e.source_stock_id)
        for e in configuration.entries
        if e.enabled and e.source_stock_id is not None and e.locked_fraction is None
    }
    fractions = spec["fractions"]
    if set(fractions) != variable_stocks:
        raise ValueError(
            "Campaign fractions must match all enabled variable stocks. Reload campaign setup after changing bottles."
        )
    if any(not math.isfinite(v) or not 0 <= v <= 1 for v in fractions.values()):
        raise ValueError("Stock fractions must lie between 0 and 1.")
    if not spec["variables"] or len(spec["variables"]) > 12:
        raise ValueError("Select 1–12 bounded variables.")
    keys = set()
    for var in spec["variables"]:
        key = var["key"]
        if key in keys:
            raise ValueError("Duplicate campaign variable.")
        keys.add(key)
        low, high = var["low"], var["high"]
        if not math.isfinite(low) or not math.isfinite(high) or not low < high:
            raise ValueError("Each variable needs finite lower < upper bounds.")
        if key.startswith("fraction:"):
            if key.split(":")[1] not in variable_stocks or low < 0 or high > 1:
                raise ValueError(
                    "Composition bounds must use enabled stocks and stay within 0–100%."
                )
        else:
            if key not in {f.name for f in fields(method)}:
                raise ValueError(
                    "Variable is not supported by this measurement method."
                )
            var["integer"] = key.endswith("_count")
            if var["integer"] and (low != int(low) or high != int(high)):
                raise ValueError("Scan/sweep count bounds must be integers.")
            for value in (low, high):
                METHODS[spec["method"]](
                    **{**spec["settings"], key: int(value) if var["integer"] else value}
                ) if key not in {
                    "begin_potential_v",
                    "vertex1_potential_v",
                    "vertex2_potential_v",
                } else None
    target = spec["target"]
    if target.get("transform", "signed") not in {"signed", "absolute", "negative"}:
        raise ValueError("Unknown target current transformation.")
    duration_low = 0.0
    if spec["method"] == "chronoamperometry":
        kind = target["kind"]
        if kind == "ca_charge":
            required = 0
        elif kind in {"ca_tail", "ca_noise"}:
            required = target.get("duration_s", 2)
            if not math.isfinite(required) or required <= 0:
                raise ValueError("CA averaging duration must be positive and finite.")
        elif kind == "ca_window":
            start, required = target["start_s"], target["end_s"]
            if (
                not math.isfinite(start)
                or not math.isfinite(required)
                or not 0 <= start < required
            ):
                raise ValueError("CA window needs finite 0 ≤ start < end.")
        elif kind == "ca_at_time":
            required = target["time_s"]
            if not math.isfinite(required) or required < 0:
                raise ValueError("CA target time must be finite and nonnegative.")
        else:
            raise ValueError("Choose a CA averaging window or target time.")
        duration_low = next(
            (v["low"] for v in spec["variables"] if v["key"] == "run_time_s"),
            method.run_time_s,
        )
        if duration_low < required:
            raise ValueError(
                "Every CA duration must cover the selected target window/time (default: final two seconds)."
            )
    elif target["kind"] == "peak_separation":
        if spec["method"] != "cyclic_voltammetry":
            raise ValueError("Peak separation requires cyclic voltammetry")
    elif target["kind"] == "peak_current":
        if target.get("branch") not in {"increasing", "decreasing"}:
            raise ValueError("Choose a scan branch for peak current")
    elif (
        target["kind"] != "current_at_potential"
        or target.get("branch") not in {"increasing", "decreasing"}
        or not math.isfinite(target["potential_v"])
    ):
        raise ValueError("Choose a finite target potential and scan direction.")
    target["unit"] = objective_unit(target["kind"])
    if target.get("secondary"):
        other = target["secondary"]
        allowed = {
            "chronoamperometry": {"ca_noise", "ca_charge"},
            "cyclic_voltammetry": {"peak_separation", "peak_current"},
            "linear_sweep_voltammetry": {"peak_current"},
        }
        if (
            other["kind"] not in allowed[spec["method"]]
            or other["kind"] == target["kind"]
        ):
            raise ValueError("Choose two distinct compatible targets")
        if other.get("transform") not in {"signed", "absolute", "negative"}:
            raise ValueError("Choose a secondary target direction")
        if other["kind"] == "peak_current":
            other["branch"] = target.get("branch", "increasing")
        if not 0 < target["secondary_weight"] < 1 or any(
            not math.isfinite(target[k]) or target[k] <= 0
            for k in ("primary_scale", "secondary_scale")
        ):
            raise ValueError(
                "Set positive reference scales and a weight between 0 and 100%"
            )
        target["unit"] = "score"
    for objective in (target, target.get("secondary", {})):
        if objective.get("kind") == "ca_noise":
            if not isinstance(method, ChronoamperometrySettings):
                raise ValueError("Stability requires chronoamperometry")
            window = objective.get("duration_s", 2)
            interval = next(
                (v["high"] for v in spec["variables"] if v["key"] == "interval_time_s"),
                method.interval_time_s,
            )
            if not 2 * interval <= window <= duration_low:
                raise ValueError(
                    "Stability needs a final window covering at least three samples in every run"
                )
    fixed = sum(e.locked_fraction or 0 for e in configuration.entries if e.enabled)
    lower = sum(
        next(
            (v["low"] for v in spec["variables"] if v["key"] == f"fraction:{key}"),
            value,
        )
        for key, value in fractions.items()
    )
    if fixed + lower > 1 + 1e-10:
        raise ValueError("Minimum fractions plus fixed components exceed 100%.")
    exact = any(
        e.enabled and e.source_config_key == "water" and e.locked_fraction is not None
        for e in configuration.entries
    )
    budget = (
        1
        - fixed
        - sum(
            value for key, value in fractions.items() if f"fraction:{key}" not in keys
        )
    )
    upper = sum(
        v["high"] for v in spec["variables"] if v["key"].startswith("fraction:")
    )
    if exact and upper < budget - 1e-10:
        raise ValueError(
            "Maximum stock fractions cannot fill the mixture with fixed water"
        )
    spec["fraction_budget"] = budget
    spec["exact_fractions"] = exact
    spec["fixed_fraction"] = fixed
    spec["source_revision"] = configuration.revision
    spec["model_version"] = MODEL_VERSION
    spec["target"]["version"] = TARGET_VERSION
    return spec


def settings_for(spec, values):
    settings, fractions = dict(spec["settings"]), dict(spec["fractions"])
    for var, value in zip(spec["variables"], values, strict=True):
        if not var["low"] <= value <= var["high"]:
            raise ValueError("Candidate exceeds an approved bound.")
        if var["key"].startswith("fraction:"):
            fractions[var["key"].split(":")[1]] = value
        else:
            settings[var["key"]] = int(value) if var.get("integer") else value
    method = METHODS[spec["method"]](**settings)
    target = spec["target"]
    peak = (
        target["kind"] == "peak_current"
        or target.get("secondary", {}).get("kind") == "peak_current"
    )
    if (
        peak
        and isinstance(method, LinearSweepVoltammetrySettings)
        and (method.end_potential_v > method.begin_potential_v)
        != (target["branch"] == "increasing")
    ):
        raise ValueError("Peak direction does not match the LSV sweep")
    if target["kind"] == "current_at_potential":
        bounds = (
            [
                method.begin_potential_v,
                method.vertex1_potential_v,
                method.vertex2_potential_v,
            ]
            if isinstance(method, CyclicVoltammetrySettings)
            else [method.begin_potential_v, method.end_potential_v]
        )
        if not min(bounds) <= target["potential_v"] <= max(bounds):
            raise ValueError("Target potential is outside this candidate scan window.")
        if isinstance(method, LinearSweepVoltammetrySettings) and (
            method.end_potential_v > method.begin_potential_v
        ) != (target["branch"] == "increasing"):
            raise ValueError("Target branch does not match the LSV direction.")
    return method, {int(k): v for k, v in fractions.items()}


def build(engine, spec, values, name):
    method, fractions = settings_for(spec, values)
    protocol_args = dict(spec["protocol"])
    protocol_args["cleanup_settings"] = ExperimentCleanupSettings(
        **protocol_args["cleanup_settings"]
    )
    protocol = engine.experiment.estimate_experiment_protocol(
        measurement_settings=method, **protocol_args
    )
    plan = engine.experiment.build_experiment_plan(
        variable_source_fractions=fractions, protocol=protocol, measurement_name=name
    )
    if spec.get("session"):
        plan = replace(plan, session=dict(spec["session"]))
    engine.validate_transfer_plan(plan)
    engine.check_recipe_allowances((plan,))
    total = sum(t.nominal_volume_ml for t in plan.mixture_transfers)
    commanded = {
        str(source.source_stock_id): sum(
            t.nominal_volume_ml
            for t in plan.mixture_transfers
            if t.source_config_key == source.source_config_key
        )
        / total
        for source in plan.sources
        if source.source_stock_id is not None
    }
    for var in spec["variables"]:
        if var["key"].startswith("fraction:"):
            actual = commanded[var["key"].split(":")[1]]
            if not var["low"] <= actual <= var["high"]:
                raise ValueError(
                    "Motor-step rounding would put a commanded fraction outside its campaign bounds."
                )
    return plan


def signature(plan):
    return json.dumps(
        [
            [
                (t.source_config_key, t.syringe_steps, t.liquid_stroke_count)
                for t in plan.mixture_transfers
            ],
            asdict(plan.measurement_settings),
        ],
        sort_keys=True,
    )


def choose(engine, state):
    spec = state["spec"]
    seen = {r["signature"] for r in state["records"]}
    records = state["records"]
    size = 1 + spec.get("replicates", 0)
    initial = len(records) < spec["initial_runs"] * size
    name = f"BO {state['id']} · {len(records) + len(state.get('excluded', [])) + 1}"
    confirming = len(records) >= spec["total_runs"] - spec.get("confirmations", 0)
    if confirming or len(records) % size:
        # Freeze the best pre-confirmation condition for the entire final block.
        reference = (
            best_group(records[: spec["total_runs"] - spec["confirmations"]])[0]
            if confirming
            else records[-1]
        )
        values = reference["requested_values"]
        plan = build(engine, spec, values, name)
        if signature(plan) != reference["signature"]:
            raise ValueError(
                "Conditions changed since the original run. Check the active calibration."
            )
        return dict(
            values=values,
            phase="confirmation" if confirming else "replicate",
            name=name,
            signature=reference["signature"],
            plan=experiment_plan_to_payload(plan),
            predicted=None,
            uncertainty=None,
            repeat_of=reference["mixture_id"],
        )
    error = "No unused feasible candidate."
    for values, mean, uncertainty in rank_candidates(
        spec["variables"],
        state["records"],
        seed=spec["seed"] + len(state["records"]),
        mode=spec["mode"],
        initial=initial,
        fraction_budget=spec.get("fraction_budget"),
        exact=spec.get("exact_fractions", False),
        version=spec.get("model_version", 1),
    ):
        if engine._abort.is_set():
            raise RuntimeError("Campaign cancelled during candidate selection")
        try:
            plan = build(engine, spec, values, name)
            key = signature(plan)
            if key in seen:
                continue
            return {
                "values": values,
                "predicted": mean,
                "uncertainty": uncertainty,
                "phase": "initial" if initial else "adaptive",
                "signature": key,
                "name": name,
                "plan": experiment_plan_to_payload(plan),
            }
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
    raise ValueError("No feasible, unused candidate within the limits: " + error)


def commanded_values(spec, plan, requested):
    total = math.fsum(t.nominal_volume_ml for t in plan.mixture_transfers)
    fractions = {
        str(source.source_stock_id): math.fsum(
            t.nominal_volume_ml
            for t in plan.mixture_transfers
            if t.source_config_key == source.source_config_key
        )
        / total
        for source in plan.sources
        if source.source_stock_id is not None
    }
    return [
        fractions[var["key"].split(":")[1]]
        if var["key"].startswith("fraction:")
        else value
        for var, value in zip(spec["variables"], requested, strict=True)
    ]


def exclude_interrupted_run(engine):
    state = load(engine)
    if not state or state["active"] is None:
        raise ValueError("There is no interrupted run to exclude.")
    workflow = engine.experiment.snapshot
    if (
        state["status"] not in {"failed", "stopped", "running", "paused"}
        or workflow.workflow_phase not in {"ready", "inactive", "complete"}
        or workflow.manual_play_state != "inactive"
    ):
        raise ValueError(
            "Finish physical recovery and discard the paused queue before excluding this run."
        )
    # Keep the attempted plan and associated raw measurements for audit.
    state.setdefault("excluded", []).append(state["active"])
    state["active"] = None
    state["status"] = "stopped"
    state["message"] = (
        "Interrupted run excluded from the model. Resume to continue with completed observations."
    )
    save(engine, state)
    return state


def record(engine, state):
    active = state["active"]
    matches = [
        (r, m)
        for r in engine.experiment.list_saved_experiment_runs(search=state["id"])
        for m in r.measurements
        if m.measurement_name == active["name"]
    ]
    plan = experiment_plan_from_payload(active["plan"])
    if len(matches) != plan.measurement_count or any(
        m.status != "completed" for _, m in matches
    ):
        raise ValueError(
            "Campaign acquisition is incomplete; no value was fed to the model."
        )
    values = []
    components = []
    for run, measurement in matches:
        loaded = engine.experiment.load_saved_experiment_measurement(
            run=run, measurement=measurement
        )
        limit = state["spec"].get("qc_current_ua", 0)
        if limit and any(
            abs(current) > limit
            for curve in loaded.series
            for current in curve.currents_ua
        ):
            active["qc"] = f"Absolute current exceeded {limit:g} µA"
            active["mixture_id"] = run.mixture_id
            raise ValueError(
                active["qc"]
                + ". Inspect the saved trace before excluding this run. No model update."
            )
        score, vector = score_trace(
            loaded.series, plan.measurement_settings, state["spec"]["target"]
        )
        values.append(score)
        components.append(vector)
    import statistics

    mean = statistics.mean(values)
    previous = [
        r["target"] for r in state["records"] if r["signature"] == active["signature"]
    ]
    if not math.isfinite(mean):
        raise ValueError("Invalid result excluded from model update")
    state["records"].append(
        dict(active)
        | {
            "target": mean,
            "objectives": [
                statistics.mean(column) for column in zip(*components, strict=True)
            ],
            "measurement_scores": values,
            "replicate_sd": statistics.stdev(previous + [mean]) if previous else None,
            "qc": "complete finite target",
            "requested_values": active["values"],
            "values": commanded_values(state["spec"], plan, active["values"]),
            "volume_basis": "nominal syringe steps",
            "measurement_ids": [m.measurement_id for _, m in matches],
            "mixture_id": matches[0][0].mixture_id,
            "settings": asdict(plan.measurement_settings),
            "commanded_volumes_ml": {
                key: math.fsum(
                    t.nominal_volume_ml
                    for t in plan.mixture_transfers
                    if t.source_config_key == key
                )
                for key in dict.fromkeys(
                    t.source_config_key for t in plan.mixture_transfers
                )
            },
        }
    )
    state["active"] = None
    save(engine, state)


def estimate(engine, spec):
    """Sample feasible conditions without motion or updating the campaign."""
    from engine.preflight import rehearse

    spec = validate(engine, spec)
    values = [[v[key] for v in spec["variables"]] for key in ("low", "high")]
    from itertools import islice

    values.extend(
        x
        for x, _, _ in islice(
            rank_candidates(
                spec["variables"],
                [],
                seed=spec["seed"],
                mode=spec["mode"],
                initial=True,
                fraction_budget=spec["fraction_budget"],
                exact=spec["exact_fractions"],
            ),
            20,
        )
    )
    totals = []
    for x in values:
        if engine._abort.is_set():
            raise ValueError("Estimate cancelled")
        try:
            plan = build(engine, spec, x, "Resource estimate")
        except (ValueError, RuntimeError):
            continue
        one = rehearse(engine, (plan,))
        rest = rehearse(engine, (plan,), prime=False)
        n = spec["total_runs"] - 1
        totals.append(
            {k: one[k] + n * rest[k] for k in ("waste_ml", "seconds")}
            | {
                "draws": {
                    k: v + n * rest["draws"].get(k, 0) for k, v in one["draws"].items()
                }
            }
        )
    if not totals:
        raise ValueError(
            "No feasible examples. Check limits, bottle allowances and method."
        )
    return dict(
        samples=len(totals),
        waste=[f(t["waste_ml"] for t in totals) for f in (min, max)],
        minutes=[f(t["seconds"] for t in totals) / 60 for f in (min, max)],
        draws={
            k: max(t["draws"].get(k, 0) for t in totals)
            for k in {k for t in totals for k in t["draws"]}
        },
    )


def run(engine, spec=None, *, resume=False, finish_current=False, waste_space_ml=None):
    if waste_space_ml is not None and (
        not math.isfinite(waste_space_ml) or waste_space_ml <= 0
    ):
        raise ValueError("Enter positive usable waste space after reserving a margin")
    if not engine.runze.connected or not engine.emstat.connected:
        raise ValueError(
            "Connect both the pump and electrochemical instrument before starting or resuming a campaign."
        )
    old = load(engine)
    if not resume and engine.experiment.snapshot.manual_play_state != "inactive":
        raise ValueError(
            "Resume or discard the paused queue before starting a campaign"
        )
    if resume:
        if not old or old["status"] == "completed":
            raise ValueError("There is no resumable campaign.")
        workflow = engine.experiment.snapshot
        if workflow.workflow_phase == "recovery_required":
            raise ValueError("Complete physical recovery before resuming the campaign.")
        if (
            old["status"] in {"failed", "stopped"}
            and old["active"]
            and old["active"]["execution"] != "selected"
        ):
            raise ValueError(
                "Inspect the interrupted run, complete recovery, then exclude it before resuming."
            )
        if old["active"] is None and (
            workflow.workflow_phase not in {"ready", "inactive", "complete"}
            or workflow.manual_play_state != "inactive"
        ):
            raise ValueError("Finish recovery/cleanup before resuming the campaign.")
        state = old
        if waste_space_ml is not None and not state.get("waste_blocked"):
            raise ValueError("Only replace the waste budget at a resource pause.")
    else:
        if old and old["status"] not in {"completed", "failed", "stopped"}:
            raise ValueError(
                "Resume or finish the existing campaign before creating another."
            )
        # Before superseding the authoritative checkpoint, repair any missing
        # archive from a previously interrupted two-file save. Never replay a run.
        if old:
            archive_checkpoint(engine, old, json.dumps(old, indent=2, allow_nan=False))
        spec = validate(engine, spec)
        if engine.experiment.snapshot.workflow_phase not in {
            "ready",
            "inactive",
            "complete",
        }:
            raise ValueError(
                "Finish recovery/cleanup and clear the prepared mixture first."
            )
        state = {
            "id": uuid4().hex[:12],
            "spec": spec,
            "records": [],
            "active": None,
            "status": "running",
            "message": "Starting a fresh campaign; no historical observations are used.",
        }
        save(engine, state)
    if waste_space_ml is not None:
        state["waste_remaining_ml"] = waste_space_ml
        state.setdefault("waste_checks", []).append(
            [len(state["records"]), waste_space_ml]
        )
        save(engine, state)
    if finish_current:
        engine._campaign_stop.set()
    try:
        if (
            state["spec"]["source_revision"]
            != engine.experiment.source_configuration.revision
        ):
            raise ValueError(
                "Source assignments changed. Start a new campaign with the new setup."
            )
        state["status"] = "running"
        save(engine, state)
        while len(state["records"]) < state["spec"]["total_runs"]:
            if engine._abort.is_set():
                state["status"] = "stopped"
                break
            if engine._pause.is_set():
                state["status"] = "paused"
                break
            if state["active"] is None and engine._campaign_stop.is_set():
                state["status"] = "stopped"
                state["message"] = (
                    "Stopped between experiments; completed data retained."
                )
                break
            if state["active"] is None:
                state["active"] = choose(engine, state)
                state["active"]["execution"] = "selected"
                save(engine, state)
            active = state["active"]
            workflow = engine.experiment.snapshot
            if active["execution"] == "selected" and engine._campaign_stop.is_set():
                state["status"] = "stopped"
                state["message"] = "Stopped before the selected experiment started."
                break
            if active["execution"] == "selected":
                plan = experiment_plan_from_payload(active["plan"])
                cost = engine.preflight(plans=(plan,))
                left = state.get("waste_remaining_ml")
                if left is not None and left < cost["waste_ml"]:
                    state.update(
                        status="paused",
                        waste_blocked=True,
                        message=f"Next run needs {cost['waste_ml']:.3f} mL waste capacity. Check the container and resume with measured free space.",
                    )
                    break
                state["waste_blocked"] = False
                if left is not None:
                    state["waste_remaining_ml"] = left - cost["waste_ml"]
                active["stage_seconds"] = cost["stage_seconds"]
                active["estimated_draw_ml"] = cost["draws"]
                active["estimated_waste_ml"] = cost["waste_ml"]
                active["execution"] = "running"
                save(engine, state)  # Durable intent precedes hardware commands.
                engine.run_queue(plans=(plan,), _preserve_signals=True)
            elif workflow.manual_play_state == "paused":
                engine.run_queue(resume=True, _preserve_signals=True)
            elif (
                workflow.workflow_phase != "ready"
                or workflow.manual_play_state != "inactive"
            ):
                raise ValueError(
                    "Interrupted campaign requires hardware/workflow recovery; commands will not be replayed automatically."
                )
            workflow = engine.experiment.snapshot
            if engine._abort.is_set():
                state["status"] = "stopped"
                break
            if workflow.manual_play_state == "paused":
                state["status"] = "paused"
                break
            record(engine, state)
            state["message"] = (
                f"Completed {len(state['records'])}/{state['spec']['total_runs']}; updating the campaign model."
            )
            save(engine, state)
            if engine._campaign_stop.is_set():
                state["status"] = "stopped"
                state["message"] = (
                    "Current experiment and cleanup completed; campaign stopped."
                )
                break
        else:
            state["status"] = "completed"
            state["message"] = "Campaign run budget reached."
    except Exception as exc:
        state["status"] = "stopped" if engine._abort.is_set() else "failed"
        state["message"] = str(exc)
        save(engine, state)
        raise
    save(engine, state)
    return state
