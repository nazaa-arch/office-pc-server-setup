"""Unit tests for server_setup.preflight."""

from __future__ import annotations

import socket
import unittest

from server_setup.preflight import check_port_available, run_preflight


class TestPreflight(unittest.TestCase):
    def test_run_preflight_returns_valid_structure(self) -> None:
        report = run_preflight(disk_path=".", min_free_gb=0.01, check_ports=False, tools=("python",))
        self.assertGreaterEqual(report.cpu_cores, 1)
        self.assertGreater(report.disk_total_gb, 0.0)
        self.assertTrue(report.disk_ok)
        self.assertGreaterEqual(report.readiness_score, 0)
        self.assertLessEqual(report.readiness_score, 100)
        data = report.to_dict()
        self.assertIn("hostname", data)
        self.assertIn("tools", data)

    def test_check_port_available_detects_bound_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            busy_port = srv.getsockname()[1]
            self.assertFalse(check_port_available(busy_port))


if __name__ == "__main__":
    unittest.main()
