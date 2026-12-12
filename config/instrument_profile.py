"""Conservative planning limits; physical characterization is still required."""

import json
import math
from pathlib import Path

DEFAULT_MINIMUM_STROKE_ML = 0.05


def minimum_stroke_ml(root: Path) -> float:
    path = Path(root) / "instrument-profile.json"
    if not path.exists():
        return DEFAULT_MINIMUM_STROKE_ML
    value = float(
        json.loads(path.read_text()).get("minimum_stroke_ml", DEFAULT_MINIMUM_STROKE_ML)
    )
    if not math.isfinite(value) or value <= 0:
        raise ValueError("minimum_stroke_ml must be finite and positive")
    return value


def syringe_capacity_ml(root: Path) -> float:
    path = Path(root) / "instrument-profile.json"
    value = (
        float(json.loads(path.read_text()).get("syringe_capacity_ml", 5.0))
        if path.exists()
        else 5.0
    )
    if not math.isfinite(value) or not 4 <= value <= 6:
        raise ValueError(
            "The calibrated 5 mL syringe capacity must be between 4 and 6 mL"
        )
    return value


def calibration_evidence(root: Path) -> dict:
    path = root / "instrument-profile.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text()).get("syringe_calibration", {})


def save_syringe_capacity(root: Path, value: float, evidence: dict) -> None:
    if not math.isfinite(value) or not 4 <= value <= 6:
        raise ValueError(
            "Check the syringe and plumbing: correction exceeds the supported ±20% range"
        )
    path = Path(root) / "instrument-profile.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data.update(syringe_capacity_ml=value, syringe_calibration=evidence)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False))
    temporary.replace(path)
