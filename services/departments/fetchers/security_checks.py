"""Prefetch: run weekly invariant checks for the cybersecurity department.

Read-only checks against the repo this engine runs from: gitignore coverage
of .runtime, the Caddyfile's served routes, secret-pattern scans (filenames
only, never matched content), and hardcoded-VPS-IP absence outside archive.
Output goes to the department's runtime dir, never to Git.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / ".runtime" / "departments" / "cybersecurity" / "security-checks.md"
CADDYFILE = REPO / "infra" / "docker" / "caddy" / "Caddyfile"
SECRET_PATTERN = r"(sk-[A-Za-z0-9]{20,}|BEGIN (RSA|OPENSSH) PRIVATE KEY|ghp_[A-Za-z0-9]{30,})"
VPS_IP = os.environ.get("FOUNDER_OS_VPS_IP", "203.0.113.10")
ARCHIVE_PATHSPEC = ":!docs/archive"


def run(argv: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        result = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"TIMED OUT after {timeout}s"
    return result.returncode, (result.stdout or result.stderr).strip()


def check_gitignore() -> str:
    rc, _ = run(["git", "-C", str(REPO), "check-ignore", ".runtime"])
    return f"rc={rc} ({'ignored' if rc == 0 else 'NOT IGNORED'})"


def check_public_routes() -> str:
    if not CADDYFILE.is_file():
        return "(Caddyfile not found)"
    text = CADDYFILE.read_text(encoding="utf-8", errors="replace")
    lines = [line.strip() for line in text.splitlines() if re.search(r"^\s*(handle|route|@\w+ path)\b", line)]
    return "\n".join(lines) if lines else "(no handle/route lines found)"


def check_secret_patterns() -> str:
    rc, out = run(["git", "grep", "-nIE", SECRET_PATTERN, "--", ".", ARCHIVE_PATHSPEC])
    if rc == 1:
        return "none found"
    if rc != 0:
        return f"(scan failed rc={rc})"
    # filenames only, never the matched content/line
    files = sorted({line.split(":", 1)[0] for line in out.splitlines() if line})
    return "FOUND in: " + ", ".join(files) if files else "none found"


def check_hardcoded_ip() -> str:
    rc, out = run(["git", "grep", "-n", VPS_IP, "--", ".", ARCHIVE_PATHSPEC])
    if rc == 1:
        return "none found"
    if rc != 0:
        return f"(scan failed rc={rc})"
    files = sorted({line.split(":", 1)[0] for line in out.splitlines() if line})
    return "FOUND in: " + ", ".join(files) if files else "none found"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "# Security checks (weekly)\n\n"
        f"## gitignore covers .runtime\n{check_gitignore()}\n\n"
        f"## Public routes (Caddyfile)\n{check_public_routes()}\n\n"
        f"## Secret-pattern scan (filenames only)\n{check_secret_patterns()}\n\n"
        f"## Hardcoded VPS IP outside archive\n{check_hardcoded_ip()}\n",
        encoding="utf-8",
    )
    print(f"security checks -> {OUT}")


if __name__ == "__main__":
    main()
