"""Prefetch: write a 7-day repo digest for the engineering department.

Read-only git queries against the repo this engine runs from; output goes to
the department's runtime dir, never to Git.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / ".runtime" / "departments" / "engineering" / "repo-digest.md"


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(REPO), *args], capture_output=True, text=True, timeout=30
    )
    return result.stdout.strip() if result.returncode == 0 else f"(git {' '.join(args)} failed rc={result.returncode})"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    head = git("rev-parse", "--short", "HEAD")
    log = git("log", "--since=7 days ago", "--pretty=format:%h %ad %s", "--date=short")
    stat = git("diff", "--stat", "HEAD@{7 days ago}", "HEAD") or "(no window diff)"
    status = git("status", "--short") or "(clean)"
    OUT.write_text(
        f"# Repo digest (last 7 days)\n\nHEAD: {head}\n\n## Commits\n{log or '(none)'}\n\n"
        f"## Diffstat vs 7 days ago\n{stat[-3000:]}\n\n## Working tree\n{status}\n",
        encoding="utf-8",
    )
    print(f"repo digest -> {OUT}")
    # Code map of the live system (understand-anything, the lean way): modules,
    # size, local imports — synced into the brain as page `code-map`.
    import re
    lines = ["# Code map — live system\n"]
    for py in sorted((REPO / "services" / "departments").rglob("*.py")):
        text = py.read_text(encoding="utf-8", errors="replace")
        defs = len(re.findall(r"^(?:def|class) ", text, re.M))
        local = sorted(set(re.findall(r"^(?:from|import) (engine|brain|console|live)\b", text, re.M)))
        rel = py.relative_to(REPO)
        lines.append(f"- **{rel}** — {len(text.splitlines())} LOC, {defs} defs"
                     + (f", imports: {', '.join(local)}" if local else ""))
    (OUT.parent / "code-map.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("code map -> code-map.md")


if __name__ == "__main__":
    main()
