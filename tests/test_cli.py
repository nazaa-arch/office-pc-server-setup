"""Unit tests for server_setup.cli."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from server_setup import __version__
from server_setup.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestCLI(unittest.TestCase):
    def test_version_matches_pyproject(self) -> None:
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f'version = "{__version__}"', pyproject_text)

    def test_checklist_command_reads_docs_file(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["checklist"])
        self.assertEqual(rc, 0)
        self.assertIn("Restore on AC Power Loss", buf.getvalue())
        self.assertIn("00-office-server-hardening.conf", buf.getvalue())

    def test_preflight_json_and_min_score_exit_code(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["preflight", "--skip-ports", "--skip-docker", "--min-score", "0", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("readiness_score", data)

        buf_fail = io.StringIO()
        with redirect_stdout(buf_fail):
            rc_fail = main(["preflight", "--skip-ports", "--skip-docker", "--min-score", "101", "--json"])
        self.assertEqual(rc_fail, 1)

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
