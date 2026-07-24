"""Create pending approval records for the live console's typed-phrase gate.

The one writer for `.runtime/approvals/pending/<id>.json` (live.py is the
reader/consumer). Validates against live.py's own rules so a queued card can
never be malformed: bare id, non-empty phrase, executor on the allowlist.
Optional payload text (e.g. a job description) lands in
`.runtime/approvals/payloads/<id>.txt` for the executor to read.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live  # noqa: E402


def create_approval(
    approvals_root: Path,
    *,
    approval_id: str,
    action_class: str,
    summary: str,
    effect: str,
    phrase: str,
    executor: str = "",
    payload_text: str = "",
    one_click: bool = False,
) -> Path:
    """Validate + write one pending approval record. Raises ValueError on bad input."""
    if not live._bare_filename(approval_id):
        raise ValueError(f"invalid id (bare filename required): {approval_id!r}")
    if one_click and executor not in live.INTERNAL_EXECUTORS:
        raise ValueError("one_click is only allowed for internal-only executors")
    if not one_click and not phrase.strip():
        raise ValueError("phrase must be non-empty — the typed phrase IS the gate")
    if executor and executor not in live.APPROVAL_EXECUTORS:
        raise ValueError(f"executor not allowlisted: {executor}")
    pending = approvals_root / "pending" / f"{approval_id}.json"
    if pending.exists() or (approvals_root / "approved" / f"{approval_id}.json").exists():
        raise ValueError(f"approval id already exists: {approval_id}")
    record = {
        "id": approval_id,
        "class": action_class,
        "summary": summary,
        "effect": effect,
        "phrase": phrase.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if executor:
        record["executor"] = executor
    if one_click:
        record["one_click"] = True
        record["phrase"] = ""
    if payload_text:
        payload_path = approvals_root / "payloads" / f"{approval_id}.txt"
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        payload_path.write_text(payload_text, encoding="utf-8")
        record["payload"] = str(payload_path.relative_to(approvals_root))
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return pending


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="queue-approval", description=__doc__)
    parser.add_argument("action_class", help="action class, e.g. career-apply")
    parser.add_argument("--id", required=True, dest="approval_id")
    parser.add_argument("--summary", required=True)
    parser.add_argument("--effect", required=True)
    parser.add_argument("--phrase", default="", help="typed-phrase gate (required unless --one-click)")
    parser.add_argument("--executor", default="", help="repo-relative executor path (must be allowlisted)")
    parser.add_argument("--payload-file", default="", help="file whose text the executor will receive")
    parser.add_argument("--one-click", action="store_true", dest="one_click",
                        help="approve with one click, no phrase (internal-only executors)")
    args = parser.parse_args(argv)
    payload_text = Path(args.payload_file).read_text(encoding="utf-8") if args.payload_file else ""
    try:
        path = create_approval(
            live.APPROVALS_ROOT,
            approval_id=args.approval_id,
            action_class=args.action_class,
            summary=args.summary,
            effect=args.effect,
            phrase=args.phrase,
            executor=args.executor,
            payload_text=payload_text,
            one_click=args.one_click,
        )
    except (ValueError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    gate = "one-click" if args.one_click else f"phrase: {args.phrase!r}"
    print(f"queued: {path} ({gate})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
