"""Deterministic instrument simulation, using the production fluidics code."""

import hashlib
import math
import os
import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast

from controllers.runze_controller import RunzeController
from engine.measurement import Array, Curve, PortableMeasurement, simulated_bytes
from fluidics.runze_fluidics import RunzeFluidics
from palmsens.emstat4s import EmStat4S, EmStatDataBatch, MeasurementAbortedError
from runze.bus import RunzeBus
from runze.device import RunzeStatus
from runze.protocol import RawRunzeReply
from runze.sv07m import SV07M, SV07MStatus
from runze.sy01b import SY01B


def simulation_delay(variable, default):
    value = float(os.environ.get(variable, str(default)))
    if not math.isfinite(value) or value < 0 or value > 30:
        raise ValueError(f"{variable} must be between 0 and 30 seconds")
    return value


def simulation_axis(settings):
    """Respect potential vertices and sampling settings, capped for UI training."""
    if hasattr(settings, "run_time_s"):
        count = min(
            5000, max(2, math.ceil(settings.run_time_s / settings.interval_time_s) + 1)
        )
        return [(i * settings.run_time_s / (count - 1), 1) for i in range(count)]
    vertices = (
        (
            settings.begin_potential_v,
            settings.vertex1_potential_v,
            settings.vertex2_potential_v,
            settings.begin_potential_v,
        )
        if hasattr(settings, "vertex1_potential_v")
        else (settings.begin_potential_v, settings.end_potential_v)
    )
    points = []
    for a, b in zip(vertices, vertices[1:], strict=False):
        count = min(1600, max(1, math.ceil(abs(b - a) / settings.step_potential_v)))
        direction = 1 if b >= a else -1
        if not points:
            points.append((a, direction))
        points.extend((a + (b - a) * i / count, direction) for i in range(1, count + 1))
    return points


def simulated_current(settings, x, direction, solution, *, time_s=0, scan=0):
    """Illustrative response, not a predictor of the named substances' chemistry.

    CA uses diffusion-like t^-1/2 decay plus double-layer charging; CV has
    direction-dependent oxidation/reduction peaks and scan-rate scaling.
    Concentrations are mol/L, potential V, current microampere.
    """
    ca = hasattr(settings, "run_time_s")
    rate = getattr(settings, "scan_rate_v_per_s", 0.1)
    potential = settings.potential_v if ca else x
    current = (
        1.2 * math.exp(-time_s / 0.08) * potential
        if ca
        else 0.35 * direction * rate / 0.1
    )
    for label, concentration in solution:
        if label == "Synthetic BO control" and ca:
            # Positive control at 60% of a 1 mM stock and 0.45 V.
            distance = ((concentration / 0.001 - 0.6) / 0.21) ** 2 + (
                (potential - 0.45) / 0.14
            ) ** 2
            current += 12 * math.exp(-distance) / math.sqrt(time_s + 0.05)
            continue
        signature = int.from_bytes(hashlib.sha256(label.encode()).digest()[:2], "big")
        midpoint = -0.12 + 0.24 * (signature / 65535)
        amplitude = max(0, concentration) / 0.001 * (7 + signature % 5)
        amplitude *= 1 + 0.2 * math.tanh(settings.conditioning_potential_v) * (
            1 - math.exp(-settings.conditioning_time_s / 2)
        )
        if ca:
            drive = math.tanh((potential - midpoint) / 0.09)
            current += amplitude * drive / math.sqrt(time_s + 0.05)
        else:
            peak = midpoint + (0.045 if direction > 0 else -0.045)
            width = 0.055 + 0.012 * math.sqrt(rate / 0.1)
            current += (
                direction
                * amplitude
                * math.sqrt(rate / 0.1)
                * math.exp(-0.5 * ((potential - peak) / width) ** 2)
            )
    # Small deterministic baseline ripple; no random global state.
    return current + 0.015 * math.sin(31 * x + scan)


class SimulatedSyringe(SY01B):
    def __init__(self):
        self.syringe_volume_ml = 5.0
        self.position = 0
        self.valve_state = 1
        self.inlet_valve_state = 1
        self.outlet_valve_state = 3
        self.rpm = 10
        self.trace = []
        self.fail_next = False
        self._stopped = threading.Event()

    def query_syringe_position(self):
        return self.position

    def query_syringe_position_or_none(self):
        return self.position

    def query_motor_status(self):
        return RunzeStatus.OK

    def query_valve_status(self):
        return RunzeStatus.OK

    def query_valve_state(self):
        return self.valve_state

    def set_dynamic_speed_rpm(self, rpm):
        self._validate_dynamic_speed_rpm(rpm)
        self.rpm = rpm
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def move_valve_to_state(self, state, wait=True):
        self.valve_state = state
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def move_plunger_to_position(self, position, wait=True):
        self._validate_syringe_position(position)
        if self.fail_next:
            self.fail_next = False
            self.position = (self.position + position) // 2
            raise RuntimeError("Simulated serial failure after partial movement")
        self.trace.append((self.position, position, self.valve_state, self.rpm))
        self.position = position
        delay = simulation_delay("AUTONOMOUS_FLOW_SIMULATION_STEP_DELAY_S", 0.002)
        if os.environ.get("AUTONOMOUS_FLOW_NOMINAL_TIMING") == "1":
            delay = self.estimated_move_duration_s_from_steps(
                abs(self.trace[-1][0] - position), rpm=self.rpm
            )
        if self._stopped.wait(delay):
            raise RuntimeError(
                "Simulated transfer stopped; inspect simulated liquid state"
            )
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def synchronize_syringe_position(self, *, wait=True):
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def reset_syringe(self, wait=True):
        self._stopped.clear()
        self.position = 0
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def emergency_stop(self):
        self._stopped.set()
        return RawRunzeReply(b"", 0, 0, 0, 0)


