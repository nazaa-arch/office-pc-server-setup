"""Office PC Server Setup: preflight checker, security config auditor, and env generator."""

from __future__ import annotations

import re
from importlib import metadata
from pathlib import Path

from .config_audit import (
    AuditFinding,
    AuditReport,
    audit_active_ssh,
    audit_directory,
    audit_watchdog_and_logs,
    generate_secure_env,
)
from .preflight import (
    GpuStatus,
    PreflightReport,
    check_gpu_status,
    check_port_status,
    get_total_ram_gb,
    run_preflight,
)


def _resolve_version() -> str:
    try:
        return metadata.version("office-pc-server-setup")
    except metadata.PackageNotFoundError:
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        if pyproject.exists():
            m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.MULTILINE)
            if m:
                return m.group(1)
        return "0.0.0"


__version__ = _resolve_version()

__all__ = [
    "AuditFinding",
    "AuditReport",
    "GpuStatus",
    "PreflightReport",
    "__version__",
    "audit_active_ssh",
    "audit_directory",
    "audit_watchdog_and_logs",
    "check_gpu_status",
    "check_port_status",
    "generate_secure_env",
    "get_total_ram_gb",
    "run_preflight",
]
