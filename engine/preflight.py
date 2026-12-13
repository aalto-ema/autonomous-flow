"""Rehearse the same fluidics procedures against isolated, instantaneous devices."""

from collections import defaultdict
from typing import Any

from adapters.simulated import SimulatedSelector, SimulatedSyringe
from config.instrument_profile import calibration_evidence
from fluidics.runze_fluidics import RunzeFluidics, StoppedFlowHooks
from runze.protocol import RawRunzeReply


class Meter(SimulatedSyringe):
    def __init__(self, capacity, selector, plumbing):
        super().__init__()
        self.syringe_volume_ml = capacity
        self.selector = selector
        self.sources = {p.number: p.key for p in plumbing.liquid_sources}
        self.draws = defaultdict(float)
        self.seconds = 0.0
        self.peak = 0
        self.moves = 0
        self.longest = 0.0

    def move_plunger_to_position(self, position, wait=True):
        self._validate_syringe_position(position)
        delta = position - self.position
        if delta > 0 and self.valve_state == self.inlet_valve_state:
            source = self.sources.get(self.selector.port)
            if source:
                self.draws[source] += delta * self.ml_per_step
        duration = self.estimated_move_duration_s_from_steps(abs(delta), rpm=self.rpm)
        self.seconds += duration
        self.longest = max(self.longest, duration)
        self.peak = max(self.peak, position)
        self.position = position
        self.moves += 1
        return RawRunzeReply(b"", 0, 0, 0, 0)


def rehearse(engine, plans, *, prime=True) -> dict[str, Any]:
    if not plans:
        raise ValueError("Choose at least one experiment")
    plumbing = engine.plumbing
    selector = SimulatedSelector()
    meter = Meter(engine.runze.syringe_capacity_ml, selector, plumbing)
    pump = RunzeFluidics(
        syringe=meter,
        selector=selector,
        plumbing=plumbing,
        run_step=lambda *, name, target, action: action(),
    )
    lines = {p.selector_port: p.status for p in engine.experiment.snapshot.priming}
    ports = [
        e.selector_port
        for e in engine.experiment.source_configuration.enabled_entries
        if lines.get(e.selector_port) != "primed"
    ]
    if prime and ports:
        pump.prime_selected_liquid_source_lines(
            source_ports=ports,
            rpm=plans[0].handling_rpm,
            prime_water=plumbing.water.number in ports,
        )
    timing = []
    for index, plan in enumerate(plans, 1):
        start = meter.seconds
        rpm = plan.handling_rpm
        cleanup = plan.cleanup_settings
        stopped = plan.workflow_kind == "stopped_flow"
        if cleanup.mixing_rinse_volume_ml > meter.syringe_volume_ml:
            raise ValueError(
                f"Experiment {index} mixing vessel rinse {cleanup.mixing_rinse_volume_ml:g} mL "
                f"exceeds syringe capacity {meter.syringe_volume_ml:g} mL. Reduce the rinse and increase cycles."
            )
        prepare = (
            pump.prepare_mixture_with_common_line_stroke_transfers
            if stopped
            else pump.prepare_mixture_with_single_aspiration_transfers
        )
        prepare(
            source_fractions=plan.fractions_by_source_key,
            total_volume_ml=plan.total_mixture_volume_ml,
            rpm=rpm,
            inlet_aspiration_rpm=plan.inlet_aspiration_rpm,
            water_distribution=plan.water_distribution,
        )
        prepared = meter.seconds
        if stopped:
            pump.run_stopped_flow_series_from_mixing_vessel(
                measurement_count=plan.measurement_count,
                between_measurement_displacement_volume_ml=plan.between_measurement_displacement_volume_ml,
                rinse_through_volume_ml=cleanup.flow_cell_rinse_through_volume_ml,
                rpm=rpm,
                approach_rpm=plan.approach_rpm,
                hooks=StoppedFlowHooks(measure_at_stop=lambda _: None),
            )
            meter.seconds += (
                plan.estimated_measurement_duration_s * plan.measurement_count
            )
        else:
            pump.fill_flow_cell_from_mixing_vessel(
                volume_ml=plan.measurement_flow_volume_ml,
                rpm=rpm,
                flow_rpm=plan.flow_rpm,
                approach_rpm=plan.approach_rpm,
            )
        measured = meter.seconds
        pump.drain_mixing_vessel_to_outlet(
            expected_vessel_volume_ml=plan.mixing_vessel_reserve_volume_ml, rpm=rpm
        )
        pump.rinse_mixing_vessel(
            rinse_volume_ml=cleanup.mixing_rinse_volume_ml,
            rpm=rpm,
            cycles=cleanup.mixing_rinse_cycles,
        )
        if not stopped:
            pump.rinse_flow_cell_with_water(
                rinse_through_volume_ml=cleanup.flow_cell_rinse_through_volume_ml,
                handling_rpm=rpm,
                rinsing_rpm=plan.approach_rpm,
            )
        timing.append(
            dict(
                prime=start if index == 1 else 0,
                prepare=prepared - start,
                measure=measured - prepared,
                clean=meter.seconds - measured,
            )
        )
        if meter.position:
            raise ValueError(f"Experiment {index} would leave the syringe nonempty")
    return dict(
        stage_seconds=timing,
        seconds=meter.seconds,
        moves=meter.moves,
        longest_move_s=meter.longest,
        draws=dict(meter.draws),
        waste_ml=sum(meter.draws.values()),
        peak_ml=meter.peak * meter.ml_per_step,
        capacity_ml=meter.syringe_volume_ml,
        calibration=calibration_evidence(engine.root),
        unknown=[p for p in ports if lines.get(p) != "air_filled"],
    )
