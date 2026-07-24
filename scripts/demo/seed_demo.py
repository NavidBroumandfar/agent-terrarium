#!/usr/bin/env python3
"""Seed a fully synthetic demo state so `deptctl console` renders a populated console.

Everything this writes is fake. No model is called, no network is touched, no
real company data exists in this repository. The point is that a stranger who
clones the repo can regenerate the same screenshot-worthy console offline:

    python3 scripts/demo/seed_demo.py
    scripts/runtime/deptctl console

What it writes (all gitignored except the copied configs, which are listed in
.gitignore by name):

  services/departments/configs/{qa,platform-ops,engineering}.json  <- examples/demo/
  .runtime/departments/<dept>/outbox/{latest.md,receipt.json,history/*.md}
  .runtime/departments/<dept>/runs.jsonl
  .runtime/departments/<dept>/tasks/*.md          (kanban)
  .runtime/departments/memory/inbox/*.md          (org-memory graph, amber nodes)
  .runtime/departments/career/applications/*/status.json  (pipeline board)
  .runtime/approvals/pending/*.json               (waiting-on-you counter)
  .runtime/email/receipts/*tick*.json             (email ops card)
  .runtime/hermes/{primary,secondary}-jobs.json   (schedule page)

Stdlib only. Idempotent: re-running wipes and rewrites the demo state.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEMO_CONFIGS = REPO / "examples" / "demo"
CONFIG_DIR = REPO / "services" / "departments" / "configs"
RUNTIME = REPO / ".runtime"
STATE = RUNTIME / "departments"

NOW = datetime.now(timezone.utc)


def iso(delta_hours: float) -> str:
    return (NOW - timedelta(hours=delta_hours)).isoformat()


def stamp(delta_hours: float) -> str:
    return (NOW - timedelta(hours=delta_hours)).strftime("%Y%m%d-%H%M%S")


def sha256(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- demo reports -----------------------------------------------------------
# One synthetic report body per department. Deliberately about a fictional
# "example repo" / "example.com" so nothing here can be mistaken for real
# operating data. No production metrics are claimed.

REPORTS: dict[str, tuple[str, str, list[tuple[str, str, float]]]] = {
    # dept: (headline, body, [(role, backend, seconds)])
    "ceo": (
        "weekly operating brief for the example company",
        """### What moved
- Documentation department flagged 3 drifted lines in the example README; fixes proposed, none applied.
- QA suite stayed green across the week's runs; no receipt showed an external effect.
- Engineering closed the input-allowlist loop; the open loop on fetcher timeouts is still open.

### What is waiting on you
| item | where | age |
|---|---|---|
| 2 approval cards | approvals panel | 1 day |
| 1 follow-up due | career board | today |
| 3 open tasks | tasks board | 2 days |

### Call for the week
Ship the fetcher timeout fix, then let documentation re-run before touching the README by hand.

## Memory notes
- Departments that read `org-memory/notes/*.md` produce noticeably more specific reports than those that do not.""",
        [("analyst", "cli:codex", 6.4), ("chief-of-staff", "cli:claude", 11.2)],
    ),
    "career": (
        "5 roles matched the example profile, 2 packaged for review",
        """### Shortlist
| role | company | match | why |
|---|---|---|---|
| Platform Engineer | Example Systems | 0.81 | agent runtime + Python, remote |
| Data Engineer | Example Analytics | 0.74 | pipeline ownership, hybrid |
| ML Ops Engineer | Example Labs | 0.66 | infra-heavy, on-site 3d/wk |

### Packaged
- `career-apply-example-systems` — tailored CV + cover letter written to the package dir; nothing submitted.
- `career-apply-example-analytics` — packaged, waiting on your one-click approval.

### Not packaged
Two listings were dropped: no salary band and no remote policy on the posting.

