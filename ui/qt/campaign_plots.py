"""Pure background map calculation; Matplotlib rendering stays on the Qt thread."""

from typing import Any

import numpy as np

from analysis.campaigns import normalize, posterior
from engine.campaign import settings_for


def calculate_maps(state, pairs, reference):
    variables = state["spec"]["variables"]
    records = state["records"]
    y = np.array([r["target"] for r in records])
    x = np.array([r["values"] for r in records])
    result: dict[str, Any] = dict(state=state, x=x, y=y, maps=[])
    if not records:
        return result
    ref = (
        x[np.argmax(y)].copy()
        if reference == 0
        else x[-1].copy()
        if reference == 1
        else np.array([(v["low"] + v["high"]) / 2 for v in variables])
    )
    grids = []
    for a, b in pairs:
        av, bv = variables[a], variables[b]
        xx = np.linspace(av["low"], av["high"], 30)
        yy = np.linspace(bv["low"], bv["high"], 30)
        gx, gy = np.meshgrid(xx, yy)
        points = np.tile(ref, (30 if a == b else 900, 1))
        points[:, a] = xx if a == b else gx.ravel()
        if a != b:
            points[:, b] = gy.ravel()
        # For a fixed balance the feasible region can be a line rather
        # than a surface. Resolve the dependent component before predicting.
        spec = state["spec"]
        fractional = [
            j for j, v in enumerate(variables) if v["key"].startswith("fraction:")
        ]
        dependent = -1
        if spec.get("exact_fractions") and fractional:
            dependent = next((j for j in fractional if j not in {a, b}), fractional[-1])
            points[:, dependent] = spec["fraction_budget"] - points[
                :, [j for j in fractional if j != dependent]
            ].sum(axis=1)
        mask = np.ones(len(points), dtype=bool)
        for i, point in enumerate(points):
            try:
                _, fractions = settings_for(state["spec"], point)
                mask[i] = (
                    abs(sum(fractions.values()) + spec.get("fixed_fraction", 0) - 1)
                    <= 1e-9
                    if spec.get("exact_fractions")
                    else sum(fractions.values()) + spec.get("fixed_fraction", 0)
                    <= 1 + 1e-10
                )
            except ValueError:
                mask[i] = False
        if spec.get("exact_fractions") and fractional:
            if dependent in {a, b}:
                axis = (
                    gx.ravel()
                    if dependent == a and a != b
                    else gy.ravel()
                    if a != b
                    else xx
                )
                step = (variables[dependent]["high"] - variables[dependent]["low"]) / 29
                mask &= np.abs(points[:, dependent] - axis) <= step / 2 + 1e-9
        fixed = ", ".join(
            f"{v['label']}={ref[i] * v.get('display_scale', 1):.4g}"
            for i, v in enumerate(variables)
            if i not in {a, b}
            and not (spec.get("exact_fractions") and fractional and i == dependent)
        )
        result["maps"].append(
            dict(a=a, b=b, xx=xx, gx=gx, gy=gy, mask=mask, fixed=fixed)
        )
        grids.append(points)
    # All pairs share one GP factorization instead of fitting the same data per map.
    means, std = posterior(
        normalize(x, variables),
        y,
        normalize(np.concatenate(grids), variables),
        version=state["spec"].get("model_version", 1),
    )
    offset = 0
    for item in result["maps"]:
        count = len(item["mask"])
        item["mean"] = np.where(item["mask"], means[offset : offset + count], np.nan)
        item["std"] = np.where(item["mask"], std[offset : offset + count], np.nan)
        offset += count
    return result


def render_maps(canvas, result):
    figure = canvas.figure
    figure.clear()
    maps, x, y = result["maps"], result["x"], result["y"]
    count = max(1, len(maps))
    canvas.setFixedHeight(320 * count)
    axes = figure.subplots(count, 3, squeeze=False)
    history = axes[0, 0]
    history.set_title("Observed target / best so far")
    history.set_xlabel("Experiment")
    spec = result["state"]["spec"]
    unit = spec.get("target", {}).get("unit", "µA")
    history.set_ylabel(f"Target ({unit})")
    if not len(y):
        axes[0, 1].text(0.5, 0.5, "Waiting for measurements", ha="center")
        axes[0, 1].set_axis_off()
        axes[0, 2].set_axis_off()
        canvas.draw_idle()
        return
    n = np.arange(1, len(y) + 1)
    if np.ptp(y) < max(1e-9, abs(y.mean()) * 1e-6):
        pad = max(1e-6, abs(y.mean()) * 0.05)
        history.set_ylim(y.mean() - pad, y.mean() + pad)
        history.ticklabel_format(axis="y", useOffset=False)
    history.plot(n, y, "o-", label="Observed")
    history.plot(n, np.maximum.accumulate(y), label="Best")
    history.axvline(
        spec["initial_runs"] * (1 + spec.get("replicates", 0)) + 0.5,
        color="#aaa",
        linestyle=":",
    )
    history.legend(fontsize=8)
    variables = result["state"]["spec"]["variables"]
    for row, item in enumerate(maps):
        a, b = item["a"], item["b"]
        av, bv = variables[a], variables[b]
        if row:
            axes[row, 0].set_axis_off()
            axes[row, 0].text(
                0,
                0.9,
                f"Pair {row + 1}\nOther variables held at:\n"
                + (item["fixed"] or "none"),
                wrap=True,
                va="top",
                fontsize=9,
            )
        else:
            history.set_title("Observed target / best so far", fontsize=10)
        for ax, z, title in [
            (axes[row, 1], item["mean"], f"Predicted target ({unit})"),
            (axes[row, 2], item["std"], f"Model uncertainty ({unit})"),
        ]:
            ax.set_title(title, fontsize=10)
            ax.set_xlabel(av["label"], fontsize=9)
            if a == b:
                xx = item["xx"] * av.get("display_scale", 1)
                ax.plot(xx, z)
                if ax is axes[row, 1]:
                    ax.scatter(x[:, a] * av.get("display_scale", 1), y, s=14)
                    ax.fill_between(
                        xx,
                        item["mean"] - 2 * item["std"],
                        item["mean"] + 2 * item["std"],
                        alpha=0.2,
                    )
            else:
                image = ax.pcolormesh(
                    item["gx"] * av.get("display_scale", 1),
                    item["gy"] * bv.get("display_scale", 1),
                    z.reshape(30, 30),
                    shading="auto",
                    cmap="viridis",
                )
                figure.colorbar(image, ax=ax, shrink=0.7)
                ax.scatter(
                    x[:, a] * av.get("display_scale", 1),
                    x[:, b] * bv.get("display_scale", 1),
                    s=16,
                    facecolors="none",
                    edgecolors="white",
                )
                ax.set_ylabel(bv["label"], fontsize=9)
        if row == 0 and item["fixed"]:
            axes[row, 1].text(
                0,
                -0.38,
                "Held: " + item["fixed"],
                transform=axes[row, 1].transAxes,
                fontsize=8,
                wrap=True,
            )
    canvas.draw_idle()
