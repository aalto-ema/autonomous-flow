"""Check the vendor runtime in a disposable process without connecting devices."""

import subprocess
import sys


def check_palmsens() -> str:
    try:
        result = subprocess.run(
            [sys.executable, "-c", "from palmsens.sdk import load; load()"],
            capture_output=True,
            timeout=20,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "PalmSens SDK startup timed out. Check the .NET runtime and DOTNET_ROOT."
        ) from exc
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        raise RuntimeError(
            lines[-1]
            if lines
            else "PalmSens SDK failed to start. Check the hardware extra and .NET runtime."
        )
    return "PalmSens SDK loaded. This check did not connect to an instrument."
