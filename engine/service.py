"""Authoritative command admission and workflow execution, independent of a UI."""

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from adapters.session_repository import PortableSessionRepository
from config.plumbing_profile import load_plumbing, parse_plumbing, save_plumbing
from controllers.emstat_controller import EmStatController
from controllers.experiment_controller import ExperimentController
from controllers.runze_controller import RunzeController
from engine.protocol_visual import ProtocolTracker
from storage.experiment_repository import ExperimentRepository, SourceConfigurationEntry

logger = logging.getLogger(__name__)


READ_ONLY = frozenset(
    [
        "available_result_source_scopes",
        "current_measurement_objectives",
        "current_recipe_allowances",
        "current_source_setup_id",
        "current_source_setup_identity",
        "data_since",
        "events",
        "events_since",
        "list_completed_measurements_for_analysis",
        "list_measurement_metrics",
        "list_metric_observations",
        "list_saved_experiment_runs",
        "list_saved_measurements",
        "list_source_stocks",
        "list_substances",
        "load_current_source_configuration",
        "load_experiment_workspace_state",
        "load_saved_experiment_measurement",
        "load_run_protocol",
        "load_saved_measurement",
        "load_saved_measurement_session",
        "mixture_substance_concentrations",
        "objective_experiment_summaries",
        "objective_observations",
        "saved_protocol_for_run",
        "settings_fingerprint",
        "snapshot",
        "campaign_status",
        "calibration_profile",
        "preflight",
        "source_fraction_for_concentration",
        "source_line_state_editable",
        "source_setup_identity",
        "source_setup_members",
        "source_stock",
        "syringe_capacity_ml",
        "syringe_estimated_move_duration_s_from_steps",
        "syringe_estimated_move_duration_s_from_volume_ml",
        "syringe_flow_rate_ml_per_min_from_rpm",
        "syringe_ready",
        "syringe_rpm_options_from_ml_per_min",
        "syringe_state",
        "water_substance",
    ]
)
PRIORITY = frozenset(
    [
        "abort",
        "abort_measurement",
        "cancel_manual_play_pause",
        "cancel_sequence_stop",
        "emergency_stop",
        "emergency_stop_active",
        "request_manual_play_pause",
        "request_pause",
        "request_campaign_stop",
        "request_sequence_stop",
    ]
)


def direct_command(name):
    return name in READ_ONLY or name in PRIORITY


@dataclass(frozen=True)
class EngineSnapshot:
    simulation: bool
    busy: bool
    operation: str | None
    runze_connected: bool
    emstat_connected: bool
    experiment: object
    runze: object
    measurement: object
    error: str | None
    available_actions: tuple[str, ...]
    protocol_steps: tuple = ()
    running_stage: str | None = None


