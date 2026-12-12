"""Persistent, explicitly reviewed water calibration and verification workflow."""

import copy
import json
import math
import statistics
from typing import Any
from dataclasses import asdict
from uuid import uuid4

from config.calibration import (
    equipment,
    fingerprint,
    new_profile,
    now,
    positive,
    targets,
    tube_reading,
)
from config.instrument_profile import (
    calibration_evidence,
    save_syringe_capacity,
    syringe_capacity_ml,
)
from config.plumbing_profile import parse_plumbing
from runze.sy01b import SY01B_MAX_STEPS, SY01B_MAX_DYNAMIC_SPEED_RPM


class CalibrationService:
    def __init__(self, engine):
        self.engine = engine
        self.path = engine.root / "calibration.json"
        self.prepared: dict[str, Any] | None = None
        if self.path.exists():
            data = self._load()
            interrupted = [
                record for record in data["runs"] if record["status"] == "running"
            ]
            for record in interrupted:
                record.update(
                    status="interrupted", error="Engine restarted before completion"
                )
            if interrupted:
                self._write(data)

    def _load(self) -> dict[str, Any]:
        return (
            json.loads(self.path.read_text())
            if self.path.exists()
            else new_profile(self.engine.plumbing, self.engine.simulation)
        )

    def _write(self, data: dict[str, Any]) -> dict[str, Any]:
        data = copy.deepcopy(data)
        data["revision"] += 1
        data["updated_at"] = now()
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2, allow_nan=False))
        temporary.replace(self.path)
        return data

    def profile(self) -> dict[str, Any]:
        data = self._load()
        data["active_capacity_ml"] = syringe_capacity_ml(self.engine.root)
        data["active_evidence"] = calibration_evidence(self.engine.root)
        data["current_hash"] = fingerprint(self.engine.plumbing)
        data["targets"] = targets(self.engine.plumbing)
        data["prepared"] = copy.deepcopy(self.prepared)
        return data

    def _idle(self):
        engine = self.engine
        if engine.runze.busy or engine.emstat.busy or engine.experiment.busy:
            raise ValueError(
                "Wait for the instruments and current operation before calibration"
            )
        state = engine.experiment.snapshot
        if (
            state.workflow_phase not in {"ready", "inactive", "complete"}
            or state.manual_play_state != "inactive"
        ):
            raise ValueError(
                "Finish the queue, clear prepared mixtures and complete recovery before calibration"
            )
        campaign = engine.campaign_status()
        if campaign and campaign["status"] not in {"completed", "stopped", "failed"}:
            raise ValueError(
                "Finish or stop the autonomous campaign before calibration"
            )

    def save(self, values, notes):
        data = self._load()
        values = equipment(values)
        if values != data["equipment"]:
            data["candidate"] = None
        data.update(equipment=values, equipment_confirmed=True, notes=str(notes)[:4000])
        self._write(data)
        return self.profile()

    def tube(self, target, reading):
        data = self._load()
        if target not in {t["key"] for t in targets(self.engine.plumbing)}:
            raise ValueError(
                "This tube no longer exists in the apparatus configuration"
            )
        if not data["equipment_confirmed"]:
            raise ValueError("Check and save the cylinder details first")
        if reading is None:
            data["tubes"].pop(target, None)
            data["candidate"] = None
            self._write(data)
            return self.profile()
        value = tube_reading(reading)
        prior = data["tubes"].get(target, [])
        if prior and prior[-1]["method"] != value["method"]:
            raise ValueError(
                "Clear this route's readings before switching measurement method"
            )
        if (
            value["method"] == "cylinder"
            and value["inputs"]["initial_ml"] > data["equipment"]["capacity_ml"]
        ):
            raise ValueError("The initial reading exceeds the cylinder capacity")
        data["tubes"].setdefault(target, []).append(value)
        data["candidate"] = None
        self._write(data)
        return self.profile()

    def apply_tubes(self):
        self._idle()
        data = self._load()
        if data["reference_hash"] != fingerprint(self.engine.plumbing):
            raise ValueError(
                "Plumbing changed since these readings. Export the readings and load them again to review against the current apparatus"
            )
        if data.get("restore_required"):
            raise ValueError(
                "Finish the calibration purge before changing tube volumes"
            )
        if not data["tubes"]:
            raise ValueError("Record at least one tube measurement first")
        payload = asdict(self.engine.plumbing)
        for key, readings in data["tubes"].items():
            value = statistics.mean(r["value_ml"] for r in readings)
            if ":" in key:
                kind, port_key = key.split(":", 1)
                port = next(
                    p for p in payload["selector_ports"] if p["key"] == port_key
                )
                port[
                    "source_line_dead_volume_ml"
                    if kind == "source"
                    else "destination_route_dead_volume_ml"
                ] = value
            else:
                payload[key] = value
        parse_plumbing(payload)  # all constraints before mutation
        self.engine.configure_plumbing(payload)
        data.update(
            reference_plumbing=payload,
            reference_hash=fingerprint(self.engine.plumbing),
            tubes_applied_at=now(),
            candidate=None,
        )
        self.prepared = None
        self._write(data)
        return self.profile()

    def _settings(self, kind, source_port, rpm, aspiration_rpm):
        if kind not in {"syringe", "route"}:
            raise ValueError("Choose syringe delivery or bottle-to-vessel delivery")
        for value in (rpm, aspiration_rpm):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 1 <= value <= SY01B_MAX_DYNAMIC_SPEED_RPM
            ):
                raise ValueError("Choose a supported integer pump speed")
        source = self.engine.plumbing.port_by_number(source_port)
        if not source.is_liquid_source:
            raise ValueError("Choose a liquid source containing calibration water")
        if kind == "syringe" and source.key != "water":
            raise ValueError("Use the configured water port for syringe calibration")
        return dict(
            kind=kind,
            source_port=source_port,
            rpm=rpm,
            aspiration_rpm=aspiration_rpm,
            plumbing_hash=fingerprint(self.engine.plumbing),
        )

    def _purge(self, rpm, aspiration_rpm):
        plumbing = self.engine.plumbing
        capacity = self.engine.runze.syringe_capacity_ml
        # More than one full route displacement; OUT must discharge to waste.
        volume = 2 * (
            plumbing.common_line_dead_volume_ml
            + plumbing.syringe_outlet_to_waste_dead_volume_ml
            + plumbing.clearance_margin_ml
        )
        steps = math.ceil(volume / capacity * SY01B_MAX_STEPS)
        self.engine.runze._calibration_water_sequence(
            source_port=plumbing.air.number,
            steps=steps,
            rpm=rpm,
            aspiration_rpm=aspiration_rpm,
            purge=True,
        )

    def prepare(self, kind, source_port, rpm, aspiration_rpm, confirmed):
        self._idle()
        data = self._load()
        if not confirmed or not data["equipment_confirmed"]:
            raise ValueError(
                "Save the cylinder details and confirm water, empty syringe and waste routing first"
            )
        if not self.engine.runze.connected:
            raise ValueError(
                "Connect and initialize the pump in Setup → Instruments first"
            )
        if any(record["status"] == "awaiting_reading" for record in data["runs"]):
            raise ValueError(
                "Record or exclude the previous collection before preparing again"
            )
        settings = self._settings(kind, source_port, rpm, aspiration_rpm)
        self.prepared = None
        plumbing = self.engine.plumbing
        capacity = self.engine.runze.syringe_capacity_ml
        source = plumbing.port_by_number(source_port)
        volume = (
            (source.source_line_dead_volume_ml or 0)
            + plumbing.common_line_dead_volume_ml
            + plumbing.syringe_outlet_to_waste_dead_volume_ml
            + 2 * capacity
        )
        data["restore_required"] = True
        self._write(data)
        mixing = plumbing.mixing_vessel
        assert mixing is not None

        def prime():
            self.engine.runze._calibration_water_sequence(
                source_port=source_port,
                steps=math.ceil(volume / capacity * SY01B_MAX_STEPS),
                rpm=rpm,
                aspiration_rpm=aspiration_rpm,
            )
            if kind == "route":
                self._purge(rpm, aspiration_rpm)
                # Water conditioning clears the mixing-vessel route before the
                # cylinder is placed. Its normal final air chase restores air.
                self.engine.runze.transfer_liquid_to_route_with_common_line_strokes(
                    volume_ml=capacity,
                    rpm=rpm,
                    inlet_aspiration_rpm=aspiration_rpm,
                    source_port=source_port,
                    destination_port=mixing.number,
                )

        self.engine.experiment._run_water_calibration(prime)
        self.prepared = settings
        self._write(data)
        return self.profile()

    def run(self, requested_ml, verification, confirmed, dose_count=1):
        self._idle()
        data = self._load()
        if not confirmed or not self.prepared:
            raise ValueError(
                "Prepare the water path, then place the empty cylinder and confirm collection"
            )
        if self.prepared["plumbing_hash"] != fingerprint(self.engine.plumbing):
            raise ValueError("Plumbing changed; prepare the water path again")
        if any(r["status"] == "awaiting_reading" for r in data["runs"]):
            raise ValueError("Record the previous collection before starting another")
        settings = dict(self.prepared)
        capacity = self.engine.runze.syringe_capacity_ml
        candidate = data.get("candidate")
        if verification:
            if (
                not candidate
                or settings != candidate["settings"]
                or capacity != candidate["previous_capacity_ml"]
            ):
                raise ValueError(
                    "Prepare the syringe path at the proposed correction's original speeds before verification"
                )
            requested_ml = candidate["requested_ml"]
            capacity = candidate["capacity_ml"]
        requested_ml = positive(requested_ml, "collection target", maximum=500)
        eq = data["equipment"]
        if requested_ml * 1.1 > eq["capacity_ml"]:
            raise ValueError(
                "Use a cylinder with at least 10% headroom above the collection target"
            )
        if requested_ml < 20 * eq["division_ml"]:
            raise ValueError(
                "Collect at least 20 cylinder divisions, or use a finer cylinder"
            )
        if type(dose_count) is not int or not 1 <= dose_count <= 200:
            raise ValueError("Choose 1–200 doses per cylinder")
        if dose_count != 1 and (verification or settings["kind"] != "route"):
            raise ValueError("Repeated doses are for bottle-to-vessel validation only")
        dose_ml = requested_ml / dose_count
        dose_steps = math.floor(dose_ml * (SY01B_MAX_STEPS / capacity) + 0.5)
        if (
            dose_steps < 1
            or dose_steps * capacity / SY01B_MAX_STEPS
            < self.engine.minimum_stroke_ml - 1e-10
        ):
            raise ValueError(
                "Individual dose is below the minimum stroke. Reduce the dose count."
            )
        steps = dose_steps * dose_count
        if steps * capacity / SY01B_MAX_STEPS * 1.1 > eq["capacity_ml"] + 1e-9:
            raise ValueError("Allow 10% cylinder headroom after step rounding")
        record: dict[str, Any] = dict(
            id=uuid4().hex,
            status="running",
            started_at=now(),
            **settings,
            verification=bool(verification),
            candidate_id=candidate["id"] if verification and candidate else None,
            requested_ml=requested_ml,
            dose_count=dose_count,
            requested_dose_ml=dose_ml,
            commanded_ml=steps * capacity / SY01B_MAX_STEPS,
            steps=steps,
            capacity_ml=capacity,
            equipment=dict(eq),
            simulation=self.engine.simulation,
        )
        data["runs"].append(record)
        self._write(data)  # durable intent before any motion
        previous_capacity = self.engine.runze.syringe_capacity_ml
        mixing = self.engine.plumbing.mixing_vessel
        assert mixing is not None

        def collect():
            self.engine.runze._set_calibrated_capacity(capacity)
            try:
                if settings["kind"] == "syringe":
                    return self.engine.runze._calibration_water_sequence(
                        source_port=settings["source_port"],
                        steps=steps,
                        rpm=settings["rpm"],
                        aspiration_rpm=settings["aspiration_rpm"],
                    )
                for _ in range(dose_count):
                    self.engine.runze.transfer_liquid_to_route_with_common_line_strokes(
                        volume_ml=dose_ml,
                        rpm=settings["rpm"],
                        inlet_aspiration_rpm=settings["aspiration_rpm"],
                        source_port=settings["source_port"],
                        destination_port=mixing.number,
                    )
            finally:
                self.engine.runze._set_calibrated_capacity(
                    previous_capacity, require_empty=False
                )

        try:
            self.engine.experiment._run_water_calibration(collect)
        except BaseException as error:
            record.update(status="interrupted", error=str(error))
            self.prepared = None
            self._write(data)
            raise
        record.update(status="awaiting_reading", completed_at=now())
        if self.engine.simulation:
            # Independent virtual 4.85 mL syringe; not a reading from the device.
            record["simulated_reading_ml"] = steps * 4.85 / SY01B_MAX_STEPS
        self._write(data)
        return self.profile()

    def record(self, run_id, initial_ml, final_ml):
        data = self._load()
        record = next((r for r in data["runs"] if r["id"] == run_id), None)
        if not record or record["status"] != "awaiting_reading":
            raise ValueError(
                "Choose a completed collection awaiting a cylinder reading"
            )
        initial = positive(initial_ml, "initial reading", zero=True)
        final = positive(final_ml, "final reading", zero=True)
        if final < initial or final > record["equipment"]["capacity_ml"]:
            raise ValueError(
                "Check the readings: final must be at least initial and within the cylinder capacity"
            )
        measured = final - initial
        error = 100 * (measured / record["commanded_ml"] - 1)
        record.update(
            status="measured",
            initial_ml=initial,
            final_ml=final,
            measured_ml=measured,
            mean_dose_ml=measured / record.get("dose_count", 1),
            error_percent=error,
            within_limit=abs(error) <= record["equipment"]["tolerance_percent"] + 1e-9,
            recorded_at=now(),
        )
        self._write(data)
        return self.profile()

    def propose(self):
        self._idle()
        data = self._load()
        active = syringe_capacity_ml(self.engine.root)
        runs = [
            r
            for r in data["runs"]
            if r["status"] == "measured"
            and r["kind"] == "syringe"
            and not r["verification"]
            and r["capacity_ml"] == active
            and r["plumbing_hash"] == fingerprint(self.engine.plumbing)
        ]
        if not runs:
            raise ValueError(
                "Collect and record three syringe-delivery measurements first"
            )
        last = runs[-1]
        if last["equipment"] != data["equipment"]:
            raise ValueError(
                "Repeat the collections using the current cylinder settings"
            )
        fields = ("source_port", "rpm", "aspiration_rpm", "requested_ml", "equipment")
        runs = [r for r in runs if all(r[k] == last[k] for k in fields)][-5:]
        if len(runs) < 3:
            raise ValueError(
                "Record at least three syringe collections with the same target, speeds and cylinder settings"
            )
        gains = [r["measured_ml"] / r["commanded_ml"] for r in runs]
        if (
            min(gains) <= 0
            or 100 * statistics.stdev(gains) / statistics.mean(gains)
            > data["equipment"]["tolerance_percent"]
        ):
            raise ValueError(
                "Delivery is inconsistent; inspect bubbles, leaks and cylinder readings before correcting the pump"
            )
        capacity = active * statistics.mean(gains)
        if not 4 <= capacity <= 6:
            raise ValueError(
                "The correction exceeds ±20% of a 5 mL syringe; check the apparatus and measurements"
            )
        candidate = dict(
            id=uuid4().hex,
            capacity_ml=capacity,
            previous_capacity_ml=active,
            proposed_at=now(),
            requested_ml=last["requested_ml"],
            basis_ids=[r["id"] for r in runs],
            settings={
                k: last[k]
                for k in (
                    "kind",
                    "source_port",
                    "rpm",
                    "aspiration_rpm",
                    "plumbing_hash",
                )
            },
        )
        data["candidate"] = candidate
        self._write(data)
        return self.profile()

    def activate(self):
        self._idle()
        data = self._load()
        candidate = data.get("candidate")
        if not candidate or candidate.get("activated_at"):
            raise ValueError("Propose a new correction and verify it first")
        if candidate["settings"]["plumbing_hash"] != fingerprint(
            self.engine.plumbing
        ) or candidate["previous_capacity_ml"] != syringe_capacity_ml(self.engine.root):
            raise ValueError("Configuration changed; repeat the calibration")
        checks = [r for r in data["runs"] if r["candidate_id"] == candidate["id"]]
        if (
            not checks
            or checks[-1]["status"] != "measured"
            or not checks[-1]["within_limit"]
        ):
            raise ValueError(
                "A fresh verification collection must meet the chosen error limit before activation"
            )
        if any(r["status"] == "awaiting_reading" for r in data["runs"]):
            raise ValueError("Record the outstanding collection first")
        previous = candidate["previous_capacity_ml"]
        # Invalidate old plans before publishing any new volume conversion.
        self.engine.runze._set_calibrated_capacity(candidate["capacity_ml"])
        self.engine.runze._set_calibrated_capacity(previous)
        current = self.engine.repository.load_current_source_configuration()
        updated = self.engine.repository.replace_current_source_configuration(
            entries=current.entries, expected_revision=current.revision
        )
        self.engine.experiment._replace_plumbing(
            self.engine.plumbing, updated, simulation=self.engine.simulation
        )
        self.engine.runze._set_calibrated_capacity(candidate["capacity_ml"])
        try:
            save_syringe_capacity(
                self.engine.root,
                candidate["capacity_ml"],
                dict(
                    candidate_id=candidate["id"],
                    verified_run=checks[-1]["id"],
                    basis_ids=candidate["basis_ids"],
                    plumbing_hash=candidate["settings"]["plumbing_hash"],
                    verified_at=now(),
                    simulation=self.engine.simulation,
                ),
            )
        except BaseException:
            self.engine.runze._set_calibrated_capacity(previous, require_empty=False)
            raise
        candidate["activated_at"] = now()
        self.prepared = None
        self._write(data)
        return self.profile()

    def finish(self, confirmed):
        self._idle()
        if not confirmed:
            raise ValueError("Move the syringe OUT tube back to waste before purging")
        self.engine.experiment._run_water_calibration(lambda: self._purge(30, 10))
        self.prepared = None
        data = self._load()
        data["restore_required"] = False
        self._write(data)
        return self.profile()

    def exclude(self, run_id):
        self._idle()
        data = self._load()
        record = next((r for r in data["runs"] if r["id"] == run_id), None)
        if not record or record["status"] not in {"measured", "awaiting_reading"}:
            raise ValueError("Select a measured or unread completed collection")
        active = calibration_evidence(self.engine.root)
        if run_id == active.get("verified_run") or run_id in active.get(
            "basis_ids", []
        ):
            raise ValueError(
                "This record supports the active correction and cannot be excluded"
            )
        candidate = data.get("candidate")
        if (
            candidate
            and candidate.get("activated_at")
            and (
                run_id in candidate["basis_ids"]
                or record["candidate_id"] == candidate["id"]
            )
        ):
            raise ValueError(
                "This record supports the active correction. Start a new calibration session to replace that correction"
            )
        record.update(
            previous_status=record["status"], status="excluded", excluded_at=now()
        )
        data["candidate"] = None
        self._write(data)
        return self.profile()

    def _archive(self):
        if self.path.exists():
            folder = self.engine.root / "calibration-history"
            folder.mkdir(exist_ok=True)
            (folder / f"{uuid4().hex}.json").write_bytes(self.path.read_bytes())

    def reset(self):
        self._idle()
        if self._load().get("restore_required"):
            raise ValueError(
                "Finish the calibration purge before starting a new session"
            )
        self._archive()
        self.prepared = None
        self._write(new_profile(self.engine.plumbing, self.engine.simulation))
        return self.profile()

    def import_profile(self, payload):
        self._idle()
        if self._load().get("restore_required"):
            raise ValueError("Finish the calibration purge before importing a session")
        if (
            not isinstance(payload, dict)
            or payload.get("schema") != 1
            or payload.get("simulation") is not self.engine.simulation
        ):
            raise ValueError(
                "Choose a version-1 calibration file from the same simulation/instruments mode"
            )
        if len(json.dumps(payload, allow_nan=False)) > 2_000_000:
            raise ValueError("Calibration file is too large")
        data = new_profile(self.engine.plumbing, self.engine.simulation)
        data.update(
            equipment=equipment(payload["equipment"]),
            equipment_confirmed=True,
            notes=str(payload.get("notes", ""))[:4000],
        )
        old = parse_plumbing(payload["reference_plumbing"])
        identity = lambda p: {
            (s.key, s.number, s.source_kind, s.destination_kind)
            for s in p.selector_ports
        }
        if identity(old) != identity(self.engine.plumbing):
            raise ValueError(
                "This file uses different selector-port assignments. Configure the matching apparatus first"
            )
        allowed = {t["key"] for t in targets(self.engine.plumbing)}
        for key, values in payload.get("tubes", {}).items():
            if key not in allowed or not isinstance(values, list) or not values:
                raise ValueError("Invalid tube measurement in calibration file")
            readings = [
                tube_reading(dict(method=r["method"], **r["inputs"])) for r in values
            ]
            if len({r["method"] for r in readings}) != 1:
                raise ValueError(
                    "A route cannot mix dimensional estimates and cylinder readings"
                )
            if any(
                r["method"] == "cylinder"
                and r["inputs"]["initial_ml"] > data["equipment"]["capacity_ml"]
                for r in readings
            ):
                raise ValueError("An imported reading exceeds the cylinder capacity")
            data["tubes"][key] = readings
        # Imported history stays available for inspection, never authorizes
        # activation or supplies fresh pump-verification evidence.
        supplied_runs = payload.get("runs", [])
        supplied_history = payload.get("imported_history", [])
        if not isinstance(supplied_runs, list) or not isinstance(
            supplied_history, list
        ):
            raise ValueError("Invalid measurement history")
        history = []
        for original in supplied_runs + supplied_history:
            if not isinstance(original, dict) or original.get("kind") not in {
                "syringe",
                "route",
            }:
                raise ValueError("Invalid historical collection")
            record = copy.deepcopy(original)
            for key in ("requested_ml", "commanded_ml", "capacity_ml"):
                record[key] = positive(record[key], key)
            if not isinstance(record.get("verification"), bool) or record.get(
                "status"
            ) not in {
                "running",
                "interrupted",
                "awaiting_reading",
                "measured",
                "excluded",
            }:
                raise ValueError("Invalid historical collection state")
            port = record.get("source_port")
            if (
                isinstance(port, bool)
                or not isinstance(port, int)
                or not 1 <= port <= 10
            ):
                raise ValueError("Invalid historical source port")
            if "measured_ml" in record:
                record["measured_ml"] = positive(
                    record["measured_ml"], "measured volume", zero=True
                )
                record["error_percent"] = 100 * (
                    record["measured_ml"] / record["commanded_ml"] - 1
                )
                eq = equipment(record["equipment"])
                record["within_limit"] = (
                    abs(record["error_percent"]) <= eq["tolerance_percent"] + 1e-9
                )
            history.append(record)
        data["imported_history"] = history
        self._archive()
        self.prepared = None
        self._write(data)
        return self.profile()
