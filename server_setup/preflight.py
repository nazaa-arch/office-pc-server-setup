"""Cross-platform Day-1 preflight readiness checker for an office PC server."""

from __future__ import annotations

import ctypes
import errno
import os
import platform
import shutil
import socket
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_SERVER_PORTS: tuple[int, ...] = (80, 443, 3000, 3001, 8080, 9000, 11434)
DEFAULT_REQUIRED_TOOLS: tuple[str, ...] = ("git", "docker", "tailscale", "ssh")


@dataclass(frozen=True)
class ToolStatus:
    name: str
    installed: bool
    path: str | None


@dataclass(frozen=True)
class PortStatus:
    port: int
    available: bool
    status: str = "available"  # "available" | "in_use" | "privileged" | "error"


@dataclass(frozen=True)
class DockerStatus:
    compose_available: bool
    compose_version: str | None
    daemon_reachable: bool
    server_version: str | None


@dataclass(frozen=True)
class GpuStatus:
    available: bool
    vendor: str | None = None
    name: str | None = None
    vram_total_gb: float | None = None
    vram_free_gb: float | None = None
    driver_version: str | None = None
    gpu_count: int = 0


@dataclass(frozen=True)
class PreflightReport:
    hostname: str
    os_name: str
    os_release: str
    architecture: str
    python_version: str
    cpu_cores: int
    ram_total_gb: float | None
    ram_ok: bool
    disk_path: str
    disk_total_gb: float
    disk_free_gb: float
    disk_used_pct: float
    disk_headroom_gb: float
    disk_ok: bool
    docker: DockerStatus
    gpu: GpuStatus
    tools: tuple[ToolStatus, ...]
    ports: tuple[PortStatus, ...]
    readiness_score: int
    recommendations: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


