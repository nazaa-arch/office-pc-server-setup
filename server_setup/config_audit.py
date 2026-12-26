"""Static & live security auditor for Docker Compose, .env, and SSH configs."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Matches known placeholder tokens (exact or prefixed like CHANGE_ME_*) without
# false-positiving on real secrets that merely begin with the word "secret".
_PLACEHOLDER_VALUE_RE = re.compile(
    r"^(change_me.*|changeme.*|replace_me.*|password123|admin123|secret|your[_-]?secret.*|todo)$",
    re.IGNORECASE,
)
_SECRET_KEY_RE = re.compile(r"(secret|password|passwd|token|api[_-]?key|private[_-]?key)", re.IGNORECASE)
_SSH_ROOT_RE = re.compile(r"^\s*PermitRootLogin\s+yes\b", re.IGNORECASE)
_SSH_PASS_RE = re.compile(r"^\s*PasswordAuthentication\s+yes\b", re.IGNORECASE)
_SSH_KBD_RE = re.compile(r"^\s*KbdInteractiveAuthentication\s+yes\b", re.IGNORECASE)

ADMIN_PORTS = {3000, 3001, 8080, 9000, 11434}
DANGEROUS_CAPS = {"SYS_ADMIN", "NET_ADMIN", "ALL", "SYS_PTRACE", "SYS_MODULE"}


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_dir": self.target_dir,
            "files_scanned": self.files_scanned,
            "passed": self.passed,
            "findings": [asdict(f) for f in self.findings],
        }


def _try_docker_compose_json(path: Path) -> dict[str, Any] | None:
    """Use `docker compose --profile "*" config --format json` when available for authoritative parsing."""
    if shutil.which("docker") is None:
        return None
    env = dict(os.environ)
    env.setdefault("WEBUI_SECRET_KEY", "audit-dummy-secret-value")
    try:
        res = subprocess.run(
            ["docker", "compose", "-f", str(path), "--profile", "*", "config", "--format", "json"],
            capture_output=True,
            text=True,
            timeout=8,
            env=env,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, dict) and isinstance(data.get("services"), dict):
                return data
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def _parse_compose_services_fallback(path: Path) -> dict[str, dict[str, Any]]:
    """Lightweight stdlib YAML service-block parser for offline compose auditing."""
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    services: dict[str, dict[str, Any]] = {}
    in_services = False
    current_svc: str | None = None
    current_list_key: str | None = None
    in_logging = False
    in_logging_options = False

    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            in_services = stripped == "services:"
            current_svc = None
            current_list_key = None
            in_logging = False
            in_logging_options = False
            continue
        if not in_services:
            continue
        if indent == 2 and stripped.endswith(":"):
            current_svc = stripped[:-1].strip()
            services[current_svc] = {
                "_line": idx,
                "image": None,
                "privileged": False,
                "restart": None,
                "network_mode": None,
                "profiles": [],
                "ports": [],
                "volumes": [],
                "cap_add": [],
                "logging": {},
            }
            current_list_key = None
            in_logging = False
            in_logging_options = False
            continue
        if current_svc is None:
            continue
        svc = services[current_svc]
        if indent == 4:
            current_list_key = None
            in_logging = False
            in_logging_options = False
            if ":" in stripped:
                key, val = stripped.split(":", 1)
                key = key.strip()
                val = val.strip().strip("'\"")
                if key == "image":
                    svc["image"] = val
                elif key == "privileged":
                    svc["privileged"] = val.lower() == "true"
                elif key == "restart":
                    svc["restart"] = val
                elif key == "network_mode":
                    svc["network_mode"] = val
                elif key == "profiles" and val.startswith("["):
                    inner = val.strip("[]")
                    svc["profiles"] = [p.strip().strip("'\"") for p in inner.split(",") if p.strip()]
                elif key in {"ports", "volumes", "cap_add", "profiles"} and not val:
                    current_list_key = key
                elif key == "logging" and not val:
                    in_logging = True
                    svc["logging"] = {"driver": None, "options": {}}
        elif indent == 6 and in_logging and ":" in stripped:
            in_logging_options = False
            lkey, lval = stripped.split(":", 1)
            lkey = lkey.strip()
            lval = lval.strip().strip("'\"")
            if lkey == "driver":
                svc["logging"]["driver"] = lval
            elif lkey == "options" and not lval:
                in_logging_options = True
        elif indent >= 8 and in_logging and in_logging_options and ":" in stripped:
            okey, oval = stripped.split(":", 1)
            svc["logging"]["options"][okey.strip()] = oval.strip().strip("'\"")
        elif indent >= 6 and stripped.startswith("- ") and current_list_key:
            item = stripped[2:].strip().strip("'\"")
            svc[current_list_key].append(item)

    return services


def _port_is_exposed_admin(port_spec: Any) -> int | None:
    """Return exposed admin container port if published on 0.0.0.0 or without localhost/Tailscale host IP."""
    if isinstance(port_spec, dict):
        host_ip = str(port_spec.get("host_ip") or "")
        target = int(port_spec.get("target") or 0)
        if target in ADMIN_PORTS and (not host_ip or host_ip in {"0.0.0.0", "::"}):
            return target
        return None

    spec = str(port_spec).strip().strip("'\"")
    parts = spec.split(":")
    # Examples:
    # "9000:9000" -> len 2, no host IP -> exposed on 0.0.0.0!
    # "0.0.0.0:9000:9000" -> len 3, host_ip == 0.0.0.0 -> exposed!
    # "127.0.0.1:${PORT:-9000}:9000" -> host_ip == 127.0.0.1 -> safe!
    if spec.startswith(("127.0.0.1:", "[::1]:", "100.")):
        return None
    last_part = parts[-1].split("/")[0]
    m = re.search(r"(\d+)$", last_part)
    if m and int(m.group(1)) in ADMIN_PORTS:
        return int(m.group(1))
    return None


def audit_compose_file(path: Path, use_docker_cli: bool = False) -> list[AuditFinding]:
    """Audit each service in a Docker Compose file for security & 24/7 reliability issues."""
    findings: list[AuditFinding] = []
    parsed_json = _try_docker_compose_json(path) if use_docker_cli else None
    services = parsed_json["services"] if parsed_json else _parse_compose_services_fallback(path)

    if not services:
        findings.append(
            AuditFinding(
                rule_id="COMPOSE-000",
                severity="HIGH",
                file=str(path),
                line=1,
                message="Zero services parsed from Compose file (check syntax or active `--profile` filters).",
                remediation="Ensure services are defined under `services:` and `--profile '*'` is enabled when using `docker compose config`.",
            )
        )
        return findings

    for svc_name, svc in services.items():
        line = int(svc.get("_line", 1))
        img = str(svc.get("image") or "")
        if img and (img.endswith(":latest") or ":" not in img):
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-001",
                    severity="MEDIUM",
                    file=str(path),
                    line=line,
                    message=f"Service '{svc_name}' uses unpinned image tag '{img}'.",
                    remediation="Pin an explicit version tag for reproducible upgrades.",
                )
            )

        if bool(svc.get("privileged")):
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-002",
                    severity="CRITICAL",
                    file=str(path),
                    line=line,
                    message=f"Service '{svc_name}' runs with `privileged: true`.",
                    remediation="Remove `privileged: true` and grant only specific capabilities if needed.",
                )
            )

        if not svc.get("restart"):
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-003",
                    severity="LOW",
                    file=str(path),
                    line=line,
                    message=f"Service '{svc_name}' has no `restart:` policy.",
                    remediation="Add `restart: unless-stopped` so the service recovers after power loss.",
                )
            )

        profiles = set(svc.get("profiles") or [])
        for vol in svc.get("volumes") or []:
            vol_str = (
                f"{vol.get('source')}:{vol.get('target')}:{'ro' if vol.get('read_only') else 'rw'}"
                if isinstance(vol, dict)
                else str(vol)
            )
            if "/var/run/docker.sock" in vol_str:
                is_ro = vol_str.endswith(":ro")
                # Opt-in admin profile gets MEDIUM warning; default/core writable socket is HIGH
                sev = "MEDIUM" if (is_ro or "admin" in profiles) else "HIGH"
                findings.append(
                    AuditFinding(
                        rule_id="COMPOSE-004",
                        severity=sev,
                        file=str(path),
                        line=line,
                        message=f"Service '{svc_name}' mounts Docker socket ({vol_str}).",
                        remediation="Mount `:ro` where possible, isolate in an opt-in profile, or use a Docker socket proxy.",
                    )
                )

        for port_spec in svc.get("ports") or []:
            exposed = _port_is_exposed_admin(port_spec)
            if exposed is not None:
                findings.append(
                    AuditFinding(
                        rule_id="COMPOSE-005",
                        severity="HIGH",
                        file=str(path),
                        line=line,
                        message=f"Service '{svc_name}' publishes admin/internal port {exposed} to 0.0.0.0 (bypasses UFW).",
                        remediation="Bind to `127.0.0.1:<port>:<port>` and expose via Caddy HTTPS or `tailscale serve`.",
                    )
                )

        if str(svc.get("network_mode") or "").lower() == "host":
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-006",
                    severity="HIGH",
                    file=str(path),
                    line=line,
                    message=f"Service '{svc_name}' uses `network_mode: host`.",
                    remediation="Use an isolated bridge network instead of sharing the host network namespace.",
                )
            )

        for cap in svc.get("cap_add") or []:
            cap_upper = str(cap).upper().removeprefix("CAP_")
            if cap_upper in DANGEROUS_CAPS:
                findings.append(
                    AuditFinding(
                        rule_id="COMPOSE-007",
                        severity="HIGH",
                        file=str(path),
                        line=line,
                        message=f"Service '{svc_name}' requests dangerous Linux capability '{cap_upper}'.",
                        remediation="Remove broad capabilities (`SYS_ADMIN`/`NET_ADMIN`/`ALL`) unless strictly required.",
                    )
                )

        logging_cfg = svc.get("logging") if isinstance(svc.get("logging"), dict) else {}
        log_driver = str(logging_cfg.get("driver") or "json-file").lower()
        log_opts = logging_cfg.get("options") if isinstance(logging_cfg.get("options"), dict) else {}
        if log_driver in {"json-file", "local", ""} and not (
            "max-size" in log_opts and "max-file" in log_opts
        ):
            findings.append(
                AuditFinding(
                    rule_id="COMPOSE-008",
                    severity="LOW",
                    file=str(path),
                    line=line,
                    message=f"Service '{svc_name}' has no explicit log rotation (`max-size`/`max-file`).",
                    remediation="Add `logging: {driver: json-file, options: {max-size: '10m', max-file: '3'}}` so 24/7 logs never fill the disk.",
                )
            )

    return findings


def audit_env_file(path: Path) -> list[AuditFinding]:
    """Audit a .env file for empty or placeholder secret values."""
    findings: list[AuditFinding] = []
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_val = stripped.split("=", 1)
        key = key.strip()
        val = raw_val.strip().strip("'\"")

        if not val and _SECRET_KEY_RE.search(key):
            findings.append(
                AuditFinding(
                    rule_id="ENV-002",
                    severity="HIGH",
                    file=str(path),
                    line=idx,
                    message=f"Empty secret value for '{key}'.",
                    remediation="Run `python3 -m server_setup generate-env --output docker/.env` to populate random secrets.",
                )
            )
        elif val and _PLACEHOLDER_VALUE_RE.match(val):
            findings.append(
                AuditFinding(
                    rule_id="ENV-001",
                    severity="HIGH",
                    file=str(path),
                    line=idx,
                    message=f"Default/placeholder secret detected for '{key}'.",
                    remediation="Run `python3 -m server_setup generate-env --output docker/.env` to generate strong random secrets.",
                )
            )
    return findings


def audit_sshd_config(path: Path) -> list[AuditFinding]:
    """Audit a static sshd_config or drop-in hardening file."""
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
                    remediation="Set `PermitRootLogin no` in `/etc/ssh/sshd_config.d/00-office-server-hardening.conf`.",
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
                    remediation="Add your Ed25519 SSH key first, then set `PasswordAuthentication no` in `00-*.conf`.",
                )
            )
        if _SSH_KBD_RE.match(line):
            findings.append(
                AuditFinding(
                    rule_id="SSH-003",
                    severity="HIGH",
                    file=str(path),
                    line=idx,
                    message="SSH keyboard-interactive authentication is enabled.",
                    remediation="Set `KbdInteractiveAuthentication no` in `00-*.conf`.",
                )
            )
    return findings


def audit_active_ssh(sshd_t_output: str | None = None) -> AuditReport:
    """Audit effective active SSH daemon config from `sshd -T` (catches 50-cloud-init.conf overrides)."""
    raw = sshd_t_output
    if raw is None:
        if shutil.which("sshd") is None:
            return AuditReport(
                target_dir="sshd -T",
                files_scanned=0,
                findings=(
                    AuditFinding(
                        rule_id="SSH-000",
                        severity="MEDIUM",
                        file="sshd -T",
                        line=1,
                        message="`sshd` binary not found on this host (run on the Linux server with sudo).",
                        remediation="Install `openssh-server` and re-run `sudo python3 -m server_setup audit --ssh`.",
                    ),
                ),
            )
        res = subprocess.run(["sshd", "-T"], capture_output=True, text=True, timeout=5, check=False)
        if res.returncode != 0:
            return AuditReport(
                target_dir="sshd -T",
                files_scanned=0,
                findings=(
                    AuditFinding(
                        rule_id="SSH-000",
                        severity="HIGH",
                        file="sshd -T",
                        line=1,
                        message=f"`sshd -T` failed: {(res.stderr or res.stdout).strip()}",
                        remediation="Run with `sudo` and verify `/etc/ssh/sshd_config` syntax.",
                    ),
                ),
            )
        raw = res.stdout

    effective: dict[str, str] = {}
    for line in raw.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            effective[parts[0].lower()] = parts[1].strip().lower()

    findings: list[AuditFinding] = []
    if effective.get("permitrootlogin") in {"yes", "prohibit-password", "without-password"}:
        sev = "CRITICAL" if effective["permitrootlogin"] == "yes" else "MEDIUM"
        findings.append(
            AuditFinding(
                rule_id="SSH-001",
                severity=sev,
                file="sshd -T",
                line=1,
                message=f"Effective SSH setting has `permitrootlogin {effective['permitrootlogin']}`.",
                remediation="Set `PermitRootLogin no` in `/etc/ssh/sshd_config.d/00-office-server-hardening.conf`.",
            )
        )
    if effective.get("passwordauthentication") == "yes":
        findings.append(
            AuditFinding(
                rule_id="SSH-002",
                severity="HIGH",
                file="sshd -T",
                line=1,
                message="Effective SSH setting has `passwordauthentication yes` (may be overridden by 50-cloud-init.conf).",
                remediation="Use `00-office-server-hardening.conf` so `PasswordAuthentication no` wins first-match.",
            )
        )
    if effective.get("kbdinteractiveauthentication") == "yes":
        findings.append(
            AuditFinding(
                rule_id="SSH-003",
                severity="HIGH",
                file="sshd -T",
                line=1,
                message="Effective SSH setting has `kbdinteractiveauthentication yes`.",
                remediation="Set `KbdInteractiveAuthentication no` in `00-office-server-hardening.conf`.",
            )
        )

    return AuditReport(target_dir="sshd -T", files_scanned=1, findings=tuple(findings))


def audit_directory(target_dir: str | Path, use_docker_cli: bool = False) -> AuditReport:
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
            findings.extend(audit_compose_file(path, use_docker_cli=use_docker_cli))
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


def audit_watchdog_and_logs(
    daemon_json_path: str | Path = "/etc/docker/daemon.json",
    watchdog_script: str | Path | None = None,
    journald_conf_dir: str | Path = "/etc/systemd/journald.conf.d",
    systemd_timer_path: str | Path = "/etc/systemd/system/office-watchdog.timer",
) -> AuditReport:
    """Audit host-level Docker log rotation, journald disk cap, and 24/7 watchdog timer setup."""
    findings: list[AuditFinding] = []
    files_scanned = 0

    daemon_path = Path(daemon_json_path)
    if daemon_path.is_file():
        files_scanned += 1
        try:
            cfg = json.loads(daemon_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            findings.append(
                AuditFinding(
                    rule_id="LOG-001",
                    severity="HIGH",
                    file=str(daemon_path),
                    line=1,
                    message=f"Invalid Docker daemon JSON config: {exc}",
                    remediation="Fix JSON syntax in `/etc/docker/daemon.json` and restart Docker.",
                )
            )
            cfg = {}
        if isinstance(cfg, dict):
            log_opts = cfg.get("log-opts") if isinstance(cfg.get("log-opts"), dict) else {}
            if not (log_opts.get("max-size") and log_opts.get("max-file")):
                findings.append(
                    AuditFinding(
                        rule_id="LOG-002",
                        severity="MEDIUM",
                        file=str(daemon_path),
                        line=1,
                        message="Docker daemon `/etc/docker/daemon.json` is missing `log-opts.max-size` / `max-file`.",
                        remediation='Configure `"log-driver": "json-file"` with `"log-opts": {"max-size": "10m", "max-file": "3"}`.',
                    )
                )
    else:
        findings.append(
            AuditFinding(
                rule_id="LOG-001",
                severity="MEDIUM",
                file=str(daemon_path),
                line=1,
                message=f"Docker daemon log-rotation config not found at {daemon_path}.",
                remediation="Run `scripts/ubuntu-bootstrap.sh` or create `/etc/docker/daemon.json` with `max-size` and `max-file`.",
            )
        )

    j_dir = Path(journald_conf_dir)
    journald_capped = False
    if j_dir.is_dir():
        for conf in sorted(j_dir.glob("*.conf")):
            files_scanned += 1
            text = conf.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"^\s*SystemMaxUse\s*=\s*\S+", text, re.MULTILINE):
                journald_capped = True
                break
    if not journald_capped:
        findings.append(
            AuditFinding(
                rule_id="LOG-003",
                severity="LOW",
                file=str(j_dir),
                line=1,
                message="No `SystemMaxUse=` cap found in systemd journald drop-in configs.",
                remediation="Create `/etc/systemd/journald.conf.d/00-office-server.conf` with `SystemMaxUse=500M` (see docs/SYSTEMD_WATCHDOG.md).",
            )
        )

    script_path = (
        Path(watchdog_script)
        if watchdog_script is not None
        else Path(__file__).resolve().parent.parent / "scripts" / "watchdog.sh"
    )
    if script_path.is_file():
        files_scanned += 1
    else:
        findings.append(
            AuditFinding(
                rule_id="WATCHDOG-001",
                severity="HIGH",
                file=str(script_path),
                line=1,
                message=f"Watchdog script not found at {script_path}.",
                remediation="Ensure `scripts/watchdog.sh` is present and executable (`chmod +x scripts/watchdog.sh`).",
            )
        )

    timer_path = Path(systemd_timer_path)
    if timer_path.is_file():
        files_scanned += 1
    else:
        findings.append(
            AuditFinding(
                rule_id="WATCHDOG-002",
                severity="MEDIUM",
                file=str(timer_path),
                line=1,
                message=f"Systemd watchdog timer not installed at {timer_path}.",
                remediation="Install `office-watchdog.service` & `office-watchdog.timer` per `docs/SYSTEMD_WATCHDOG.md`.",
            )
        )

    return AuditReport(
        target_dir="watchdog+logs",
        files_scanned=files_scanned,
        findings=tuple(findings),
    )


def generate_secure_env(template_path: str | Path, output_path: str | Path, overwrite: bool = False) -> Path:
    """Create a hardened .env file (mode 0600 on Unix) replacing placeholder/empty secrets."""
    src = Path(template_path)
    dst = Path(output_path)
    if dst.exists() and not overwrite:
        raise FileExistsError(f"{dst} already exists. Pass overwrite=True (or --force) to replace it.")

    out_lines: list[str] = []
    for line in src.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, raw_val = stripped.split("=", 1)
            key = key.strip()
            val = raw_val.strip().strip("'\"")
            if (_SECRET_KEY_RE.search(key) and not val) or (val and _PLACEHOLDER_VALUE_RE.match(val)):
                if key.upper().endswith("MASTER_KEY"):
                    generated = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
                else:
                    generated = secrets.token_hex(32)
                out_lines.append(f"{key}={generated}")
                continue
        out_lines.append(line)

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    try:
        os.chmod(dst, 0o600)
    except OSError:
        pass
    return dst
