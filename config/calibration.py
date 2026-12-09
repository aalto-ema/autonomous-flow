"""Water-calibration data and calculations; no hardware or UI dependencies."""

import hashlib
import json
import math
from typing import Any
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import uuid4


def now():
    return datetime.now(UTC).isoformat()


def fingerprint(plumbing):
    return hashlib.sha256(
        json.dumps(asdict(plumbing), sort_keys=True).encode()
    ).hexdigest()


def positive(value, name, *, zero=False, maximum=100000):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    value = float(value)
    if (
        not math.isfinite(value)
        or value < 0
        or (not zero and value == 0)
        or value > maximum
    ):
        raise ValueError(
            f"Check {name}: enter a {'non-negative' if zero else 'positive'} finite value no greater than {maximum:g}"
        )
    return value


def equipment(data) -> dict[str, Any]:
    result = {
        "capacity_ml": positive(data["capacity_ml"], "cylinder capacity", maximum=1000),
        "division_ml": positive(
            data["division_ml"], "smallest cylinder division", maximum=100
        ),
        "tolerance_percent": positive(
            data["tolerance_percent"], "acceptable delivery error", maximum=20
        ),
        "label": str(data.get("label", ""))[:200],
    }
    if result["division_ml"] >= result["capacity_ml"]:
        raise ValueError("The cylinder division must be smaller than its capacity")
    return result


def targets(plumbing):
    items = []
    for port in plumbing.selector_ports:
        if port.is_liquid_source:
            items.append(
                dict(
                    key="source:" + port.key,
                    label=f"{port.label} · port {port.number}",
                    value=port.source_line_dead_volume_ml,
                    route=f"Bottle intake tip → selector port {port.number}",
                    help="Include the full source tube and fittings up to the selector port. Exclude the shared common line.",
                )
            )
        elif port.is_destination:
            items.append(
                dict(
                    key="destination:" + port.key,
                    label=f"{port.label} route · port {port.number}",
                    value=port.destination_route_dead_volume_ml,
                    route=f"Selector port {port.number} → {port.label}",
                    help="Include the tube and fittings from this port to the destination boundary. For the cell, use the sample-loading boundary, not the entire effluent tube. Exclude the common line.",
                )
            )
    for key, label, route, help_text in (
        (
            "common_line_dead_volume_ml",
            "Shared common line",
            "Selector common port → syringe IN",
            "Measure this shared route once. It is separate from individual source and destination tubes.",
        ),
        (
            "syringe_outlet_to_waste_dead_volume_ml",
            "Syringe outlet tube",
            "Syringe OUT → outlet waste tip",
            "Include outlet fittings and tubing to the discharge tip.",
        ),
        (
            "flow_cell_full_route_dead_volume_ml",
            "Complete flow-cell route",
            "Syringe IN → common line → selector → cell → effluent tip",
            "This is the full clearing route. Include the common line, cell, fittings and effluent tube. It overlaps other entries intentionally because it is used for a different clearing operation.",
        ),
    ):
        items.append(
            dict(
                key=key,
                label=label,
                value=getattr(plumbing, key),
                route=route,
                help=help_text,
            )
        )
    return items


def tube_reading(data) -> dict[str, Any]:
    method = data.get("method")
    if method == "cylinder":
        initial = positive(data["initial_ml"], "initial cylinder reading", zero=True)
        final = positive(data["final_ml"], "final cylinder reading", zero=True)
        value = positive(initial - final, "water withdrawn to fill the route")
        inputs = dict(initial_ml=initial, final_ml=final)
    elif method == "dimensions":
        diameter = positive(data["diameter_mm"], "internal tube diameter", maximum=100)
        length = positive(data["length_mm"], "tube length", maximum=100000)
        extra = positive(
            data.get("extra_ml", 0), "additional fitting/cell volume", zero=True
        )
        value = math.pi * diameter**2 * length / 4000 + extra
        inputs = dict(diameter_mm=diameter, length_mm=length, extra_ml=extra)
    else:
        raise ValueError("Choose cylinder measurement or tubing dimensions")
    return dict(
        method=method,
        value_ml=positive(value, "route volume"),
        inputs=inputs,
        recorded_at=now(),
    )


def new_profile(plumbing, simulation) -> dict[str, Any]:
    return dict(
        schema=1,
        id=uuid4().hex,
        simulation=simulation,
        revision=0,
        updated_at=now(),
        equipment=dict(
            capacity_ml=25.0, division_ml=0.1, tolerance_percent=5.0, label=""
        ),
        equipment_confirmed=False,
        notes="",
        tubes={},
        runs=[],
        candidate=None,
        restore_required=False,
        reference_plumbing=asdict(plumbing),
        reference_hash=fingerprint(plumbing),
    )
