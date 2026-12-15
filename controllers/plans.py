"""Experiment plan values, volume calculations and stable workspace codecs."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Literal, cast

from common.validation import (
    require_finite_number,
    require_integer,
    require_non_negative_finite_number,
    require_positive_finite_number,
    require_positive_integer,
)
from controllers.emstat_controller import EmStatMeasurementSettings
from fluidics.runze_fluidics import (
    MixtureTransferDiagnostic,
    MixtureTransferRegime,
    WaterDistribution,
)
from palmsens.emstat4s import (
    ChronoamperometrySettings,
    CyclicVoltammetrySettings,
    EmStatMeasurementType,
    LinearSweepVoltammetrySettings,
)

from fluidics.runze_plumbing import RunzePlumbingConfig

ExperimentWorkflowKind = Literal["continuous_flow", "stopped_flow"]
ManualPlayState = Literal["inactive", "running", "pause_requested", "paused"]
ManualPlayStage = Literal["prime", "prepare", "measure", "clean"]


def _validate_workflow(
    workflow_kind: ExperimentWorkflowKind, measurement_count: int
) -> None:
    if workflow_kind not in ("continuous_flow", "stopped_flow"):
        raise ValueError(f"Unsupported experiment workflow: {workflow_kind!r}")
    require_positive_integer(measurement_count, name="measurement_count")
    if workflow_kind == "continuous_flow" and measurement_count != 1:
        raise ValueError("Continuous-flow experiments must have one measurement")


def _validate_workflow_flow_rpm(
    workflow_kind: ExperimentWorkflowKind, flow_rpm: int | None
) -> None:
    if workflow_kind == "continuous_flow" and flow_rpm is None:
        raise ValueError("flow_rpm is required for continuous-flow experiments")
    if workflow_kind == "stopped_flow" and flow_rpm is not None:
        raise ValueError("Stopped-flow experiments do not use flow_rpm")


def _validate_between_measurement_displacement(
    workflow_kind: ExperimentWorkflowKind,
    measurement_count: int,
    volume_ml: float | None,
) -> None:
    if workflow_kind == "continuous_flow":
        if volume_ml is not None:
            raise ValueError(
                "Continuous-flow experiments do not use "
                "between_measurement_displacement_volume_ml"
            )
        return
    if measurement_count == 1:
        if volume_ml is not None:
            raise ValueError(
                "Single-measurement stopped flow does not use "
                "between_measurement_displacement_volume_ml"
            )
        return
    if volume_ml is None:
        raise ValueError(
            "between_measurement_displacement_volume_ml is required for "
            "stopped-flow experiments"
        )
    require_positive_finite_number(
        volume_ml, name="between_measurement_displacement_volume_ml"
    )


@dataclass(frozen=True, slots=True)
class ExperimentPlanSource:
    source_stock_id: int | None
    selector_port: int
    source_config_key: str
    fraction: float
    locked_fraction: float | None
    control_substance_id: int | None
    control_substance_label: str | None
    stock_control_concentration_mol_l: float | None

    @property
    def controlled_concentration_mol_l(self) -> float | None:
        if self.stock_control_concentration_mol_l is None:
            return None
        return self.fraction * self.stock_control_concentration_mol_l


@dataclass(frozen=True, slots=True)
class ExperimentPlanSubstanceConcentration:
    substance_id: int
    substance_label: str
    concentration_mol_l: float


@dataclass(frozen=True, slots=True)
class ExperimentCleanupSettings:
    mixing_rinse_volume_ml: float
    mixing_rinse_cycles: int
    flow_cell_rinse_through_volume_ml: float
    source_line_additional_rinse_volume_ml: float = 0.0

    def __post_init__(self) -> None:
        require_positive_finite_number(
            self.mixing_rinse_volume_ml, name="mixing_rinse_volume_ml"
        )
        require_positive_integer(self.mixing_rinse_cycles, name="mixing_rinse_cycles")
        require_positive_finite_number(
            self.flow_cell_rinse_through_volume_ml,
            name="flow_cell_rinse_through_volume_ml",
        )
        require_non_negative_finite_number(
            self.source_line_additional_rinse_volume_ml,
            name="source_line_additional_rinse_volume_ml",
        )


@dataclass(frozen=True, slots=True)
class ExperimentProtocolEstimate:
    measurement_type: EmStatMeasurementType
    measurement_settings: EmStatMeasurementSettings
    handling_rpm: int
    approach_rpm: int
    flow_rpm: int | None
    water_distribution: WaterDistribution
    cleanup_settings: ExperimentCleanupSettings
    estimated_measurement_duration_s: float
    flow_rate_ml_min: float | None
    measurement_flow_volume_ml: float | None
    mixing_path_condition_volume_ml: float
    flow_cell_load_volume_ml: float
    mixing_vessel_reserve_volume_ml: float
    total_mixture_volume_ml: float
    inlet_aspiration_rpm: int | None = None
    workflow_kind: ExperimentWorkflowKind = "continuous_flow"
    measurement_count: int = 1
    between_measurement_displacement_volume_ml: float | None = None

    def __post_init__(self) -> None:
        _validate_workflow(self.workflow_kind, self.measurement_count)
        _validate_workflow_flow_rpm(self.workflow_kind, self.flow_rpm)
        _validate_between_measurement_displacement(
            self.workflow_kind,
            self.measurement_count,
            self.between_measurement_displacement_volume_ml,
        )


@dataclass(frozen=True, slots=True)
class ExperimentPlan:
    source_configuration_revision: int
    sources: tuple[ExperimentPlanSource, ...]
    measurement_type: EmStatMeasurementType
    measurement_settings: EmStatMeasurementSettings
    measurement_name: str | None
    handling_rpm: int
    approach_rpm: int
    flow_rpm: int | None
    water_distribution: WaterDistribution
    cleanup_settings: ExperimentCleanupSettings
    estimated_measurement_duration_s: float
    flow_rate_ml_min: float | None
    measurement_flow_volume_ml: float | None
    mixing_path_condition_volume_ml: float
    flow_cell_load_volume_ml: float
    mixing_vessel_reserve_volume_ml: float
    total_mixture_volume_ml: float
    substance_concentrations: tuple[ExperimentPlanSubstanceConcentration, ...]
    mixture_transfers: tuple[MixtureTransferDiagnostic, ...] = ()
    inlet_aspiration_rpm: int | None = None
    workflow_kind: ExperimentWorkflowKind = "continuous_flow"
    measurement_count: int = 1
    between_measurement_displacement_volume_ml: float | None = None
    session: dict[str, str] | None = None

    def __post_init__(self) -> None:
        _validate_workflow(self.workflow_kind, self.measurement_count)
        _validate_workflow_flow_rpm(self.workflow_kind, self.flow_rpm)
        _validate_between_measurement_displacement(
            self.workflow_kind,
            self.measurement_count,
            self.between_measurement_displacement_volume_ml,
        )

    @property
    def fractions_by_source_key(self) -> dict[str, float]:
        return {source.source_config_key: source.fraction for source in self.sources}


@dataclass(frozen=True, slots=True)
class ManualExperimentPlanRequest:
    variable_source_fractions: Mapping[int, float]
    measurement_name: str | None = None
    measurement_settings: EmStatMeasurementSettings | None = None


@dataclass(frozen=True, slots=True)
class SavedExperimentProtocol:
    workflow_kind: ExperimentWorkflowKind
    measurement_type: EmStatMeasurementType
    measurement_settings: EmStatMeasurementSettings
    measurement_name: str | None
    handling_rpm: int
    approach_rpm: int
    flow_rpm: int | None
    water_distribution: WaterDistribution
    mixing_rinse_volume_ml: float
    mixing_rinse_cycles: int
    flow_cell_rinse_through_volume_ml: float
    source_line_additional_rinse_volume_ml: float
    historical_estimate: Mapping[str, object]
    inlet_aspiration_rpm: int | None = None
    measurement_count: int = 1
    between_measurement_displacement_volume_ml: float | None = None


@dataclass(slots=True)
class _ManualPlaySequence:
    plans: tuple[ExperimentPlan, ...]
    active_index: int = 0
    state: ManualPlayState = "inactive"


def experiment_plan_to_payload(plan: ExperimentPlan) -> dict[str, object]:
    return {
        **({"session": plan.session} if plan.session else {}),
        "version": 3,
        "workflow_kind": plan.workflow_kind,
        "measurement_count": plan.measurement_count,
        "between_measurement_displacement_volume_ml": (
            plan.between_measurement_displacement_volume_ml
        ),
        "source_configuration_revision": plan.source_configuration_revision,
        "sources": [asdict(source) for source in plan.sources],
        "measurement_type": plan.measurement_type,
        "measurement_settings": asdict(plan.measurement_settings),
        "measurement_name": plan.measurement_name,
        "handling_rpm": plan.handling_rpm,
        "inlet_aspiration_rpm": plan.inlet_aspiration_rpm,
        "approach_rpm": plan.approach_rpm,
        "flow_rpm": plan.flow_rpm,
        "water_distribution": plan.water_distribution,
        "cleanup_settings": asdict(plan.cleanup_settings),
        "estimated_measurement_duration_s": plan.estimated_measurement_duration_s,
        "flow_rate_ml_min": plan.flow_rate_ml_min,
        "measurement_flow_volume_ml": plan.measurement_flow_volume_ml,
        "mixing_path_condition_volume_ml": plan.mixing_path_condition_volume_ml,
        "flow_cell_load_volume_ml": plan.flow_cell_load_volume_ml,
        "mixing_vessel_reserve_volume_ml": plan.mixing_vessel_reserve_volume_ml,
        "total_mixture_volume_ml": plan.total_mixture_volume_ml,
        "substance_concentrations": [
            asdict(concentration) for concentration in plan.substance_concentrations
        ],
        "mixture_transfers": [asdict(transfer) for transfer in plan.mixture_transfers],
    }


def _manual_plan_protocol_key(plan: ExperimentPlan) -> tuple[object, ...]:
    return (
        plan.handling_rpm,
        plan.inlet_aspiration_rpm,
        plan.approach_rpm,
        plan.flow_rpm,
        plan.water_distribution,
        plan.cleanup_settings,
        plan.workflow_kind,
        plan.measurement_count,
        plan.between_measurement_displacement_volume_ml,
    )


def _manual_play_sequence_to_payload(
    sequence: _ManualPlaySequence, *, next_stage: ManualPlayStage | None
) -> dict[str, object]:
    return {
        "workspace_execution_version": 1,
        "plans": [experiment_plan_to_payload(plan) for plan in sequence.plans],
        "active_index": sequence.active_index,
        "play_state": sequence.state,
        "next_stage": next_stage,
    }


def _workspace_execution_from_payload(
    payload: Mapping[str, object],
) -> tuple[ExperimentPlan, _ManualPlaySequence]:
    if payload.get("workspace_execution_version") != 1:
        raise ValueError("Unsupported saved workspace-execution version")
    plans = tuple(
        experiment_plan_from_payload(item)
        for item in _payload_mapping_list(payload, "plans")
    )
    if not plans:
        raise ValueError("Saved workspace execution must contain at least one plan")
    active_index = require_integer(payload.get("active_index"), name="active_index")
    if active_index < 0 or active_index > len(plans):
        raise ValueError("Saved workspace execution has an invalid active index")
    state_value = payload.get("play_state")
    if state_value not in {"inactive", "running", "pause_requested", "paused"}:
        raise ValueError(f"Unsupported saved Play state: {state_value!r}")
    state = cast(ManualPlayState, state_value)
    if active_index == len(plans) and state != "inactive":
        raise ValueError("A completed workspace execution cannot have active Play")
    next_stage = payload.get("next_stage")
    if next_stage is not None and next_stage not in {
        "prime",
        "prepare",
        "measure",
        "clean",
    }:
        raise ValueError(f"Unsupported saved Play stage: {next_stage!r}")

    active_plan = plans[min(active_index, len(plans) - 1)]
    return active_plan, _ManualPlaySequence(
        plans=plans, active_index=active_index, state=state
    )


def experiment_protocol_snapshot_to_payload(plan: ExperimentPlan) -> dict[str, object]:
    """Encode the immutable operator protocol separately from mixture composition."""

    return {
        "version": 2,
        "workflow": {
            "kind": plan.workflow_kind,
            "measurement_count": plan.measurement_count,
            "between_measurement_displacement_volume_ml": (
                plan.between_measurement_displacement_volume_ml
            ),
        },
        "measurement_type": plan.measurement_type,
        "measurement_settings": asdict(plan.measurement_settings),
        "measurement_name": plan.measurement_name,
        "fluid_handling": {
            "handling_rpm": plan.handling_rpm,
            "inlet_aspiration_rpm": plan.inlet_aspiration_rpm,
            "approach_rpm": plan.approach_rpm,
            "flow_rpm": plan.flow_rpm,
            "water_distribution": plan.water_distribution,
        },
        "cleanup": asdict(plan.cleanup_settings),
        "historical_estimate": {
            "estimated_measurement_duration_s": plan.estimated_measurement_duration_s,
            "flow_rate_ml_min": plan.flow_rate_ml_min,
            "measurement_flow_volume_ml": plan.measurement_flow_volume_ml,
            "mixing_path_condition_volume_ml": plan.mixing_path_condition_volume_ml,
            "flow_cell_load_volume_ml": plan.flow_cell_load_volume_ml,
            "mixing_vessel_reserve_volume_ml": plan.mixing_vessel_reserve_volume_ml,
            "total_mixture_volume_ml": plan.total_mixture_volume_ml,
        },
    }


def saved_protocol_from_snapshot(
    payload: Mapping[str, object],
) -> SavedExperimentProtocol:
    version = payload.get("version")
    if version != 2:
        raise ValueError("Unsupported saved experiment-protocol version")
    measurement_type = _payload_measurement_type(payload)
    settings = _measurement_settings_from_payload(
        measurement_type, _payload_mapping(payload, "measurement_settings")
    )
    fluid = _payload_mapping(payload, "fluid_handling")
    cleanup = _payload_mapping(payload, "cleanup")
    estimate = _payload_mapping(payload, "historical_estimate")
    workflow = _payload_mapping(payload, "workflow")
    workflow_kind = workflow.get("kind")
    if workflow_kind not in ("continuous_flow", "stopped_flow"):
        raise ValueError(f"Unsupported saved experiment workflow: {workflow_kind!r}")
    normalized_workflow_kind = cast(ExperimentWorkflowKind, workflow_kind)
    measurement_count = require_integer(
        workflow.get("measurement_count"), name="measurement_count"
    )
    _validate_workflow(normalized_workflow_kind, measurement_count)
    between_measurement_displacement_volume_ml = _optional_mapping_float(
        workflow, "between_measurement_displacement_volume_ml"
    )
    _validate_between_measurement_displacement(
        normalized_workflow_kind,
        measurement_count,
        between_measurement_displacement_volume_ml,
    )
    water_value = _payload_str(fluid, "water_distribution")
    if water_value not in {"single", "between_components"}:
        raise ValueError(f"Unsupported water distribution: {water_value!r}")
    water_distribution = cast(WaterDistribution, water_value)
    flow_rpm = _optional_mapping_int(fluid, "flow_rpm")
    _validate_workflow_flow_rpm(normalized_workflow_kind, flow_rpm)
    return SavedExperimentProtocol(
        workflow_kind=normalized_workflow_kind,
        measurement_type=measurement_type,
        measurement_settings=settings,
        measurement_name=_payload_optional_str(payload, "measurement_name"),
        handling_rpm=_payload_int(fluid, "handling_rpm"),
        inlet_aspiration_rpm=_nullable_mapping_int(fluid, "inlet_aspiration_rpm"),
        approach_rpm=_payload_int(fluid, "approach_rpm"),
        flow_rpm=flow_rpm,
        water_distribution=water_distribution,
        mixing_rinse_volume_ml=_payload_float(cleanup, "mixing_rinse_volume_ml"),
        mixing_rinse_cycles=_payload_int(cleanup, "mixing_rinse_cycles"),
        flow_cell_rinse_through_volume_ml=_payload_float(
            cleanup, "flow_cell_rinse_through_volume_ml"
        ),
        source_line_additional_rinse_volume_ml=_payload_float(
            cleanup, "source_line_additional_rinse_volume_ml"
        ),
        historical_estimate=estimate,
        measurement_count=measurement_count,
        between_measurement_displacement_volume_ml=(
            between_measurement_displacement_volume_ml
        ),
    )


def _optional_mapping_int(payload: Mapping[str, object], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    return require_integer(value, name=key)


def _nullable_mapping_int(payload: Mapping[str, object], key: str) -> int | None:
    if key not in payload:
        raise ValueError(f"Saved payload is missing {key!r}")
    return _optional_mapping_int(payload, key)


def _optional_mapping_float(payload: Mapping[str, object], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    return float(require_finite_number(value, name=key))


def experiment_plan_from_payload(payload: Mapping[str, object]) -> ExperimentPlan:
    version = payload.get("version")
    if version != 3:
        raise ValueError("Unsupported saved experiment-plan version")
    workflow_value = _payload_str(payload, "workflow_kind")
    if workflow_value not in ("continuous_flow", "stopped_flow"):
        raise ValueError(f"Unsupported saved workflow: {workflow_value!r}")
    workflow_kind = cast(ExperimentWorkflowKind, workflow_value)
    measurement_count = _payload_int(payload, "measurement_count")
    _validate_workflow(workflow_kind, measurement_count)
    measurement_type = _payload_measurement_type(payload)
    measurement_settings = _measurement_settings_from_payload(
        measurement_type, _payload_mapping(payload, "measurement_settings")
    )
    water_distribution_value = _payload_str(payload, "water_distribution")
    if water_distribution_value not in {"single", "between_components"}:
        raise ValueError(
            f"Unsupported saved water distribution: {water_distribution_value!r}"
        )
    water_distribution = cast(WaterDistribution, water_distribution_value)
    return ExperimentPlan(
        source_configuration_revision=_payload_int(
            payload, "source_configuration_revision"
        ),
        sources=tuple(
            _plan_source_from_payload(source)
            for source in _payload_mapping_list(payload, "sources")
        ),
        measurement_type=measurement_type,
        measurement_settings=measurement_settings,
        measurement_name=_payload_optional_str(payload, "measurement_name"),
        handling_rpm=_payload_int(payload, "handling_rpm"),
        inlet_aspiration_rpm=_nullable_mapping_int(payload, "inlet_aspiration_rpm"),
        approach_rpm=_payload_int(payload, "approach_rpm"),
        flow_rpm=_optional_mapping_int(payload, "flow_rpm"),
        water_distribution=water_distribution,
        cleanup_settings=_cleanup_settings_from_payload(
            _payload_mapping(payload, "cleanup_settings")
        ),
        estimated_measurement_duration_s=_payload_float(
            payload, "estimated_measurement_duration_s"
        ),
        flow_rate_ml_min=_optional_mapping_float(payload, "flow_rate_ml_min"),
        measurement_flow_volume_ml=_optional_mapping_float(
            payload, "measurement_flow_volume_ml"
        ),
        mixing_path_condition_volume_ml=_payload_float(
            payload, "mixing_path_condition_volume_ml"
        ),
        flow_cell_load_volume_ml=_payload_float(payload, "flow_cell_load_volume_ml"),
        mixing_vessel_reserve_volume_ml=_payload_float(
            payload, "mixing_vessel_reserve_volume_ml"
        ),
        total_mixture_volume_ml=_payload_float(payload, "total_mixture_volume_ml"),
        substance_concentrations=tuple(
            _plan_concentration_from_payload(concentration)
            for concentration in _payload_mapping_list(
                payload, "substance_concentrations"
            )
        ),
        mixture_transfers=tuple(
            _mixture_transfer_from_payload(transfer)
            for transfer in _payload_mapping_list(payload, "mixture_transfers")
        ),
        workflow_kind=workflow_kind,
        measurement_count=measurement_count,
        between_measurement_displacement_volume_ml=_optional_mapping_float(
            payload, "between_measurement_displacement_volume_ml"
        ),
        session={k: str(v) for k, v in _payload_mapping(payload, "session").items()}
        if payload.get("session")
        else None,
    )


def _payload_mapping(payload: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"Saved experiment plan field {key!r} must be an object")
    return value


def _payload_mapping_list(
    payload: Mapping[str, object], key: str
) -> tuple[Mapping[str, object], ...]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise TypeError(f"Saved experiment plan field {key!r} must be a list")
    mappings: list[Mapping[str, object]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise TypeError(
                f"Saved experiment plan field {key}[{index}] must be an object"
            )
        mappings.append(item)
    return tuple(mappings)


def _payload_measurement_type(payload: Mapping[str, object]) -> EmStatMeasurementType:
    value = _payload_str(payload, "measurement_type")
    if value == "chronoamperometry":
        return "chronoamperometry"
    if value == "cyclic_voltammetry":
        return "cyclic_voltammetry"
    if value == "linear_sweep_voltammetry":
        return "linear_sweep_voltammetry"
    raise ValueError(f"Unsupported saved measurement type: {value!r}")


def _measurement_settings_from_payload(
    measurement_type: EmStatMeasurementType, payload: Mapping[str, object]
) -> EmStatMeasurementSettings:
    if measurement_type == "chronoamperometry":
        return ChronoamperometrySettings(
            interval_time_s=_payload_float(payload, "interval_time_s"),
            potential_v=_payload_float(payload, "potential_v"),
            run_time_s=_payload_float(payload, "run_time_s"),
            equilibration_time_s=_payload_float(payload, "equilibration_time_s"),
            conditioning_potential_v=(
                _payload_float(payload, "conditioning_potential_v")
                if "conditioning_potential_v" in payload
                else 0.0
            ),
            conditioning_time_s=(
                _payload_float(payload, "conditioning_time_s")
                if "conditioning_time_s" in payload
                else 0.0
            ),
        )
    if measurement_type == "cyclic_voltammetry":
        return CyclicVoltammetrySettings(
            begin_potential_v=_payload_float(payload, "begin_potential_v"),
            vertex1_potential_v=_payload_float(payload, "vertex1_potential_v"),
            vertex2_potential_v=_payload_float(payload, "vertex2_potential_v"),
            step_potential_v=_payload_float(payload, "step_potential_v"),
            scan_rate_v_per_s=_payload_float(payload, "scan_rate_v_per_s"),
            scan_count=_payload_int(payload, "scan_count"),
            equilibration_time_s=_payload_float(payload, "equilibration_time_s"),
            conditioning_potential_v=(
                _payload_float(payload, "conditioning_potential_v")
                if "conditioning_potential_v" in payload
                else 0.0
            ),
            conditioning_time_s=(
                _payload_float(payload, "conditioning_time_s")
                if "conditioning_time_s" in payload
                else 0.0
            ),
        )
    return LinearSweepVoltammetrySettings(
        begin_potential_v=_payload_float(payload, "begin_potential_v"),
        end_potential_v=_payload_float(payload, "end_potential_v"),
        step_potential_v=_payload_float(payload, "step_potential_v"),
        scan_rate_v_per_s=_payload_float(payload, "scan_rate_v_per_s"),
        sweep_count=_payload_int(payload, "sweep_count"),
        equilibration_time_s=_payload_float(payload, "equilibration_time_s"),
        conditioning_potential_v=(
            _payload_float(payload, "conditioning_potential_v")
            if "conditioning_potential_v" in payload
            else 0.0
        ),
        conditioning_time_s=(
            _payload_float(payload, "conditioning_time_s")
            if "conditioning_time_s" in payload
            else 0.0
        ),
    )


def _cleanup_settings_from_payload(
    payload: Mapping[str, object],
) -> ExperimentCleanupSettings:
    return ExperimentCleanupSettings(
        mixing_rinse_volume_ml=_payload_float(payload, "mixing_rinse_volume_ml"),
        mixing_rinse_cycles=_payload_int(payload, "mixing_rinse_cycles"),
        flow_cell_rinse_through_volume_ml=_payload_float(
            payload, "flow_cell_rinse_through_volume_ml"
        ),
        source_line_additional_rinse_volume_ml=_payload_float(
            payload, "source_line_additional_rinse_volume_ml"
        ),
    )


def _plan_source_from_payload(payload: Mapping[str, object]) -> ExperimentPlanSource:
    return ExperimentPlanSource(
        source_stock_id=_payload_optional_int(payload, "source_stock_id"),
        selector_port=_payload_int(payload, "selector_port"),
        source_config_key=_payload_str(payload, "source_config_key"),
        fraction=_payload_float(payload, "fraction"),
        locked_fraction=_payload_optional_float(payload, "locked_fraction"),
        control_substance_id=_payload_optional_int(payload, "control_substance_id"),
        control_substance_label=_payload_optional_str(
            payload, "control_substance_label"
        ),
        stock_control_concentration_mol_l=_payload_optional_float(
            payload, "stock_control_concentration_mol_l"
        ),
    )


def _mixture_transfer_from_payload(
    payload: Mapping[str, object],
) -> MixtureTransferDiagnostic:
    regime_value = _payload_str(payload, "regime")
    if regime_value not in {
        "short_single_aspiration",
        "bulk_single_aspiration",
        "common_line_strokes",
    }:
        raise ValueError(f"Unsupported mixture-transfer regime: {regime_value!r}")
    return MixtureTransferDiagnostic(
        source_config_key=_payload_str(payload, "source_config_key"),
        selector_port=_payload_int(payload, "selector_port"),
        requested_volume_ml=_payload_float(payload, "requested_volume_ml"),
        syringe_steps=_payload_int(payload, "syringe_steps"),
        nominal_volume_ml=_payload_float(payload, "nominal_volume_ml"),
        regime=cast(MixtureTransferRegime, regime_value),
        liquid_stroke_count=_payload_int(payload, "liquid_stroke_count"),
    )


def _plan_concentration_from_payload(
    payload: Mapping[str, object],
) -> ExperimentPlanSubstanceConcentration:
    return ExperimentPlanSubstanceConcentration(
        substance_id=_payload_int(payload, "substance_id"),
        substance_label=_payload_str(payload, "substance_label"),
        concentration_mol_l=_payload_float(payload, "concentration_mol_l"),
    )


def _payload_float(payload: Mapping[str, object], key: str) -> float:
    return float(require_finite_number(_payload_value(payload, key), name=key))


def _payload_optional_float(payload: Mapping[str, object], key: str) -> float | None:
    value = _payload_value(payload, key)
    if value is None:
        return None
    return float(require_finite_number(value, name=key))


def _payload_int(payload: Mapping[str, object], key: str) -> int:
    return require_integer(_payload_value(payload, key), name=key)


def _payload_optional_int(payload: Mapping[str, object], key: str) -> int | None:
    value = _payload_value(payload, key)
    if value is None:
        return None
    return require_integer(value, name=key)


def _payload_str(payload: Mapping[str, object], key: str) -> str:
    value = _payload_value(payload, key)
    if not isinstance(value, str):
        raise TypeError(f"Saved experiment plan field {key!r} must be text")
    return value


def _payload_optional_str(payload: Mapping[str, object], key: str) -> str | None:
    value = _payload_value(payload, key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"Saved experiment plan field {key!r} must be text or null")
    return value


def _payload_value(payload: Mapping[str, object], key: str) -> object:
    if key not in payload:
        raise ValueError(f"Saved experiment plan is missing field {key!r}")
    return payload[key]


def estimate_volumes(
    *,
    plumbing: RunzePlumbingConfig,
    syringe_capacity_ml: float,
    flow_rate_ml_min: float | None,
    measurement_type: EmStatMeasurementType,
    estimated_duration_s: float,
    mixing_route_volume_ml: float,
    flow_cell_route_volume_ml: float,
    measurement_settings: EmStatMeasurementSettings,
    handling_rpm: int,
    inlet_aspiration_rpm: int | None = None,
    flow_rpm: int | None,
    approach_rpm: int | None,
    water_distribution: WaterDistribution,
    cleanup_settings: ExperimentCleanupSettings,
    workflow_kind: ExperimentWorkflowKind,
    measurement_count: int,
    between_measurement_displacement_volume_ml: float | None,
) -> ExperimentProtocolEstimate:
    if workflow_kind == "continuous_flow":
        if flow_rpm is None:
            raise ValueError("flow_rpm is required for continuous flow")
        if flow_rate_ml_min is None:
            raise ValueError("Flow rate is required for continuous flow")
        require_positive_finite_number(flow_rate_ml_min, name="flow_rate_ml_min")
        measurement_flow_volume_ml: float | None = (
            flow_rate_ml_min * float(estimated_duration_s) / 60.0
        )
        require_positive_finite_number(
            measurement_flow_volume_ml, name="measurement_flow_volume_ml"
        )
        mixing_path_condition_volume_ml = math.fsum(
            (
                mixing_route_volume_ml,
                plumbing.common_line_dead_volume_ml,
                plumbing.clearance_margin_ml,
            )
        )
        flow_cell_load_volume_ml = math.fsum(
            (
                flow_cell_route_volume_ml,
                plumbing.flow_cell_overtravel_volume_ml,
                measurement_flow_volume_ml,
            )
        )
        resolved_approach_rpm = flow_rpm if approach_rpm is None else approach_rpm
    else:
        if approach_rpm is None:
            raise ValueError("approach_rpm is required for stopped flow")
        if measurement_count > 1 and between_measurement_displacement_volume_ml is None:
            raise ValueError(
                "between-measurement displacement is required for stopped flow"
            )
        total_between_measurement_volume_ml = (
            0.0
            if measurement_count == 1
            else (measurement_count - 1)
            * cast(float, between_measurement_displacement_volume_ml)
        )
        flow_rate_ml_min = None
        measurement_flow_volume_ml = None
        mixing_path_condition_volume_ml = math.fsum(
            (mixing_route_volume_ml, plumbing.clearance_margin_ml)
        )
        flow_cell_load_volume_ml = math.fsum(
            (
                flow_cell_route_volume_ml,
                2 * plumbing.flow_cell_overtravel_volume_ml,
                total_between_measurement_volume_ml,
            )
        )
        resolved_approach_rpm = approach_rpm
    total_mixture_volume_ml = math.fsum(
        (
            mixing_path_condition_volume_ml,
            flow_cell_load_volume_ml,
            plumbing.mixing_vessel_reserve_volume_ml,
        )
    )

    if mixing_path_condition_volume_ml > syringe_capacity_ml:
        raise ValueError(
            "Mixing-path conditioning volume exceeds syringe capacity: "
            f"{mixing_path_condition_volume_ml:g} mL > "
            f"{syringe_capacity_ml:g} mL"
        )
    if workflow_kind == "continuous_flow" and (
        flow_cell_load_volume_ml > syringe_capacity_ml
    ):
        raise ValueError(
            "Flow-cell loading and measurement volume exceed syringe capacity: "
            f"{flow_cell_load_volume_ml:g} mL > {syringe_capacity_ml:g} mL"
        )
    if workflow_kind == "stopped_flow":
        stopped_chase_volume_ml = math.fsum(
            (
                flow_cell_route_volume_ml,
                plumbing.flow_cell_overtravel_volume_ml,
                cleanup_settings.flow_cell_rinse_through_volume_ml,
            )
        )
        available_stroke_capacity_ml = math.fsum(
            (syringe_capacity_ml, -stopped_chase_volume_ml)
        )
        if available_stroke_capacity_ml <= 0:
            raise ValueError(
                "Stopped-flow chase water leaves no syringe capacity for a "
                "mixture stroke"
            )

    return ExperimentProtocolEstimate(
        measurement_type=measurement_type,
        measurement_settings=measurement_settings,
        handling_rpm=handling_rpm,
        inlet_aspiration_rpm=inlet_aspiration_rpm,
        approach_rpm=resolved_approach_rpm,
        flow_rpm=flow_rpm,
        water_distribution=water_distribution,
        cleanup_settings=cleanup_settings,
        estimated_measurement_duration_s=float(estimated_duration_s),
        flow_rate_ml_min=flow_rate_ml_min,
        measurement_flow_volume_ml=measurement_flow_volume_ml,
        mixing_path_condition_volume_ml=mixing_path_condition_volume_ml,
        flow_cell_load_volume_ml=flow_cell_load_volume_ml,
        mixing_vessel_reserve_volume_ml=(plumbing.mixing_vessel_reserve_volume_ml),
        total_mixture_volume_ml=total_mixture_volume_ml,
        workflow_kind=workflow_kind,
        measurement_count=measurement_count,
        between_measurement_displacement_volume_ml=(
            between_measurement_displacement_volume_ml
        ),
    )
