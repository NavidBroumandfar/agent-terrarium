"""Career application tracking: one status.json per apply-package dir.

The JustHireMe adoption (decision 2026-07-10) — a status pipeline over files,
no DB: `.runtime/departments/career/applications/<id>/status.json` holds
{status, updated_at, followup_due, events[]}. The apply-package executor seeds
`packaged`; the operator moves it along with the CLI (`application-status`).
Console renders the pipeline board + outcome tiles from these files.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATUSES = ("packaged", "applied", "interview", "offer", "rejected", "dead")
APPLICATIONS_ROOT = Path(__file__).resolve().parents[2] / ".runtime" / "departments" / "career" / "applications"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_status(app_dir: Path) -> dict:
    path = app_dir / "status.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_status(app_dir: Path, status: str, followup_due: str = "", note: str = "") -> dict:
    """Set the pipeline status (+ optional follow-up date), appending to the event log."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    record = read_status(app_dir)
    record.setdefault("events", []).append(
        {"ts": _now(), "action": status + (f" — {note}" if note else "")}
    )
    record["status"] = status
    record["updated_at"] = _now()
    if followup_due:
        record["followup_due"] = followup_due
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "status.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def pipeline(root: Path | None = None) -> dict[str, list[dict]]:
    """All applications grouped by status: {status: [{id, updated_at, followup_due}]}."""
    root = root or APPLICATIONS_ROOT
    board: dict[str, list[dict]] = {s: [] for s in STATUSES}
    if not root.is_dir():
        return board
    for app_dir in sorted(root.iterdir()):
        if not app_dir.is_dir():
            continue
        record = read_status(app_dir)
        status = record.get("status", "packaged")
        if status not in board:
            status = "packaged"
        board[status].append({
            "id": app_dir.name,
            "updated_at": record.get("updated_at", ""),
            "followup_due": record.get("followup_due", ""),
        })
    return board


def outcome_counts(root: Path | None = None, days: int = 7) -> dict:
    """Tile numbers: packaged/applied this week, active pipeline, due follow-ups."""
    board = pipeline(root)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    today = datetime.now(timezone.utc).date().isoformat()
    recent = sum(
        1 for items in board.values() for a in items if a["updated_at"] >= cutoff
    )
    active = sum(len(board[s]) for s in ("packaged", "applied", "interview", "offer"))
    due = sum(
        1 for items in board.values() for a in items
        if a["followup_due"] and a["followup_due"] <= today
    )
    return {
        "applications_active": active,
        "applications_this_week": recent,
        "applications_applied": len(board["applied"]) + len(board["interview"]) + len(board["offer"]),
        "followups_due": due,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="application-status", description=__doc__)
    parser.add_argument("app_id", help="application id (dir name under career/applications/)")
    parser.add_argument("status", choices=STATUSES)
    parser.add_argument("--followup", default="", help="follow-up due date YYYY-MM-DD")
    parser.add_argument("--note", default="", help="short note for the event log")
    args = parser.parse_args(argv)
    app_dir = APPLICATIONS_ROOT / args.app_id
    if not app_dir.is_dir():
        print(f"refused: no such application package: {app_dir}", file=sys.stderr)
        return 1
    record = write_status(app_dir, args.status, followup_due=args.followup, note=args.note)
    print(f"{args.app_id}: {record['status']}"
          + (f" (follow-up {record['followup_due']})" if record.get("followup_due") else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
