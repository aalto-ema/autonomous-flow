import logging.config
from pathlib import Path
from typing import Any

from common.workspace import default_workspace


def _build_logging_config(directory: Path) -> dict[str, Any]:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": (
                    "%(asctime)s | %(levelname)-8s | "
                    "PID=%(process)d | %(threadName)s | "
                    "%(name)s | %(message)s"
                ),
                "datefmt": "%Y-%m-%d %H:%M:%S",
            }
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": "INFO",
                "formatter": "standard",
                "stream": "ext://sys.stderr",
            },
            "application_file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": "DEBUG",
                "formatter": "standard",
                "filename": str(directory / "autonomous_flow.log"),
                "maxBytes": 5 * 1024 * 1024,
                "backupCount": 5,
                "encoding": "utf-8",
                "delay": True,
            },
            "runze_trace_file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": "INFO",
                "formatter": "standard",
                "filename": str(directory / "runze_trace.log"),
                "maxBytes": 10 * 1024 * 1024,
                "backupCount": 5,
                "encoding": "utf-8",
                "delay": True,
            },
        },
        "loggers": {
            "runze.trace": {
                "level": "INFO",
                "handlers": ["runze_trace_file"],
                "propagate": False,
            },
            "pypalmsens": {"level": "INFO"},
            "asyncio": {"level": "WARNING"},
            "nicegui": {"level": "WARNING"},
            "uvicorn": {"level": "WARNING"},
            "uvicorn.access": {"level": "WARNING"},
            "watchfiles": {"level": "WARNING"},
            "pymodbus": {"level": "WARNING"},
        },
        "root": {"level": "DEBUG", "handlers": ["console", "application_file"]},
    }


def configure_logging(root: Path | None = None) -> Path:
    """Configure application-wide logging and return the log path."""
    directory = (root or default_workspace()) / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(_build_logging_config(directory))
    return directory / "autonomous_flow.log"