## Memory notes
- Postings without a stated remote policy convert badly; worth a standing filter.""",
        [("scout", "cli:codex", 8.9), ("planner", "cli:claude", 12.6)],
    ),
    "career-cv": (
        "one CV tailored to the pasted example job description",
        """### Tailoring summary
- Rewrote the summary paragraph around the posting's three stated must-haves.
- Reordered experience so the platform work leads; dropped two unrelated bullets.
- Kept every claim traceable to the master CV — nothing invented.

### Gaps against the posting
| requirement | evidence in CV | verdict |
|---|---|---|
| Kubernetes at scale | one project bullet | thin |
| Python services | four bullets | strong |
| On-call rotation | none | missing — address in cover letter |

Output is a draft file. Nothing was submitted anywhere.""",
        [("tailor", "cli:claude", 14.8)],
    ),
    "marketing": (
        "3 post drafts from this week's real building work",
        """### Drafts
1. **The gate is the product** — on why an agent that cannot act is more useful than one that can. 180 words.
2. **Receipts without content** — hash-only auditing, and what it costs you. 210 words.
3. **One config is a department** — the case against agent frameworks. 160 words.

### Sourcing
Every draft cites a change in the example repo from the last 7 days. No draft references a customer, a number, or a claim that the repo does not show.

Nothing is published. Drafts sit here until a human posts them.""",
        [("strategist", "cli:codex", 7.1), ("writer", "cli:claude", 15.3)],
    ),
    "platform-ops": (
        "host green, all scheduled work on time",
        """### Host
- uptime: 41 days, load 0.18 0.22 0.19
- disk: 38% used, 27G free on `/`

### Scheduled work
| timer | last run | next run |
|---|---|---|
| demo-console-refresh | 07:45 | tomorrow 07:45 |
| demo-dept-qa | 09:00 Fri | Fri 09:00 |
| demo-email-tick | 4m ago | in 1m |

### Public surface
`https://example.com/health.txt` returned `ok`. Exposed routes unchanged: `/`, `/health.txt`, `/proxy-health`.

Verdict: green — nothing degraded, no action requested.""",
        [("operator", "cli:codex", 5.2)],
    ),
    "engineering": (
        "4 changes shipped, 1 doc drift, 2 open loops",
        """### Shipped
- `services/departments/engine.py` — input allowlist now records `matched_files` per input.
- `services/departments/console.py` — sparkline falls back cleanly with fewer than 2 runs.
- `services/departments/fetchers/qa_checks.py` — prefetch writes a digest instead of raw output.
- `examples/demo/` — three demo department configs added.

### Drift
- README says "two departments ship in this repo"; the config directory shows four. Proposed: "four departments ship in this repo".

### Open loops
- Fetcher timeouts are still uniform at 30s; the repo digest shows a TODO from 3 days ago.
- No test covers the console sparkline with exactly 1 history file.

## Memory notes
- Prefetch scripts that write a digest file are easier to audit than ones that stream raw output into the prompt.""",
        [("lead", "cli:claude", 13.7)],
    ),
    "qa": (
        "suite green, 1 stale receipt, 0 external effects",
        """### Suite
`95 tests, 94 passed, 1 skipped, 0 failed` — exactly as printed by the digest.

### Receipts
| department | newest receipt | last step route | external_effects |
|---|---|---|---|
| engineering | 6h ago | cli | 0 |
| documentation | 1d ago | cli | 0 |
| marketing | 3d ago | cli | 0 |
| legal-compliance | 9d ago | cli | 0 |

Finding: `legal-compliance` is past the 8-day staleness threshold — it runs monthly, so this is expected, not a fault.

### External effects
No receipt reported a non-zero `external_effects`. No unavailable routes this week.

## Memory notes
- Monthly departments trip the 8-day staleness rule by design; the console should read cadence from the config, not assume weekly.""",
        [("auditor", "cli:codex", 9.8)],
    ),
    "finance": (
        "run cost stayed inside the flat-rate lane",
        """### Spend this month
