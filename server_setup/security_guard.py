"""Expert Linux Server Malware Scanner, File Integrity Monitor (FIM), & Active Intrusion Guard.

Zero-dependency Python stdlib security engine for 24/7 office/private Ubuntu servers:
1. Heuristic Malware & Sabotage Scanner:
   - Cryptominers (xmrig, stratum+tcp, minerd, cryptonight)
   - Reverse shells & C2 droppers (bash /dev/tcp, nc -e, curl|sh, python socket+dup2)
   - Webshells (PHP/JS/Python eval/system/child_process backdoors)
   - Rootkit / LD_PRELOAD hijacking & suspicious temp-dir executables
   - Optional ClamAV (`clamscan`/`clamdscan`) integration when installed on Linux
2. File Integrity Monitoring (FIM):
   - SHA-256 baseline creation & verification for critical configs, SSH keys, crontabs, and app files
   - Detects deliberate insider tampering (MODIFIED / ADDED / DELETED)
3. Safe Auto-Quarantine:
   - Neutralizes confirmed threats (chmod 000 + move to locked 0700 quarantine dir + JSON forensic manifest)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_SCAN_BYTES = 2 * 1024 * 1024  # 2 MB per text/script file for fast heuristic scan

SKIP_DIRS = frozenset({
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    "quarantine",
})

TEXT_EXTS = frozenset({
    ".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".php",
    ".pl", ".rb", ".conf", ".service", ".timer", ".env", ".yml", ".yaml",
    ".json", ".txt", ".cron", "",
})


@dataclass(frozen=True)
class ThreatRule:
    """Weighted static/heuristic threat detection rule."""

    rule_id: str
    category: str  # cryptominer | reverse_shell | webshell | dropper | persistence | sabotage
    severity: str  # HIGH | CRITICAL
    description: str
    pattern: re.Pattern[str]


THREAT_RULES: tuple[ThreatRule, ...] = (
    ThreatRule(
        rule_id="MAL-MINER-001",
        category="cryptominer",
        severity="CRITICAL",
        description="Cryptominer binary/pool signature detected (xmrig / stratum pool / cryptonight)",
        pattern=re.compile(
            r"(?i)(?:stratum\+tcp://|stratum\+ssl://|\bxmrig\b|\bminerd\b|\bcpuminer\b|"
            r"cryptonight|randomx|moneroocean|supportxmr|nanopool\.org)"
        ),
    ),
    ThreatRule(
        rule_id="MAL-REVSHELL-001",
        category="reverse_shell",
        severity="CRITICAL",
        description="Interactive reverse shell command detected (/dev/tcp, nc -e, mkfifo backdoor)",
        pattern=re.compile(
            r"(?i)(?:bash\s+-i\s+>&\s*/dev/tcp/|/dev/tcp/\d{1,3}(?:\.\d{1,3}){3}/\d+|"
            r"\bnc(?:at)?\b[^\n]{0,40}\s+-e\s+/bin/(?:ba)?sh|"
            r"mkfifo\s+/tmp/[^\n]{0,40}\|\s*/bin/(?:ba)?sh|"
            r"os\.dup2\s*\(\s*\w+\.fileno\(\)\s*,\s*0\s*\))"
        ),
    ),
    ThreatRule(
        rule_id="MAL-DROPPER-001",
        category="dropper",
        severity="HIGH",
        description="Obfuscated remote download-and-execute dropper (curl/wget piped to shell or base64 exec)",
        pattern=re.compile(
            r"(?i)(?:(?:curl|wget)\s+[^\n|]{0,160}https?://\d{1,3}(?:\.\d{1,3}){3}[^\n|]*\|\s*(?:ba)?sh|"
            r"base64\s+-d[^\n|]{0,60}\|\s*(?:ba)?sh|"
            r"python3?\s+-c\s+['\"]import\s+(?:urllib|socket|base64)[^\n]{0,120}(?:exec|eval)\()"
        ),
    ),
    ThreatRule(
        rule_id="MAL-WEBSHELL-001",
        category="webshell",
        severity="CRITICAL",
        description="Webshell backdoor pattern detected (eval/system/exec bound to HTTP request input)",
        pattern=re.compile(
            r"(?i)(?:(?:eval|assert|system|passthru|shell_exec)\s*\(\s*(?:base64_decode\s*\()?\s*\$_(?:GET|POST|REQUEST|COOKIE)|"
            r"child_process['\"]?\)\.exec(?:Sync)?\s*\(\s*req\.(?:query|body|params))"
        ),
    ),
    ThreatRule(
        rule_id="MAL-PERSIST-001",
        category="persistence",
        severity="CRITICAL",
        description="Rootkit / LD_PRELOAD library hijacking or unauthorized /etc/ld.so.preload reference",
        pattern=re.compile(
            r"(?i)(?:/etc/ld\.so\.preload|LD_PRELOAD\s*=\s*(?:/tmp/|/dev/shm/|/var/tmp/))"
        ),
    ),
    ThreatRule(
        rule_id="MAL-SABOTAGE-001",
        category="sabotage",
        severity="CRITICAL",
        description="Destructive wiper / sabotage command detected (rm -rf /, mkfs, dd zeroing disk)",
        pattern=re.compile(
            r"(?i)(?:\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+(?:--no-preserve-root\s+)?/(?:\s|$|\*)|"
            r"\bdd\s+if=/dev/(?:zero|urandom)\s+of=/dev/(?:sd[a-z]|nvme\d+n\d+)|"
            r"\bshred\s+-[a-z]*\s+/dev/(?:sd[a-z]|nvme\d+n\d+))"
        ),
    ),
)


@dataclass
class ThreatFinding:
    """A single malware, intrusion, or sabotage finding."""

    rule_id: str
    category: str
    severity: str
    target: str
    message: str
    sha256: str = ""
    snippet: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GuardScanReport:
    """Aggregated security scan report."""

    scanned_at: str
    files_scanned: int
    clamav_used: bool
    passed: bool
    findings: list[ThreatFinding] = field(default_factory=list)
    quarantined: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scanned_at": self.scanned_at,
            "files_scanned": self.files_scanned,
            "clamav_used": self.clamav_used,
            "passed": self.passed,
            "findings": [f.to_dict() for f in self.findings],
            "quarantined": self.quarantined,
        }


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_elf_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def scan_file(path: Path, *, flag_temp_elf: bool = False) -> list[ThreatFinding]:
    """Scan a single file with heuristic malware/sabotage rules."""
    findings: list[ThreatFinding] = []
    try:
        st = path.stat()
    except OSError:
        return findings

    if flag_temp_elf and _is_elf_binary(path):
        findings.append(
            ThreatFinding(
                rule_id="MAL-TEMP-ELF",
                category="dropper",
                severity="CRITICAL",
                target=str(path),
                message="ELF executable binary found inside temporary/world-writable directory",
                sha256=sha256_file(path),
            )
        )
        return findings

    if st.st_size == 0 or st.st_size > MAX_SCAN_BYTES:
        return findings
    if path.suffix.lower() not in TEXT_EXTS:
        return findings

    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return findings

    file_hash = ""
    for rule in THREAT_RULES:
        m = rule.pattern.search(content)
        if m:
            if not file_hash:
                file_hash = sha256_file(path)
            findings.append(
                ThreatFinding(
                    rule_id=rule.rule_id,
                    category=rule.category,
                    severity=rule.severity,
                    target=str(path),
                    message=rule.description,
                    sha256=file_hash,
                    snippet=m.group(0)[:100],
                )
            )
    return findings


def _run_clamav(target_dir: Path) -> tuple[bool, list[ThreatFinding]]:
    """Run ClamAV (`clamdscan` or `clamscan`) if installed on the host."""
    exe = shutil.which("clamdscan") or shutil.which("clamscan")
    if not exe:
        return False, []
    cmd = [exe, "--no-summary", "--infected", "-r", str(target_dir)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False, []

    findings: list[ThreatFinding] = []
    for line in proc.stdout.splitlines():
        if line.strip().endswith("FOUND"):
            parts = line.rsplit(":", 1)
            fpath = parts[0].strip()
            sig = parts[1].strip() if len(parts) > 1 else "ClamAV malware"
            p = Path(fpath)
            findings.append(
                ThreatFinding(
                    rule_id="CLAMAV-FOUND",
                    category="malware",
                    severity="CRITICAL",
                    target=fpath,
                    message=f"ClamAV signature match: {sig}",
                    sha256=sha256_file(p) if p.is_file() else "",
                )
            )
    return True, findings


def quarantine_file(file_path: Path, quarantine_dir: Path, reasons: list[str]) -> Path:
    """Neutralize a malicious file by moving it into a locked quarantine directory with forensic JSON."""
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(quarantine_dir, 0o700)
    except OSError:
        pass

    digest = sha256_file(file_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_name = f"{stamp}_{digest[:12]}_{file_path.name}.quarantined"
    dest = quarantine_dir / safe_name

    shutil.move(str(file_path), str(dest))
    try:
        os.chmod(dest, 0o000)
    except OSError:
        pass

    manifest = {
        "quarantined_at": stamp,
        "original_path": str(file_path.resolve()),
        "quarantine_path": str(dest.resolve()),
        "sha256": digest,
        "reasons": reasons,
    }
    meta_path = quarantine_dir / f"{safe_name}.json"
    meta_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dest


def scan_directory(
    target_dir: str | Path,
    *,
    use_clamav: bool = True,
    flag_temp_elf: bool = False,
    quarantine_dir: str | Path | None = None,
) -> GuardScanReport:
    """Recursively scan a directory for malware, reverse shells, cryptominers, and sabotage scripts."""
    root = Path(target_dir)
    findings: list[ThreatFinding] = []
    files_scanned = 0
    quarantined: list[str] = []

    if root.is_file():
        files_scanned = 1
        findings.extend(scan_file(root, flag_temp_elf=flag_temp_elf))
    elif root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.is_symlink() or not p.is_file():
                    continue
                files_scanned += 1
                findings.extend(scan_file(p, flag_temp_elf=flag_temp_elf))

    clamav_used = False
    if use_clamav and root.exists():
        clamav_used, clam_hits = _run_clamav(root)
        findings.extend(clam_hits)

    if quarantine_dir and findings:
        qdir = Path(quarantine_dir)
        by_file: dict[str, list[str]] = {}
        for f in findings:
            by_file.setdefault(f.target, []).append(f"{f.rule_id}: {f.message}")
        for fpath_str, reasons in by_file.items():
            fp = Path(fpath_str)
            if fp.is_file():
                dest = quarantine_file(fp, qdir, reasons)
                quarantined.append(str(dest))

    return GuardScanReport(
        scanned_at=datetime.now(timezone.utc).isoformat(),
        files_scanned=files_scanned,
        clamav_used=clamav_used,
        passed=len(findings) == 0,
        findings=findings,
        quarantined=quarantined,
    )


# ==================== FILE INTEGRITY MONITORING (FIM) ====================
def _collect_fim_hashes(paths: list[str | Path]) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        targets = [p] if p.is_file() else [
            Path(dp) / fn
            for dp, dns, fns in os.walk(p)
            for fn in fns
            if not (dns.__setitem__(slice(None), [d for d in dns if d not in SKIP_DIRS]))
        ]
        for fp in targets:
            if fp.is_symlink() or not fp.is_file():
                continue
            try:
                st = fp.stat()
                records[str(fp.resolve())] = {
                    "sha256": sha256_file(fp),
                    "size": st.st_size,
                    "mode": oct(stat.S_IMODE(st.st_mode)),
                }
            except OSError:
                continue
    return records


def create_fim_baseline(paths: list[str | Path], baseline_file: str | Path) -> dict[str, Any]:
    """Create a cryptographic SHA-256 baseline for critical server files."""
    files = _collect_fim_hashes(paths)
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "monitored_roots": [str(Path(p).resolve()) for p in paths if Path(p).exists()],
        "file_count": len(files),
        "files": files,
    }
    out = Path(baseline_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass
    return payload


def verify_fim_baseline(baseline_file: str | Path) -> dict[str, Any]:
    """Compare current filesystem state against a saved SHA-256 FIM baseline."""
    bpath = Path(baseline_file)
    if not bpath.is_file():
        raise FileNotFoundError(f"FIM baseline not found: {bpath}")
    base = json.loads(bpath.read_text(encoding="utf-8"))
    expected: dict[str, dict[str, Any]] = base.get("files", {})
    roots = base.get("monitored_roots", list(expected.keys()))
    current = _collect_fim_hashes(roots)

    modified: list[dict[str, Any]] = []
    deleted: list[str] = []
    added: list[str] = []

    for fpath, meta in expected.items():
        if fpath not in current:
            deleted.append(fpath)
        elif current[fpath]["sha256"] != meta["sha256"] or current[fpath]["mode"] != meta["mode"]:
            modified.append({
                "file": fpath,
                "expected_sha256": meta["sha256"],
                "actual_sha256": current[fpath]["sha256"],
                "expected_mode": meta["mode"],
                "actual_mode": current[fpath]["mode"],
            })

    for fpath in current:
        if fpath not in expected:
            added.append(fpath)

    passed = not (modified or deleted or added)
    return {
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "baseline_count": len(expected),
        "modified": modified,
        "deleted": deleted,
        "added": added,
    }
