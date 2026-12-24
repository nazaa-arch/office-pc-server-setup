"""Unit tests for server_setup.preflight."""

from __future__ import annotations

import errno
import socket
import subprocess
import unittest
from unittest.mock import patch

from server_setup.preflight import (
    check_gpu_status,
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
            check_gpu=False,
            tools=("python",),
        )
        self.assertGreaterEqual(report.cpu_cores, 1)
        self.assertGreater(report.disk_total_gb, 0.0)
        self.assertGreaterEqual(report.disk_used_pct, 0.0)
        self.assertLessEqual(report.disk_used_pct, 100.0)
        self.assertGreater(report.disk_headroom_gb, 0.0)
        self.assertTrue(report.disk_ok)
        self.assertGreaterEqual(report.readiness_score, 0)
        self.assertLessEqual(report.readiness_score, 100)
        data = report.to_dict()
        self.assertIn("hostname", data)
        self.assertIn("ram_total_gb", data)
        self.assertIn("docker", data)
        self.assertIn("gpu", data)
        self.assertIn("disk_headroom_gb", data)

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

    def test_check_gpu_status_parses_nvidia_smi_gracefully(self) -> None:
        mock_completed = subprocess.CompletedProcess(
            args=["nvidia-smi"],
            returncode=0,
            stdout="NVIDIA GeForce RTX 3060, 12288, 10240, 550.54.14\n",
            stderr="",
        )
        with (
            patch("server_setup.preflight.shutil.which", return_value="/usr/bin/nvidia-smi"),
            patch("server_setup.preflight.subprocess.run", return_value=mock_completed),
        ):
            gpu = check_gpu_status()
            self.assertTrue(gpu.available)
            self.assertEqual(gpu.vendor, "NVIDIA")
            self.assertEqual(gpu.name, "NVIDIA GeForce RTX 3060")
            self.assertEqual(gpu.vram_total_gb, 12.0)
            self.assertEqual(gpu.vram_free_gb, 10.0)
            self.assertEqual(gpu.driver_version, "550.54.14")
            self.assertEqual(gpu.gpu_count, 1)

    def test_check_gpu_status_handles_missing_nvidia_smi(self) -> None:
        with patch("server_setup.preflight.shutil.which", return_value=None):
            gpu = check_gpu_status()
            self.assertFalse(gpu.available)
            self.assertEqual(gpu.gpu_count, 0)

    def test_preflight_warns_on_disk_retention_and_vram_thresholds(self) -> None:
        with patch("server_setup.preflight.shutil.which", return_value=None):
            report = run_preflight(
                disk_path=".",
                min_free_gb=0.01,
                max_disk_pct=0.0,
                min_vram_gb=8.0,
                check_ports=False,
                check_docker=False,
                check_gpu=True,
                tools=(),
            )
            joined = " ".join(report.recommendations)
            self.assertIn("retention threshold", joined)
            self.assertIn("nvidia-smi", joined)


if __name__ == "__main__":
    unittest.main()
