"""Display nominal liquid transfers without inferring actual delivered volume."""


def matching_strokes(plans):
    """Match ordered liquid steps only, regardless of the electrochemical method."""
    groups = {}
    for number, plan in enumerate(plans, 1):
        steps = tuple(
            (
                item.source_config_key,
                item.selector_port,
                item.regime,
                item.syringe_steps,
                item.liquid_stroke_count,
            )
            for item in plan.mixture_transfers
        )
        if steps:
            groups.setdefault(steps, []).append(number)
    return {row: rows[0] for rows in groups.values() for row in rows[1:]}


def volume_ul(volume_ml):
    return f"{volume_ml * 1000:.3f}".rstrip("0").rstrip(".")
