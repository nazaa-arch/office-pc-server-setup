"""Unit tests for server_setup.config_audit and generate_secure_env."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server_setup.config_audit import (
    audit_active_ssh,
    audit_directory,
    audit_watchdog_and_logs,
    generate_secure_env,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestConfigAudit(unittest.TestCase):
    def test_shipped_docker_directory_passes_audit(self) -> None:
        report = audit_directory(REPO_ROOT / "docker")
        self.assertEqual(report.files_scanned, 1)
        self.assertTrue(report.passed)
        # Only expected MEDIUM advisory findings are docker.sock mounts on opt-in monitoring/admin profiles
        for finding in report.findings:
            self.assertEqual(finding.rule_id, "COMPOSE-004")
            self.assertEqual(finding.severity, "MEDIUM")

    def test_detects_all_compose_env_and_sshd_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docker-compose.yml").write_text(
                "services:\n"
                "  app:\n"
                "    image: nginx:latest\n"
                "    privileged: true\n"
                "    network_mode: host\n"
                "    ports:\n"
                "      - '9000:9000'\n"
                "    volumes:\n"
                "      - /var/run/docker.sock:/var/run/docker.sock\n"
                "    cap_add:\n"
                "      - SYS_ADMIN\n"
                "  worker:\n"
                "    image: alpine:3.21\n"
                "    restart: unless-stopped\n",
                encoding="utf-8",
            )
            (root / ".env").write_text(
                "WEBUI_SECRET_KEY=CHANGE_ME_NOW\n"
                "API_TOKEN=\n"
                "REAL_KEY=secret_real_token_9f8e7d6c5b4a\n",
                encoding="utf-8",
            )
            (root / "sshd_config").write_text(
                "PermitRootLogin yes\nPasswordAuthentication yes\nKbdInteractiveAuthentication yes\n",
                encoding="utf-8",
            )
            report = audit_directory(root)
            self.assertEqual(report.files_scanned, 3)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            for expected in (
                "COMPOSE-001",
                "COMPOSE-002",
                "COMPOSE-003",
                "COMPOSE-004",
                "COMPOSE-005",
                "COMPOSE-006",
                "COMPOSE-007",
                "COMPOSE-008",
                "ENV-001",
                "ENV-002",
                "SSH-001",
                "SSH-002",
                "SSH-003",
            ):
                self.assertIn(expected, rule_ids)

            # Ensure REAL_KEY starting with "secret_" did NOT trigger false positive
            env_msgs = " ".join(f.message for f in report.findings if f.rule_id.startswith("ENV-"))
            self.assertNotIn("REAL_KEY", env_msgs)

    def test_audit_active_ssh_catches_cloud_init_override(self) -> None:
        bad_sshd_t = (
            "permitrootlogin yes\n"
            "passwordauthentication yes\n"
            "kbdinteractiveauthentication no\n"
        )
        bad_report = audit_active_ssh(sshd_t_output=bad_sshd_t)
        self.assertFalse(bad_report.passed)
        self.assertEqual({f.rule_id for f in bad_report.findings}, {"SSH-001", "SSH-002"})

        good_sshd_t = (
            "permitrootlogin no\n"
            "passwordauthentication no\n"
            "kbdinteractiveauthentication no\n"
        )
        good_report = audit_active_ssh(sshd_t_output=good_sshd_t)
        self.assertTrue(good_report.passed)
        self.assertEqual(len(good_report.findings), 0)

    def test_empty_compose_reports_compose_000(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
            report = audit_directory(root)
            self.assertFalse(report.passed)
            self.assertEqual([f.rule_id for f in report.findings], ["COMPOSE-000"])

    def test_generate_secure_env_replaces_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / ".env"
            generated = generate_secure_env(REPO_ROOT / "docker" / ".env.example", dst)
            self.assertTrue(generated.exists())
            content = generated.read_text(encoding="utf-8")
            self.assertNotIn("CHANGE_ME", content)
            self.assertIn("WEBUI_SECRET_KEY=", content)

            report = audit_directory(tmp)
            self.assertTrue(report.passed)

            with self.assertRaises(FileExistsError):
                generate_secure_env(REPO_ROOT / "docker" / ".env.example", dst, overwrite=False)

    def test_audit_watchdog_and_logs_pass_and_fail_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daemon_json = root / "daemon.json"
            journald_dir = root / "journald.conf.d"
            journald_dir.mkdir()
            watchdog_sh = root / "watchdog.sh"
            timer_unit = root / "office-watchdog.timer"

            # Fully configured host passes with zero findings
            daemon_json.write_text(
                '{"log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "3"}}\n',
                encoding="utf-8",
            )
            (journald_dir / "00-office-server.conf").write_text(
                "[Journal]\nSystemMaxUse=500M\n",
                encoding="utf-8",
            )
            watchdog_sh.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            timer_unit.write_text("[Timer]\nOnUnitActiveSec=2min\n", encoding="utf-8")

            good = audit_watchdog_and_logs(
                daemon_json_path=daemon_json,
                watchdog_script=watchdog_sh,
                journald_conf_dir=journald_dir,
                systemd_timer_path=timer_unit,
            )
            self.assertTrue(good.passed)
            self.assertEqual(good.files_scanned, 4)
            self.assertEqual(len(good.findings), 0)

            # Missing files & unconfigured log-opts trigger expected findings
            bad_daemon = root / "daemon-missing-opts.json"
            bad_daemon.write_text('{"log-driver": "json-file"}\n', encoding="utf-8")
            bad = audit_watchdog_and_logs(
                daemon_json_path=bad_daemon,
                watchdog_script=root / "nonexistent-watchdog.sh",
                journald_conf_dir=root / "empty-journald",
                systemd_timer_path=root / "missing.timer",
            )
            self.assertFalse(bad.passed)
            rule_ids = {f.rule_id for f in bad.findings}
            self.assertEqual(rule_ids, {"LOG-002", "LOG-003", "WATCHDOG-001", "WATCHDOG-002"})


if __name__ == "__main__":
    unittest.main()
