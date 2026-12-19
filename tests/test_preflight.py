"""Unit tests for server_setup.preflight."""

from __future__ import annotations

import errno
import socket
import unittest
from unittest.mock import patch

from server_setup.preflight import (
    check_port_available,
    check_port_status,
    get_total_ram_gb,
    run_preflight,
)


class TestPreflight(unittest.TestCase):
    def test_run_preflight_returns_valid_structure(self) -> None:
        report = run_preflight(
            disk_path=".",
            min_free_gb=0.01,
            min_ram_gb=0.1,
            check_ports=False,
            check_docker=False,
            tools=("python",),
        )
        self.assertGreaterEqual(report.cpu_cores, 1)
        self.assertGreater(report.disk_total_gb, 0.0)
        self.assertTrue(report.disk_ok)
        self.assertGreaterEqual(report.readiness_score, 0)
        self.assertLessEqual(report.readiness_score, 100)
        data = report.to_dict()
        self.assertIn("hostname", data)
        self.assertIn("ram_total_gb", data)
        self.assertIn("docker", data)

    def test_ram_detection_returns_positive_number_on_supported_os(self) -> None:
        ram = get_total_ram_gb()
        if ram is not None:
            self.assertGreater(ram, 0.5)

    def test_check_port_status_detects_bound_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            busy_port = srv.getsockname()[1]
            st = check_port_status(busy_port)
            self.assertEqual(st.status, "in_use")
            self.assertFalse(st.available)
            self.assertFalse(check_port_available(busy_port))

    def test_check_port_status_distinguishes_eacces_as_privileged(self) -> None:
        with patch.object(socket.socket, "bind", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            st = check_port_status(80)
            self.assertEqual(st.status, "privileged")
            self.assertTrue(st.available)


if __name__ == "__main__":
    unittest.main()
