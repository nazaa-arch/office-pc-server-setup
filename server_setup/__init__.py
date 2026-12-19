"""Office PC Server Setup: preflight checker, security config auditor, and env generator."""

from .config_audit import AuditFinding, AuditReport, audit_directory, generate_secure_env
from .preflight import PreflightReport, run_preflight

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AuditFinding",
    "AuditReport",
    "PreflightReport",
    "audit_directory",
    "generate_secure_env",
    "run_preflight",
]
