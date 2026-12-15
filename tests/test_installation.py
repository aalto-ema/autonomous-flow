from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from common.logging_setup import _build_logging_config
from common.sdk_check import check_palmsens
from common.workspace import default_workspace
from palmsens import sdk


class InstallationTests(unittest.TestCase):
    def test_installed_defaults_and_custom_logs(self):
        with patch("common.workspace.__file__", "/site-packages/common/workspace.py"):
            self.assertEqual(default_workspace(), Path.home() / ".autonomous-flow")
        handlers = _build_logging_config(Path("bench/logs"))["handlers"]
        for name in ("application_file", "runze_trace_file"):
            self.assertEqual(
                Path(handlers[name]["filename"]).parent, Path("bench/logs")
            )

    def test_missing_extra_is_actionable(self):
        with (
            patch.dict(sys.modules, {"pypalmsens": None}),
            self.assertRaisesRegex(RuntimeError, "hardware"),
        ):
            sdk.load()

    @patch("common.sdk_check.subprocess.run")
    def test_import_only_diagnostic(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        self.assertIn("loaded", check_palmsens())
        self.assertNotIn("connect", run.call_args.args[0][-1])
        run.return_value = subprocess.CompletedProcess(
            [], 1, "", "RuntimeError: missing runtime"
        )
        with self.assertRaisesRegex(RuntimeError, "missing runtime"):
            check_palmsens()
        run.side_effect = subprocess.TimeoutExpired("python", 20)
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            check_palmsens()
