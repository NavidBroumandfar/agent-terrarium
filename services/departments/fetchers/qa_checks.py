"""Prefetch: run the real check suite and write results for the QA department."""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / ".runtime" / "departments" / "qa" / "qa-results.md"


def run(argv: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        result = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"TIMED OUT after {timeout}s: {' '.join(argv)}"
    return result.returncode, (result.stdout + result.stderr).strip()[-2000:]


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    test_rc, test_out = run(
        ["python3", "-m", "unittest", "discover", "-s", "services/departments", "-p", "test_*.py"]
    )
    wrappers = sorted((REPO / "scripts" / "hermes" / "founder-os").glob("*.sh"))
    shell_fails = [w.name for w in wrappers if run(["bash", "-n", str(w)])[0] != 0]
    OUT.write_text(
        f"# QA check results\n\n## Unit suite\nrc={test_rc}\n```\n{test_out}\n```\n\n"
        f"## Wrapper syntax\n{'FAIL: ' + ', '.join(shell_fails) if shell_fails else 'all pass'} "
        f"({len(wrappers)} wrappers)\n",
        encoding="utf-8",
    )
    print(f"qa results -> {OUT}")


if __name__ == "__main__":
    main()
