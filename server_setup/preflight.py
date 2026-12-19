"""Cross-platform Day-1 preflight readiness checker for an office PC server."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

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


@dataclass(frozen=True)
class PreflightReport:
    hostname: str
    os_name: str
    os_release: str
    architecture: str
    python_version: str
    cpu_cores: int
    disk_path: str
    disk_total_gb: float
    disk_free_gb: float
    disk_ok: bool
    tools: tuple[ToolStatus, ...]
    ports: tuple[PortStatus, ...]
    readiness_score: int
    recommendations: tuple[str, ...]

    def to_dict(self) -> dict:
        return asdict(self)


def check_port_available(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if a local TCP port can be bound (not currently in use)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def run_preflight(
    disk_path: str | Path = ".",
    min_free_gb: float = 20.0,
    ports: Sequence[int] = DEFAULT_SERVER_PORTS,
    tools: Sequence[str] = DEFAULT_REQUIRED_TOOLS,
    check_ports: bool = True,
) -> PreflightReport:
    """Inspect host hardware, binaries, disk space, and port availability."""
    resolved_disk = Path(disk_path).resolve()
    usage = shutil.disk_usage(resolved_disk)
    total_gb = round(usage.total / (1024**3), 2)
    free_gb = round(usage.free / (1024**3), 2)
    disk_ok = free_gb >= min_free_gb

    tool_statuses = tuple(
        ToolStatus(name=t, installed=shutil.which(t) is not None, path=shutil.which(t))
        for t in tools
    )
    port_statuses = (
        tuple(PortStatus(port=p, available=check_port_available(p)) for p in ports)
        if check_ports
        else tuple()
    )

    recommendations: list[str] = []
    if not disk_ok:
        recommendations.append(
            f"Free disk space ({free_gb} GB) is below recommended {min_free_gb} GB for Docker images & LLM models."
        )
    for ts in tool_statuses:
        if not ts.installed:
            recommendations.append(f"Install '{ts.name}' using scripts/ubuntu-bootstrap.sh or scripts/windows-wsl-prep.ps1.")
    busy_ports = [ps.port for ps in port_statuses if not ps.available]
    if busy_ports:
        recommendations.append(
            f"Ports already in use: {', '.join(str(p) for p in busy_ports)}. Adjust overrides in docker/.env if needed."
        )

    # Compute 0-100 readiness score
    score = 0
    score += 25 if disk_ok else 10
    if tool_statuses:
        installed_ratio = sum(1 for t in tool_statuses if t.installed) / len(tool_statuses)
        score += round(installed_ratio * 55)
    else:
        score += 55
    if port_statuses:
        free_ratio = sum(1 for p in port_statuses if p.available) / len(port_statuses)
        score += round(free_ratio * 20)
    else:
        score += 20

    return PreflightReport(
        hostname=socket.gethostname(),
        os_name=platform.system(),
        os_release=platform.release(),
        architecture=platform.machine(),
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        cpu_cores=os.cpu_count() or 1,
        disk_path=str(resolved_disk),
        disk_total_gb=total_gb,
        disk_free_gb=free_gb,
        disk_ok=disk_ok,
        tools=tool_statuses,
        ports=port_statuses,
        readiness_score=min(100, max(0, score)),
        recommendations=tuple(recommendations),
    )
