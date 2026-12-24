"""Command-line interface for Office PC Server Setup."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .config_audit import audit_active_ssh, audit_directory, audit_watchdog_and_logs, generate_secure_env
from .preflight import run_preflight


def _load_checklist_text() -> str:
    """Load Day-1 checklist directly from docs/DAY1_CHECKLIST.md (single source of truth)."""
    doc_path = Path(__file__).resolve().parent.parent / "docs" / "DAY1_CHECKLIST.md"
    if doc_path.exists():
        return doc_path.read_text(encoding="utf-8").strip()
    return (
        "Day-1 Checklist: See docs/DAY1_CHECKLIST.md in the repository.\n"
        "Quick flow: BIOS AC Power On -> Ubuntu/WSL2 -> bootstrap -> preflight -> generate-env -> audit -> docker compose up."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="office-server",
        description="Preflight checker, security config auditor, and secret generator for your Office PC server.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    pre = sub.add_parser("preflight", help="Check OS, RAM, GPU VRAM, hardware, Docker runtime, disk headroom, and ports.")
    pre.add_argument("--disk", default=".", help="Path to check free disk space (default: .)")
    pre.add_argument(
        "--min-disk-gb",
        "--min-gb",
        dest="min_disk_gb",
        type=float,
        default=20.0,
        help="Minimum recommended free disk GB (default: 20)",
    )
    pre.add_argument(
        "--max-disk-pct",
        type=float,
        default=85.0,
        help="Disk usage percentage threshold for retention warning (default: 85)",
    )
    pre.add_argument("--min-ram-gb", type=float, default=8.0, help="Minimum recommended RAM GB for Ollama (default: 8)")
    pre.add_argument(
        "--min-vram-gb",
        type=float,
        default=0.0,
        help="Optional minimum NVIDIA GPU VRAM GB for local AI/Whisper/Ollama (default: 0 = informational)",
    )
    pre.add_argument("--min-score", type=int, default=70, help="Minimum readiness score for exit code 0 (default: 70)")
    pre.add_argument("--skip-ports", action="store_true", help="Skip local TCP port availability checks")
    pre.add_argument("--skip-docker", action="store_true", help="Skip Docker daemon & compose checks")
    pre.add_argument("--skip-gpu", action="store_true", help="Skip NVIDIA GPU / VRAM detection")
    pre.add_argument("--json", action="store_true", help="Output report as JSON")

    aud = sub.add_parser("audit", help="Audit Docker Compose, .env, SSH (`sshd -T`), or host watchdog/log-rotation.")
    aud.add_argument("--dir", default="docker", help="Directory to scan (default: docker)")
    aud.add_argument("--ssh", action="store_true", help="Audit active effective SSH daemon config via `sshd -T`")
    aud.add_argument(
        "--watchdog",
        action="store_true",
        help="Audit host Docker daemon log rotation, journald cap, and edge watchdog timer",
    )
    aud.add_argument("--use-docker-cli", action="store_true", help="Parse compose files via `docker compose config --format json`")
    aud.add_argument("--json", action="store_true", help="Output audit report as JSON")

    gen = sub.add_parser("generate-env", help="Generate a secure .env file (mode 0600) from .env.example.")
    gen.add_argument("--template", default="docker/.env.example", help="Source template path")
    gen.add_argument("--output", default="docker/.env", help="Destination .env path")
    gen.add_argument("--force", action="store_true", help="Overwrite existing .env file")

    sub.add_parser("checklist", help="Print docs/DAY1_CHECKLIST.md (Bahasa Indonesia).")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "checklist":
        print(_load_checklist_text())
        return 0

    if args.command == "preflight":
        report = run_preflight(
            disk_path=args.disk,
            min_free_gb=args.min_disk_gb,
            min_ram_gb=args.min_ram_gb,
            max_disk_pct=args.max_disk_pct,
            min_vram_gb=args.min_vram_gb,
            check_ports=not args.skip_ports,
            check_docker=not args.skip_docker,
            check_gpu=not args.skip_gpu,
        )
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            ram_txt = f"{report.ram_total_gb} GB" if report.ram_total_gb is not None else "unknown"
            print(f"Host: {report.hostname} ({report.os_name} {report.os_release} / {report.architecture})")
            print(f"Python: {report.python_version} | CPU Cores: {report.cpu_cores} | RAM: {ram_txt}")
            print(
                f"Disk ({report.disk_path}): {report.disk_free_gb} GB free / {report.disk_total_gb} GB total "
                f"({report.disk_used_pct}% used, headroom: {report.disk_headroom_gb:+.2f} GB)"
            )
            if report.gpu.available:
                print(
                    f"GPU: {report.gpu.name} | VRAM: {report.gpu.vram_free_gb} GB free / "
                    f"{report.gpu.vram_total_gb} GB total (driver {report.gpu.driver_version})"
                )
            else:
                print("GPU: None detected (CPU-only mode or `nvidia-smi` unavailable)")
            print(
                f"Docker: compose={'OK (' + str(report.docker.compose_version) + ')' if report.docker.compose_available else 'MISSING'} | "
                f"daemon={'REACHABLE (' + str(report.docker.server_version) + ')' if report.docker.daemon_reachable else 'UNREACHABLE'}"
            )
            print(f"Readiness Score: {report.readiness_score}/100 (threshold: {args.min_score})")
            print("\nTools:")
            for t in report.tools:
                mark = "OK" if t.installed else "MISSING"
                print(f"  - {t.name:10s}: {mark}")
            if report.ports:
                print("\nPorts:")
                for p in report.ports:
                    label = {"available": "FREE", "in_use": "IN USE", "privileged": "PRIVILEGED (<1024, need root)"}.get(
                        p.status, p.status.upper()
                    )
                    print(f"  - :{p.port:<5d} -> {label}")
            if report.recommendations:
                print("\nRecommendations:")
                for rec in report.recommendations:
                    print(f"  * {rec}")
        return 0 if report.readiness_score >= args.min_score else 1

    if args.command == "audit":
        if args.ssh:
            report = audit_active_ssh()
        elif args.watchdog:
            report = audit_watchdog_and_logs()
        else:
            report = audit_directory(args.dir, use_docker_cli=args.use_docker_cli)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            status = "PASS" if report.passed else "FAIL"
            print(f"Config Audit [{status}] — scanned {report.files_scanned} target(s) in {report.target_dir}")
            for f in report.findings:
                print(f"  [{f.severity}] {f.rule_id} ({Path(f.file).name}:{f.line}): {f.message}")
                print(f"     Fix: {f.remediation}")
            if not report.findings:
                print("  No security or hygiene issues found.")
        return 0 if report.passed else 1

    if args.command == "generate-env":
        try:
            out = generate_secure_env(args.template, args.output, overwrite=args.force)
        except (FileNotFoundError, FileExistsError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Generated secure environment file at {out} (mode 0600 on Unix; never commit to Git).")
        return 0

    return 1
