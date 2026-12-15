"""Public local command surface. Unlisted methods cannot be looked up or run remotely."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

Kind = Literal["read", "priority", "write"]


@dataclass(frozen=True)
class Policy:
    kind: Kind = "write"
    needs_clean_path: bool = False
    blocked_in_recovery: bool = False
    blocked_by_campaign: bool = False
    calibration: bool = False
    manual_motion: bool = False
    plan_input: bool = False
    plan_output: bool = False
    refresh_sources: bool = False
    connect: bool = False
    disconnect: bool = False
    during_measurement: bool = False

    @property
    def direct(self):
        return self.kind != "write"


_registry: dict[tuple[str, str], Policy] = {}


WRITE = Policy()


def declare(target: str, names: str, policy: Policy = WRITE):
    for name in names.split():
        key = (target, name)
        if key in _registry:
            raise ValueError(f"Duplicate command {key}")
        _registry[key] = policy


read = Policy("read")
priority = Policy("priority")
experiment = Policy(
    needs_clean_path=True, blocked_in_recovery=True, blocked_by_campaign=True
)

declare(
    "engine",
    "busy simulation simulation_speed minimum_stroke_ml events events_since snapshot campaign_status calibration_profile preflight",
    read,
)
declare("engine", "abort request_pause request_campaign_stop", priority)
declare(
    "engine",
    "configure_simulation prepare_simulation_example reset_stopped_simulation exclude_interrupted_campaign_run estimate_campaign close",
)
declare("engine", "recover_instrument", Policy(during_measurement=True))
declare("engine", "run_queue", experiment)
# Campaign validates recovery separately for new runs and resumed checkpoints.
declare("engine", "run_campaign", Policy(needs_clean_path=True))
declare(
    "engine",
    "configure_plumbing",
    Policy(needs_clean_path=True, blocked_by_campaign=True),
)
declare(
    "engine",
    """calibration_save calibration_tube calibration_apply_tubes calibration_prepare calibration_run
    calibration_record calibration_propose calibration_activate calibration_exclude calibration_finish
    calibration_import calibration_reset""",
    Policy(calibration=True),
)

declare(
    "experiment",
    """busy source_configuration prepared_mixture prepared_mixture_volume_state manual_experiment_plans
    active_manual_experiment_plan source_configuration_locked snapshot default_stopped_flow_displacement_volume_ml
    maintenance_plan source_line_state_editable source_fraction_for_concentration current_source_setup_id
    current_source_setup_identity available_result_source_scopes objective_observations objective_experiment_summaries
    current_measurement_objectives list_saved_experiment_runs saved_protocol_for_run load_saved_experiment_measurement""",
    read,
)
declare(
    "experiment",
    "request_manual_play_pause cancel_manual_play_pause emergency_stop",
    priority,
)
declare(
    "experiment",
    "replace_source_configuration",
    Policy(needs_clean_path=True, blocked_by_campaign=True, refresh_sources=True),
)
declare(
    "experiment",
    "set_source_line_state acknowledge_experiment_recovery estimate_experiment_protocol select_manual_experiment_plan analyze_completed_measurements",
)
declare("experiment", "discard_manual_play", Policy(blocked_by_campaign=True))
declare(
    "experiment",
    "prime_required_sources run_flow_cell_measurement wash_all_lines clean_after_experiment recover_source_lines_and_clear_flow_cell rinse_recovered_source_lines air_empty_maintained_source_lines",
    experiment,
)
declare(
    "experiment",
    "prepare_mixture run_experiment",
    Policy(
        needs_clean_path=True,
        blocked_in_recovery=True,
        blocked_by_campaign=True,
        plan_input=True,
    ),
)
declare(
    "experiment",
    "build_experiment_plan build_manual_experiment_plans",
    Policy(plan_output=True),
)

declare(
    "repository",
    """list_substances water_substance list_source_stocks source_stock load_current_source_configuration
    source_setup_identity source_setup_members mixture_substance_concentrations list_measurement_metrics
    list_completed_measurements_for_analysis current_recipe_allowances load_run_protocol list_saved_experiment_runs
    list_metric_observations settings_fingerprint load_experiment_workspace_state""",
    read,
)
declare(
    "repository",
    "find_or_create_substance record_recipe_allowance clear_recipe_allowance",
)
declare("repository", "create_source_stock", Policy(refresh_sources=True))

for target in ("runze", "emstat"):
    declare(target, "connect", Policy(connect=True))
    declare(target, "disconnect", Policy(disconnect=True))
    declare(target, "connected busy", read)
declare(
    "runze",
    """active_operation sequence_control_state active_target syringe_state syringe_ready selector_state
    selector_ready fluidics_available selector_ports plumbing liquid_source_ports destination_ports status_known
    last_snapshot syringe_rpm_options_from_ml_per_min syringe_flow_rate_ml_per_min_from_rpm syringe_capacity_ml
    syringe_estimated_move_duration_s_from_steps syringe_estimated_move_duration_s_from_volume_ml""",
    read,
)
declare(
    "runze",
    "emergency_stop_active request_sequence_stop cancel_sequence_stop",
    priority,
)
declare("runze", "refresh_status discard_paused_sequence")
# Manual moves are also used to inspect and recover a stopped device.
declare(
    "runze",
    "aspirate dispense empty_syringe move_selector_to_port reset_syringe reset_selector_to_home",
    Policy(manual_motion=True, blocked_by_campaign=True),
)
declare(
    "runze",
    """resume_sequence prime_all_liquid_source_lines flush_system rinse_mixing_vessel
    rinse_flow_cell_with_water recover_source_lines_and_clear_flow_cell rinse_source_lines_with_water
    air_empty_source_lines flush_working_destination_routes transfer_liquid_to_route_with_single_aspiration
    transfer_liquid_to_route_with_common_line_strokes prepare_mixture_with_single_aspiration_transfers
    prepare_mixture_with_common_line_stroke_transfers fill_flow_cell_from_mixing_vessel
    pass_mixing_plug_through_flow_cell drain_mixing_vessel_to_outlet""",
    experiment,
)
declare(
    "emstat",
    "abort_available state snapshot data_since list_saved_measurements load_saved_measurement load_saved_measurement_session last_saved_session_path",
    read,
)
declare("emstat", "abort_measurement", priority)
declare(
    "emstat",
    "estimate_chronoamperometry_duration_s estimate_cyclic_voltammetry_duration_s estimate_linear_sweep_voltammetry_duration_s",
)
declare(
    "emstat",
    "measure_chronoamperometry measure_cyclic_voltammetry measure_linear_sweep_voltammetry",
    experiment,
)

COMMANDS = MappingProxyType(_registry.copy())


class UnsupportedCommand(ValueError):
    pass


def policy_for(target, name):
    try:
        return COMMANDS[target, name]
    except (TypeError, KeyError) as exc:
        raise UnsupportedCommand("Unsupported engine request") from exc


class CommandError(RuntimeError):
    """Structured engine failure, compatible with callers catching RuntimeError."""

    def __init__(self, code, detail):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def failure(error):
    return ("error", (type(error).__name__, str(error)))
