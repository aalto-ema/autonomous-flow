import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from common.atomic_write import atomic_open, write_json
from storage.provenance import archives
from analysis.delivery import save_report, FIELDS


class SafeWriteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_failed_flush_and_partial_exports_preserve_data(self):
        path = self.root / "data.csv"
        path.write_text("original")
        with self.assertRaises(ValueError), atomic_open(path) as output:
            output.write("incomplete")
            raise ValueError("invalid row")
        with (
            patch("common.atomic_write.os.fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            write_json(path, {"good": "data"})
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(path.read_text(), "original")

    def test_checkpoint_wins_over_stale_archive(self):
        folder = self.root / "campaigns"
        folder.mkdir()
        state = dict(id="demo", records=[], spec={}, status="running")
        write_json(folder / "demo.json", state)
        state["status"] = "paused"
        write_json(self.root / "campaign.json", state)
        self.assertEqual(list(archives(self.root)), [state])

    def test_balance_report_with_evidence_and_bad_input(self):
        path = self.root / "input.csv"
        path.write_text(
            FIELDS + "\nwater,CA,50,1,1,2,3,1\nwater,CA,50.0,1,1,3,4,1\n",
            encoding="utf-8-sig",
        )
        report, groups = save_report(
            self.root, path, simulation=True, calibration={"revision": 3}
        )
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["n"], 2)
        self.assertEqual(groups[0]["mean_delivered_ml"], 1)
        self.assertEqual(
            json.loads(report.read_text())["calibration_at_import"]["revision"], 3
        )
        path.write_text(FIELDS + "\nwater,CA,50,1,1,2,3\n")
        with self.assertRaisesRegex(ValueError, "row 2"):
            save_report(self.root, path, simulation=False, calibration={})
        self.assertEqual(list(report.parent.iterdir()), [report])
