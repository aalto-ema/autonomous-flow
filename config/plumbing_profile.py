"""Workspace plumbing profile shared by controllers and desktop."""

import json
from pathlib import Path
from dataclasses import asdict
from config.runze_setup import RUNZE_PLUMBING
from fluidics.runze_plumbing import RunzePlumbingConfig, SelectorPortConfig


def load_plumbing(root):
    path = Path(root) / "plumbing.json"
    if not path.exists():
        return RUNZE_PLUMBING
    return parse_plumbing(json.loads(path.read_text()))


def parse_plumbing(data):
    data = dict(data)
    data["selector_ports"] = tuple(
        SelectorPortConfig(**p) for p in data["selector_ports"]
    )
    result = RunzePlumbingConfig(**data)
    if len([p for p in result.liquid_sources if p.key == "water"]) != 1:
        raise ValueError("Keep exactly one water source.")
    if (
        len(result.destinations_of_kind("flow_cell")) != 1
        or len(result.destinations_of_kind("waste")) != 1
    ):
        raise ValueError("One flow cell and waste route are required.")
    return result


def save_plumbing(root, profile):
    path = Path(root) / "plumbing.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(profile), indent=2))
    temporary.replace(path)