| lane | runs | metered cost |
|---|---|---|
| subscription CLI | 46 | 0¢ |
| flat-rate gateway | 11 | 0¢ (included) |
| capped API | 0 | 0¢ |
| local model | 18 | 0¢ |

### Reading
Every department report this month came from a lane with no per-token bill. The capped API ledger was untouched, so the monthly cap never came into play.

### Watch
If the API lane is ever used, the receipt field `budget_spent_cents_this_month` is the only number to trust — it is written per run, not estimated.""",
        [("controller", "cli:codex", 4.6)],
    ),
    "cybersecurity": (
        "8 invariants checked, 8 held",
        """### Invariant verdicts
| invariant | verdict |
|---|---|
| no secrets tracked in git | held |
| `.env` ignored, only `.env.example` tracked | held |
| public routes unchanged (`/`, `/health.txt`, `/proxy-health`) | held |
| console never bound to a public interface | held |
| approval executors limited to the allowlist | held |
| one-click approval limited to internal executors | held |
| untrusted-input preamble present on every prompt | held |
| receipts store hashes, never raw model output | held |

### Notes
The secret scan reads tracked files only; untracked local files are out of scope by design.

## Memory notes
- Prompt-injection defence is a property of the prompt builder, not of any single department config — it cannot be turned off per department.""",
        [("auditor", "cli:claude", 10.4)],
    ),
    "research-intel": (
        "6 external signals, 2 worth acting on",
        """### Signals
- Bounded-agent tooling keeps appearing in public discussion; the recurring objection is auditability, not capability.
- Several public posts describe the same failure mode: agents given write access before anyone defined a rollback.
- Flat-rate model gateways are being adopted for batch agent work over per-token APIs.

### Worth acting on
1. **Marketing** — the auditability objection is the exact thing the receipt design answers; make it the next post.
2. **Engineering** — the rollback failure mode maps to the missing "undo" story for approvals; worth a note, not a build.

All items are summaries of public discussion, treated as untrusted input. No link was followed on your behalf.""",
        [("scanner", "cli:codex", 8.2), ("analyst", "cli:claude", 12.9)],
    ),
    "website": (
        "review package for example.com — copy ready, deploy stays human",
        """### Proposed copy changes
| section | old | new |
|---|---|---|
| hero | "An agent platform" | "Agents that report, and never act without you" |
| features | "Fully autonomous" | "Bounded and auditable" |

### Preview steps
1. Apply the diff on a branch.
2. Serve locally and check the hero at 375px and 1280px.
3. Merge yourself. This department never deploys.

No file was written to any web root and no deploy command exists in this department's config.""",
        [("editor", "cli:claude", 11.5)],
    ),
    "documentation": (
        "documentation drift in the example repo — 3 lines to fix",
        """### Drift found
- old -> `The engine ships with two department configs.`
- new -> `The engine ships with four department configs.`

- old -> `Reports are written to the outbox and to the console.`
- new -> `Reports are written to the outbox; the console renders them on demand.`

- old -> `Receipts record the model response.`
- new -> `Receipts record SHA-256 hashes of inputs and output, never the response text.`

### Consistent
Everything else in the README and the status doc matched the repo digest this run.

Nothing was applied. Each line is a proposal for a human to accept or reject.

## Memory notes
- Doc drift clusters around counts (how many departments, how many tests) — those lines should cite the command that produces the number.""",
        [("tech-writer", "cli:claude", 9.3)],
    ),
    "legal-compliance": (
        "monthly review — every external action matched a gate",
        """### Approvals this period
| class | queued | approved | gate |
|---|---|---|---|
| career-apply | 3 | 2 | one-click, internal executor only |
| draft-write-proof | 1 | 1 | typed phrase |

### Verdict
Every approved card names an executor on the allowlist. No card was approved without its gate, and no executor ran outside an approval.

### Open question for you
The one-click lane is convenient and its executor writes files on this host only. If that executor ever grows an outward effect, it must move back behind a typed phrase — worth a calendar reminder.""",
        [("reviewer", "cli:codex", 7.8)],
    ),
}