def get_total_ram_gb() -> float | None:
    """Return total system RAM in GiB across Linux, Windows, and macOS (stdlib-only)."""
    system = platform.system()
    try:
        if system == "Linux":
            meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
            for line in meminfo.splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 * 1024), 2)
        elif system == "Windows":
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = (
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                )

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return round(stat.ullTotalPhys / (1024**3), 2)
        elif system == "Darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=3).strip()
            return round(int(out) / (1024**3), 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def check_port_status(port: int, host: str = "127.0.0.1") -> PortStatus:
    """Inspect whether a local TCP port is free, in use, or privileged (<1024 without root)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        try:
            sock.bind((host, port))
            return PortStatus(port=port, available=True, status="available")
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EPERM):
                return PortStatus(port=port, available=True, status="privileged")
            if exc.errno == errno.EADDRINUSE:
                return PortStatus(port=port, available=False, status="in_use")
            return PortStatus(port=port, available=False, status="error")


def check_port_available(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if the port is not actively bound by another process."""
    return check_port_status(port, host=host).status != "in_use"


def check_docker_runtime() -> DockerStatus:
    """Check `docker compose version` and whether the Docker daemon is reachable."""
    if shutil.which("docker") is None:
        return DockerStatus(False, None, False, None)

    compose_ok = False
    compose_ver: str | None = None
    try:
        res = subprocess.run(
            ["docker", "compose", "version", "--short"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0:
            compose_ok = True
            compose_ver = res.stdout.strip() or "available"
    except (OSError, subprocess.SubprocessError):
        compose_ok = False

    daemon_ok = False
    server_ver: str | None = None
    try:
        res = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            daemon_ok = True
            server_ver = res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        daemon_ok = False

    return DockerStatus(compose_ok, compose_ver, daemon_ok, server_ver)


def check_gpu_status() -> GpuStatus:
    """Gracefully detect NVIDIA GPU and VRAM via `nvidia-smi` for local AI/Whisper/Ollama."""
    if shutil.which("nvidia-smi") is None:
        return GpuStatus(available=False)

    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return GpuStatus(available=False)

        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        if not lines:
            return GpuStatus(available=False)

        names: list[str] = []
        total_mib = 0.0
        free_mib = 0.0
        driver_ver: str | None = None

        for ln in lines:
            parts = [p.strip() for p in ln.split(",")]
            if len(parts) < 4:
                continue
            names.append(parts[0])
            total_mib += float(parts[1])
            free_mib += float(parts[2])
            if driver_ver is None:
                driver_ver = parts[3]

        if not names:
            return GpuStatus(available=False)

        return GpuStatus(
            available=True,
            vendor="NVIDIA",
            name=names[0] if len(names) == 1 else f"{names[0]} (+{len(names) - 1} more)",
            vram_total_gb=round(total_mib / 1024.0, 2),
            vram_free_gb=round(free_mib / 1024.0, 2),
            driver_version=driver_ver,
            gpu_count=len(names),
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return GpuStatus(available=False)


def run_preflight(
    disk_path: str | Path = ".",
    min_free_gb: float = 20.0,
    min_ram_gb: float = 8.0,
    max_disk_pct: float = 85.0,
    min_vram_gb: float = 0.0,
    ports: Sequence[int] = DEFAULT_SERVER_PORTS,
    tools: Sequence[str] = DEFAULT_REQUIRED_TOOLS,
    check_ports: bool = True,
    check_docker: bool = True,
    check_gpu: bool = True,
) -> PreflightReport:
    """Inspect host hardware, RAM, GPU VRAM, binaries, Docker runtime, disk headroom, and port status."""
    resolved_disk = Path(disk_path).resolve()
    usage = shutil.disk_usage(resolved_disk)
    total_gb = round(usage.total / (1024**3), 2)
    free_gb = round(usage.free / (1024**3), 2)
    used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total > 0 else 0.0
    headroom_gb = round(free_gb - min_free_gb, 2)
    disk_ok = free_gb >= min_free_gb

    ram_gb = get_total_ram_gb()
    ram_ok = ram_gb is None or ram_gb >= min_ram_gb

    tool_statuses = tuple(
        ToolStatus(name=t, installed=shutil.which(t) is not None, path=shutil.which(t))
        for t in tools
    )
    docker_status = check_docker_runtime() if check_docker else DockerStatus(False, None, False, None)
    gpu_status = check_gpu_status() if check_gpu else GpuStatus(available=False)
    port_statuses = tuple(check_port_status(p) for p in ports) if check_ports else ()

    recommendations: list[str] = []
    if not disk_ok:
        recommendations.append(
            f"Free disk space ({free_gb} GB) is below recommended {min_free_gb} GB for Docker images, CCTV clips & LLM models."
        )
    if used_pct >= max_disk_pct:
        recommendations.append(
            f"Disk usage ({used_pct}%) meets/exceeds {max_disk_pct}% retention threshold; enable ring-buffer pruning via scripts/watchdog.sh."
        )
    if ram_gb is not None and not ram_ok:
        recommendations.append(
            f"System RAM ({ram_gb} GB) is below recommended {min_ram_gb} GB for running Ollama local LLMs."
        )
    if min_vram_gb > 0:
        if not gpu_status.available:
            recommendations.append(
                f"No NVIDIA GPU detected via `nvidia-smi` (requested >= {min_vram_gb} GB VRAM for local AI/Whisper/Ollama)."
            )
        elif gpu_status.vram_total_gb is not None and gpu_status.vram_total_gb < min_vram_gb:
            recommendations.append(
                f"GPU VRAM ({gpu_status.vram_total_gb} GB) is below requested {min_vram_gb} GB; use smaller quantized models."
            )
    for ts in tool_statuses:
        if not ts.installed:
            recommendations.append(
                f"Install '{ts.name}' using scripts/ubuntu-bootstrap.sh or scripts/windows-wsl-prep.ps1."
            )
    if check_docker and any(t.name == "docker" and t.installed for t in tool_statuses):
        if not docker_status.compose_available:
            recommendations.append("Docker Compose plugin (`docker compose`) is not available.")
        if not docker_status.daemon_reachable:
            recommendations.append(
                "Docker daemon is not reachable (start Docker service or add user to the `docker` group)."
            )

    busy_ports = [ps.port for ps in port_statuses if ps.status == "in_use"]
    if busy_ports:
        recommendations.append(
            f"Ports already in use: {', '.join(str(p) for p in busy_ports)}. Adjust overrides in docker/.env."
        )
    priv_ports = [ps.port for ps in port_statuses if ps.status == "privileged"]
    if priv_ports:
        recommendations.append(
            f"Privileged ports ({', '.join(str(p) for p in priv_ports)}) need root/CAP_NET_BIND_SERVICE (normal when running preflight as non-root)."
        )

    score = 0
    score += 20 if disk_ok else 8
    score += 15 if ram_ok else 5
    if tool_statuses:
        installed_ratio = sum(1 for t in tool_statuses if t.installed) / len(tool_statuses)
        score += round(installed_ratio * 35)
    else:
        score += 35
    if check_docker:
        if docker_status.compose_available:
            score += 8
        if docker_status.daemon_reachable:
            score += 7
    else:
        score += 15
    if port_statuses:
        free_ratio = sum(1 for p in port_statuses if p.status != "in_use") / len(port_statuses)
        score += round(free_ratio * 15)
    else:
        score += 15

    return PreflightReport(
        hostname=socket.gethostname(),
        os_name=platform.system(),
        os_release=platform.release(),
        architecture=platform.machine(),
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        cpu_cores=os.cpu_count() or 1,
        ram_total_gb=ram_gb,
        ram_ok=ram_ok,
        disk_path=str(resolved_disk),
        disk_total_gb=total_gb,
        disk_free_gb=free_gb,
        disk_used_pct=used_pct,
        disk_headroom_gb=headroom_gb,
        disk_ok=disk_ok,
        docker=docker_status,
        gpu=gpu_status,
        tools=tool_statuses,
        ports=port_statuses,
        readiness_score=min(100, max(0, score)),
        recommendations=tuple(recommendations),
    )
