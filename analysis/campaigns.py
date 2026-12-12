"""Campaign-local Gaussian process and explicit, versioned electrochemical targets."""

import math

import numpy as np

TARGET_VERSION = "2.0"
MODES = {"hotspot": 0.2, "balanced": 1.0, "screening": None}


def posterior(x, y, candidates):
    """Fixed RBF GP on normalized inputs; deviation is model uncertainty in µA."""
    candidates = np.asarray(candidates, dtype=float)
    if not len(x):
        return np.zeros(len(candidates)), np.ones(len(candidates))
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    scale = max(float(np.std(y)), abs(float(np.mean(y))) * 0.05, 1e-6)
    center = float(np.mean(y))

    def kernel(a, b):
        return np.exp(-0.5 * np.sum(((a[:, None, :] - b) / 0.25) ** 2, axis=2))

    k = kernel(x, x) + np.eye(len(x)) * 1e-4
    factor = np.linalg.cholesky(k)
    projected = np.linalg.solve(factor, kernel(x, candidates))
    mean = center + scale * projected.T @ np.linalg.solve(factor, (y - center) / scale)
    deviation = scale * np.sqrt(np.maximum(0, 1 - np.sum(projected**2, axis=0)))
    return mean, deviation


def normalize(values, variables):
    low = np.array([v["low"] for v in variables])
    span = np.array([v["high"] - v["low"] for v in variables])
    return (np.asarray(values) - low) / span


def rank_candidates(
    variables, records, *, seed, mode, initial, fraction_budget=None, exact=False
):
    if mode not in MODES:
        raise ValueError("Choose hotspot, screening or balanced acquisition.")
    rng = np.random.default_rng(seed)
    low = np.array([v["low"] for v in variables])
    high = np.array([v["high"] for v in variables])
    candidates = rng.uniform(low, high, size=(512, len(variables)))
    indices = [
        i for i, v in enumerate(variables) if v.get("key", "").startswith("fraction:")
    ]
    if fraction_budget is not None and indices:
        # Draw on the bounded simplex. Randomize the dependent stock to
        # avoid always putting the residual on the same component.
        for point in candidates:
            left = float(fraction_budget)
            order = rng.permutation(indices)
            for k, i in enumerate(order):
                tail = order[k + 1 :]
                lo = max(low[i], left - high[tail].sum()) if exact else low[i]
                hi = min(high[i], left - low[tail].sum())
                if hi < lo - 1e-10:
                    raise ValueError(
                        "Stock bounds cannot satisfy the remaining mixture percentage"
                    )
                point[i] = np.clip(rng.uniform(lo, max(lo, hi)), low[i], high[i])
                left -= point[i]
    for i, var in enumerate(variables):
        if var.get("integer"):
            candidates[:, i] = np.clip(
                np.rint(candidates[:, i]), math.ceil(low[i]), math.floor(high[i])
            )
    z = normalize(candidates, variables)
    completed = [r for r in records if r.get("target") is not None]
    mean, deviation = posterior(
        [normalize(r["values"], variables) for r in completed],
        [r["target"] for r in completed],
        z,
    )
    if initial or not completed:
        order = np.arange(len(candidates))
    else:
        beta = MODES[mode]
        score = deviation if beta is None else mean + beta * deviation
        order = np.argsort(-score, kind="stable")
    return [
        (candidates[i].tolist(), float(mean[i]), float(deviation[i])) for i in order
    ]