# Hours since "now" for each department's newest run — staggers the console's
# "last run" ages so the overview reads like a live system, not a bulk import.
AGES = {
    "ceo": 20, "career": 19, "career-cv": 52, "marketing": 44, "platform-ops": 3,
    "engineering": 6, "qa": 11, "finance": 27, "cybersecurity": 35, "research-intel": 30,
    "website": 41, "documentation": 14, "legal-compliance": 96,
}


def build_report(dept: str, generated: str, trim: int = 0) -> str:
    """Same shape the real engine writes: '# <dept> department report' + Generated + body."""
    headline, body, _steps = REPORTS[dept]
    lines = body.splitlines()
    if trim:
        lines = lines[: max(6, len(lines) - trim)]
    return f"# {dept} department report — {headline}\n\nGenerated: {generated}\n\n" + "\n".join(lines) + "\n"


def write_department(dept: str) -> None:
    age = AGES[dept]
    root = STATE / dept
    outbox = root / "outbox"
    history = outbox / "history"
    history.mkdir(parents=True, exist_ok=True)
    _headline, _body, steps = REPORTS[dept]

    runs = []
    # four older runs, then the newest — trimmed bodies give the sparkline shape
    for index, trim in enumerate((9, 4, 6, 2, 0)):
        offset = age + (4 - index) * 168  # older runs step back one week each
        started = iso(offset)
        report = build_report(dept, started, trim=trim)
        if index == 4:
            (outbox / "latest.md").write_text(report, encoding="utf-8")
        (history / f"{stamp(offset)}.md").write_text(report, encoding="utf-8")
        steps_run = [
            {
                "role": role,
                "route": "cli",
                "model": None,
                "backend": backend,
                "route_failures": [],
                "prompt_class": "analysis",
                "output_hash": sha256(report + role),
                "output_chars": len(report),
                "duration_seconds": seconds,
            }
            for role, backend, seconds in steps
        ]
        receipt = {
            "department": dept,
            "started_at": started,
            "finished_at": iso(offset - 0.02),
            "dry_run": False,
            "prefetch": "not_configured",
            "inputs": ["org-memory"],
            "input_status": [
                {"name": "org-memory", "type": "files", "matched_files": 5, "empty": False}
            ],
            "context_hash": sha256(f"{dept}-context-{offset}"),
            "config_hash": sha256(f"{dept}-config"),
            "steps": steps_run,
            "report_hash": sha256(report),
            # repo-relative on purpose: demo receipts must not carry anyone's home path
            "report_path": str((outbox / "latest.md").relative_to(REPO)),
            "budget_spent_cents_this_month": 0,
            "external_effects": 0,
            "raw_model_response_retained_in_receipt": False,
            "tasks": {"open": 0, "completed": [], "assigned": []},
            "demo_data": True,
        }
        if index == 4:
            (outbox / "receipt.json").write_text(
                json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        runs.append(
            json.dumps(
                {"at": started, "dry_run": False, "steps": steps_run, "report_hash": receipt["report_hash"]},
                sort_keys=True,
            )
        )
    (root / "runs.jsonl").write_text("\n".join(runs) + "\n", encoding="utf-8")


# --- boards, gates, feeds ---------------------------------------------------

TASKS = {
    "engineering": [
        ("Make fetcher timeouts configurable per input (repo digest TODO)", 50),
        ("Add a console test for a single history file", 26),
    ],
    "documentation": [("Accept or reject the 3 proposed README lines", 14)],
    "career": [("Decide on the two packaged applications", 19)],
}
DONE_TASKS = {
    "engineering": [("Record matched_files per input in the receipt", 190)],
    "ceo": [("Write the weekly operating brief", 20)],
}

APPROVALS = [
    {
        "id": "career-apply-example-analytics",
        "class": "career-apply",
        "summary": "Package an application for Data Engineer at Example Analytics",
        "effect": "Writes a CV + cover letter into the local package directory. Nothing is submitted.",
        "phrase": "",
        "one_click": True,
        "executor": "scripts/vps/founder-os-career-apply-package.sh",
        "created_at": iso(28),
    },
    {
        "id": "draft-write-proof-2026-example",
        "class": "draft-write-proof",
        "summary": "Prove the mailbox draft-write path still works (writes one unsent draft)",
        "effect": "Creates a single unsent draft in the connected mailbox. It can never send.",
        "phrase": "write one unsent draft",
        "executor": "scripts/vps/founder-os-outlook-draft-write-proof.sh",
        "created_at": iso(9),
    },
]

APPLICATIONS = [
    ("career-apply-example-systems", "applied", 30, ""),
    ("career-apply-example-analytics", "packaged", 28, ""),
    ("career-apply-example-labs", "interview", 74, NOW.date().isoformat()),
    ("career-apply-example-cloud", "applied", 120, (NOW - timedelta(days=1)).date().isoformat()),
    ("career-apply-example-retail", "rejected", 400, ""),
]

MEMORY_PROPOSALS = {
    "qa": "- Monthly departments trip the 8-day staleness rule by design; cadence belongs in the config.\n- The suite's one skipped test is an intentionally held-back config, not a gap.",
    "engineering": "- Prefetch scripts that write a digest file are easier to audit than ones that stream raw output.\n- Fetcher timeouts are uniform at 30s; per-input timeouts are still an open loop.",
    "documentation": "- Doc drift clusters around counts; those lines should cite the command that produces the number.",
}

# (name, last_status, schedule_display, days_ahead, hour, minute)
CRON_JOBS = {
    "primary": [
        ("demo-dept-ceo-brief", "ok", "every Mon 08:00", 1, 8, 0),
        ("demo-dept-career-shortlist", "ok", "every Mon 08:30", 1, 8, 30),
        ("demo-dept-platform-ops-digest", "ok", "every day 08:15", 1, 8, 15),
        ("demo-dept-qa-audit", "ok", "every Fri 09:00", 3, 9, 0),
        ("demo-dept-marketing-drafts", "error", "every Thu 08:00", 2, 8, 0),
        ("demo-console-refresh", "ok", "every day 07:45", 1, 7, 45),
    ],
    "secondary": [
        ("demo-vault-sync", "ok", "every 15m", 0, NOW.hour, (NOW.minute // 15 + 1) * 15 % 60),
        ("demo-vault-digest", "ok", "every Sun 20:00", 5, 20, 0),
    ],
}


def write_boards() -> None:
    for dept, items in TASKS.items():
        tasks_dir = STATE / dept / "tasks"
        tasks_dir.mkdir(parents=True, exist_ok=True)
        for index, (text, age) in enumerate(items):
            (tasks_dir / f"{stamp(age)}-{index}.md").write_text(
                f"---\nfrom: ceo\ncreated: {iso(age)}\n---\n\n{text}\n", encoding="utf-8"
            )
    for dept, items in DONE_TASKS.items():
        done_dir = STATE / dept / "tasks" / "done"
        done_dir.mkdir(parents=True, exist_ok=True)
        for index, (text, age) in enumerate(items):
            (done_dir / f"{stamp(age)}-{index}.md").write_text(
                f"---\nfrom: ceo\ncreated: {iso(age)}\n---\n\n{text}\n", encoding="utf-8"
            )

    pending = RUNTIME / "approvals" / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    for card in APPROVALS:
        (pending / f"{card['id']}.json").write_text(json.dumps(card, indent=2), encoding="utf-8")

    apps_root = STATE / "career" / "applications"
    for app_id, status, age, followup in APPLICATIONS:
        app_dir = apps_root / app_id
        app_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "status": status,
            "updated_at": iso(age),
            "events": [
                {"ts": iso(age + 24), "action": "packaged"},
                {"ts": iso(age), "action": status},
            ],
        }
        if followup:
            record["followup_due"] = followup
        (app_dir / "status.json").write_text(json.dumps(record, indent=2), encoding="utf-8")

    inbox = STATE / "memory" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for dept, body in MEMORY_PROPOSALS.items():
        age = AGES[dept]
        (inbox / f"{dept}-{stamp(age)}.md").write_text(
            f"---\nsource: {dept}\nproposed: {stamp(age)}\nstatus: inbox\n---\n\n"
            f"# Memory proposals from {dept} ({stamp(age)})\n{body}\n",
            encoding="utf-8",
        )


def write_feeds() -> None:
    receipts = RUNTIME / "email" / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    for tick in range(12):
        minutes_ago = (11 - tick) * 5
        (receipts / f"tick-{stamp(minutes_ago / 60)}.json").write_text(
            json.dumps(
                {
                    "created_at": iso(minutes_ago / 60),
                    "delta_sync": {"messages_seen": 3 + (tick % 4)},
                    "runtime_counts": {
                        "drafts_created": tick % 2,
                        "model_calls": 2 + (tick % 3),
                        "actual_cost_cents": 0,
                        "email_sends": 0,
                        "message_moves": 1 + (tick % 3),
                        "local_ollama_fast_calls": 2 + (tick % 3),
                    },
                    "recurring_model_use_state": {"active": True},
                    "demo_data": True,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    hermes = RUNTIME / "hermes"
    hermes.mkdir(parents=True, exist_ok=True)
    for bot, jobs in CRON_JOBS.items():
        (hermes / f"{bot}-jobs.json").write_text(
            json.dumps(
                [
                    {
                        "name": name,
                        "last_status": status,
                        "schedule_display": display,
                        "next_run_at": (NOW + timedelta(days=days)).replace(
                            hour=hour % 24, minute=minute % 60, second=0, microsecond=0
                        ).isoformat(),
                    }
                    for name, status, display, days, hour, minute in jobs
                ],
                indent=2,
            ),
            encoding="utf-8",
        )

    # engineering's config reads this digest; give the dry-run something to find
    digest = STATE / "engineering"
    digest.mkdir(parents=True, exist_ok=True)
    (digest / "repo-digest.md").write_text(
        "# Repo digest (synthetic demo data)\n\n"
        "Window: last 7 days on the example repo.\n\n"
        "- engine.py — input allowlist records matched_files per input\n"
        "- console.py — sparkline degrades cleanly under 2 runs\n"
        "- examples/demo/ — three demo department configs added\n"
        "- TODO (3 days old): make fetcher timeouts configurable per input\n",
        encoding="utf-8",
    )
    qa_digest = STATE / "qa"
    qa_digest.mkdir(parents=True, exist_ok=True)
    (qa_digest / "test-digest.md").write_text(
        "# Test digest (synthetic demo data)\n\n"
        "`python3 -m unittest discover -p 'test_*.py'`\n\n"
        "95 tests, 94 passed, 1 skipped, 0 failed\n",
        encoding="utf-8",
    )


def copy_configs() -> list[str]:
    copied = []
    for src in sorted(DEMO_CONFIGS.glob("*.json")):
        shutil.copyfile(src, CONFIG_DIR / src.name)
        copied.append(src.name)
    return copied


def main() -> int:
    if STATE.exists():
        shutil.rmtree(STATE)
    for stale in (RUNTIME / "approvals", RUNTIME / "email", RUNTIME / "hermes"):
        if stale.exists():
            shutil.rmtree(stale)
    copied = copy_configs()
    for dept in REPORTS:
        write_department(dept)
    write_boards()
    write_feeds()
    print(f"demo configs copied into services/departments/configs/: {', '.join(copied)}")
    print(f"synthetic state seeded for {len(REPORTS)} departments under {STATE}")
    print("next: scripts/runtime/deptctl console")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