class ExperimentEngine:
    def __init__(self, root: Path, *, simulate=False, minimum_stroke_ml=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        mode_file = self.root / "workspace-mode.json"
        if mode_file.exists():
            if bool(json.loads(mode_file.read_text())["simulation"]) != bool(simulate):
                raise RuntimeError(
                    "This data folder belongs to a different instrument mode. Choose a separate simulation or hardware folder."
                )
        else:
            if simulate and (self.root / "data" / "autonomous_flow.sqlite3").exists():
                raise RuntimeError(
                    "Simulation cannot use an existing unmarked experiment database. Choose a new simulation folder."
                )
            mode_file.write_text(json.dumps({"simulation": bool(simulate)}))
        self.plumbing = load_plumbing(self.root)
        self.simulation = simulate
        from config.instrument_profile import (
            minimum_stroke_ml as configured_minimum,
            syringe_capacity_ml,
        )

        self.minimum_stroke_ml = (
            configured_minimum(self.root)
            if minimum_stroke_ml is None
            else minimum_stroke_ml
        )
        self._device_leases = {}
        self._admission = threading.Lock()
        self._signal_lock = threading.Lock()
        self._operation = None
        self._error = None
        self._campaign_stop = threading.Event()
        self._pause = threading.Event()
        self._abort = threading.Event()
        self._events = []
        self._event_count = 0
        self._event_lock = threading.Lock()
        self.repository = ExperimentRepository(
            self.root / "data" / "autonomous_flow.sqlite3"
        )
        if not self.repository.load_current_source_configuration().entries:
            self.repository.replace_current_source_configuration(
                entries=tuple(
                    SourceConfigurationEntry(p.number, p.key, None, p.key == "water")
                    for p in self.plumbing.liquid_sources
                ),
                expected_revision=0,
            )
        if simulate:
            from adapters.simulated import SimulatedEmStat, SimulatedRunzeController

            self.runze = SimulatedRunzeController(
                plumbing=self.plumbing, syringe_volume_ml=syringe_capacity_ml(self.root)
            )
            instrument = SimulatedEmStat()
            instrument.solution_provider = self._simulation_solution
        else:
            from adapters.palmsens_worker import PalmSensWorker

            self.runze = RunzeController(
                plumbing=self.plumbing, syringe_volume_ml=syringe_capacity_ml(self.root)
            )
            instrument = PalmSensWorker()
        self.protocol_tracker = ProtocolTracker()
        self.instrument = instrument
        self.emstat = EmStatController(
            instrument,
            session_repository=PortableSessionRepository(
                self.root / "measurements", instrument
            ),
        )
        self.runze.command_cancelled = self.emstat.command_cancelled = self._abort
        self.experiment = ExperimentController(
            runze_controller=self.runze,
            emstat_controller=self.emstat,
            repository=self.repository,
            provenance=self._provenance,
        )
        from engine.calibration import CalibrationService

        self._calibration = CalibrationService(self)
        self._refresh_protocol_sources()
        self.runze.set_step_observer(self.protocol_tracker.observe)
        self.emstat.set_step_observer(self.protocol_tracker.observe)
        self.targets = {
            "runze": self.runze,
            "emstat": self.emstat,
            "experiment": self.experiment,
            "repository": self.repository,
            "engine": self,
        }

        if simulate:
            import os

            pace_file = self.root / "simulation-pacing.json"
            self.simulation_speed = (
                "slow"
                if os.environ.get("AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S") == "4.5"
                else "fast"
            )
            if pace_file.exists():
                try:
                    speed = json.loads(pace_file.read_text())["speed"]
                    self.configure_simulation(speed=speed)
                except (ValueError, KeyError, TypeError):
                    logger.warning(
                        "Invalid saved simulation pacing; using environment defaults"
                    )

    def _provenance(self):
        from config.instrument_profile import calibration_evidence

        return dict(
            simulation=self.simulation,
            calibration=calibration_evidence(self.root),
            minimum_stroke_ml=self.minimum_stroke_ml,
        )

    def _simulation_solution(self):
        prepared = self.experiment.prepared_mixture
        if prepared is None:
            return [("Demonstration redox couple", 0.001)]
        water_id = self.repository.water_substance().id
        return [
            (c.substance_label, c.concentration_mol_l)
            for c in prepared.plan.substance_concentrations
            if c.substance_id != water_id
        ]

    def configure_simulation(
        self,
        *,
        speed="realistic",
        fail_next_transfer=False,
        fail_next_measurement=False,
    ):
        if not self.simulation:
            raise ValueError("Simulation controls cannot change real instruments.")
        pacing = {
            "fast": (0.002, 0.005),
            "realistic": (0.45, 0.08),
            "nominal": (0, 0),
            "slow": (4.5, 0.8),
            "very_slow": (9.0, 1.6),
        }
        if speed not in pacing:
            raise ValueError("Choose fast, realistic, slow or very_slow pacing.")
        import os

        os.environ["AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S"] = str(pacing[speed][0])
        os.environ["AUTONOMOUS_FLOW_SIMULATION_POINT_DELAY_S"] = str(pacing[speed][1])
        os.environ["AUTONOMOUS_FLOW_NOMINAL_TIMING"] = (
            "1" if speed == "nominal" else "0"
        )
        self.simulation_speed = speed
        pace_file = self.root / "simulation-pacing.json"
        temporary = pace_file.with_suffix(".tmp")
        temporary.write_text(json.dumps({"speed": speed}))
        temporary.replace(pace_file)
        if fail_next_measurement:
            from adapters.simulated import SimulatedEmStat

            if not isinstance(self.instrument, SimulatedEmStat):
                raise ValueError("Simulated measurement instrument unavailable")
            self.instrument.fail_next_measurement = True
        if fail_next_transfer:
            if not self.runze.connected:
                raise ValueError("Connect the simulated pump before arming a failure.")
            from adapters.simulated import SimulatedSyringe

            syringe = self.runze._syringe
            if not isinstance(syringe, SimulatedSyringe):
                raise ValueError("Simulated syringe is unavailable.")
            syringe.fail_next = True
        return True

    def prepare_simulation_example(self, *, control=False):
        if not self.simulation:
            raise ValueError("Examples can initialise bottles only in Simulation mode.")
        if self.experiment.snapshot.workflow_phase not in {
            "ready",
            "inactive",
            "complete",
        }:
            raise ValueError(
                "Finish the current experiment, or open Maintenance → "
                "Record completed recovery inspection before loading an example."
            )
        campaign = self.campaign_status()
        if campaign and campaign["status"] not in {"completed", "failed", "stopped"}:
            raise ValueError(
                "Resume and finish the existing campaign before loading an example."
            )
        nonwater = [p for p in self.plumbing.liquid_sources if p.key != "water"]
        if control and not nonwater:
            raise ValueError("Add a simulated stock port in Setup first")
        self.experiment._reset_idle_simulation_workflow()
        if not self.runze.connected:
            self.runze.connect(port="simulation")
        if not self.emstat.connected:
            self.emstat.connect()
        current = self.repository.load_current_source_configuration()
        # Only the simulated apparatus may establish these physical states.
        for port in self.plumbing.liquid_sources:
            self.experiment.set_source_line_state(
                selector_port=port.number, status="air_filled"
            )
        stock = substance = None
        if control:
            from storage.experiment_repository import SourceStockComponentInput

            substance = self.repository.find_or_create_substance(
                key="synthetic_bo_control", label="Synthetic BO control"
            )
            stock = self.repository.create_source_stock(
                components=[SourceStockComponentInput(substance, 0.001)]
            )
        self.experiment.replace_source_configuration(
            entries=tuple(
                SourceConfigurationEntry(
                    p.number, p.key, stock, True, control_substance_id=substance
                )
                if control and p == nonwater[0]
                else SourceConfigurationEntry(p.number, p.key, None, p.key == "water")
                for p in self.plumbing.liquid_sources
            ),
            expected_revision=current.revision,
        )
        self.repository.record_recipe_allowance(stock_id=None, volume_ml=100)
        return True

    def calibration_profile(self):
        return self._calibration.profile()

    def calibration_save(self, *, equipment, notes):
        return self._calibration.save(equipment, notes)

    def calibration_tube(self, *, target, reading):
        return self._calibration.tube(target, reading)

    def calibration_apply_tubes(self):
        return self._calibration.apply_tubes()

    def calibration_prepare(
        self, *, kind, source_port, rpm, aspiration_rpm, confirmed=False
    ):
        return self._calibration.prepare(
            kind, source_port, rpm, aspiration_rpm, confirmed
        )

    def calibration_run(
        self, *, requested_ml=10.0, verification=False, confirmed=False, dose_count=1
    ):
        return self._calibration.run(requested_ml, verification, confirmed, dose_count)

    def calibration_record(self, *, run_id, initial_ml, final_ml):
        return self._calibration.record(run_id, initial_ml, final_ml)

    def calibration_propose(self):
        return self._calibration.propose()

    def calibration_activate(self):
        return self._calibration.activate()

    def calibration_exclude(self, *, run_id):
        return self._calibration.exclude(run_id)

    def calibration_finish(self, *, confirmed=False):
        return self._calibration.finish(confirmed)

    def calibration_import(self, *, payload):
        return self._calibration.import_profile(payload)

    def calibration_reset(self):
        return self._calibration.reset()

    def configure_plumbing(self, payload):
        if self.experiment.busy or self.emstat.busy or self.runze.busy:
            raise ValueError(
                "Finish or stop the active operation before changing plumbing."
            )
        campaign = self.campaign_status()
        if self.experiment.snapshot.manual_play_state in {
            "running",
            "pause_requested",
            "paused",
        } or (
            campaign and campaign["status"] not in {"completed", "failed", "stopped"}
        ):
            raise ValueError(
                "Finish or stop the queue or campaign before changing plumbing."
            )
        phase = self.experiment.snapshot.workflow_phase
        if phase not in {"ready", "inactive", "complete"}:
            if self.simulation:
                action = "To discard this virtual sample, choose Maintenance → Reset stopped simulation."
            elif phase in {"prepared", "flow_completed"}:
                action = "With the instruments connected and tubing still in its original configuration, use Manual controls → Clean prepared mixture."
            elif phase == "sources_recovered":
                action = "With the pump connected, use Maintenance → Rinse lines, then Empty maintained lines."
            elif phase == "sources_rinsed":
                action = (
                    "With the pump connected, use Maintenance → Empty maintained lines."
                )
            else:
                action = "Inspect the apparatus and complete physical recovery, then choose Maintenance → Record completed recovery inspection."
            raise ValueError(
                f"Plumbing edits are blocked while Workflow is {phase}. {action}"
            )
        profile = parse_plumbing(payload)
        if profile == self.plumbing:
            return True
        current = self.repository.load_current_source_configuration()
        previous = {p.number: p for p in self.plumbing.liquid_sources}
        assignments = {e.selector_port: e for e in current.entries}
        entries = tuple(
            assignments[p.number]
            if p.number in assignments
            and p.number in previous
            and previous[p.number].key == p.key
            and previous[p.number].source_kind == p.source_kind
            else SourceConfigurationEntry(p.number, p.key, None, p.key == "water")
            for p in profile.liquid_sources
        )
        save_plumbing(self.root, profile)
        try:
            saved = self.repository.replace_current_source_configuration(
                entries=entries, expected_revision=current.revision
            )
        except Exception:
            save_plumbing(self.root, self.plumbing)
            raise
        self.runze._replace_plumbing(profile)
        self.experiment._replace_plumbing(profile, saved, simulation=self.simulation)
        self.plumbing = profile
        self._refresh_protocol_sources()
        return True

    def _refresh_protocol_sources(self):
        stocks = {stock.id: stock for stock in self.repository.list_source_stocks()}
        entries = {
            e.selector_port: e for e in self.experiment.source_configuration.entries
        }
        routes = {}
        for route in self.plumbing.selector_ports:
            entry = entries.get(route.number)
            stock = (
                stocks.get(entry.source_stock_id)
                if entry and entry.source_stock_id is not None
                else None
            )
            routes[route.label] = (
                (stock.label + (f" • {stock.batch_name}" if stock.batch_name else ""))
                if stock
                else "Mixture"
                if route.key == "mixing_vessel"
                else route.label
            )
        with self.protocol_tracker.lock:
            self.protocol_tracker.routes = routes

    @property
    def busy(self):
        return (
            self._admission.locked()
            or self.runze.busy
            or self.emstat.busy
            or self.experiment.busy
        )

    def publish(self, kind, message):
        with self._event_lock:
            self._event_count += 1
            self._events.append((kind, str(message)))
            self._events = self._events[-500:]
        logger.info("%s: %s", kind, message)
        if kind in {"abort", "failed", "pause", "stage"} or (
            kind == "completed"
            and ("recover" in str(message) or "wash" in str(message))
        ):
            from datetime import UTC, datetime

            try:
                entry = dict(
                    time=datetime.now(UTC).isoformat(),
                    kind=kind,
                    message=str(message),
                    mixture_id=self.experiment.snapshot.mixture_id,
                )
                with (
                    self._event_lock,
                    (self.root / "workflow-events.jsonl").open(
                        "a", encoding="utf-8"
                    ) as log,
                ):
                    log.write(json.dumps(entry) + "\n")
            except Exception:
                logger.warning("Could not save workflow event", exc_info=True)

    def events_since(self, cursor=0):
        with self._event_lock:
            start = max(0, cursor - (self._event_count - len(self._events)))
            return self._event_count, tuple(self._events[start:])

    def events(self):
        with self._event_lock:
            return tuple(self._events)

    def snapshot(self):
        e = self.experiment.snapshot
        actions = (
            ["refresh", "abort", "pause"]
            if self.busy
            else ["connect", "manual", "configure", "plan", "results"]
        )
        if not self.busy and self.runze.connected:
            if e.workflow_phase == "recovery_required":
                actions += ["recover"]
            else:
                actions += [
                    "prime",
                    "prepare",
                    "measure",
                    "clean",
                    "maintenance",
                    "run_queue",
                ]
        return EngineSnapshot(
            self.simulation,
            self.busy,
            self._operation,
            self.runze.connected,
            self.emstat.connected,
            e,
            self.runze.last_snapshot,
            self.emstat.snapshot,
            self._error,
            tuple(actions),
            self.protocol_tracker.snapshot(),
            self.protocol_tracker.stage.lower()
            if e.manual_play_state == "running" and self.protocol_tracker.stage
            else None,
        )

    def invoke(self, target, name, args=(), kwargs=None, *, still_current=None):
        if target not in self.targets or name.startswith("_"):
            raise ValueError("Unknown command")
        obj = self.targets[target]
        attr = getattr(obj, name)
        if not callable(attr):
            return attr
        if direct_command(name):
            return attr(*args, **(kwargs or {}))
        if name in {
            "run_queue",
            "run_campaign",
            "prepare_mixture",
            "run_experiment",
            "run_flow_cell_measurement",
            "prime_required_sources",
            "start_manual_play",
            "configure_plumbing",
            "wash_all_lines",
            "replace_source_configuration",
        } and self._calibration._load().get("restore_required"):
            raise ValueError(
                "Finish calibration: move OUT to waste and run the purge in Setup → Calibration before experiments or configuration changes"
            )
        # Reset only on admission, never inside a nested queue or after
        # publishing 'started'. A stop covers every stage of this command.
        with self._signal_lock:
            if still_current is not None and not still_current():
                raise RuntimeError("Command cancelled by a subsequent pause or stop")
            if not self._admission.acquire(blocking=False):
                raise RuntimeError(
                    "Another operation is running; pause or stop it first"
                )
            self._abort.clear()
            self._pause.clear()
            self._campaign_stop.clear()
        if not name.startswith("calibration_"):
            self._calibration.prepared = None
        self._operation = name.replace("_", " ")
        self._error = None
        self.publish("started", self._operation)
        try:
            if self.emstat.busy and target != "emstat" and name != "recover_instrument":
                raise RuntimeError(
                    "Measurement is still active or stopping; wait for recovery"
                )
            if self.experiment.snapshot.workflow_phase == "recovery_required" and (
                name == "run_queue"
                or target == "experiment"
                and name
                in {
                    "prime_required_sources",
                    "prepare_mixture",
                    "run_experiment",
                    "run_flow_cell_measurement",
                    "start_manual_play",
                }
            ):
                raise RuntimeError(
                    "Inspect and complete recovery before starting another experiment"
                )
            if name in {
                "run_queue",
                "resume_manual_play",
                "discard_manual_play",
                "start_manual_play",
            }:
                campaign = self.campaign_status()
                if campaign and campaign["status"] in {"paused", "running"}:
                    raise RuntimeError(
                        "Use Autonomous to resume or stop the active campaign first"
                    )
            if target == "experiment" and name == "wash_all_lines":
                campaign = self.campaign_status()
                if campaign and campaign["status"] not in {
                    "completed",
                    "failed",
                    "stopped",
                }:
                    raise RuntimeError("Finish or stop the campaign before washing.")
            if target == "experiment" and name in {
                "prepare_mixture",
                "run_experiment",
                "start_manual_play",
                "build_experiment_plan",
                "build_manual_experiment_plans",
            }:
                if name in {"prepare_mixture", "run_experiment"}:
                    if args or "plan" not in (kwargs or {}):
                        raise TypeError("Pass plan as a keyword argument")
                    self.validate_transfer_plan((kwargs or {})["plan"])
            direct_visual = target == "runze" and name in {
                "aspirate",
                "dispense",
                "empty_syringe",
                "move_selector_to_port",
                "reset_syringe",
                "reset_selector_to_home",
            }
            visual_name = name.replace("_", " ") + " " + str(kwargs or {})
            if direct_visual:
                self.protocol_tracker.observe(visual_name, "runze", "started")
            lease = None
            if (
                not self.simulation
                and target in {"runze", "emstat"}
                and name == "connect"
                and target not in self._device_leases
            ):
                from common.device_lease import DeviceLease

                identity = (
                    "palmsens-default-instrument"
                    if target == "emstat"
                    else "serial:" + str(Path((kwargs or {})["port"]).resolve())
                )
                lease = DeviceLease(identity)
            try:
                result = attr(*args, **(kwargs or {}))
            except BaseException:
                if lease:
                    lease.close()
                if direct_visual:
                    self.protocol_tracker.observe(visual_name, "runze", "failed")
                raise
            if direct_visual:
                self.protocol_tracker.observe(visual_name, "runze", "completed")
            if lease:
                self._device_leases[target] = lease
            if name == "disconnect" and target in self._device_leases:
                self._device_leases.pop(target).close()
            if name in {"build_experiment_plan", "build_manual_experiment_plans"}:
                plans = result if isinstance(result, tuple) else (result,)
                self.check_recipe_allowances(plans)
                for plan in plans:
                    self.validate_transfer_plan(plan)
            if name in {"replace_source_configuration", "create_source_stock"}:
                self._refresh_protocol_sources()
            self.publish("completed", self._operation)
            return result
        except Exception as error:
            self._error = str(error)
            self.publish("failed", error)
            raise
        finally:
            self._operation = None
            self._admission.release()

    def preflight(self, *, plans):
        from engine.preflight import rehearse

        return rehearse(self, plans)

    def validate_transfer_plan(self, plan):
        from fluidics.runze_fluidics import validate_minimum_strokes

        validate_minimum_strokes(
            plan.mixture_transfers,
            self.runze.syringe_capacity_ml,
            self.minimum_stroke_ml,
        )

        self.preflight(plans=(plan,))

    def check_recipe_allowances(self, plans):
        remaining = self.repository.current_recipe_allowances()
        for index, plan in enumerate(plans, 1):
            ids = {s.source_config_key: s.source_stock_id for s in plan.sources}
            for transfer in plan.mixture_transfers:
                stock = ids[transfer.source_config_key]
                if stock in remaining:
                    remaining[stock] -= transfer.nominal_volume_ml
                    if remaining[stock] < -1e-9:
                        raise ValueError(
                            f"{transfer.source_config_key}: recipe allowance is short by {-remaining[stock]:.3f} mL in experiment {index}. Check bottle and update its usable volume."
                        )
        return remaining

    def request_pause(self):
        self._pause.set()
        self.experiment.request_manual_play_pause()
        self.publish("pause", "Pause requested at the next experiment-stage boundary")
        return True

    def request_campaign_stop(self):
        self._campaign_stop.set()
        self.publish("stop", "Finish the current experiment and cleanup, then stop")
        return True

    def reset_stopped_simulation(self):
        if not self.simulation:
            raise ValueError("Virtual reset is available only in Simulation mode.")
        if self.experiment.busy or self.runze.busy or self.emstat.busy:
            raise ValueError(
                "Wait for the simulated operation to stop before resetting."
            )
        self.experiment._discard_stopped_simulation()
        if self.runze.connected:
            self.runze.disconnect()
        if self.emstat.connected:
            self.emstat.disconnect()
        self.runze.connect(port="simulation")
        self.emstat.connect()
        # Disconnect can invalidate the checkpoint; clear it again after reconnect.
        self.experiment._discard_stopped_simulation()
        for source in self.plumbing.liquid_sources:
            self.experiment.set_source_line_state(
                selector_port=source.number, status="air_filled"
            )
        from engine.campaign import load, save

        state = load(self)
        if state and state["status"] not in {"completed", "failed", "stopped"}:
            state["status"] = "stopped"
            state["message"] = (
                "Stopped simulation reset; unfinished virtual sample discarded."
            )
            save(self, state)
        self._abort.clear()
        self._pause.clear()
        return True

    def abort(self):
        with self._signal_lock:
            self._abort.set()
            self._pause.set()
        result = self.experiment.emergency_stop()
        # A paused campaign has no running loop to record the stop itself.
        if self._admission.acquire(blocking=False):
            try:
                from engine.campaign import load, save

                state = load(self)
                self.experiment.discard_manual_play()
                if state and state["status"] not in {"completed", "failed", "stopped"}:
                    state["status"] = "stopped"
                    state["message"] = (
                        "Immediate stop requested; recover the physical workflow before another run."
                    )
                    save(self, state)
            finally:
                self._admission.release()
        self.publish(
            "abort",
            "Stop requested; verify instrument and liquid state before continuing",
        )
        return result

    def campaign_status(self):
        from engine.campaign import load

        return load(self)

    def exclude_interrupted_campaign_run(self):
        from engine.campaign import exclude_interrupted_run

        return exclude_interrupted_run(self)

    def estimate_campaign(self, *, spec):
        from engine.campaign import estimate

        return estimate(self, spec)

    def run_campaign(
        self, *, spec=None, resume=False, finish_current=False, waste_space_ml=None
    ):
        from engine.campaign import run

        return run(
            self,
            spec,
            resume=resume,
            finish_current=finish_current,
            waste_space_ml=waste_space_ml,
        )

    def run_queue(
        self, *, plans=None, resume=False, _preserve_signals=False, waste_space_ml=None
    ):
        if self._abort.is_set():
            raise RuntimeError("Queue cancelled before starting")
        if resume:
            if not self.experiment.resume_manual_play():
                raise RuntimeError("No paused queue can be resumed")
        else:
            if not plans:
                raise ValueError("Review a nonempty experiment queue first")
            for plan in plans:
                self.validate_transfer_plan(plan)
            self.check_recipe_allowances(plans)
            if waste_space_ml is not None:
                required = self.preflight(plans=plans)["waste_ml"]
                if not waste_space_ml >= required:
                    raise ValueError(
                        f"Reserve {required:.2f} mL plus margin in waste before starting"
                    )
            self.experiment.start_manual_play(plans=plans)
        while not self._abort.is_set():
            if self._pause.is_set():
                self.experiment.request_manual_play_pause()
            stage = self.experiment.manual_play_next_stage()
            if stage is None:
                break
            plan = self.experiment.active_manual_experiment_plan
            if plan is None:
                raise RuntimeError("No active experiment plan")
            prepared = self.experiment.prepared_mixture
            self.protocol_tracker.stage = stage.capitalize()
            self.publish(
                "stage",
                f"Experiment {self.experiment.snapshot.manual_play_plan_index}: {stage}",
            )
            try:
                if self._abort.is_set():
                    break
                if stage == "prime":
                    self.experiment.prime_required_sources(rpm=plan.handling_rpm)
                elif stage == "prepare":
                    self.experiment.prepare_mixture(plan=plan)
                elif stage == "measure":
                    if prepared is None:
                        raise RuntimeError("No prepared mixture")
                    self.experiment.run_flow_cell_measurement(prepared_mixture=prepared)
                elif stage == "clean":
                    if prepared is None:
                        raise RuntimeError("No prepared mixture")
                    self.experiment.clean_after_experiment(prepared_mixture=prepared)
                else:
                    raise ValueError("Unknown stage")
                self.experiment.finish_manual_play_stage(stage)
            except BaseException:
                self.experiment.deactivate_manual_play_after_failure()
                raise
        if self._abort.is_set():
            self.experiment.deactivate_manual_play_after_failure()
        return self.experiment.snapshot

    def recover_instrument(self, *, verified_stopped=False):
        if not verified_stopped:
            raise ValueError(
                "Inspect and confirm the measurement instrument is stopped first"
            )
        if self.runze.busy or self.experiment.busy:
            raise RuntimeError("Wait for fluidics and workflow operations to stop")
        if not hasattr(self.instrument, "recover"):
            return False
        getattr(self.instrument, "recover")()
        return True

    def close(self):
        if self.runze.busy or self.emstat.busy or self.experiment.busy:
            raise RuntimeError(
                "Pause or stop the active operation before closing the engine"
            )
        if self.emstat.connected:
            self.emstat.disconnect()
        if self.runze.connected:
            self.runze.disconnect()
        if hasattr(self.instrument, "close"):
            getattr(self.instrument, "close")()
        for lease in self._device_leases.values():
            lease.close()
        self._device_leases.clear()
