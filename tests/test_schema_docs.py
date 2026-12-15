"""Check the tracked diagram against an isolated, freshly migrated database."""

import subprocess
import sys
import unittest
from pathlib import Path


class SchemaTests(unittest.TestCase):
    def test_database_diagram(self):
        subprocess.run(
            [sys.executable, "scripts/generate_database_erd.py", "--check"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            text=True,
        )
