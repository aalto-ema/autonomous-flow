"""Independent balance checks. These never change the active calibration."""

import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path


FIELDS = "source,workflow,rpm,requested_ml,commanded_ml,mass_before_g,mass_after_g,density_g_ml"


def summarize(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        yield from read_groups(handle)


def read_groups(handle):
    groups = defaultdict(list)
    reader = csv.DictReader(handle, strict=True)
    if sorted(reader.fieldnames or []) != sorted(FIELDS.split(",")):
        raise ValueError(f"Expected CSV columns {FIELDS}")
    try:
        for index, row in enumerate(reader, 2):
            try:
                if None in row or not all(
                    (row[k] or "").strip() for k in ("source", "workflow")
                ):
                    raise ValueError("Check source, workflow and field count")
                rpm = float(row["rpm"])
                if not math.isfinite(rpm) or rpm <= 0:
                    raise ValueError("Invalid RPM")
                requested, commanded, before, after, density = (
                    float(row[k])
                    for k in (
                        "requested_ml",
                        "commanded_ml",
                        "mass_before_g",
                        "mass_after_g",
                        "density_g_ml",
                    )
                )
                if (
                    not all(
                        math.isfinite(x)
                        for x in (requested, commanded, before, after, density)
                    )
                    or min(requested, commanded, density) <= 0
                    or after < before
                ):
                    raise ValueError("Invalid mass, density or volume")
                measured = (after - before) / density
                if not math.isfinite(measured):
                    raise ValueError("Invalid measured volume")
                groups[
                    (
                        row["source"].strip(),
                        row["workflow"].strip(),
                        rpm,
                        requested,
                        commanded,
                    )
                ].append(measured)
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError(f"CSV row {index}: {error}") from error
    except csv.Error as exc:
        raise ValueError(f"Invalid CSV near line {reader.line_num}") from exc
    if not groups:
        raise ValueError("No measurements found")
    for key, values in sorted(groups.items()):
        mean = statistics.mean(values)
        deviation = statistics.stdev(values) if len(values) > 1 else None
        yield dict(
            source=key[0],
            workflow=key[1],
            rpm=key[2],
            requested_ml=key[3],
            commanded_ml=key[4],
            n=len(values),
            mean_delivered_ml=mean,
            bias_vs_requested_percent=100 * (mean - key[3]) / key[3],
            bias_vs_commanded_percent=100 * (mean - key[4]) / key[4],
            cv_percent=100 * deviation / mean
            if deviation is not None and mean
            else None,
        )


def save_report(root, source, *, simulation, calibration):
    from datetime import UTC, datetime
    from io import StringIO
    from hashlib import sha256
    from uuid import uuid4
    from common.atomic_write import write_json

    content = Path(source).read_bytes()
    text = content.decode("utf-8-sig")
    groups = list(read_groups(StringIO(text, newline="")))
    path = Path(root) / "delivery-validation" / (uuid4().hex + ".json")
    path.parent.mkdir(exist_ok=True)
    write_json(
        path,
        {
            "version": 1,
            "imported_at": datetime.now(UTC).isoformat(),
            "workspace_simulation": simulation,
            "source_file": Path(source).name,
            "sha256": sha256(content).hexdigest(),
            "raw_csv": text,
            "groups": groups,
            "calibration_at_import": {
                k: calibration.get(k)
                for k in (
                    "revision",
                    "active_capacity_ml",
                    "active_evidence",
                    "current_hash",
                    "targets",
                )
            },
        },
    )
    return path, groups
