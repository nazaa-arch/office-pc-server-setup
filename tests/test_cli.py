"""Unit tests for server_setup.cli."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from server_setup.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestCLI(unittest.TestCase):
    def test_checklist_command(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["checklist"])
        self.assertEqual(rc, 0)
        self.assertIn("Restore on AC Power Loss", buf.getvalue())

    def test_preflight_json_command(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["preflight", "--skip-ports", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("readiness_score", data)

    def test_audit_and_generate_env_cli(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["audit", "--dir", str(REPO_ROOT / "docker"), "--json"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["passed"])

        with tempfile.TemporaryDirectory() as tmp:
            out_env = Path(tmp) / ".env"
            rc2 = main(
                [
                    "generate-env",
                    "--template",
                    str(REPO_ROOT / "docker" / ".env.example"),
                    "--output",
                    str(out_env),
                ]
            )
            self.assertEqual(rc2, 0)
            self.assertTrue(out_env.exists())


if __name__ == "__main__":
    unittest.main()
