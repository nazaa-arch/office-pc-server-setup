"""Unit tests for server_setup.config_audit and generate_secure_env."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server_setup.config_audit import audit_directory, generate_secure_env

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestConfigAudit(unittest.TestCase):
    def test_shipped_docker_directory_passes_audit(self) -> None:
        report = audit_directory(REPO_ROOT / "docker")
        self.assertEqual(report.files_scanned, 1)
        self.assertTrue(report.passed)
        self.assertEqual(len(report.findings), 0)

    def test_detects_insecure_compose_env_and_sshd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docker-compose.yml").write_text(
                "services:\n  app:\n    image: nginx:latest\n    privileged: true\n",
                encoding="utf-8",
            )
            (root / ".env").write_text("WEBUI_SECRET_KEY=CHANGE_ME_NOW\n", encoding="utf-8")
            (root / "sshd_config").write_text(
                "PermitRootLogin yes\nPasswordAuthentication yes\n",
                encoding="utf-8",
            )
            report = audit_directory(root)
            self.assertEqual(report.files_scanned, 3)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("COMPOSE-001", rule_ids)
            self.assertIn("COMPOSE-002", rule_ids)
            self.assertIn("COMPOSE-003", rule_ids)
            self.assertIn("ENV-001", rule_ids)
            self.assertIn("SSH-001", rule_ids)
            self.assertIn("SSH-002", rule_ids)

    def test_generate_secure_env_replaces_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / ".env"
            generated = generate_secure_env(REPO_ROOT / "docker" / ".env.example", dst)
            self.assertTrue(generated.exists())
            content = generated.read_text(encoding="utf-8")
            self.assertNotIn("CHANGE_ME", content)
            self.assertIn("WEBUI_SECRET_KEY=", content)

            # Auditing generated .env should pass cleanly
            report = audit_directory(tmp)
            self.assertTrue(report.passed)

            # Refuses overwrite without overwrite=True
            with self.assertRaises(FileExistsError):
                generate_secure_env(REPO_ROOT / "docker" / ".env.example", dst, overwrite=False)


if __name__ == "__main__":
    unittest.main()