def target_value(series, settings, target):
    """Current in µA; rejects missing windows/branches rather than extrapolating."""
    values = []
    for curve in series:
        x, y = (
            np.asarray(curve.x_values, dtype=float),
            np.asarray(curve.currents_ua, dtype=float),
        )
        if (
            len(x) < 2
            or len(x) != len(y)
            or not np.all(np.isfinite(x))
            or not np.all(np.isfinite(y))
        ):
            raise ValueError("Target needs complete, finite X/Y data.")
        kind = target["kind"]
        if kind in {"peak_current", "peak_separation"}:

            def peak(direction, x=x, y=y):
                start = np.flatnonzero(np.diff(x) * direction > 0)
                if len(start) < 3:
                    raise ValueError("Too few points on the selected scan branch")
                # Require an interior local extremum, not a window edge.
                interior = start[start > 0]
                interior = interior[(x[interior] - x[interior - 1]) * direction > 0]
                if not len(interior):
                    raise ValueError("No interior peak on the requested branch")
                i = int(interior[np.argmax(direction * y[interior])])
                if direction * y[i] <= max(direction * y[i - 1], direction * y[i + 1]):
                    raise ValueError(
                        "No resolved interior peak. Inspect the trace before continuing."
                    )
                return i

            if kind == "peak_separation":
                values.append(float(abs(x[peak(1)] - x[peak(-1)])))
            else:
                values.append(
                    float(y[peak(1 if target["branch"] == "increasing" else -1)])
                )
        elif kind in {"ca_tail", "ca_window", "ca_at_time", "ca_charge", "ca_noise"}:
            end_of_trace = float(x[-1])
            if (
                np.any(np.diff(x) <= 0)
                or abs(end_of_trace - settings.run_time_s)
                > settings.interval_time_s * 1.1 + 1e-8
            ):
                raise ValueError("CA target requires a complete measurement trace.")
            if kind == "ca_charge":
                if x[0] > settings.interval_time_s + 1e-8:
                    raise ValueError(
                        "Charge requires acquisition from the initial sample"
                    )
                values.append(float(np.sum(np.diff(x) * (y[1:] + y[:-1]) / 2)))
                continue
            if kind == "ca_at_time":
                point = float(target["time_s"])
                if not x[0] <= point <= end_of_trace:
                    raise ValueError("Selected CA time is not covered by the trace.")
                values.append(float(np.interp(point, x, y)))
                continue
            end = (
                end_of_trace
                if kind in {"ca_tail", "ca_noise"}
                else float(target["end_s"])
            )
            start = (
                end - float(target.get("duration_s", 2))
                if kind in {"ca_tail", "ca_noise"}
                else float(target["start_s"])
            )
            if not (0 <= start < end <= end_of_trace + 1e-8) or x[0] > start + 1e-8:
                raise ValueError(
                    "CA target requires the complete selected averaging window."
                )
            points = np.r_[start, x[(x > start) & (x < end)], end]
            current = np.interp(points, x, y)
            if kind == "ca_noise":
                samples = y[(x >= start) & (x <= end)]
                if len(samples) < 3:
                    raise ValueError(
                        "Stability requires at least three samples in the final window"
                    )
                values.append(float(np.std(samples, ddof=1)))
                continue
            values.append(
                float(
                    np.sum(np.diff(points) * (current[:-1] + current[1:]) / 2)
                    / (end - start)
                )
            )
        elif target["kind"] == "current_at_potential":
            potential = float(target["potential_v"])
            direction = 1 if target.get("branch", "increasing") == "increasing" else -1
            crossings = []
            for i, delta in enumerate(np.diff(x)):
                if delta * direction <= 0:
                    continue
                if min(x[i], x[i + 1]) <= potential <= max(x[i], x[i + 1]):
                    crossings.append(
                        float(y[i] + (y[i + 1] - y[i]) * (potential - x[i]) / delta)
                    )
            if not crossings:
                raise ValueError(
                    "Selected potential/scan direction is not covered by the measured curve."
                )
            values.append(float(np.mean(crossings)))
        else:
            raise ValueError("Unknown campaign target.")
    if not values:
        raise ValueError("Measurement contains no target curves.")
    raw = float(np.mean(values))
    if not math.isfinite(raw):
        raise ValueError("Non-finite objective. Inspect the raw trace.")
    transform = target.get("transform", "signed")
    return (
        abs(raw)
        if transform == "absolute"
        else -raw
        if transform == "negative"
        else raw
    )


def objective_unit(kind):
    return {"ca_charge": "µC", "peak_separation": "V"}.get(kind, "µA")


def score_trace(series, settings, target):
    """Weighted utility in user-specified reference units, always maximized."""
    primary = target_value(series, settings, target)
    secondary = target.get("secondary")
    if not secondary:
        return primary, [primary]
    other = target_value(series, settings, secondary)
    weight = target["secondary_weight"]
    score = (1 - weight) * primary / target["primary_scale"] + weight * other / target[
        "secondary_scale"
    ]
    if not math.isfinite(score):
        raise ValueError("Invalid combined score. Check the reference scales.")
    return score, [primary, other]


def best_group(records):
    """Rank distinct commanded conditions by mean utility, including replicates."""
    groups = {}
    for record in records:
        groups.setdefault(record["signature"], []).append(record)
    return max(
        groups.values(), key=lambda rows: sum(r["target"] for r in rows) / len(rows)
    )


def pareto_rows(records):
    points = [r["objectives"] for r in records]
    return {
        i
        for i, (a, b) in enumerate(points)
        if not any(x >= a and y >= b and (x > a or y > b) for x, y in points)
    }
