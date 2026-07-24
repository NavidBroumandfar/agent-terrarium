"""Live console server: localhost-only, reachable only via ssh tunnel.

Stage 7a: read-only — serves the generated console HTML + /api/status.
Stage 7b/7c: an allowlisted act surface — POST /api/action runs a department,
pauses/resumes a Hermes cron job, or approves/rejects a memory inbox proposal;
GET /api/approvals + approve_external/reject_external gate anything with an
external effect behind a typed-phrase match. No plaintext phrase is ever
logged. The ssh tunnel IS the auth boundary — there is no login here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import console

PORT = int(os.environ.get("FOUNDER_OS_CONSOLE_PORT", "8137"))
INDEX = console.STATE_ROOT / "console" / "index.html"
ACTIONS_LOG = console.STATE_ROOT / "console" / "actions.log"
ACTIONS_LOG_CAP = 200_000
ACTIONS_LOG_KEEP_LINES = 200
APPROVALS_ROOT = console.STATE_ROOT.parent / "approvals"
CRON_JOB_ID_RE = re.compile(r"^[0-9a-f]{12}$")

# Stage 7b: injected into the served "/" HTML, right before </body>.
# Adds a "Run now" pill on each department card + a fixed approvals panel.
# Vanilla JS, no deps. Memory-inbox actions stay API-only (no UI) for now.
LIVE_ACTIONS_JS = """
<style>
:root{--ease:cubic-bezier(.2,.8,.2,1);--line:#232838;--accent:#4d8eff}
[data-run-btn]{margin-left:8px;font-size:13px;min-height:40px;padding:8px 14px;border-radius:10px;border:1px solid var(--line);background:#1c2130;color:#9aa3b8;cursor:pointer;transition:border-color 160ms var(--ease),background-color 160ms var(--ease),color 160ms var(--ease)}
[data-run-btn]:hover{border-color:var(--accent);color:#d7dae0}
[data-run-btn]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.approvals-panel{position:fixed;right:14px;bottom:14px;width:320px;max-height:70vh;overflow-y:auto;background:#161923;border:1px solid var(--line);border-radius:14px;padding:16px;font-size:14px;color:#e6e9f0;z-index:20}
.approvals-panel:focus{outline:2px solid var(--accent);outline-offset:2px}
.approvals-panel .aptitle{font-weight:700;margin-bottom:6px}
.approvals-panel [data-approvals-list]{color:#6b7385}
.apcard{border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:8px;background:#10121a}
.apcard .apclass{font-weight:600;color:#fff}
.apcard .apsummary{margin:4px 0;color:#9aa3b8}
.apcard .apeffect{margin:4px 0;color:#fbbf24}
.apcard .apphrase{margin:8px 0 4px;font-size:13px;color:#9aa3b8}
.apcard .apphrase code{background:#0d0f14;border:1px solid #2b3350;border-radius:6px;padding:2px 8px;color:#5a9bff;font-weight:600}
.apcard input{width:100%;box-sizing:border-box;background:#0d0f14;border:1px solid var(--line);color:#e6e9f0;border-radius:10px;padding:9px 11px;min-height:40px;margin-bottom:8px;font-size:14px;transition:border-color 160ms var(--ease)}
.apcard input:hover{border-color:#39415a}
.apcard input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.apcard button{font-size:13px;min-height:40px;padding:8px 14px;border-radius:10px;border:1px solid var(--line);cursor:pointer;transition:border-color 160ms var(--ease),opacity 160ms var(--ease)}
.apcard button:hover{opacity:.85}
.apcard button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.apcard [data-approve]{margin-right:6px;background:#12331c;color:#4ade80}
.apcard [data-reject]{background:#331416;color:#f87171}
.apcard [data-msg]{margin-left:8px;color:#6b7385}
@media (prefers-reduced-motion:reduce){[data-run-btn],.apcard input,.apcard button{transition:none}}
</style>
<script>
(function(){
  if (!location.protocol.startsWith('http')) return;

  function post(action, cb){
    fetch('/api/action', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(action)})
      .then(function(r){ return r.json().then(function(d){ return {ok:r.ok, body:d}; }); })
      .then(cb).catch(function(e){ cb({ok:false, body:{reason:String(e)}}); });
  }

  document.querySelectorAll('[data-live-pill]').forEach(function(pill){
    var dept = pill.getAttribute('data-live-pill');
    var card = pill.closest('a.card') || pill.closest('.card');
    if (!card || card.querySelector('[data-run-btn]')) return;
    var btn = document.createElement('button');
    btn.textContent = 'Run now';
    btn.setAttribute('data-run-btn', dept);
    btn.addEventListener('click', function(ev){
      ev.preventDefault(); ev.stopPropagation();
      btn.disabled = true; btn.textContent = 'starting…';
      post({action:'run', department: dept}, function(res){
        btn.textContent = res.ok ? 'started' : 'error';
        setTimeout(function(){ btn.disabled = false; btn.textContent = 'Run now'; }, 4000);
      });
    });
    (pill.parentNode || card).appendChild(btn);
  });

  var panel = document.createElement('div');
  panel.className = 'approvals-panel';
  panel.id = 'approvals-panel';
  panel.tabIndex = -1;
  panel.innerHTML = '<div class="aptitle">Pending approvals</div><div data-approvals-list>loading…</div>';
  document.body.appendChild(panel);

  function renderApprovals(items){
    var list = panel.querySelector('[data-approvals-list]');
    if (!items || !items.length){ list.textContent = '(none pending — nothing with an external effect is waiting on you)'; return; }
    list.innerHTML = '';
    function el(cls, text){ var d=document.createElement('div'); d.className=cls; d.textContent=text||''; return d; }
    items.forEach(function(a){
      var card = document.createElement('div');
      card.className = 'apcard';
      // textContent, never innerHTML, on approval fields — a crafted approval JSON must not run script.
      card.appendChild(el('apclass', a.class));
      card.appendChild(el('apsummary', a.summary));
      card.appendChild(el('apeffect', a.effect));
      // One-click cards (internal-only executors) need no phrase; external effects show it.
      var input = null;
      if(a.one_click){
        card.appendChild(el('apphrase','one-click: builds files on the VPS only, nothing leaves'));
      } else {
        // Show the exact phrase to type — the friction is deliberate typing, not secrecy.
        if(a.phrase){ var ph=el('apphrase',''); var lbl=document.createElement('span'); lbl.textContent='To approve, type: '; ph.appendChild(lbl); var code=document.createElement('code'); code.textContent=a.phrase; ph.appendChild(code); card.appendChild(ph); }
        input = document.createElement('input');
        input.type = 'text'; input.placeholder = a.phrase ? ('type: '+a.phrase) : 'type the exact phrase to approve';
        card.appendChild(input);
      }
      var row = document.createElement('div');
      row.innerHTML = '<button data-approve>Approve</button><button data-reject>Reject</button><span data-msg></span>';
      card.appendChild(row);
      var msg = card.querySelector('[data-msg]');
      card.querySelector('[data-approve]').addEventListener('click', function(ev){
        ev.stopPropagation();
        post({action:'approve_external', id:a.id, phrase: input ? input.value : ''}, function(res){
          if(!res.ok){ msg.textContent = (res.body && res.body.reason) || 'error'; return; }
          var ex = res.body && res.body.executed;
          msg.textContent = ex && ex.status==='ok' ? '✓ approved & executed' : ex && ex.status && ex.status!=='none' ? ('approved — executor '+ex.status+': '+(ex.detail||'')) : 'approved';
          if(!ex || ex.status==='ok' || ex.status==='none') setTimeout(function(){ card.remove(); }, ex && ex.status==='ok' ? 2500 : 0);
        });
      });
      card.querySelector('[data-reject]').addEventListener('click', function(ev){
        ev.stopPropagation();
        post({action:'reject_external', id:a.id}, function(res){
          msg.textContent = res.ok ? 'rejected' : (res.body && res.body.reason) || 'error';
          if (res.ok) card.remove();
        });
      });
      list.appendChild(card);
    });
  }

  function loadApprovals(){
    fetch('/api/approvals').then(function(r){ return r.json(); }).then(renderApprovals)
      .catch(function(){ panel.querySelector('[data-approvals-list]').textContent = '(unavailable)'; });
  }
  loadApprovals(); setInterval(loadApprovals, 15000);
  window.addEventListener('hashchange', function(){ if (location.hash === '#approvals-panel') panel.focus(); });
})();
</script>
"""


def build_status(state_root: Path, cron_paths: dict[str, Path], approvals_dir: Path | None = None) -> dict:
    """Pure snapshot of department receipts + cron jobs; testable without a server."""
    departments = {}
    for dept in console.DEPARTMENTS:
        receipt = console.read_json(state_root / dept / "outbox" / "receipt.json") or {}
        state, label = console.dept_status(receipt)
        departments[dept] = {
            "state": state,
            "label": label,
            "finished_at": receipt.get("finished_at", ""),
        }
    crons = []
    for profile, path in cron_paths.items():
        data = console.read_json(path) or {}
        for job in data.get("jobs", data if isinstance(data, list) else []):
            if "founder-os" not in str(job.get("name", "")):
                continue
            crons.append(
                {
                    "profile": profile,
                    "name": job.get("name"),
                    "schedule": job.get("schedule_display") or job.get("schedule"),
                    "last_status": job.get("last_status"),
                    "last_run_at": job.get("last_run_at"),
                    "next_run_at": job.get("next_run_at"),
                    "paused": bool(job.get("paused_at")),
                }
            )
    pending_approvals = 0
    if approvals_dir is not None:
        pending_approvals = len(list((approvals_dir / "pending").glob("*.json"))) if (approvals_dir / "pending").is_dir() else 0
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "departments": departments,
        "crons": crons,
        "pending_approvals": pending_approvals,
    }


def _log_action(payload: dict, result: dict) -> None:
    """Append one action-log line. Phrase text is never stored, only its sha256 prefix."""
    safe_payload = dict(payload)
    if "phrase" in safe_payload:
        safe_payload["phrase"] = "sha256:" + hashlib.sha256(safe_payload["phrase"].encode()).hexdigest()[:12]
    line = json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "action": safe_payload,
        "result": result,
    })
    try:
        ACTIONS_LOG.parent.mkdir(parents=True, exist_ok=True)
        if ACTIONS_LOG.exists() and ACTIONS_LOG.stat().st_size > ACTIONS_LOG_CAP:
            lines = ACTIONS_LOG.read_text(encoding="utf-8").splitlines()[-ACTIONS_LOG_KEEP_LINES:]
            ACTIONS_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with ACTIONS_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass  # ponytail: logging is best-effort, never blocks the action itself


def _bare_filename(name: str) -> bool:
    return isinstance(name, str) and bool(name) and len(name) < 200 and "/" not in name and ".." not in name


def handle_action(payload: dict, paths: dict[str, Path]) -> tuple[int, dict]:
    """Pure routing logic for POST /api/action. paths: repo, state_root, approvals_root."""
    if not isinstance(payload, dict):
        return 400, {"ok": False, "reason": "payload must be a JSON object"}
    action = payload.get("action")

    if action == "run":
        dept = payload.get("department")
        if not isinstance(dept, str) or dept not in console.DEPARTMENTS:
            return 400, {"ok": False, "reason": "unknown department"}
        wrapper_log = paths["state_root"] / dept / "wrapper.log"
        wrapper_log.parent.mkdir(parents=True, exist_ok=True)
        with wrapper_log.open("ab") as log:
            subprocess.Popen(
                ["scripts/runtime/deptctl", "run", dept],
                cwd=paths["repo"], stdout=log, stderr=log, start_new_session=True,
            )
        return 200, {"ok": True, "started": dept}

    if action == "cron":
        op = payload.get("op")
        job_id = payload.get("job_id", "")
        if op not in ("pause", "resume") or not isinstance(job_id, str) or not CRON_JOB_ID_RE.match(job_id):
            return 400, {"ok": False, "reason": "invalid cron op or job_id"}
        try:
            result = subprocess.run(["hermes", "cron", op, job_id], capture_output=True, text=True, timeout=20)
            out = (result.stdout + result.stderr)[-200:]
            return 200, {"ok": result.returncode == 0, "rc": result.returncode, "output": out}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 200, {"ok": False, "reason": str(exc)}

    if action == "memory":
        op = payload.get("op")
        name = payload.get("file", "")
        if op not in ("approve", "reject") or not _bare_filename(name) or not name.endswith(".md"):
            return 400, {"ok": False, "reason": "invalid memory op or file"}
        src = paths["state_root"] / "memory" / "inbox" / name
        if not src.is_file():
            return 400, {"ok": False, "reason": "file not found"}
        if op == "reject":
            src.unlink()
            return 200, {"ok": True, "rejected": name}
        dest_dir = paths["state_root"] / "memory" / "curated-pending"
        dest_dir.mkdir(parents=True, exist_ok=True)
        src.rename(dest_dir / name)
        return 200, {"ok": True, "approved": name}

    if action in ("approve_external", "reject_external"):
        approvals_id = payload.get("id", "")
        if not _bare_filename(approvals_id):
            return 400, {"ok": False, "reason": "invalid id"}
        src = paths["approvals_root"] / "pending" / f"{approvals_id}.json"
        record = console.read_json(src)
        if not record:
            return 400, {"ok": False, "reason": "no such pending approval"}

        if action == "reject_external":
            dest_dir = paths["approvals_root"] / "rejected"
            dest_dir.mkdir(parents=True, exist_ok=True)
            src.rename(dest_dir / f"{approvals_id}.json")
            return 200, {"ok": True, "rejected": approvals_id}

        phrase = payload.get("phrase", "")
        required = str(record.get("phrase", "")).strip()
        # One-click path: only for records that opt in AND whose executor is internal-only
        # (files on this host). Everything external keeps the typed-phrase gate.
        one_click = record.get("one_click") is True and record.get("executor", "") in INTERNAL_EXECUTORS
        if not one_click:
            # A record without a phrase must never be approvable — the typed phrase IS the gate.
            if not required or not isinstance(phrase, str) or phrase.strip() != required:
                return 403, {"ok": False, "reason": "phrase mismatch"}
        record["approved_at"] = datetime.now(timezone.utc).isoformat()
        dest_dir = paths["approvals_root"] / "approved"
        dest_dir.mkdir(parents=True, exist_ok=True)
        (dest_dir / f"{approvals_id}.json").write_text(json.dumps(record), encoding="utf-8")
        src.unlink()
        # The typed phrase IS the authorization: run the registered executor now, behind the gate.
        ran = run_executor(record.get("executor", ""), paths["repo"])
        return 200, {"ok": True, "approved": approvals_id, "executed": ran}

    return 400, {"ok": False, "reason": "unknown action"}


# Executors an approval may trigger must live in scripts/vps/ and be on this allowlist.
APPROVAL_EXECUTORS = {
    "scripts/vps/founder-os-outlook-draft-write-proof.sh",
    "scripts/vps/founder-os-career-apply-package.sh",
}
# Subset whose ONLY effect is files on this host — one-click approvable (no typed
# phrase). Anything that reaches the outside world must never be listed here.
INTERNAL_EXECUTORS = {"scripts/vps/founder-os-career-apply-package.sh"}


def run_executor(rel: str, repo: Path) -> dict:
    """Run an allowlisted executor script after its approval gate passed. Never raises into the handler."""
    if not rel:
        return {"status": "none", "detail": "no executor registered"}
    if rel not in APPROVAL_EXECUTORS:
        return {"status": "refused", "detail": f"executor not allowlisted: {rel}"}
    script = (repo / rel).resolve()
    if repo.resolve() not in script.parents or not script.is_file():
        return {"status": "refused", "detail": "executor missing or outside repo"}
    try:
        # 420s: executors may run a one-step department model call (career-cv).
        result = subprocess.run(["bash", str(script)], cwd=repo, capture_output=True, text=True, timeout=420)
        tail = (result.stdout + result.stderr).strip()[-400:]
        return {"status": "ok" if result.returncode == 0 else "failed", "rc": result.returncode, "detail": tail}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "error", "detail": type(exc).__name__}


def _pending_approvals(approvals_root: Path) -> list[dict]:
    pending_dir = approvals_root / "pending"
    if not pending_dir.is_dir():
        return []
    items = []
    for path in sorted(pending_dir.glob("*.json")):
        record = console.read_json(path)
        if record:
            items.append(record)
    return items


# Terra Deck (live mode only): clock + ticker header, system feed, Ask-Terra box.
NAVE_DECK_JS = """
<script>(function(){
  var css=document.createElement('style');
  css.textContent='.deck{position:sticky;top:0;z-index:8;background:#0d0f14ee;backdrop-filter:blur(6px);border-bottom:1px solid #232838;padding:13px 20px;display:flex;align-items:center;gap:20px;font-size:14px;color:#9aa3b8}.deck .nv{font-weight:800;letter-spacing:.18em;color:#4d8eff}.deck .clk{font-variant-numeric:tabular-nums;color:#d7dae0}.deck .tick{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#8b93a7;font-variant-numeric:tabular-nums}'
    +'.askbox{margin:20px 0;background:#12141c;border:1px solid #242938;border-radius:14px;padding:20px}'
    +'.askbox .aktitle{color:#fff;font-size:19px;font-weight:700}'
    +'.askbox .akrow{margin-top:8px;display:flex;gap:8px;flex-wrap:wrap}'
    +'.askbox input{flex:1;min-width:220px;min-height:44px;background:#171a24;border:1px solid #242938;border-radius:10px;padding:11px 14px;color:#e6e9f0;font-size:16px;transition:border-color 160ms cubic-bezier(.2,.8,.2,1)}'
    +'.askbox input:hover{border-color:#39415a}'
    +'.askbox input:focus-visible{outline:2px solid #4d8eff;outline-offset:2px}'
    +'.askbox button{border-radius:10px;padding:11px 18px;min-height:44px;cursor:pointer;font-size:15px;transition:border-color 160ms cubic-bezier(.2,.8,.2,1),background-color 160ms cubic-bezier(.2,.8,.2,1),opacity 160ms cubic-bezier(.2,.8,.2,1)}'
    +'.askbox button:focus-visible{outline:2px solid #4d8eff;outline-offset:2px}'
    +'#nvgo{background:#1c2c4d;border:1px solid #4d8eff;color:#fff}'
    +'#nvgo:hover{background:#22355c}'
    +'#nvnew{background:transparent;border:1px solid #232838;color:#9aa3b8}'
    +'#nvnew:hover{border-color:#4d8eff;color:#d7dae0}'
    +'.askans{margin-top:14px;font-size:16px;line-height:1.6;color:#e6e9f0;white-space:pre-wrap;border-left:2px solid #4d8eff;padding-left:12px;display:none}'
    +'.feedp{margin:20px 0;background:#12141c;border:1px solid #242938;border-radius:14px;padding:20px;max-height:320px;overflow-y:auto}'
    +'.feedp .fptitle{color:#fff;font-size:19px;font-weight:700}'
    +'.feedp .fe{font-size:14px;padding:8px 0;color:#9aa3b8;border-bottom:1px solid #232838}'
    +'.feedp .fe:last-child{border-bottom:0}'
    +'.feedp .fe b{color:#79b8ff;font-weight:500;font-variant-numeric:tabular-nums}'
    +'.feedp .fe .fedate{color:#565e70}'
    +'#nvmic{background:transparent;border:1px solid #232838;color:#9aa3b8}'
    +'#nvmic:hover{border-color:#4d8eff;color:#d7dae0}'
    +'#nvmic.on{background:#331416;border-color:#f87171;color:#f87171}'
    +'#nvfull{background:transparent;border:1px solid #232838;color:#9aa3b8;border-radius:8px;min-height:32px;padding:4px 12px;cursor:pointer;font-size:13px}'
    +'#nvfull:hover{border-color:#4d8eff;color:#d7dae0}'
    /* Terra presence mode: full-screen operator overlay */
    +'.nvov{position:fixed;inset:0;z-index:60;background:radial-gradient(ellipse 70% 55% at 50% 35%,#131a2e 0%,#0a0c12 75%);display:none;flex-direction:column;align-items:center;justify-content:center;gap:28px;padding:32px}'
    +'.nvov.on{display:flex}'
    +'.nvov .nvring{position:relative;width:180px;height:180px}'
    +'.nvov .nvring svg{width:100%;height:100%;transform:rotate(-90deg)}'
    +'.nvov .nvring .bg{fill:none;stroke:#242938;stroke-width:5}'
    +'.nvov .nvring .fg{fill:none;stroke:#5a9bff;stroke-width:5;stroke-linecap:round;transition:stroke-dashoffset 600ms cubic-bezier(.2,.8,.2,1)}'
    +'.nvov .nvcore{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#e6e9f0}'
    +'.nvov .nvcore .nvok{font-size:32px;font-weight:700;font-variant-numeric:tabular-nums}'
    +'.nvov .nvcore .nvoklabel{font-size:13px;color:#6b7385;text-transform:uppercase;letter-spacing:.08em}'
    +'.nvov.thinking .nvring{animation:nvpulse 1.6s ease-in-out infinite}'
    +'@keyframes nvpulse{0%,100%{filter:drop-shadow(0 0 6px rgba(90,155,255,.25))}50%{filter:drop-shadow(0 0 22px rgba(90,155,255,.6))}}'
    +'.nvov .nvclock{font-size:64px;font-weight:700;color:#fff;font-variant-numeric:tabular-nums;line-height:1}'
    +'.nvov .nvdate{font-size:16px;color:#9aa3b8;margin-top:6px}'
    +'.nvov .nvaskrow{display:flex;gap:10px;width:100%;max-width:560px}'
    +'.nvov input{flex:1;min-height:52px;background:#12141ccc;border:1px solid #2b3350;border-radius:14px;padding:14px 18px;color:#e6e9f0;font-size:19px}'
    +'.nvov input:focus-visible{outline:2px solid #4d8eff;outline-offset:2px}'
    +'.nvov .nvanswer{max-width:640px;width:100%;font-size:19px;line-height:1.6;color:#e6e9f0;white-space:pre-wrap;border-left:2px solid #4d8eff;padding-left:16px;max-height:32vh;overflow-y:auto;display:none}'
    +'.nvov .nvhint{font-size:13px;color:#565e70}'
    +'.nvov .nvclose{position:absolute;top:18px;right:18px;width:44px;height:44px;border-radius:10px;background:transparent;border:1px solid #232838;color:#9aa3b8;font-size:18px;cursor:pointer}'
    +'.nvov .nvclose:hover{border-color:#4d8eff;color:#fff}'
    +'@media (prefers-reduced-motion:reduce){.askbox input,.askbox button{transition:none}.nvov.thinking .nvring{animation:none}}';
  document.head.appendChild(css);
  var main=document.querySelector('main'); if(!main) return;
  var deck=document.createElement('div'); deck.className='deck';
  deck.innerHTML='<span class="nv">TERRA</span><span class="clk" id="nvclk"></span><span class="tick" id="nvtick">…</span><button id="nvfull" title="Terra presence mode">◉ Terra</button>';
  main.prepend(deck);
  setInterval(function(){var d=new Date();document.getElementById('nvclk').textContent=d.toLocaleTimeString([], {hour12:false})+' · '+d.toDateString();},1000);
  function tickerLink(href, text){ return '<a href="' + href + '" style="color:inherit;text-decoration:none;border-bottom:1px dotted #565e70">' + text + '</a>'; }
  function ticker(){fetch('/api/status').then(function(r){return r.json()}).then(function(st){
    var ok=0,tot=0;Object.keys(st.departments||{}).forEach(function(d){tot++;if(st.departments[d].state==='ok')ok++;});
    document.getElementById('nvtick').innerHTML=
      tickerLink('#overview', ok+'/'+tot+' departments healthy') + ' · ' +
      tickerLink('#schedule', (st.crons||[]).length+' scheduled lanes') + ' · ' +
      tickerLink('#approvals-panel', (st.pending_approvals||0)+' approvals waiting');
  }).catch(function(){});}
  ticker(); setInterval(ticker,20000);
  var ov=document.querySelector('section');
  var ask=document.createElement('div'); ask.className='askbox';
  ask.innerHTML='<span class="aktitle">Ask Terra</span><div class="akrow"><input id="nvq" placeholder="Ask the company anything…" maxlength="500"><button id="nvgo">Ask</button><button id="nvnew">What\\u2019s new?</button><button id="nvmic" title="Speak your question">🎤 Speak</button></div><div class="askans" id="nvans"></div>';
  if(ov) ov.prepend(ask);
  // Voice out: Web Speech API SpeechSynthesis — native browser, runs on the Mac, no server, no key.
  var voiceOn=true, SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  function speak(text){ if(!voiceOn||!window.speechSynthesis) return; try{ var u=new SpeechSynthesisUtterance(text.slice(0,600)); u.rate=1.05; u.pitch=1; window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);}catch(e){} }
  function doAsk(q){var a=document.getElementById('nvans');a.style.display='block';a.textContent='Terra is thinking…';
    fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})})
      .then(function(r){return r.json()}).then(function(j){var ans=j.ok?j.answer:('(no answer: '+(j.reason||'')+')');a.textContent=ans;if(j.ok)speak(ans);})
      .catch(function(){a.textContent='(ask failed — is the tunnel up?)';});}
  document.getElementById('nvgo').onclick=function(){var q=document.getElementById('nvq').value.trim();if(q)doAsk(q);};
  document.getElementById('nvq').addEventListener('keydown',function(e){if(e.key==='Enter'&&this.value.trim())doAsk(this.value.trim());});
  document.getElementById('nvnew').onclick=function(){doAsk('What is new since yesterday? Biggest change, any risks, anything waiting on me.');};
  // Voice in: one-shot dictation into the ask box.
  var micBtn=document.getElementById('nvmic');
  if(SR){ micBtn.onclick=function(){ var rec=new SR(); rec.lang='en-US'; rec.interimResults=false; rec.maxAlternatives=1;
      micBtn.classList.add('on'); micBtn.textContent='🎤 Listening…';
      rec.onresult=function(ev){ var t=ev.results[0][0].transcript.trim(); document.getElementById('nvq').value=t; if(t) doAsk(t); };
      rec.onerror=function(){}; rec.onend=function(){ micBtn.classList.remove('on'); micBtn.textContent='🎤 Speak'; };
      try{ rec.start(); }catch(e){ micBtn.classList.remove('on'); micBtn.textContent='🎤 Speak'; } }; }
  else { micBtn.disabled=true; micBtn.title='Speech recognition needs Chrome/Safari'; micBtn.textContent='🎤 n/a'; }
  // Terra presence mode: full-screen operator overlay (clock + health ring + ask).
  var ov=document.createElement('div'); ov.className='nvov'; ov.id='nvov';
  var CIRC=2*Math.PI*84;
  ov.innerHTML='<button class="nvclose" id="nvovclose" title="Close (Esc)">✕</button>'
    +'<div class="nvring"><svg viewBox="0 0 180 180"><circle class="bg" cx="90" cy="90" r="84"/>'
    +'<circle class="fg" id="nvovring" cx="90" cy="90" r="84" stroke-dasharray="'+CIRC+'" stroke-dashoffset="'+CIRC+'"/></svg>'
    +'<div class="nvcore"><span class="nvok" id="nvovok">–/–</span><span class="nvoklabel">healthy</span></div></div>'
    +'<div style="text-align:center"><div class="nvclock" id="nvovclk"></div><div class="nvdate" id="nvovdate"></div></div>'
    +'<div class="nvaskrow"><input id="nvovq" placeholder="Ask Terra anything…" maxlength="500"></div>'
    +'<div class="nvanswer" id="nvovans"></div>'
    +'<span class="nvhint">Enter to ask · Esc to close</span>';
  document.body.appendChild(ov);
  function ovClock(){ var d=new Date();
    var el=document.getElementById('nvovclk'); if(el) el.textContent=d.toLocaleTimeString([], {hour12:false});
    var de=document.getElementById('nvovdate'); if(de) de.textContent=d.toDateString(); }
  setInterval(ovClock,1000); ovClock();
  function ovRing(){ fetch('/api/status').then(function(r){return r.json()}).then(function(st){
      var ok=0,tot=0;Object.keys(st.departments||{}).forEach(function(d){tot++;if(st.departments[d].state==='ok')ok++;});
      var okEl=document.getElementById('nvovok'); if(okEl) okEl.textContent=ok+'/'+tot;
      var ring=document.getElementById('nvovring');
      if(ring&&tot) ring.style.strokeDashoffset=String(CIRC*(1-ok/tot));
    }).catch(function(){}); }
  function ovOpen(){ ov.classList.add('on'); ovRing(); var q=document.getElementById('nvovq'); if(q) q.focus(); }
  function ovClose(){ ov.classList.remove('on'); }
  document.getElementById('nvfull').onclick=ovOpen;
  document.getElementById('nvovclose').onclick=ovClose;
  document.addEventListener('keydown',function(e){ if(e.key==='Escape') ovClose(); });
  document.getElementById('nvovq').addEventListener('keydown',function(e){
    if(e.key!=='Enter'||!this.value.trim()) return;
    var q=this.value.trim(), ans=document.getElementById('nvovans');
    ans.style.display='block'; ans.textContent='Terra is thinking…'; ov.classList.add('thinking');
    fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})})
      .then(function(r){return r.json()}).then(function(j){ ov.classList.remove('thinking');
        var t=j.ok?j.answer:('(no answer: '+(j.reason||'')+')'); ans.textContent=t; if(j.ok)speak(t); })
      .catch(function(){ ov.classList.remove('thinking'); ans.textContent='(ask failed)'; });
  });
  var feed=document.createElement('div'); feed.className='feedp'; feed.innerHTML='<span class="fptitle">System feed</span><div id="nvfeed" style="margin-top:6px">loading…</div>';
  if(ov) ov.appendChild(feed);
  function loadFeed(){fetch('/api/feed').then(function(r){return r.json()}).then(function(ev){
    document.getElementById('nvfeed').innerHTML=ev.map(function(e){
      var text=e.text.replace(/[<>]/g,'');
      if (e.dept) text='<a href="#dept-'+e.dept+'" style="color:inherit">'+text+'</a>';
      return '<div class="fe"><b>'+(e.ts||'').slice(11,19)+'</b> '+text+' <span class="fedate">'+(e.ts||'').slice(0,10)+'</span></div>';
    }).join('')||'<div class="fe">(quiet — no department runs or operator actions yet today)</div>';
  }).catch(function(){});}
  loadFeed(); setInterval(loadFeed,30000);
})();</script>
"""


def build_feed(state_root: Path, actions_log: Path, limit: int = 30) -> list[dict]:
    """Merged company event feed: department runs + operator actions, newest first."""
    events = []
    for receipt_path in state_root.glob("*/outbox/receipt.json"):
        r = console.read_json(receipt_path) or {}
        if r.get("finished_at"):
            backend = (r.get("steps") or [{}])[-1].get("backend", "")
            dept = receipt_path.parent.parent.name
            events.append({"ts": r["finished_at"], "kind": "run", "dept": dept,
                           "text": f"{dept} reported ({backend})"})
    if actions_log.exists():
        for line in actions_log.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
            try:
                entry = json.loads(line)
                events.append({"ts": entry.get("ts", ""), "kind": "action", "dept": "",
                               "text": f"operator: {entry.get('action', {}).get('action', '?')}"})
            except json.JSONDecodeError:
                continue
    return sorted(events, key=lambda e: e["ts"], reverse=True)[:limit]


def run_ask(question: str) -> tuple[int, dict]:
    if not question or len(question) > 500:
        return 400, {"ok": False, "reason": "question must be 1-500 chars"}
    try:
        result = subprocess.run(
            [str(console.REPO / "scripts" / "runtime" / "deptctl"), "ask", question],
            capture_output=True, text=True, timeout=180, cwd=console.REPO,
        )
        answer = result.stdout.strip()
        return (200, {"ok": True, "answer": answer}) if result.returncode == 0 and answer else \
               (200, {"ok": False, "reason": (answer or result.stderr.strip())[-300:] or "no answer"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 200, {"ok": False, "reason": f"ask failed: {type(exc).__name__}"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (stdlib API name)
        if self.path.split("?")[0] == "/api/feed":
            body = json.dumps(build_feed(console.STATE_ROOT, console.STATE_ROOT / "console" / "actions.log")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.split("?")[0] == "/api/status":
            status = build_status(console.STATE_ROOT, console.HERMES_CRON_STORES, APPROVALS_ROOT)
            status["outcomes"] = console.applications.outcome_counts()
            try:
                timers = subprocess.run(
                    ["systemctl", "--user", "list-timers", "--no-pager"],
                    capture_output=True, text=True, timeout=5,
                ).stdout
                status["timers"] = [l for l in timers.splitlines() if "founder-os" in l]
            except (OSError, subprocess.TimeoutExpired):
                status["timers"] = []
            body = json.dumps(status).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path.split("?")[0] == "/api/approvals":
            body = json.dumps(_pending_approvals(APPROVALS_ROOT)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/":
            if not INDEX.exists():
                console.build_console()
            html = INDEX.read_bytes().decode("utf-8")
            html = html.replace("</body>", LIVE_ACTIONS_JS + NAVE_DECK_JS + "</body>")
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            body = b"not found"
            self.send_response(404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _content_length(self) -> int:
        try:
            return int(self.headers.get("Content-Length", 0))
        except (TypeError, ValueError):
            return 0

    def do_POST(self) -> None:  # noqa: N802 (stdlib API name)
        if self.path.split("?")[0] == "/api/ask":
            length = self._content_length()
            try:
                payload = json.loads(self.rfile.read(length) if length else b"{}")
            except json.JSONDecodeError:
                payload = {}
            status_code, result = run_ask(str(payload.get("question", "")).strip())
            body = json.dumps(result).encode()
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.split("?")[0] != "/api/action":
            body = b"not found"
            self.send_response(404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        length = self._content_length()
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {}
        paths = {"repo": console.REPO, "state_root": console.STATE_ROOT, "approvals_root": APPROVALS_ROOT}
        status_code, result = handle_action(payload, paths)
        _log_action(payload, result)
        body = json.dumps(result).encode()
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # quiet by default
        pass


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"live console on http://127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
