"""Sync org-memory + latest department reports into the founder-os GBrain brain.

Retrieval engine only — org-memory in git stays the source of truth.
Tolerant: if gbrain is absent or uninitialized, prints and exits 0 so
callers (console-refresh cron) never fail on it.
Never syncs: private career data, Second Brain content, secrets.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def gb(*args: str, stdin: str | None = None) -> tuple[int, str]:
    result = subprocess.run(
        ["gbrain", *args], capture_output=True, timeout=120,
        input=stdin.encode("utf-8") if stdin is not None else None,
    )
    out = (result.stdout or b"").decode("utf-8", "replace") + (result.stderr or b"").decode("utf-8", "replace")
    return result.returncode, out.strip()


def main() -> None:
    if not shutil.which("gbrain"):
        print("gbrain not installed; skipping sync")
        return
    rc, out = gb("import", str(REPO / "org-memory" / "notes"), "--no-embed")
    print(f"notes import rc={rc}: {out[-200:]}")
    for receipt_dir in sorted((REPO / ".runtime" / "departments").glob("*/outbox")):
        dept = receipt_dir.parent.name
        if dept == "career-cv":  # private CV content never enters the brain
            continue
        latest = receipt_dir / "latest.md"
        if latest.exists():
            rc, out = gb("put", f"report-{dept}", stdin=latest.read_text(encoding="utf-8"))
            print(f"report-{dept} rc={rc}")
    code_map = REPO / ".runtime" / "departments" / "engineering" / "code-map.md"
    if code_map.exists():
        rc, _ = gb("put", "code-map", stdin=code_map.read_text(encoding="utf-8"))
        print(f"code-map rc={rc}")
    # Mirror org-memory [[wikilinks]] as typed graph edges (gbrain import
    # stores pages only; links power `gbrain graph` traversal — the GraphRAG part).
    import re
    linked = 0
    for note in (REPO / "org-memory" / "notes").glob("*.md"):
        src = note.stem
        for dst in set(re.findall(r"\[\[([\w\- ]+)\]\]", note.read_text(encoding="utf-8"))):
            rc, _ = gb("link", src, dst.replace(" ", "-").lower(),
                       "--link-type", "wikilink", "--link-source", "org-memory-sync")
            linked += rc == 0
    print(f"wikilink edges synced: {linked}")
    rc, out = gb("embed", "--stale")
    print(f"embed rc={rc}: {out[-120:]}")


if __name__ == "__main__":
    main()
