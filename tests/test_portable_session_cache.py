import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from adapters.session_repository import PortableSessionRepository
from engine.measurement import Array, Curve, PortableMeasurement


class PortableSessionCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.measurement = PortableMeasurement(
            (Curve("CV", Array((0, 1, 0)), Array((2, 3, -1))),),
            "Test scan",
            datetime.now(UTC),
            b"fake native session",
        )
        self.instrument = Mock()
        self.instrument.load_session.return_value = self.measurement
        self.repository = PortableSessionRepository(
            self.directory.name, self.instrument
        )

    def save(self):
        return self.repository.save(
            measurement=self.measurement,
            measurement_type="cyclic_voltammetry",
            measurement_name="scan",
            relative_directory="experiment",
        )

    def test_saved_curves_are_available_when_native_worker_is_busy(self):
        entry = self.save()
        self.instrument.load_session.side_effect = RuntimeError(
            "PalmSens is already in use"
        )
        loaded_entry, measurement = self.repository.load(entry.file_name)
        self.assertEqual(loaded_entry.file_name, entry.file_name)
        self.assertEqual(measurement.curves, self.measurement.curves)
        self.assertEqual(measurement.timestamp, self.measurement.timestamp)
        self.assertEqual(measurement.title, "Test scan")
        self.instrument.load_session.assert_not_called()

    def test_corrupt_or_stale_cache_falls_back_to_native_and_rebuilds(self):
        entry = self.save()
        raw = Path(self.directory.name) / entry.file_name
        cache = raw.with_suffix(".curves.npz")
        cache.write_bytes(b"corrupt")
        with self.assertLogs("adapters.session_repository", level="WARNING"):
            self.repository.load(entry.file_name)
        self.assertEqual(self.instrument.load_session.call_count, 1)
        self.repository.load(entry.file_name)
        self.assertEqual(self.instrument.load_session.call_count, 1)
        raw.write_bytes(b"changed raw session")
        self.repository.load(entry.file_name)
        self.assertEqual(self.instrument.load_session.call_count, 2)

    def test_cache_failure_preserves_raw_measurement(self):
        with patch(
            "adapters.session_repository.np.savez_compressed",
            side_effect=OSError("full"),
        ):
            with self.assertLogs("adapters.session_repository", level="WARNING"):
                entry = self.save()
        raw = Path(self.directory.name) / entry.file_name
        self.assertEqual(raw.read_bytes(), self.measurement.session_bytes)
        self.assertEqual(
            [item.file_name for item in self.repository.list_sessions()],
            [entry.file_name],
        )
        self.assertEqual(list(raw.parent.glob("*.tmp")), [])
        self.repository.load(entry.file_name)
        self.instrument.load_session.assert_called_once()
