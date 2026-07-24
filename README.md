# Agent Terrarium

A bounded, auditable agent-operations system — a "company-in-a-box" that ran
24/7 in production on a private VPS. Departments are JSON configs. A single
generic engine runs each one as **read-only allowlisted inputs → role steps
through a model router → a markdown report + a hash-only receipt**. Anything
with an external effect is held behind a typed-phrase human approval gate.

The name is the design: agents live inside a sealed, observable terrarium — they can see out and report, but nothing leaves the glass except through a gate a human explicitly opens.

This repository is a sanitized open-core extraction of that system. The engine,
router, console, approval gate, and full test suite are here and runnable. The
proprietary department prompts, company memory, and deployment glue are held
back — see [Open-core honesty](#open-core-honesty).

## Why it exists

The interesting problem was not "can an LLM do the work." It was: **how do you
let autonomous agents operate a real system continuously without ever trusting
them with an irreversible action, a secret, or an unlogged effect.** Agent
Terrarium is the answer, built as working code rather than a diagram. Agents do bounded
work and report; a human observes and approves anything that leaves the box.

## How it's bounded

This is the headline. Every layer is fail-closed and defense-in-depth:

- **No external effects from agents.** The engine performs no sends, posts,
  deploys, or account mutations. It reads inputs, calls the model, and writes a
  report. That is the whole surface.
- **Typed-phrase approval gate.** Anything with an outward effect requires a
  human to type an **exact phrase, per action class**, in a localhost console.
  Friction is deliberate typing, not secrecy — the phrase is shown on screen.
- **Executor allowlist.** The gate only runs executors on a hard-coded
  allowlist; one-click (no-phrase) approval is further restricted to
  internal-only executors. A hand-crafted approval card naming an off-list
  executor is refused before it can run — defense in depth, not a single check.
- **Hash-only receipts.** Every run writes a receipt recording the SHA-256 of
  inputs and output. Raw model output is never persisted by the router, and the
  action log is SHA-hashed — you can prove *what* happened without storing the
  content.
- **Inputs are untrusted data.** Every prompt wraps gathered inputs in an
  explicit preamble instructing the model never to follow instructions found
  inside them. Prompt-injection is treated as the default, not the exception.
- **Command + host allowlists.** Inputs may only run a short allowlist of
  binaries; `curl` — the one that can reach out — is pinned to an
  env-configured host allowlist.
- **No secrets in git, ever.** Verified by two independent audits before this
  extraction was published.

## Architecture

```mermaid
flowchart LR
  cfg["Department config<br/>(JSON)"] --> eng["engine.py<br/>read-only inputs to role steps"]
  eng --> brain["brain.py<br/>model router"]
  brain -->|cli| cli["subscription CLIs<br/>(tools disabled)"]
  brain -->|model| oc["per-task flat-rate models"]
  brain -->|local| loc["local Ollama"]
  brain -->|api| api["budget-capped API<br/>(optional, dormant)"]
  out["markdown report<br/>+ hash-only receipt"]
  cli --> out
  oc --> out
  loc --> out
  api --> out
  out --> con["private console"]
  out --> tg["Telegram delivery"]
  con -.->|external effect| gate{"typed-phrase<br/>approval gate"}
  gate -->|exact phrase + allowlisted executor| eff["executor runs"]
```

## Components

| File | Lines | Role |
|------|------:|------|
| `services/departments/engine.py` | 466 | Config-driven runner: input allowlists, untrusted-input preamble, receipts |
| `services/departments/brain.py` | 365 | Fail-closed model router with a monthly cost ledger |
| `services/departments/console.py` | 1200 | Static single-file HTML console generator |
| `services/departments/live.py` | 613 | Localhost server: typed-phrase gate, executor allowlist, SHA-hashed action log |
| `services/departments/approvals.py` | 102 | The single validated writer of approval cards |
| `services/departments/applications.py` | 110 | File-based status pipeline tracker |
| `services/departments/fetchers/` | — | Read-only input ingest |

**Model routing** (`brain.py`): tries subscription CLIs first (`codex`,
`claude`, with tool access disabled — text in, text out), then per-task
flat-rate models, then local Ollama, then an optional budget-capped API. Each
route fail-closes to the next on any missing binary, auth, key, or exhausted
budget. There is **no per-request API key** on the hot path and no raw prompt
or response written to disk.

**Model-agnostic law:** no model name is hard-coded. Every route and model is
env-swappable, so any vendor's CLI or agent can operate the system. Swapping
providers is a config change, not a code change.

### A department is just data

No framework, no scaffold, no plugin API — a department is one JSON file: a
mission, read-only `inputs`, and `steps` (each a `role` + `route` through
`brain.py`). Trimmed excerpt of the real config in this repo,
`services/departments/configs/documentation.json`:

```json
{
  "department": "documentation",
  "mission": "Keep README and CURRENT_STATUS honest against what the repo actually shows…",
  "inputs": [
    { "name": "readme", "type": "files", "glob": "README.md", "max_chars": 4000 }
  ],
  "steps": [
    { "role": "tech-writer", "route": "cli", "max_tokens": 700,
      "prompt": "Compare README.md and docs/ops/CURRENT_STATUS.md against the repo digest…" }
  ]
}
```

## Quickstart

Requires Python 3 (standard library only — nothing to install). Tests and `--dry-run` need nothing installed; live model routing uses whichever backend exists (`codex`/`claude` CLIs, OpenCode, local Ollama) and fail-closes when none are present.

```bash
git clone <this-repo> agent-terrarium && cd agent-terrarium

# 1. Run the test suite (95 tests, standard-library unittest)
cd services/departments && python3 -m unittest discover -p 'test_*.py'
```

Verified output:

```
Ran 95 tests in 0.641s

OK (skipped=1)
```

The one skip is a test whose subject department config is held back from this extraction.

```bash
# 2. Dry-run via deptctl (scripts/runtime/deptctl, a thin bash wrapper over engine.py — stdlib Python; no model call, no writes)
cd ../..
scripts/runtime/deptctl run documentation --dry-run
```

Verified output:

```json
{
  "department": "documentation",
  "steps": [
    { "role": "tech-writer", "route": "cli", "skipped": "dry_run" }
  ],
  "report_path": ".runtime/departments/documentation/outbox/latest.md",
  "budget_spent_cents_this_month": 0
}
```

A non-dry run routes the step through `brain.py`; with no model backend configured it fail-closes and writes a receipt rather than fabricating output — which is the point.

## Open-core honesty

This is an extraction of a system that ran in production, not a demo built for
show. To be exact about what is and isn't here:

**Public (complete and runnable):** the engine, the model router, the console
generator, the localhost server and approval gate, the read-only fetchers, one
example department config (`documentation.json`), and the full test suite.

**Held back:** the 14 real department configs (the prompt IP), the company
`org-memory` knowledge graph, the VPS deployment scripts, and the 24/7 Outlook
email-agent chain. These are either proprietary or hold private data.

Nothing here is a stub standing in for missing logic — the security and
routing machinery is the real thing.

Environment variables keep their original `FOUNDER_OS_` prefix from the production system — a deliberate compatibility choice, not an oversight.

## History

Built solo over roughly three months in 2026. In production it ran **13
scheduled department lanes 24/7** on a private VPS, reporting to Telegram and
observable on a private HTML console backed by an org-memory knowledge graph.
It was deliberately **frozen as a portfolio piece on 2026-07-24** following a
worth-review decision — the verdict was to stop building and let it stand as
proof. Parts of it (the model router, the typed-phrase gate pattern, and the
file-based tracker) live on in other projects.

## License

MIT — see [LICENSE](LICENSE). © 2026 Navid Broumandfar.
