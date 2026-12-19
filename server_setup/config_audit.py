"""Static security & hygiene auditor for Docker Compose, .env, and SSH configs."""

from __future__ import annotations

import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

_PLACEHOLDER_RE = re.compile(r"=\s*(CHANGE_ME|changeme|password123|admin123|secret|replace_me)", re.IGNORECASE)
_IMAGE_RE = re.compile(r"^\s*image\s*:\s*([^\s#]+)", re.IGNORECASE)
_PRIVILEGED_RE = re.compile(r"^\s*privileged\s*:\s*true\b", re.IGNORECASE)
_SSH_ROOT_RE = re.compile(r"^\s*PermitRootLogin\s+yes\b", re.IGNORECASE)
_SSH_PASS_RE = re.compile(r"^\s*PasswordAuthentication\s+yes\b", re.IGNORECASE)


@dataclass(frozen=True)
class AuditFinding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    remediation: str


@dataclass(frozen=True)
class AuditReport:
    target_dir: str
    files_scanned: int
    findings: tuple[AuditFinding, ...]

    @property
    def passed(self) -> bool:
        return not any(f.severity in {"HIGH", "CRITICAL"} for f in self.findings)

    def to_dict(self) -> dict:
        return {
            "target_dir": self.target_dir,
            "files_scanned": self.files_scanned,
            "passed": self.passed,
            "findings": [asdict(f) for f in self.findings],
        }


def audit_compose_file(path: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    has_restart = any(re.match(r"^\s*restart\s*:", ln) for ln in lines)

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        img_match = _IMAGE_RE.match(line)
        if img_match:
            img = img_match.group(1).strip("'\"")
            if img.endswith(":latest") or ":" not in img:
                findings.append(
                    AuditFinding(
                        rule_id="COMPOSE-001",
                        severity="MEDIUM",
                        file=str(path),
                        line=idx,
                        message=f"Unpinned container image tag: '{img}'.",
                        remediation="Pin an explicit version tag (e.g., caddy:2.8.4-alpine) for reproducible server upgrades.",
                    )
                )
        if _PRIVILEGED_RE.match(line):
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-002",
                    severity="CRITICAL",
                    file=str(path),
                    line=idx,
                    message="Container runs with `privileged: true`.",
                    remediation="Remove `privileged: true` and grant only specific Linux capabilities if needed.",
                )
            )
    if lines and not has_restart:
        findings.append(
            AuditFinding(
                rule_id="COMPOSE-003",
                severity="LOW",
                file=str(path),
                line=1,
                message="No `restart:` policy found in compose file.",
                remediation="Add `restart: unless-stopped` so services recover automatically after office power loss.",
            )
        )
    return findings


def audit_env_file(path: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _PLACEHOLDER_RE.search(stripped):
            key = stripped.split("=", 1)[0].strip()
            findings.append(
                AuditFinding(
                    rule_id="ENV-001",
                    severity="HIGH",
                    file=str(path),
                    line=idx,
                    message=f"Default/placeholder secret detected for '{key}'.",
                    remediation="Run `python -m server_setup generate-env --output docker/.env` to generate strong random secrets.",
                )
            )
    return findings


def audit_sshd_config(path: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _SSH_ROOT_RE.match(line):
            findings.append(
                AuditFinding(
                    rule_id="SSH-001",
                    severity="CRITICAL",
                    file=str(path),
                    line=idx,
                    message="SSH allows direct root login (`PermitRootLogin yes`).",
                    remediation="Set `PermitRootLogin no` and use a sudo-enabled user account.",
                )
            )
        if _SSH_PASS_RE.match(line):
            findings.append(
                AuditFinding(
                    rule_id="SSH-002",
                    severity="HIGH",
                    file=str(path),
                    line=idx,
                    message="SSH password authentication is enabled (`PasswordAuthentication yes`).",
                    remediation="Add your Ed25519 SSH key first, then set `PasswordAuthentication no`.",
                )
            )
    return findings


def audit_directory(target_dir: str | Path) -> AuditReport:
    """Scan a directory for Docker Compose, .env, and SSH configuration issues."""
    root = Path(target_dir)
    findings: list[AuditFinding] = []
    files_scanned = 0

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.name.lower()
        if name in {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
            files_scanned += 1
            findings.extend(audit_compose_file(path))
        elif name == ".env":
            files_scanned += 1
            findings.extend(audit_env_file(path))
        elif "sshd_config" in name or name.endswith("hardening.conf"):
            files_scanned += 1
            findings.extend(audit_sshd_config(path))

    return AuditReport(
        target_dir=str(root),
        files_scanned=files_scanned,
        findings=tuple(findings),
    )


def generate_secure_env(template_path: str | Path, output_path: str | Path, overwrite: bool = False) -> Path:
    """Create a hardened .env file from .env.example by replacing placeholder secrets."""
    src = Path(template_path)
    dst = Path(output_path)
    if dst.exists() and not overwrite:
        raise FileExistsError(f"{dst} already exists. Pass overwrite=True (or --force) to replace it.")

    out_lines: list[str] = []
    for line in src.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.strip().startswith("#") and _PLACEHOLDER_RE.search(line):
            key = line.split("=", 1)[0].strip()
            out_lines.append(f"{key}={secrets.token_hex(32)}")
        else:
            out_lines.append(line)

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return dst
