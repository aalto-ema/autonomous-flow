"""Portable curve caches preserve access while the instrument worker is busy."""

import json
import logging
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

import numpy as np

from engine.measurement import (
    Array,
    Curve,
    PortableMeasurement,
    from_simulated_bytes,
    portable,
)
from palmsens.emstat_session_repository import EmStatSessionRepository

logger = logging.getLogger(__name__)


class PortableSessionRepository(EmStatSessionRepository):
    def __init__(self, directory, instrument):
        super().__init__(directory)
        self.instrument = instrument

    def save(self, **kwargs):
        entry = super().save(**kwargs)
        self._cache(self._resolve_session_file(entry.file_name), kwargs["measurement"])
        return entry

    def _cache(self, path, measurement):
        destination = path.with_suffix(".curves.npz")
        temporary = destination.with_name(destination.name + "." + uuid4().hex + ".tmp")
        try:
            data = portable(measurement)
            assert data.timestamp is not None
            stamp = path.stat()
            metadata = {
                "version": 1,
                "source_size": stamp.st_size,
                "source_mtime_ns": stamp.st_mtime_ns,
                "title": data.title,
                "timestamp": data.timestamp.isoformat(),
                "curves": [c.title for c in data.curves],
            }
            arrays = {}
            for i, curve in enumerate(data.curves):
                arrays[f"x{i}"] = np.asarray(curve.x_array.values, dtype=float)
                arrays[f"y{i}"] = np.asarray(curve.y_array.values, dtype=float)
            with temporary.open("wb") as stream:
                np.savez_compressed(stream, metadata=json.dumps(metadata), **arrays)
            temporary.replace(destination)
        except Exception:
            logger.warning(
                "Could not cache curves for %s; raw session is saved",
                path,
                exc_info=True,
            )
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary curve cache %s", temporary)

    def _cached(self, path):
        cache = path.with_suffix(".curves.npz")
        if not cache.exists():
            return None
        try:
            with np.load(cache, allow_pickle=False) as data:
                metadata = json.loads(str(data["metadata"].item()))
                stamp = path.stat()
                if (
                    metadata["version"],
                    metadata["source_size"],
                    metadata["source_mtime_ns"],
                ) != (1, stamp.st_size, stamp.st_mtime_ns):
                    return None
                curves = []
                for i, title in enumerate(metadata["curves"]):
                    x, y = data[f"x{i}"], data[f"y{i}"]
                    if x.ndim != 1 or y.shape != x.shape:
                        raise ValueError("Invalid cached curve shape")
                    curves.append(
                        Curve(title, Array(tuple(x.tolist())), Array(tuple(y.tolist())))
                    )
                return PortableMeasurement(
                    tuple(curves),
                    metadata["title"],
                    datetime.fromisoformat(metadata["timestamp"]),
                )
        except Exception:
            logger.warning("Ignoring invalid curve cache for %s", path, exc_info=True)
            return None

    def load(self, file_name):
        path = self._resolve_session_file(file_name)
        entry = self._entry_from_path(path)
        if entry is None:
            raise ValueError("Unrecognized session filename")
        entry = replace(entry, file_name=file_name)
        cached = self._cached(path)
        if cached is not None:
            return entry, cached
        data = path.read_bytes()
        measurement = (
            from_simulated_bytes(data)
            if data.startswith(b"AUTONOMOUS_FLOW_SIMULATION\n")
            else self.instrument.load_session(path)
        )
        self._cache(path, measurement)
        return entry, measurement
