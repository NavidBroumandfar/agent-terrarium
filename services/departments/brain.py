"""Department brain: minimal model client for Agent Terrarium department agents.

Routes:
  cli   -> subscription CLIs on this host, tried in order (codex, claude by
           default) — zero marginal cost, frontier models
  model -> per-step model via the OpenCode CLI (opencode-go flat sub) or codex
  local -> Ollama on 127.0.0.1:11434 (free, private; same service as Phase 113B)
  api   -> OpenAI-compatible chat/completions gateway (OpenCode Zen by default),
           key file + monthly budget cap; dormant unless a cli step falls back

Fail-closed: unreachable service, missing binary/auth, missing key file, or
exhausted budget returns None and the caller falls back. No raw prompt/response
is ever written to disk by this module.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OLLAMA_URL = os.environ.get("FOUNDER_OS_DEPT_OLLAMA_URL", "http://127.0.0.1:11434")
LOCAL_MODEL = os.environ.get("FOUNDER_OS_DEPT_LOCAL_MODEL", "qwen3.5:2b-q4_K_M")
# api route points at an OpenAI-compatible chat/completions gateway. Default is
# OpenCode Zen (the OpenCode Go subscription): one key, many open models
# (glm-5.2, deepseek-v4, qwen3.7, …). Provider-agnostic — change the env to
# point anywhere OpenAI-compatible.
API_KEY_FILE = os.environ.get("FOUNDER_OS_DEPT_API_KEY_FILE", "/opt/deploy-root/secrets/FOUNDER_OS_OPENCODE_ZEN_API_KEY")
API_MODEL = os.environ.get("FOUNDER_OS_DEPT_API_MODEL", "glm-5.2")
API_URL = os.environ.get("FOUNDER_OS_DEPT_API_URL", "https://opencode.ai/zen/v1/chat/completions")
MONTHLY_CAP_CENTS = int(os.environ.get("FOUNDER_OS_DEPT_MONTHLY_CAP_CENTS", "2000"))
# ponytail: OpenCode Go is flat-rate, so this cent cap rarely bites; kept as a
# belt-and-suspenders call ceiling (est per-call) so a runaway loop still stops.
EST_COST_PER_CALL_CENTS = 2

CLI_ORDER = [item.strip() for item in os.environ.get("FOUNDER_OS_DEPT_CLI_ORDER", "codex,claude").split(",") if item.strip()]

# A step's `model` (e.g. "glm-5.2") runs through the OpenCode CLI on the
# flat OpenCode Go subscription — provider-prefixed, no per-request API credits.
OPENCODE_PROVIDER = os.environ.get("FOUNDER_OS_DEPT_OPENCODE_PROVIDER", "opencode-go")
CLI_EXTRA_PATHS = (Path.home() / ".local" / "bin", Path.home() / ".opencode" / "bin")
# argv per CLI; prompt goes on stdin for claude/codex ("-"), argv-appended for opencode
# claude gets no tool access: it only reads the prompt and answers text, same trust
# boundary as the local/api routes.
CLI_COMMANDS = {
    "claude": {
        "argv": ["claude", "-p", "--output-format", "text", "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Task"],
        "stdin": True,
    },
    "codex": {"argv": ["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "-"], "stdin": True},
    "opencode": {"argv": ["opencode", "run"], "stdin": False},
}

LAST_BACKEND = ""  # set by generate(); engine records it in receipts
LAST_CLI_FAILURES: list[dict] = []  # per-CLI failure info from the last _generate_cli() call

# BusinessOS adoption #1 (org-memory/notes/businessos-patterns.md): lean keyword-bucket
# classifier, metadata only. It does NOT alter the cli->api->local fallback chain or an
# explicit route= argument — engine.py may log the result in receipts, nothing more.
CLASSIFY_BUCKETS = {
    "code": [r"\bdef\b", r"\bclass\b", r"\bfunction\b", r"\bbug\b", r"\brefactor\b", r"\bgit\b", r"\btraceback\b", r"\bapi\b"],
    "analysis": [r"\bcompare\b", r"\bevaluate\b", r"\bwhy\b", r"\brisk\b", r"\btrade-off\b", r"\btradeoff\b", r"\bassess\b", r"\bsummariz"],
    "factual": [r"\bwhat is\b", r"\bwhen\b", r"\bwho\b", r"\blist\b", r"\bhow many\b", r"\bstatus\b"],
    "creative": [r"\bwrite\b", r"\bdraft\b", r"\bpost\b", r"\bheadline\b", r"\brewrite\b"],
}


def classify_prompt(prompt: str) -> dict:
    """Score prompt into a lightweight {mode, confidence} bucket. Pure, side-effect-free.

    Metadata only: callers may record this in receipts, but it does not change routing.
    """
    text = (prompt or "").lower()
    scores = {mode: sum(len(re.findall(pattern, text)) for pattern in patterns) for mode, patterns in CLASSIFY_BUCKETS.items()}
    total = sum(scores.values())
    if total == 0:
        return {"mode": "general", "confidence": 0.5}
    winner = max(scores, key=lambda mode: scores[mode])
    return {"mode": winner, "confidence": scores[winner] / total}


def _cli_path(binary: str) -> str | None:
    found = shutil.which(binary)
    if found:
        return found
    for directory in CLI_EXTRA_PATHS:
        candidate = directory / binary
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _generate_cli(prompt: str, state_root: Path) -> str | None:
    global LAST_BACKEND, LAST_CLI_FAILURES
    LAST_CLI_FAILURES = []
    state_root.mkdir(parents=True, exist_ok=True)
    for name in CLI_ORDER:
        spec = CLI_COMMANDS.get(name)
        if not spec:
            continue
        binary = _cli_path(spec["argv"][0])
        if not binary:
            LAST_CLI_FAILURES.append({"cli": name, "returncode": None, "stderr": "binary not found"})
            continue
        argv = [binary] + spec["argv"][1:] + ([] if spec["stdin"] else [prompt])
        try:
            result = subprocess.run(
                argv,
                input=prompt if spec["stdin"] else None,
                capture_output=True,
                text=True,
                timeout=300,
                cwd=state_root,
            )
        except subprocess.TimeoutExpired:
            LAST_CLI_FAILURES.append({"cli": name, "returncode": None, "stderr": "timeout"})
            continue
        except OSError as exc:
            LAST_CLI_FAILURES.append({"cli": name, "returncode": None, "stderr": str(exc)[-200:]})
            continue
        text = (result.stdout or "").strip()
        if result.returncode == 0 and text:
            LAST_BACKEND = f"cli:{name}"
            return text
        LAST_CLI_FAILURES.append(
            {"cli": name, "returncode": result.returncode, "stderr": (result.stderr or "").strip()[-200:]}
        )
    return None


def _generate_model(prompt: str, model: str, state_root: Path) -> str | None:
    """Dispatch a per-task `model` string to the right subscription CLI.

    Forms (provider-prefixed, optional `:effort` for reasoning/thinking):
      glm-5.2                     → OpenCode Go (default provider)
      opencode-go/kimi-k2.7-code  → OpenCode Go, explicit
      codex                       → Codex, default GPT model
      codex:high                  → Codex, high reasoning (thinking mode)
      codex/gpt-5.5-codex:high    → Codex, explicit model + thinking
    """
    global LAST_CLI_FAILURES
    LAST_CLI_FAILURES = []
    base, _, effort = model.partition(":")
    effort = effort if effort in ("low", "medium", "high") else ""
    provider, sep, name = base.partition("/")
    if provider == "codex":
        return _generate_codex_model(prompt, name, effort, state_root)
    if provider == "claude" and sep:
        return _generate_cli_model("claude", prompt, name, state_root)
    # default / opencode-go / opencode → OpenCode CLI
    return _generate_opencode(prompt, base, state_root)


def _generate_codex_model(prompt: str, model: str, effort: str, state_root: Path) -> str | None:
    """Codex CLI with an explicit GPT model and optional reasoning effort (thinking)."""
    global LAST_BACKEND, LAST_CLI_FAILURES
    binary = _cli_path("codex")
    if not binary:
        LAST_CLI_FAILURES.append({"cli": "codex", "returncode": None, "stderr": "binary not found"})
        return None
    argv = [binary, "exec", "--skip-git-repo-check", "-s", "read-only"]
    if model:
        argv += ["-m", model]
    if effort:
        argv += ["-c", f'model_reasoning_effort="{effort}"']
    argv += ["-"]
    state_root.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(argv, input=prompt, capture_output=True, text=True, timeout=300, cwd=state_root)
    except (subprocess.TimeoutExpired, OSError) as exc:
        LAST_CLI_FAILURES.append({"cli": "codex", "returncode": None, "stderr": type(exc).__name__})
        return None
    text = (result.stdout or "").strip()
    if result.returncode == 0 and text:
        LAST_BACKEND = "codex:" + (model or "default") + (f":{effort}" if effort else "")
        return text
    LAST_CLI_FAILURES.append({"cli": "codex", "returncode": result.returncode, "stderr": (result.stderr or "").strip()[-200:]})
    return None


def _generate_cli_model(cli: str, prompt: str, model: str, state_root: Path) -> str | None:
    """A named CLI (e.g. claude) with an explicit --model."""
    global LAST_BACKEND, LAST_CLI_FAILURES
    binary = _cli_path(cli)
    spec = CLI_COMMANDS.get(cli)
    if not binary or not spec:
        LAST_CLI_FAILURES.append({"cli": cli, "returncode": None, "stderr": "binary not found"})
        return None
    argv = [binary] + spec["argv"][1:] + ["--model", model]
    state_root.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(argv, input=prompt if spec["stdin"] else None, capture_output=True, text=True, timeout=300, cwd=state_root)
    except (subprocess.TimeoutExpired, OSError) as exc:
        LAST_CLI_FAILURES.append({"cli": cli, "returncode": None, "stderr": type(exc).__name__})
        return None
    text = (result.stdout or "").strip()
    if result.returncode == 0 and text:
        LAST_BACKEND = f"{cli}:{model}"
        return text
    LAST_CLI_FAILURES.append({"cli": cli, "returncode": result.returncode, "stderr": (result.stderr or "").strip()[-200:]})
    return None


def _generate_opencode(prompt: str, model: str, state_root: Path) -> str | None:
    """Run one model via the OpenCode CLI (flat OpenCode Go subscription).

    model is the bare name ('glm-5.2'); we prefix the provider. Parses the
    --format json event stream and concatenates the assistant text parts.
    """
    global LAST_BACKEND, LAST_CLI_FAILURES
    binary = _cli_path("opencode")
    if not binary:
        LAST_CLI_FAILURES.append({"cli": "opencode", "returncode": None, "stderr": "binary not found"})
        return None
    full_model = model if "/" in model else f"{OPENCODE_PROVIDER}/{model}"
    state_root.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [binary, "run", "--model", full_model, "--pure", "--format", "json"],
            input=prompt, capture_output=True, text=True, timeout=300, cwd=state_root,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        LAST_CLI_FAILURES.append({"cli": "opencode", "returncode": None, "stderr": type(exc).__name__})
        return None
    if result.returncode != 0:
        LAST_CLI_FAILURES.append({"cli": "opencode", "returncode": result.returncode, "stderr": (result.stderr or "").strip()[-200:]})
        return None
    pieces = []
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        part = event.get("part", {})
        if event.get("type") == "text" and isinstance(part.get("text"), str):
            pieces.append(part["text"])
    text = "\n".join(p.strip() for p in pieces if p.strip()).strip()
    if text:
        LAST_BACKEND = f"opencode:{full_model}"
        return text
    LAST_CLI_FAILURES.append({"cli": "opencode", "returncode": 0, "stderr": "no text in json stream"})
    return None


def _post_json(url: str, body: dict, headers: dict, timeout: int = 180) -> dict | None:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except (urllib.error.URLError, json.JSONDecodeError, OSError):
        return None


def _extract_chat_text(payload: dict) -> str:
    """OpenAI-compatible chat/completions response → text."""
    for choice in payload.get("choices", []) or []:
        msg = choice.get("message", {}) if isinstance(choice, dict) else {}
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        # some gateways return content as a list of parts
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict)]
            joined = "\n".join(t.strip() for t in parts if t.strip())
            if joined:
                return joined
    return ""


def _ledger_path(state_root: Path) -> Path:
    return state_root / "brain-budget-ledger.json"


def budget_spent_cents(state_root: Path) -> int:
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    try:
        ledger = json.loads(_ledger_path(state_root).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    return int(ledger.get(month, 0))


def _record_spend(state_root: Path, cents: int) -> None:
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    path = _ledger_path(state_root)
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        ledger = {}
    ledger[month] = int(ledger.get(month, 0)) + cents
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate(prompt: str, *, route: str = "local", state_root: Path, max_tokens: int = 800,
             model: str | None = None) -> str | None:
    """One model call. Returns text, or None fail-closed.

    model: optional per-task model for the api route (e.g. 'glm-5.2',
    'deepseek-v4-pro'). Ignored by cli/local. Absent → API_MODEL default.
    """
    global LAST_BACKEND, LAST_CLI_FAILURES
    LAST_BACKEND = ""
    LAST_CLI_FAILURES = []
    if route == "model":
        return _generate_model(prompt, model or API_MODEL, state_root)
    if route == "cli":
        return _generate_cli(prompt, state_root)
    if route == "api":
        api_model = model or API_MODEL
        try:
            api_key = Path(API_KEY_FILE).read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not api_key or budget_spent_cents(state_root) + EST_COST_PER_CALL_CENTS > MONTHLY_CAP_CENTS:
            return None
        # OpenAI-compatible chat/completions (OpenCode Zen speaks this).
        payload = _post_json(
            API_URL,
            {
                "model": api_model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "stream": False,
            },
            {"Authorization": "Bearer " + api_key},
        )
        if payload is None:
            return None
        _record_spend(state_root, EST_COST_PER_CALL_CENTS)
        text = _extract_chat_text(payload)
        if text:
            LAST_BACKEND = "api:" + api_model
        return text or None
    payload = _post_json(
        f"{OLLAMA_URL}/api/generate",
        {
            "model": LOCAL_MODEL,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2, "num_ctx": 16384, "num_predict": max_tokens},
        },
        {},
    )
    if payload is None:
        return None
    text = str(payload.get("response", "")).strip()
    if text:
        LAST_BACKEND = "local:" + LOCAL_MODEL
    return text or None