class SimulatedSelector(SV07M):
    def __init__(self):
        self.port = 1

    def read_status(self):
        return SV07MStatus(RunzeStatus.OK, self.port)

    def ensure_port(self, port):
        self.port = port

    def move_to_port(self, port, wait=True):
        self.port = port
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def reset_to_home(self, wait=True):
        self.port = 1
        return RawRunzeReply(b"", 0, 0, 0, 0)

    def emergency_stop(self):
        return RawRunzeReply(b"", 0, 0, 0, 0)


class SimulatedRunzeController(RunzeController):
    def connect(self, *, port="simulation", trace=False):
        if self.connected:
            raise RuntimeError("Already connected")
        self._bus = cast(RunzeBus, SimpleNamespace(connected=True, close=lambda: None))
        self._syringe = SimulatedSyringe()
        self._syringe.syringe_volume_ml = self._syringe_volume_ml
        self._selector = SimulatedSelector()
        self._syringe_state = self._selector_state = "ready"
        assert self._plumbing is not None
        self._fluidics = RunzeFluidics(
            syringe=self._syringe,
            selector=self._selector,
            plumbing=self._plumbing,
            run_step=self._run_sequence_step,
        )
        return self._read_status(self._syringe, self._selector)


class SimulatedEmStat(EmStat4S):
    def __init__(self):
        self.fail_next_measurement = False
        self.solution_provider = lambda: [("Demonstration redox couple", 0.001)]
        self._connected = False
        self._active = False
        self._stop = threading.Event()

    @property
    def connected(self):
        return self._connected

    @property
    def abort_available(self):
        return self._active

    def connect(self):
        self._connected = True
        return True

    def disconnect(self):
        if self._active:
            raise RuntimeError("Measurement is active")
        self._connected = False
        return True

    def abort_measurement(self):
        self._stop.set()
        return self._active

    def recover(self):
        if self._active:
            raise RuntimeError("Wait for the simulated measurement to stop")
        self._connected = False
        self._stop.clear()

    def estimate_chronoamperometry_duration_s(self, **kw):
        s = kw["settings"]
        return s.run_time_s + s.equilibration_time_s + s.conditioning_time_s

    def estimate_cyclic_voltammetry_duration_s(self, **kw):
        s = kw["settings"]
        return (
            s.equilibration_time_s
            + s.conditioning_time_s
            + s.scan_count
            * (
                abs(s.vertex1_potential_v - s.begin_potential_v)
                + abs(s.vertex2_potential_v - s.vertex1_potential_v)
                + abs(s.vertex2_potential_v - s.begin_potential_v)
            )
            / s.scan_rate_v_per_s
        )

    def estimate_linear_sweep_voltammetry_duration_s(self, **kw):
        s = kw["settings"]
        return (
            s.equilibration_time_s
            + s.conditioning_time_s
            + s.sweep_count
            * abs(s.end_potential_v - s.begin_potential_v)
            / s.scan_rate_v_per_s
        )

    def _simulate_measure(
        self, *, settings, on_data=None, on_measurement_starting=None, **kw
    ):
        self._active = True
        self._stop.clear()
        curves = []
        try:
            if on_measurement_starting:
                on_measurement_starting()
            count = getattr(settings, "scan_count", getattr(settings, "sweep_count", 1))
            cv = hasattr(settings, "vertex1_potential_v")
            ca = hasattr(settings, "run_time_s")
            kind = (
                "cyclic_voltammetry"
                if cv
                else "chronoamperometry"
                if ca
                else "linear_sweep_voltammetry"
            )
            solution = tuple(self.solution_provider())
            points = simulation_axis(settings)
            nominal = os.environ.get("AUTONOMOUS_FLOW_NOMINAL_TIMING") == "1"
            if nominal and self._stop.wait(
                settings.equilibration_time_s + settings.conditioning_time_s
            ):
                raise MeasurementAbortedError(None, measurement_type=kind)
            for scan in range(count):
                xs = []
                ys = []
                for x, direction in points:
                    delay = (
                        simulation_delay(
                            "AUTONOMOUS_FLOW_SIMULATION_POINT_DELAY_S", 0.005
                        )
                        * 41
                        / max(41, len(points))
                    )
                    if nominal:
                        delay = (
                            0
                            if not xs
                            else abs(x - xs[-1])
                            / (1 if ca else settings.scan_rate_v_per_s)
                        )
                    if self._stop.wait(delay):
                        raise MeasurementAbortedError(None, measurement_type=kind)
                    y = simulated_current(
                        settings,
                        x,
                        direction,
                        solution,
                        time_s=x if ca else 0,
                        scan=scan,
                    )
                    if self.fail_next_measurement and len(xs) >= len(points) // 2:
                        self.fail_next_measurement = False
                        raise RuntimeError(
                            "Simulated acquisition interrupted during measurement"
                        )
                    xs.append(x)
                    ys.append(y)
                    if on_data:
                        on_data(EmStatDataBatch(scan + 1, (x,), (y,)))
                curves.append(
                    Curve(f"Scan {scan + 1}", Array(tuple(xs)), Array(tuple(ys)))
                )
            m = PortableMeasurement(
                tuple(curves),
                "Simulated illustrative electrochemistry",
                datetime.now(UTC),
            )
            return PortableMeasurement(
                m.curves, m.title, m.timestamp, simulated_bytes(m)
            )
        finally:
            self._active = False

    measure_chronoamperometry = _simulate_measure
    measure_cyclic_voltammetry = _simulate_measure
    measure_linear_sweep_voltammetry = _simulate_measure
