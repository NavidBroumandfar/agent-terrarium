# Model routing

Agent Terrarium is model-agnostic. Every model is chosen by config/env, never
hardcoded. Route tiers, fail-closed in order:

| Route | Backend | Cost | When |
|---|---|---|---|
| `model` | OpenCode CLI on the **OpenCode Go** subscription | flat $10/mo | A step names a `model` |
| `cli` | Codex / Claude subscription CLIs | $0 marginal | Default — no model named |
| `api` | OpenAI-compatible endpoint (e.g. Zen) | pay-per-request | Only if `FOUNDER_OS_DEPT_API_*` set |
| `local` | Ollama (`qwen3.5:2b`) | $0 | Last-resort fallback |

## How a task picks a model
A department step may set an optional `"model"` — provider-prefixed, with an
optional `:effort` suffix for reasoning/thinking:

| `model` value | Runs on |
|---|---|
| `glm-5.2` (bare) | OpenCode Go, default provider |
| `opencode-go/kimi-k2.7-code` | OpenCode Go, explicit |
| `codex` | Codex, default GPT model |
| `codex:high` | Codex, high reasoning (thinking mode) |
| `codex/gpt-5.5-codex:high` | Codex, explicit GPT model + thinking |
| `claude/<model>` | Claude CLI, explicit model |

`:effort` is `low`/`medium`/`high` (Codex `model_reasoning_effort`). Absent
model → the step's declared `route` (normally `cli` → Codex). Every step falls
back to `local` Ollama fail-closed; returns a short notice, never crashes.
Receipt records `route`, `model`, `backend` (e.g. `codex:gpt-5.5-codex:high`,
`opencode:opencode-go/glm-5.2`).

Why the CLI, not the raw Zen API: OpenCode Go is flat-rate through its CLI;
the raw `opencode.ai/zen/v1` API bills per-request from a separate credit pool.
Routing via the CLI uses the subscription you already pay for.

## Current per-department defaults (edit freely)
| Department | Model | Why |
|---|---|---|
| ceo, qa, marketing | `glm-5.2` | synthesis / copy quality |
| research-intel, engineering | `deepseek-v4-pro` | reasoning over external + code |
| platform-ops, finance, cybersecurity, documentation, legal-compliance, career, career-cv | *(none)* → cli Codex | cheap digests, $0 |

## Config knobs (env-overridable — model-agnostic)
- `FOUNDER_OS_DEPT_CLI_ORDER` (default `codex,claude`) — cli backend order.
- `FOUNDER_OS_DEPT_OPENCODE_PROVIDER` (default `opencode-go`) — model provider prefix.
- `FOUNDER_OS_DEPT_LOCAL_MODEL` (default `qwen3.5:2b-q4_K_M`) — Ollama model.
- `FOUNDER_OS_DEPT_API_URL` / `_API_KEY_FILE` / `_API_MODEL` — optional raw
  OpenAI-compatible gateway (unused unless set).

Available Go models: `glm-5.2` / `glm-5.1`, `deepseek-v4-pro` / `-flash`,
`deepseek-v4-flash-free` (free), `qwen3.7-max` / `-plus`, `kimi-k2.7-code`,
`minimax-m3`. Swap any department's `model` — no code change. Names are bare
(`glm-5.2`); the `opencode-go/` prefix is added automatically.

## Setup
OpenCode CLI must be installed and logged into OpenCode Go on the VPS
(`opencode auth list` shows `OpenCode Go`). Already configured. If the CLI is
missing or logged out, `model`-routed steps fail closed to local Ollama —
nothing breaks.
