"""Summarize independently measured deliveries; never operates hardware.

CSV columns: source, workflow, rpm, requested_ml, commanded_ml,
             mass_before_g, mass_after_g, density_g_ml
"""

import argparse
import csv
from contextlib import nullcontext
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.delivery import summarize
from common.atomic_write import atomic_open


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = list(summarize(args.csv))
    if args.output and args.output.resolve() == args.csv.resolve():
        parser.error("Choose a separate output file")
    with atomic_open(args.output) if args.output else nullcontext(sys.stdout) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
