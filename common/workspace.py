"""Default shared by the desktop, legacy UI and standalone session tools."""

from pathlib import Path


def default_workspace() -> Path:
    source = Path(__file__).resolve().parents[1]
    if (source / "pyproject.toml").is_file() and (source / "app.py").is_file():
        return source
    return Path.home() / ".autonomous-flow"
