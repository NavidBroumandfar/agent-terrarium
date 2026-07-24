"""Agent Terrarium console 2.0: the company in one private, self-contained HTML app.

Sidebar navigation with hash routing (vanilla JS, no external assets): overview,
one page per department (pipeline, latest report, run history, how-to), email
ops, org memory (curated notes + inbox proposals + backlinks), schedule, help.

Reads department receipts/outboxes/history, email-worker tick receipts, brain
budget ledgers, org-memory, Hermes cron stores, and host health. Writes
.runtime/departments/console/index.html. Read-only inputs, never served
publicly — the file travels only over scp.
"""

from __future__ import annotations

import glob as globmod
import html
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import applications

REPO = Path(__file__).resolve().parents[2]
STATE_ROOT = REPO / ".runtime" / "departments"
ORG_MEMORY = REPO / "org-memory"
CONFIG_DIR = Path(__file__).resolve().parent / "configs"
# Both feeds live outside the repo on the deployment host. If a repo-local copy
# exists (written by scripts/demo/seed_demo.py) it wins, so the console renders
# populated from a clean clone and never reads a developer's own home directory.
_DEMO_EMAIL_RECEIPTS = REPO / ".runtime" / "email" / "receipts"
EMAIL_RECEIPTS_GLOB = (
    str(_DEMO_EMAIL_RECEIPTS / "*tick*.json")
    if _DEMO_EMAIL_RECEIPTS.is_dir()
    else "/opt/deploy-root/data/runtime/email/outlook-24x7-no-send-worker/receipts/*tick*.json"
)
_DEMO_CRON = REPO / ".runtime" / "hermes"
HERMES_CRON_STORES = (
    {"primary": _DEMO_CRON / "primary-jobs.json", "secondary": _DEMO_CRON / "secondary-jobs.json"}
    if _DEMO_CRON.is_dir()
    else {
        "primary": Path.home() / ".hermes" / "cron" / "jobs.json",
        "secondary": Path.home() / ".hermes" / "profiles" / "secondary" / "cron" / "jobs.json",
    }
)
DEPARTMENTS = {
    "ceo": ("CEO office", "Weekly operating brief from real runtime data.", "auto: Mon 08:00 → Telegram"),
    "career": ("Career", "Scans public job feeds, ranks against the profile, plans applications.", "auto: Mon 08:30 → Telegram"),
    "career-cv": ("CV tailor", "Tailors the master CV to one pasted job description, ATS/AI-ready.", "manual, on demand"),
    "marketing": ("Marketing", "Turns real building work into LinkedIn drafts via Signal Engine strategy.", "auto: Thu 08:00 → Telegram"),
    "platform-ops": ("Platform Ops", "Daily VPS runtime digest: timers, disk, public surface, wrapper logs.", "auto: daily 08:15 → Telegram"),
    "engineering": ("Engineering", "Weekly repo digest: shipped work, doc drift, open loops.", "auto: Mon 09:00 → Telegram"),
    "qa": ("QA", "Weekly audit of the suite, receipts, and cross-department consistency.", "auto: Fri 09:00 → Telegram"),
    "finance": ("Finance", "Weekly spend ledger: budgets, api burn, cost per report.", "auto: Tue 08:00 → Telegram"),
    "cybersecurity": ("Cybersecurity", "Weekly invariant audit: gitignore, public routes, secret scan.", "auto: Wed 08:00 → Telegram"),
    "research-intel": ("Research Intel", "Weekly external scan: agent-market signals for marketing + career.", "auto: Wed 09:00 → Telegram"),
    "website": ("Website", "Weekly review package for example.com: exact copy, preview steps; prod stays human.", "auto: Thu 09:00 → Telegram"),
    "documentation": ("Documentation", "Weekly docs-drift review: exact old→new line fixes, note proposals.", "auto: Sat 09:00 → Telegram"),
    "legal-compliance": ("Legal & Compliance", "Monthly review of external-action approvals vs gates.", "auto: 1st of month 10:00 → Telegram"),
}
HISTORY_LIMIT = 8

# One muted glyph per department card — single-path outline icons, currentColor, no fills.
# ponytail: hand-picked unicode/SVG per dept rather than an icon library; 13 fixed depts, never grows dynamically.
DEPARTMENT_GLYPHS = {
    "ceo": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M2 13V7l3-2 3 2 3-2 3 2v6H2Z"/><path d="M5 13V9h2v4M9 13V9h2v4"/></svg>',
    "career": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="2" y="5" width="12" height="8" rx="1"/><path d="M6 5V3.5A1.5 1.5 0 0 1 7.5 2h1A1.5 1.5 0 0 1 10 3.5V5"/></svg>',
    "career-cv": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M4 2h6l2 2v10H4V2Z"/><path d="M6 6h4M6 8.5h4M6 11h2.5"/></svg>',
    "marketing": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M2 6.5h3L9 3v10L5 9.5H2v-3Z"/><path d="M11.5 5.5a3.5 3.5 0 0 1 0 5"/></svg>',
    "platform-ops": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="8" cy="8" r="2"/><path d="M8 2v2M8 12v2M2 8h2M12 8h2M3.8 3.8l1.4 1.4M10.8 10.8l1.4 1.4M12.2 3.8l-1.4 1.4M5.2 10.8l-1.4 1.4"/></svg>',
    "engineering": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M5.5 4 2 8l3.5 4M10.5 4 14 8l-3.5 4M9 3l-2 10"/></svg>',
    "qa": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 2 3 4v4c0 3 2 5 5 6 3-1 5-3 5-6V4L8 2Z"/><path d="M5.7 8l1.6 1.6 3-3.2"/></svg>',
    "finance": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 2v12M11 4.8c0-1-1.3-1.8-3-1.8s-3 .9-3 2 1.3 1.6 3 1.8c1.7.2 3 .8 3 1.9s-1.3 2-3 2-3-.8-3-1.8"/></svg>',
    "cybersecurity": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 2 3 4v4c0 3 2 5 5 6 3-1 5-3 5-6V4L8 2Z"/></svg>',
    "research-intel": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="7" cy="7" r="4.2"/><path d="m13 13-2.6-2.6"/></svg>',
    "website": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="8" cy="8" r="6"/><path d="M2 8h12M8 2c1.7 1.8 2.6 3.9 2.6 6S9.7 12.2 8 14c-1.7-1.8-2.6-3.9-2.6-6S6.3 3.8 8 2Z"/></svg>',
    "documentation": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M4 2h6l2 2v10H4V2Z"/><path d="M6 6.5h4M6 9h4M6 11.5h2.5"/></svg>',
    "legal-compliance": '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 2v2M8 4 4 5.5v3c0 2.2 1.6 3.7 4 4.5 2.4-.8 4-2.3 4-4.5v-3L8 4Z"/><path d="M6.2 8.3 7.6 9.7l2.2-2.6"/></svg>',
}

# Route → semantic color, matched to design-language.md's ok/warn/muted vocabulary (no new hues).
ROUTE_COLORS = {"cli": "#4ade80", "api": "#fbbf24", "local": "#9aa3b8"}
ROUTE_LABELS = {"cli": "subscription CLI (free)", "api": "capped API ($ metered)", "local": "local model (free, on-host)"}

# Served by live.py (Stage 7a): polls /api/status and refreshes overview cards.
# Under file:// the fetch throws and the page stays a static snapshot.
LIVE_JS = """
(function(){
  if (!location.protocol.startsWith('http')) return;
  var badge = document.createElement('div');
  badge.style.cssText='position:fixed;top:12px;right:16px;font-size:13px;color:#9aa3b8;z-index:9';
  document.body.appendChild(badge);
  function ago(iso){ if(!iso) return '—'; var s=(Date.now()-new Date(iso))/1e3;
    return s<90?Math.round(s)+'s ago':s<5400?Math.round(s/60)+'m ago':Math.round(s/3600)+'h ago'; }
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion:reduce)').matches;
  function countTo(el, to){ if(!el) return; var from=parseInt(el.textContent,10);
    if(reduce||isNaN(from)||from===to){ el.textContent=to; return; }
    var start=null; function frame(t){ if(!start)start=t; var k=Math.min(1,(t-start)/500);
      el.textContent=Math.round(from+(to-from)*(k*(2-k))); if(k<1)requestAnimationFrame(frame); }
    requestAnimationFrame(frame); }
  function tick(){
    fetch('/api/status').then(function(r){return r.json();}).then(function(st){
      badge.textContent='live · updated '+ago(st.generated_at);
      var healthy=0, total=0, latest=null;
      Object.keys(st.departments||{}).forEach(function(d){
        var v=st.departments[d]; total++;
        if(v.state==='ok') healthy++;
        if(v.finished_at && (!latest || v.finished_at>latest)) latest=v.finished_at;
        var pill=document.querySelector('[data-live-pill="'+d+'"]');
        if(pill){ pill.textContent=v.label; pill.className='pill p-'+v.state; }
        var last=document.querySelector('[data-live-last="'+d+'"]');
        if(last){ last.textContent=ago(v.finished_at); }
        var dot=document.querySelector('[data-live-dot="'+d+'"]');
        if(dot){ dot.className='dot d-'+v.state; }
      });
      var healthyTile=document.querySelector('[data-pulse="healthy"]');
      if(healthyTile) healthyTile.textContent=healthy+'/'+total;
      var ageTile=document.querySelector('[data-pulse="age"]');
      if(ageTile) ageTile.textContent=latest?ago(latest):'—';
      var apTile=document.querySelector('[data-pulse="approvals"]');
      if(apTile && typeof st.pending_approvals==='number') countTo(apTile, st.pending_approvals);
      var waitAp=document.querySelector('[data-wait="approvals"]');
      if(waitAp && typeof st.pending_approvals==='number') countTo(waitAp, st.pending_approvals);
      if(st.outcomes){
        var appsTile=document.querySelector('[data-pulse="apps"]');
        if(appsTile) countTo(appsTile, st.outcomes.applications_active);
        var weekTile=document.querySelector('[data-pulse="apps-week"]');
        if(weekTile) countTo(weekTile, st.outcomes.applications_this_week);
        var fuWait=document.querySelector('[data-wait="followups"]');
        if(fuWait) countTo(fuWait, st.outcomes.followups_due);
      }
    }).catch(function(){ badge.textContent='live feed unavailable'; });
  }
  tick(); setInterval(tick, 15000);
})();
"""

CSS = """
:root{
  --ease:cubic-bezier(.2,.8,.2,1);
  --canvas:#0d0f14;--surface:#12141c;--raised:#171a24;--hover:#1c2030;--line:#242938;
  --text:#e6e9f0;--text2:#9aa3b8;--muted:#6b7385;
  --accent:#5a9bff;--ok:#4ade80;--warn:#fbbf24;--err:#f87171;
  --accent-dim:#2a4a8f;--glow:rgba(90,155,255,.13);
  --nav-w:220px;--page-margin:32px;--content-max:1180px;
}
*{box-sizing:border-box}
body{background:var(--canvas);color:var(--text);font:16px/1.6 -apple-system,'Segoe UI',sans-serif;margin:0;display:flex;min-height:100vh}
a,button,input,.card,.chip,.pill,.gchip,.taskcard,summary{transition:border-color 180ms var(--ease),background-color 180ms var(--ease),opacity 180ms var(--ease),color 180ms var(--ease)}
a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}

/* ---- command-deck depth: fixed vignette + faint static scanlines (no motion, doc-compliant: no shadows, one accent) ---- */
body::before{content:'';position:fixed;inset:0;z-index:0;pointer-events:none;
  background:radial-gradient(ellipse 80% 60% at 50% -10%,var(--glow),transparent 70%),radial-gradient(ellipse 60% 50% at 100% 100%,rgba(90,155,255,.05),transparent 60%)}
body::after{content:'';position:fixed;inset:0;z-index:0;pointer-events:none;opacity:.35;
  background:repeating-linear-gradient(0deg,rgba(120,140,190,.028) 0 1px,transparent 1px 3px)}
nav,main{position:relative;z-index:1}

/* ---- hero: the command-deck identity band ---- */
.hero{position:relative;overflow:hidden;background:linear-gradient(180deg,var(--raised),var(--surface));border:1px solid var(--line);border-radius:14px;padding:28px 28px 24px;margin-bottom:40px}
.hero-glow{position:absolute;top:-120px;right:-80px;width:420px;height:280px;pointer-events:none;
  background:radial-gradient(circle at 60% 40%,var(--glow),transparent 68%)}
.hero-top{position:relative;display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap;margin-bottom:24px}
.wordmark{font-size:40px;font-weight:800;letter-spacing:.06em;color:var(--text);margin:0;line-height:1;font-variant-numeric:tabular-nums}
.wordmark span{color:var(--accent);margin-left:.12em;text-shadow:0 0 18px var(--glow)}
.hero-meta{font-size:15px;color:var(--text2);text-align:right;line-height:1.5}
.hero-meta .muted{display:block;color:var(--muted);font-size:13px;margin-top:2px}
.hero .pulse{margin-bottom:0}
.hero .tile:first-child{border-color:var(--accent-dim)}
.tile{position:relative;overflow:hidden}
.tile::before{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,var(--accent),transparent 70%);opacity:.5}

/* ---- waiting-on-you strip ---- */
.wait{display:flex;align-items:center;gap:16px;flex-wrap:wrap;background:var(--raised);border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin-bottom:20px}
.wait.busy{border-color:var(--accent-dim)}
.wait .wtitle{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.wait.busy .wtitle{color:var(--accent)}
.witem{font-size:15px;color:var(--text2);text-decoration:none;display:inline-flex;align-items:center;gap:6px;min-height:24px}
a.witem:hover{color:#fff}
.witem b{font-variant-numeric:tabular-nums;color:var(--text);font-weight:600}
.wait.busy a.witem b{color:var(--accent)}
.witem.quiet{color:var(--muted);font-size:13px;margin-left:auto}
.colcount{color:var(--muted);font-weight:400;font-size:15px}

/* ---- per-card sparkline ---- */
.cardfoot{display:flex;align-items:center;gap:10px;margin-top:14px}
.spark{width:96px;height:22px;flex:none}
.spark polyline{fill:none;stroke:var(--accent);stroke-width:1.5;vector-effect:non-scaling-stroke;opacity:.75}
.spark circle{fill:var(--accent)}
.sparklabel{font-size:13px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}

/* ---- graph ---- */
.graph-wrap{position:relative}
canvas#graph{width:100%;height:560px;background:radial-gradient(ellipse at center,#131828 0%,#0b0d13 75%);border:1px solid var(--line);border-radius:14px;cursor:grab;display:block}
.legend{display:flex;gap:20px;font-size:13px;color:var(--text2);margin:12px 2px 4px;flex-wrap:wrap}
.legend span::before{content:'●';margin-right:6px}
.lg-note::before{color:#c792ea}.lg-inbox::before{color:var(--warn)}.lg-dept::before{color:var(--accent)}
.lg-fact::before{color:var(--ok)}.lg-entity::before{color:#38bdf8}.lg-pattern::before{color:#f97316}.lg-decision::before{color:#f472b6}.lg-department::before{color:var(--accent)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:14px 2px}
.gchip{background:var(--raised);border:1px solid var(--line);border-radius:10px;padding:9px 14px;min-height:40px;display:inline-flex;align-items:center;font-size:13px;color:var(--text2);cursor:pointer;user-select:none}
.gchip:hover{border-color:var(--accent);background:var(--hover)}
.gchip.active{background:#1c2c4d;border-color:var(--accent);color:#fff}
.gsearch{width:100%;max-width:360px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:9px 12px;min-height:40px;color:var(--text);font-size:15px;margin:10px 2px}
.gsearch:hover{border-color:#39415a}
.gtime{display:flex;align-items:center;gap:12px;margin:14px 2px;font-size:13px;color:var(--text2)}
.gtime input{flex:1;min-height:24px}
.panel{position:absolute;top:0;right:0;bottom:0;width:320px;background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:20px;overflow-y:auto;display:none}
.panel.open{display:block}
.panel .pclose{position:absolute;top:8px;right:8px;cursor:pointer;color:var(--muted);font-size:18px;background:none;border:none;width:44px;height:44px;border-radius:10px}
.panel .pclose:hover{color:#fff;background:var(--hover)}
.panel h3{margin:0 40px 10px 0;font-size:19px;color:#fff}
.panel .pmeta{font-size:13px;color:var(--muted);margin-bottom:12px}
.panel .pmeta b{color:var(--text2)}

/* ---- kanban ---- */
.board{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px;align-items:start}
.col h3{font-size:19px;color:#fff;margin:0 0 12px}
.taskcard{background:var(--raised);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-bottom:10px;font-size:15px;display:block;text-decoration:none;color:inherit;min-height:44px}
a.taskcard:hover{border-color:var(--accent);background:var(--hover)}
.taskcard .tfrom{color:var(--muted);font-size:13px;margin-top:6px}
.empty{color:var(--muted);font-size:15px}
.col details{margin-top:4px}
.col summary{color:var(--muted);font-size:13px}

/* ---- nav ---- */
nav{width:var(--nav-w);background:var(--surface);border-right:1px solid var(--line);padding:20px 0;position:fixed;top:0;bottom:0;overflow-y:auto}
nav .brand{padding:0 20px 16px;font-weight:700;font-size:16px;color:#fff;display:flex;align-items:center;gap:10px}
nav .brand .mark{flex:none;width:30px;height:30px;border-radius:9px;background:linear-gradient(180deg,var(--raised),#0f1119);border:1px solid var(--accent-dim);color:var(--accent);font-weight:800;display:flex;align-items:center;justify-content:center;font-size:16px;text-shadow:0 0 12px var(--glow)}
nav .brand small{display:block;font-weight:400;color:var(--muted);font-size:13px;margin-top:4px}
nav a{display:flex;align-items:center;min-height:44px;padding:10px 20px;color:var(--text2);text-decoration:none;font-size:15px;border-left:2px solid transparent}
nav a:hover{color:#fff;background:var(--hover)}
nav a.active{color:#fff;border-left-color:var(--accent);background:var(--hover)}
nav a:focus-visible{outline-offset:-2px}
nav .group{padding:16px 20px 6px;font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
nav a .dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:10px;background:var(--muted);flex:none}
nav a .dot.d-ok{background:var(--ok)}nav a .dot.d-stale{background:var(--warn)}nav a .dot.d-err{background:var(--err)}

/* ---- main / page ---- */
main{margin-left:var(--nav-w);padding:var(--page-margin);flex:1;max-width:calc(var(--content-max) + 2 * var(--page-margin));width:100%}
section{display:none} section.on{display:block}
h1{font-size:32px;margin:0 0 6px;font-weight:700;line-height:1.25}
h2{font-size:24px;color:var(--text);margin:40px 0 16px;font-weight:600;letter-spacing:0}
h2:first-child{margin-top:0}
.sub{color:var(--text2);font-size:15px;margin-bottom:32px;line-height:1.6}

/* ---- hero pulse ---- */
.pulse{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:20px;margin-bottom:40px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:24px}
.tile .tnum{font-size:44px;font-weight:700;color:#fff;font-variant-numeric:tabular-nums;display:block;line-height:1.1}
.tile .tlabel{font-size:13px;color:var(--text2);margin-top:8px;display:block;text-transform:uppercase;letter-spacing:.06em}

/* ---- cards ---- */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:20px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:24px}
a.card{display:block;text-decoration:none;color:inherit}
a.card:hover{border-color:var(--accent);background:var(--hover)}
.card h3{margin:0 0 12px;font-size:19px;color:#fff;font-weight:600;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.card .glyph{width:18px;height:18px;color:var(--text2);flex:none}
.card .glyph svg{width:100%;height:100%;display:block}
.card .excerpt{color:var(--text2);font-size:15px;margin:10px 0 0;line-height:1.6}
.card .next{color:var(--muted);font-size:13px;margin-top:12px}

/* ---- key/value rows ---- */
.kv{display:flex;justify-content:space-between;font-size:16px;padding:5px 0;color:var(--text2);gap:16px}
.kv b{color:var(--text);font-weight:500;text-align:right;font-variant-numeric:tabular-nums}

/* ---- pills / chips ---- */
.pill{display:inline-block;padding:4px 12px;border-radius:20px;font-size:13px;font-weight:600}
.p-ok{background:#12331c;color:var(--ok)}.p-stale{background:#33290f;color:var(--warn)}.p-err{background:#331416;color:var(--err)}.p-none{background:var(--hover);color:var(--text2)}
.pipe{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:16px 0}
.chip{background:var(--raised);border:1px solid var(--line);border-radius:10px;padding:8px 12px;min-height:40px;display:inline-flex;flex-direction:column;justify-content:center;font-size:13px;cursor:help}
.chip:hover{border-color:#39415a}
.chip small{display:block;color:var(--muted);font-size:13px;font-variant-numeric:tabular-nums}
.chip .rt{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px}
.arrow{color:var(--muted)}
.route-legend{display:flex;gap:20px;flex-wrap:wrap;font-size:13px;color:var(--text2);margin:10px 0 4px}
.route-legend span::before{content:'●';margin-right:6px;font-size:13px}
.rl-cli::before{color:var(--ok)}.rl-api::before{color:var(--warn)}.rl-local::before{color:var(--text2)}
.sched-day{color:var(--muted);font-size:13px;text-transform:uppercase;letter-spacing:.07em;padding:14px 12px 6px}

/* ---- disclosure / prose ---- */
details{margin:12px 0} summary{cursor:pointer;color:var(--accent);font-size:16px;padding:8px 0;min-height:44px;display:flex;align-items:center}
.report{background:transparent;border:0;border-radius:0;padding:0;margin-top:8px;font-size:16px;line-height:1.6;overflow-x:auto}
.report h3,.report h4,.report h5{color:#fff;margin:20px 0 10px}
.report table{border-collapse:collapse;width:100%;margin:12px 0}.report td,.report th{border:1px solid var(--line);padding:8px 12px;font-size:15px;text-align:left}
.report a{color:var(--accent)}
table.jobs{border-collapse:collapse;width:100%}.jobs td,.jobs th{border-bottom:1px solid var(--line);padding:10px 12px;font-size:15px;text-align:left;color:var(--text2)}
.jobs th{color:var(--muted);font-size:13px;text-transform:uppercase;letter-spacing:.05em}
.howto{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:20px 24px;font-size:16px;line-height:1.6;margin-top:24px}
.howto code{background:var(--canvas);padding:3px 7px;border-radius:6px}
code{color:#e3b341;font-size:14px}
pre{white-space:pre-wrap;background:var(--canvas);border:1px solid var(--line);border-radius:10px;padding:16px;font-size:14px;color:var(--text2);line-height:1.6}
.note-card{margin-bottom:20px}
.backlinks{font-size:13px;color:var(--muted);margin-top:12px}
.backlinks a{color:var(--accent);text-decoration:none}
.memlink{color:#c792ea;text-decoration:none;border-bottom:1px dotted #c792ea}

/* ---- responsive: phone ---- */
@media (max-width:720px){
  body{display:block}
  nav{position:static;width:100%;border-right:0;border-bottom:1px solid var(--line);padding:12px 0;display:flex;flex-wrap:nowrap;overflow-x:auto;white-space:nowrap}
  nav .brand{padding:0 16px;display:flex;align-items:center;min-height:44px}
  nav .brand small{display:none}
  nav .group{display:none}
  nav a{display:inline-flex;min-height:44px;padding:0 14px;border-left:0;border-bottom:2px solid transparent}
  nav a.active{border-left-color:transparent;border-bottom-color:var(--accent)}
  main{margin-left:0;padding:20px 16px;max-width:100%}
  h1{font-size:28px}
  h2{font-size:22px;margin:32px 0 14px}
  .pulse{grid-template-columns:repeat(2,1fr);gap:14px}
  .tile{padding:18px}
  .tile .tnum{font-size:32px}
  .grid{grid-template-columns:1fr}
  .board{grid-template-columns:1fr}
  canvas#graph{height:420px}
  .panel{width:calc(100% - 24px);left:12px;right:12px}
}
"""

JS = """
function route(){
  var h = location.hash || '#overview';
  var id = h.slice(1);
  var target = null;
  if (id.indexOf('note-') === 0) { target = id; id = 'memory'; }
  if (!document.getElementById(id)) id = 'overview';
  document.querySelectorAll('main > section').forEach(function(s){ s.classList.toggle('on', s.id === id); });
  document.querySelectorAll('nav a').forEach(function(a){ a.classList.toggle('active', a.getAttribute('href') === '#' + id); });
  if (target) { var el = document.getElementById(target); if (el) el.scrollIntoView({behavior:'smooth'}); }
  if (id === 'memory') initGraph();
}
window.addEventListener('hashchange', route); window.addEventListener('load', route);

var graphStarted = false;
var GROUP_COLORS = {fact:'#4ade80', entity:'#38bdf8', pattern:'#f97316', decision:'#f472b6', department:'#5a9bff', inbox:'#fbbf24', '':'#8b93a7'};
function initGraph(){
  if (graphStarted) return; graphStarted = true;
  var canvas = document.getElementById('graph'); if (!canvas) return;
  var data = JSON.parse(document.getElementById('graph-data').textContent);
  var deptBlurbs = JSON.parse(document.getElementById('dept-blurbs').textContent);
  var dpr = window.devicePixelRatio || 1;
  var W = canvas.clientWidth, H = canvas.clientHeight || (window.innerWidth <= 720 ? 420 : 560);
  canvas.width = W * dpr; canvas.height = H * dpr;
  var ctx = canvas.getContext('2d'); ctx.scale(dpr, dpr);

  // degree (connection count) drives node size, Obsidian-style: hubs read bigger at a glance.
  var degree = {};
  data.edges.forEach(function(e){ degree[e[0]] = (degree[e[0]]||0)+1; degree[e[1]] = (degree[e[1]]||0)+1; });
  var LABEL_FONT = '13px -apple-system,sans-serif';
  // Layout constants scale with node count so 5 nodes and 80 nodes both settle into a readable
  // constellation: LINK is the ideal edge length for the available area, and repulsion is derived
  // from it so the two forces stay in balance instead of one running away with the layout.
  var N = Math.max(data.nodes.length, 1);
  var LINK = Math.max(36, Math.min(132, Math.sqrt(W * H / N) * 0.55));
  var REPEL = LINK * LINK * 3;   // inverse-square repulsion strength
  var REPEL_CAP = 6;             // per-pair ceiling; stops close pairs from launching each other
  var SPRING = 0.035;            // edge stiffness (applied to the *normalised* direction)
  var GRAVITY = 0.015;           // pull toward canvas centre, keeps the cluster from drifting off
  // weaker horizontal gravity on a wide canvas, so the cluster relaxes into the canvas aspect
  // ratio instead of forming a circle that leaves the left and right thirds empty
  var GRAVITY_X = GRAVITY * Math.min(1, H / W), GRAVITY_Y = GRAVITY * Math.min(1, W / H);
  var DAMP = 0.82;               // velocity retained per tick
  var MAXV = 14;                 // hard speed limit in px/tick — the divergence backstop
  var ALPHA_DECAY = 0.99, MIN_ALPHA = 0.004;
  var GOLDEN = 2.399963229728653;
  ctx.font = LABEL_FONT;
  var nodes = data.nodes.map(function(n, i){
    var d = degree[n.id] || 0;
    var base = n.type === 'dept' ? 10 : 6;
    var r = Math.min(base + Math.sqrt(d) * 2.4, base + 16);
    // golden-angle spiral: deterministic, evenly spread, and never two nodes on the same point
    var seedR = Math.min(W, H) * 0.32 * Math.sqrt((i + 0.5) / N), seedA = i * GOLDEN;
    return {id:n.id, label:n.label, type:n.type, group:n.group || '', date:n.date || '', href:n.href, degree:d,
            x: W/2 + Math.cos(seedA) * seedR,
            y: H/2 + Math.sin(seedA) * seedR, vx:0, vy:0,
            r: r, lw: ctx.measureText(n.label).width,
            // padding keeps a node (and the label slot above it) clear of the canvas edge
            padX: r + 14, padT: r + 26, padB: r + 14, dim:false, ring:false};
  });
  var byId = {}; nodes.forEach(function(n){ byId[n.id] = n; });
  var edges = data.edges.filter(function(e){ return byId[e[0]] && byId[e[1]]; })
                        .map(function(e){ return [byId[e[0]], byId[e[1]]]; });
  var neighbors = {};
  nodes.forEach(function(n){ neighbors[n.id] = new Set(); });
  edges.forEach(function(e){ neighbors[e[0].id].add(e[1].id); neighbors[e[1].id].add(e[0].id); });

  var drag = null, dragged = false, hover = null;
  var alpha = 1, running = false;
  var activeGroup = null, searchTerm = '', dateCutoff = null;
  var pan = {x:0, y:0}, zoom = 1, panning = null;

  function edgeDim(e){ return e[0].dim || e[1].dim; }
  function toWorld(mx, my){ return {x: (mx - pan.x) / zoom, y: (my - pan.y) / zoom}; }
  function applyFilters(){
    nodes.forEach(function(n){
      var groupMiss = activeGroup && n.group !== activeGroup;
      var searchMiss = searchTerm && n.label.toLowerCase().indexOf(searchTerm) === -1;
      var dateMiss = dateCutoff && n.date && n.date > dateCutoff;
      n.dim = groupMiss || dateMiss;
      n.ring = !!searchTerm && !searchMiss;
      if (searchTerm) n.dim = n.dim || searchMiss;
    });
  }
  // Obsidian's signature interaction: hovering a node highlights it + its direct neighbors, dims the rest.
  function inHoverFocus(n){ return !hover || n === hover || neighbors[hover.id].has(n.id); }
  function step(){
    // --- repulsion: every pair pushes apart, inverse-square along the *unit* direction ---
    for (var i = 0; i < nodes.length; i++) for (var j = i+1; j < nodes.length; j++){
      var a = nodes[i], b = nodes[j], dx = b.x-a.x, dy = b.y-a.y;
      var d2 = dx*dx + dy*dy;
      if (d2 < 1){ dx = ((i*7+j)%5)*0.4 + 0.6; dy = ((i*3+j)%5)*0.4 + 0.6; d2 = dx*dx + dy*dy; }
      var d = Math.sqrt(d2), ux = dx/d, uy = dy/d;
      var f = Math.min(REPEL/d2, REPEL_CAP) * alpha;
      a.vx -= f*ux; a.vy -= f*uy; b.vx += f*ux; b.vy += f*uy;
      // hard separation so discs (and their labels) never stack into an unreadable smear
      var minD = a.r + b.r + 8;
      if (d < minD){
        var push = (minD - d) * 0.5;
        if (a !== drag){ a.x -= push*ux; a.y -= push*uy; }
        if (b !== drag){ b.x += push*ux; b.y += push*uy; }
      }
    }
    // --- links: Hooke spring toward LINK, also along the unit direction ---
    // (applying the force to the raw dx/dy instead made it grow as distance squared, which is
    //  what used to blow the layout apart into the canvas corners within a couple of frames)
    edges.forEach(function(e){
      var dx = e[1].x-e[0].x, dy = e[1].y-e[0].y, d = Math.sqrt(dx*dx+dy*dy);
      if (d < 0.5) d = 0.5;
      var f = (d - LINK) * SPRING * alpha, ux = dx/d, uy = dy/d;
      e[0].vx += f*ux; e[0].vy += f*uy; e[1].vx -= f*ux; e[1].vy -= f*uy;
    });
    // --- gravity, damping, speed cap, integrate ---
    var sx = 0, sy = 0;
    nodes.forEach(function(n){
      if (n === drag){
        // the held node is positioned by the cursor: drop the forces the loops above pushed onto
        // it, or they accumulate undamped and fling it across the canvas the moment it is released
        n.vx = 0; n.vy = 0;
      } else {
        n.vx += (W/2 - n.x) * GRAVITY_X * alpha; n.vy += (H/2 - n.y) * GRAVITY_Y * alpha;
        n.vx *= DAMP; n.vy *= DAMP;
        var sp = Math.hypot(n.vx, n.vy);
        if (sp > MAXV){ n.vx *= MAXV/sp; n.vy *= MAXV/sp; }
        n.x += n.vx; n.y += n.vy;
      }
      sx += n.x; sy += n.y;
    });
    // recentre on the centroid so the constellation sits in the middle whatever its shape
    // (held still during a drag, so the graph does not slide out from under the cursor)
    var ox = drag ? 0 : W/2 - sx/nodes.length, oy = drag ? 0 : H/2 - sy/nodes.length;
    nodes.forEach(function(n){
      if (n !== drag){ n.x += ox; n.y += oy; }
      // bounce off the padded bounds (and bleed the outward velocity) instead of sticking to them
      if (n.x < n.padX){ n.x = n.padX; n.vx = Math.abs(n.vx) * 0.3; }
      else if (n.x > W - n.padX){ n.x = W - n.padX; n.vx = -Math.abs(n.vx) * 0.3; }
      if (n.y < n.padT){ n.y = n.padT; n.vy = Math.abs(n.vy) * 0.3; }
      else if (n.y > H - n.padB){ n.y = H - n.padB; n.vy = -Math.abs(n.vy) * 0.3; }
    });
  }
  function draw(){
    ctx.save();
    ctx.clearRect(0, 0, W, H);
    ctx.translate(pan.x, pan.y); ctx.scale(zoom, zoom);
    edges.forEach(function(e){
      var focused = inHoverFocus(e[0]) && inHoverFocus(e[1]);
      ctx.strokeStyle = edgeDim(e) ? 'rgba(120,140,190,0.06)' : (focused ? 'rgba(180,200,255,0.55)' : 'rgba(120,140,190,0.16)');
      ctx.lineWidth = focused && hover ? 1.6 : 1;
      ctx.beginPath(); ctx.moveTo(e[0].x, e[0].y); ctx.lineTo(e[1].x, e[1].y); ctx.stroke();
    });
    nodes.forEach(function(n){
      var c = GROUP_COLORS[n.group] || '#8b93a7';
      var focused = inHoverFocus(n);
      ctx.globalAlpha = n.dim ? 0.15 : (focused ? 1 : 0.22);
      var glow = ctx.createRadialGradient(n.x, n.y, 1, n.x, n.y, n.r*3.2);
      glow.addColorStop(0, c + 'aa'); glow.addColorStop(1, 'transparent');
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(n.x, n.y, n.r*3.2, 0, 7); ctx.fill();
      ctx.fillStyle = c; ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 7); ctx.fill();
      if (n.ring){
        ctx.globalAlpha = 1; ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 3, 0, 7); ctx.stroke();
      }
      if (n === hover){
        ctx.globalAlpha = 1; ctx.strokeStyle = '#fff'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 3, 0, 7); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    });
    // --- labels last, so they sit above every disc ---
    // labels stay legible (>=13px) for hovered/dept/high-degree nodes; dimmed nodes' labels fade with them.
    // The anchor is clamped into the visible viewport (and flipped below the node when it would clip
    // off the top), and a label that would collide with one already drawn is skipped rather than
    // smeared over it — important at low node counts where a few long names sit close together.
    ctx.font = LABEL_FONT; ctx.textAlign = 'center'; ctx.fillStyle = '#e6e9f2';
    var boxes = [];
    var labelled = nodes.filter(function(n){
      return n === hover || n.type === 'dept' || n.degree >= 3 || (!hover && n.r > 9);
    }).sort(function(a, b){
      if ((a === hover) !== (b === hover)) return a === hover ? -1 : 1;   // hovered label always wins
      return b.degree - a.degree;                                        // then the biggest hubs
    });
    labelled.forEach(function(n){
      var halfW = (n.lw/2 + 6) / zoom;
      var lx = Math.max((-pan.x)/zoom + halfW, Math.min((W - pan.x)/zoom - halfW, n.x));
      var ly = n.y - n.r - 8;
      if (ly < (-pan.y)/zoom + 15/zoom) ly = n.y + n.r + 15;   // would clip off the top → put it below
      var b = [(lx - n.lw/2)*zoom + pan.x, (ly - 11)*zoom + pan.y,
               (lx + n.lw/2)*zoom + pan.x, (ly + 3)*zoom + pan.y];
      for (var k = 0; k < boxes.length; k++){
        var o = boxes[k];
        if (!(b[2] < o[0] || b[0] > o[2] || b[3] < o[1] || b[1] > o[3]) && n !== hover) return;
      }
      boxes.push(b);
      ctx.globalAlpha = n.dim ? 0.15 : (inHoverFocus(n) ? 1 : 0.22);
      ctx.fillText(n.label, lx, ly);
    });
    ctx.globalAlpha = 1;
    ctx.restore();
  }
  // The sim cools via alpha and then stops entirely, instead of jittering forever. Any interaction
  // reheats it (kick) or, when it is already frozen, just repaints the one changed frame.
  function loop(){
    if (alpha > MIN_ALPHA){ step(); alpha *= ALPHA_DECAY; }
    draw();
    if (alpha > MIN_ALPHA || drag || panning) requestAnimationFrame(loop); else running = false;
  }
  function start(){ if (!running){ running = true; requestAnimationFrame(loop); } }
  function kick(a){ alpha = Math.max(alpha, a === undefined ? 0.35 : a); start(); }
  function repaint(){ if (!running) draw(); }
  start();
  function pick(ev){
    var rect = canvas.getBoundingClientRect();
    var w = toWorld(ev.clientX-rect.left, ev.clientY-rect.top), best = null;
    nodes.forEach(function(n){ var d = Math.hypot(n.x-w.x, n.y-w.y); if (d < n.r+9 && (!best || d < best.d)) best = {n:n, d:d}; });
    return best ? best.n : null;
  }
  function openPanel(n){
    var panel = document.getElementById('graph-panel'); if (!panel) return;
    var body = document.getElementById('graph-panel-body');
    var meta = '';
    var html = '';
    if (n.type === 'dept'){
      var blurb = deptBlurbs[n.label] || {};
      meta = '<div class="pmeta"><b>department</b></div>';
      html = '<p>' + (blurb.title || n.label) + '</p><p>' + (blurb.blurb || '') + '</p>';
    } else {
      var src = document.getElementById('note-' + n.id);
      meta = '<div class="pmeta"><b>type</b> ' + (n.group || '—') + (n.date ? ' · <b>date</b> ' + n.date : '') + '</div>';
      html = src ? src.innerHTML : '<p>(no rendered content)</p>';
    }
    body.innerHTML = html;
    var titleEl = document.getElementById('graph-panel-title');
    if (n.href) titleEl.innerHTML = '<a href="#' + n.href + '" class="memlink" style="border:0">' + n.label + '</a>';
    else titleEl.textContent = n.label;
    document.getElementById('graph-panel-meta').innerHTML = meta;
    panel.classList.add('open');
  }
  canvas.addEventListener('mousedown', function(ev){
    var rect = canvas.getBoundingClientRect();
    var hit = pick(ev);
    dragged = false;
    if (hit){ drag = hit; kick(0.25); }   // grabbing a node reheats the layout…
    else { panning = {x: ev.clientX-rect.left - pan.x, y: ev.clientY-rect.top - pan.y}; repaint(); }  // …panning only moves the camera
  });
  canvas.addEventListener('mousemove', function(ev){
    var rect = canvas.getBoundingClientRect();
    if (drag){
      dragged = true;
      var w = toWorld(ev.clientX-rect.left, ev.clientY-rect.top);
      drag.x = w.x; drag.y = w.y; drag.vx = drag.vy = 0;
      kick(0.25);
    } else if (panning){
      pan.x = ev.clientX-rect.left - panning.x; pan.y = ev.clientY-rect.top - panning.y;
      repaint();
    } else {
      var next = pick(ev);
      if (next !== hover){ hover = next; repaint(); }
      canvas.style.cursor = hover ? 'pointer' : 'grab';
    }
  });
  canvas.addEventListener('mouseup', function(ev){
    if (drag){ var wasDragged = dragged; var n = drag; drag = null; dragged = false;
               if (wasDragged) kick(0.2); else openPanel(n); return; }   // let the layout relax around the moved node
    if (panning){ panning = null; return; }
  });
  canvas.addEventListener('mouseleave', function(){ drag = null; panning = null; hover = null; repaint(); });
  canvas.addEventListener('wheel', function(ev){
    ev.preventDefault();
    var rect = canvas.getBoundingClientRect();
    var mx = ev.clientX-rect.left, my = ev.clientY-rect.top;
    var before = toWorld(mx, my);
    zoom = Math.max(0.4, Math.min(2.5, zoom * (ev.deltaY < 0 ? 1.1 : 0.9)));
    pan.x = mx - before.x * zoom; pan.y = my - before.y * zoom;
    repaint();
  }, {passive:false});
  document.querySelectorAll('.gchip').forEach(function(chip){
    chip.addEventListener('click', function(){
      var g = chip.getAttribute('data-group');
      activeGroup = (activeGroup === g) ? null : g;
      document.querySelectorAll('.gchip').forEach(function(c){ c.classList.toggle('active', c.getAttribute('data-group') === activeGroup); });
      applyFilters(); repaint();
    });
  });
  var search = document.getElementById('graph-search');
  if (search) search.addEventListener('input', function(){
    searchTerm = search.value.trim().toLowerCase();
    applyFilters(); repaint();
  });
  var slider = document.getElementById('graph-date');
  var sliderLabel = document.getElementById('graph-date-label');
  if (slider){
    var stamps = nodes.map(function(n){ return n.date ? Date.parse(n.date) : NaN; }).filter(function(t){ return !isNaN(t); });
    slider.min = Math.min.apply(null, stamps); slider.max = Math.max.apply(null, stamps); slider.value = slider.max;
    slider.addEventListener('input', function(){
      dateCutoff = new Date(+slider.value).toISOString().slice(0, 10);
      if (sliderLabel) sliderLabel.textContent = dateCutoff;
      applyFilters(); repaint();
    });
  }
  var closeBtn = document.getElementById('graph-panel-close');
  if (closeBtn) closeBtn.addEventListener('click', function(){ document.getElementById('graph-panel').classList.remove('open'); });
}
"""


def esc(value) -> str:
    return html.escape(str(value))


WIKILINK_RE = re.compile(r"\[\[([\w\- ]+)\]\]")


def wikilink_slug(text: str) -> str:
    """Normalize a [[wikilink]] target to the anchor/node key used everywhere: lowercase, spaces to dashes."""
    return text.strip().lower().replace(" ", "-")


def inline_md(text: str) -> str:
    text = esc(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    text = WIKILINK_RE.sub(
        lambda m: f'<a class="memlink" href="#note-{wikilink_slug(m.group(1))}">{m.group(1)}</a>',
        text,
    )
    text = re.sub(r"(https?://[^\s<)\"']+)", r'<a href="\1">\1</a>', text)
    return text


def md_to_html(text: str) -> str:
    out: list[str] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
            out.append("<tr>" + "".join(f"<td>{inline_md(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if stripped.startswith("#"):
            level = min(len(stripped) - len(stripped.lstrip("#")), 3)
            out.append(f"<h{level + 2}>{inline_md(stripped.lstrip('# '))}</h{level + 2}>")
        elif stripped.startswith(("- ", "* ")):
            out.append(f"<div>&bull; {inline_md(stripped[2:])}</div>")
        elif stripped:
            out.append(f"<p>{inline_md(stripped)}</p>")
    if in_table:
        out.append("</table>")
    return "\n".join(out)


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def age_label(iso: str) -> str:
    try:
        then = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        hours = (datetime.now(timezone.utc) - then).total_seconds() / 3600
    except (ValueError, AttributeError):
        return "unknown"
    if hours < 1:
        return f"{int(hours * 60)}m ago"
    if hours < 48:
        return f"{hours:.0f}h ago"
    return f"{hours / 24:.0f}d ago"


def run_cmd(argv: list[str]) -> str:
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=20)
        return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def dept_status(receipt) -> tuple[str, str]:
    if not receipt:
        return "none", "never run"
    step = (receipt.get("steps") or [{}])[-1]
    if "unavailable" in str(step.get("route", "")):
        return "err", "brain unavailable"
    try:
        days = (datetime.now(timezone.utc) - datetime.fromisoformat(receipt.get("finished_at", ""))).days
        if days >= 8:
            return "stale", f"stale ({days}d)"
    except (ValueError, TypeError):
        pass
    return "ok", "healthy"


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0] if text else ""


def role_prompts(dept: str) -> dict[str, str]:
    """role -> first sentence of its config prompt, for pipeline chip tooltips."""
    cfg = read_json(CONFIG_DIR / f"{dept}.json") or {}
    return {step.get("role", ""): first_sentence(step.get("prompt", "")) for step in cfg.get("steps", [])}


def pipeline_html(receipt, dept: str = "") -> str:
    steps = (receipt or {}).get("steps") or []
    if not steps:
        return ""
    prompts = role_prompts(dept) if dept else {}
    chips = []
    for step in steps:
        role = step.get("role", "?")
        detail = step.get("backend") or step.get("route", "")
        route = str(step.get("route", ""))
        duration = step.get("duration_seconds")
        extra = f" · {duration}s" if duration else ""
        tooltip = prompts.get(role, "")
        title_attr = f' title="{esc(tooltip)}"' if tooltip else ""
        dot = f'<span class="rt" style="background:{ROUTE_COLORS.get(route, "#565e70")}"></span>' if route in ROUTE_COLORS else ""
        chips.append(f'<span class="chip"{title_attr}>{dot}{esc(role)}<small>{esc(detail)}{esc(extra)}</small></span>')
    return '<div class="pipe">' + '<span class="arrow">→</span>'.join(chips) + "</div>"


def route_legend_html() -> str:
    return '<div class="route-legend">' + "".join(
        f'<span class="rl-{r}">{esc(r)} — {esc(ROUTE_LABELS[r])}</span>' for r in ("cli", "api", "local")
    ) + "</div>"


PRIVATE_PATH_PREFIX = "/opt/deploy-root/data/private/"


def input_source_label(inp: dict) -> str:
    """Human-readable source for one config['inputs'] entry: glob(s), argv, or retrieval kind."""
    kind = inp.get("type", "?")
    if kind == "files":
        glob = inp.get("glob", "")
        globs = glob if isinstance(glob, list) else [glob]
        labels = []
        for g in globs:
            if g.startswith(PRIVATE_PATH_PREFIX):
                labels.append(f"{g} (private, never in Git)")
            elif g == "org-memory/notes/*.md":
                labels.append("org-memory notes")
            else:
                labels.append(g)
        source = "; ".join(labels)
        if inp.get("fallback_glob"):
            source += f" (falls back to {inp['fallback_glob']})"
        return source
    if kind == "command":
        argv = inp.get("argv", [])
        return " ".join(argv) if argv else "(no command)"
    if kind == "gbrain-query":
        return "memory retrieval — " + inp.get("query", "")[:80]
    return kind


def access_section_html(dept: str) -> str:
    """## Access: read-only allowlist from the dept's config, rendered as a definition list."""
    cfg = read_json(CONFIG_DIR / f"{dept}.json") or {}
    rows = []
    prefetch = cfg.get("prefetch") or {}
    if prefetch.get("script"):
        rows.append(
            '<div class="kv"><span>prefetch script</span>'
            f'<b>{esc(prefetch["script"])}</b></div>'
        )
    for inp in cfg.get("inputs", []):
        name = inp.get("name", "?")
        kind = inp.get("type", "?")
        source = input_source_label(inp)
        rows.append(
            f'<div class="kv"><span>{esc(name)} <code>{esc(kind)}</code></span><b>{esc(source)}</b></div>'
        )
    routes = sorted({step.get("route", "") for step in cfg.get("steps", []) if step.get("route")})
    route_badges = "".join(
        f'<span class="chip"><span class="rt" style="background:{ROUTE_COLORS.get(r, "#565e70")}"></span>{esc(r)}</span>'
        for r in routes
    )
    invariant = (
        '<div class="sub" style="margin-top:10px">No external effects — reads only; '
        "all outward actions are fail-closed behind approval.</div>"
    )
    return (
        "<h2>Access</h2>"
        + "".join(rows)
        + (f'<div class="pipe" style="margin-top:8px">{route_badges}</div>' if route_badges else "")
        + invariant
    )


def report_excerpt(dept: str) -> str:
    """First heading or first sentence of the department's latest report, for the overview card."""
    latest = STATE_ROOT / dept / "outbox" / "latest.md"
    if not latest.is_file():
        return ""
    for line in latest.read_text(encoding="utf-8").splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return first_sentence(stripped)[:140]
    return ""


def dept_sparkline(dept: str, points: int = 7) -> str:
    """Inline SVG sparkline of recent report sizes (proxy for per-run output volume).
    Server-rendered so it also works under file://. Real data, no new storage —
    ponytail: report byte-size over the last N runs, not a metrics pipeline."""
    history = sorted((STATE_ROOT / dept / "outbox" / "history").glob("*.md"))
    sizes = [p.stat().st_size for p in history[-points:]]
    latest = STATE_ROOT / dept / "outbox" / "latest.md"
    if latest.is_file():
        sizes.append(latest.stat().st_size)
    sizes = sizes[-points:]
    if len(sizes) < 2:
        return ""
    lo, hi = min(sizes), max(sizes)
    span = (hi - lo) or 1
    w, h = 96.0, 22.0
    step = w / (len(sizes) - 1)
    pts = " ".join(f"{i * step:.1f},{h - 3 - (s - lo) / span * (h - 6):.1f}" for i, s in enumerate(sizes))
    last_x, last_y = pts.split()[-1].split(",")
    return (
        f'<svg class="spark" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none" aria-hidden="true">'
        f'<polyline points="{pts}"/><circle cx="{last_x}" cy="{last_y}" r="1.8"/></svg>'
    )


def overview_section() -> str:
    site = run_cmd(["curl", "-s", "--max-time", "8", "https://founderos.example.com/health.txt"]) or "(unreachable)"
    df = run_cmd(["df", "-h", "/"])
    disk = "(n/a)"
    if df:
        parts = df.splitlines()[-1].split()
        if len(parts) >= 5:
            disk = f"{parts[4]} used · {parts[3]} free"
    timers = run_cmd(["systemctl", "--user", "list-timers", "--no-pager"])
    timer_count = max(len(timers.splitlines()) - 3, 0) if timers else "(n/a)"

    receipts = {d: read_json(STATE_ROOT / d / "outbox" / "receipt.json") for d in DEPARTMENTS}
    healthy = sum(1 for r in receipts.values() if r and dept_status(r)[0] == "ok")
    open_tasks = sum(
        len(list((STATE_ROOT / d / "tasks").glob("*.md"))) for d in DEPARTMENTS if (STATE_ROOT / d / "tasks").is_dir()
    )
    pending_approvals = len(list((STATE_ROOT.parent / "approvals" / "pending").glob("*.json"))) \
        if (STATE_ROOT.parent / "approvals" / "pending").is_dir() else 0
    finished_ats = [r["finished_at"] for r in receipts.values() if r and r.get("finished_at")]
    last_report_age = age_label(max(finished_ats)) if finished_ats else "—"

    outcomes = applications.outcome_counts()
    waiting_total = pending_approvals + outcomes["followups_due"] + open_tasks
    wait_cls = "wait busy" if waiting_total else "wait"
    waiting = (
        f'<div class="{wait_cls}"><span class="wtitle">Waiting on you</span>'
        f'<a class="witem" href="#approvals-panel"><b data-wait="approvals">{pending_approvals}</b> approvals</a>'
        f'<a class="witem" href="#dept-career"><b data-wait="followups">{outcomes["followups_due"]}</b> follow-ups due</a>'
        f'<a class="witem" href="#tasks"><b data-wait="tasks">{open_tasks}</b> open tasks</a>'
        f'<span class="witem quiet">newest report {esc(last_report_age)}</span></div>'
    )
    pulse = (
        '<div class="pulse" id="pulse">'
        f'<div class="tile"><span class="tnum" data-pulse="apps">{outcomes["applications_active"]}</span><span class="tlabel">applications in play</span></div>'
        f'<div class="tile"><span class="tnum" data-pulse="apps-week">{outcomes["applications_this_week"]}</span><span class="tlabel">moved this week</span></div>'
        f'<div class="tile"><span class="tnum" data-pulse="healthy">{healthy}/{len(DEPARTMENTS)}</span><span class="tlabel">departments healthy</span></div>'
        f'<div class="tile"><span class="tnum" data-pulse="tasks"><a href="#tasks" style="color:inherit;text-decoration:none">{open_tasks}</a></span><span class="tlabel">open tasks</span></div>'
        f'<div class="tile"><span class="tnum" data-pulse="approvals">{pending_approvals}</span><span class="tlabel">pending approvals</span></div>'
        f'<div class="tile"><span class="tnum" data-pulse="age">{esc(last_report_age)}</span><span class="tlabel">last report age</span></div>'
        "</div>"
    )

    host = (
        f'<div class="card"><h3>Host</h3>'
        f'<div class="kv">public site <b>{esc(site)}</b></div>'
        f'<div class="kv">disk <b>{esc(disk)}</b></div>'
        f'<div class="kv">systemd timers <b>{esc(timer_count)}</b></div></div>'
    )
    cards = [host, email_card(compact=True)]
    for dept, (title, blurb, schedule) in DEPARTMENTS.items():
        receipt = receipts[dept]
        state, label = dept_status(receipt)
        last = age_label(receipt.get("finished_at", "")) if receipt else "—"
        glyph = DEPARTMENT_GLYPHS.get(dept, "")
        excerpt = report_excerpt(dept)
        excerpt_html = f'<div class="excerpt">{esc(excerpt)}</div>' if excerpt else ""
        spark = dept_sparkline(dept)
        spark_html = f'<div class="cardfoot">{spark}<span class="sparklabel">recent output volume</span></div>' if spark else ""
        cards.append(
            f'<a class="card" href="#dept-{esc(dept)}"><h3><span class="glyph">{glyph}</span>{esc(title)} <span class="pill p-{state}" data-live-pill="{esc(dept)}">{esc(label)}</span></h3>'
            f'<div class="kv">last run <b data-live-last="{esc(dept)}">{esc(last)}</b></div>'
            f'<div class="kv" style="color:#6b7385">{esc(blurb)}</div>'
            f"{excerpt_html}"
            f"{spark_html}"
            f'<div class="next">next: {esc(schedule)}</div></a>'
        )
    generated = esc(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    hero = (
        '<div class="hero"><div class="hero-glow" aria-hidden="true"></div>'
        '<div class="hero-top">'
        '<h1 class="wordmark">AGENT<span>TERRARIUM</span></h1>'
        '<div class="hero-meta">Agent Terrarium · Company Console'
        f'<span class="muted">Generated {generated} · private artifact</span></div>'
        "</div>"
        + waiting
        + pulse
        + "</div>"
    )
    return hero + f'<div class="grid">{"".join(cards)}</div>'


def application_board_html() -> str:
    """Career-page pipeline board from applications/<id>/status.json files."""
    board = applications.pipeline()
    if not any(board.values()):
        return (
            '<h2>Application pipeline</h2><p class="empty">(no applications packaged yet — '
            'queue a career-apply card, one click on the phone, and the package appears here)</p>'
        )
    cols = []
    for status in applications.STATUSES:
        items = board[status]
        cards = "".join(
            f'<div class="taskcard">{esc(a["id"].replace("career-apply-", ""))}'
            f'<div class="tfrom">{esc(age_label(a["updated_at"]) if a["updated_at"] else "—")}'
            + (f' · follow-up {esc(a["followup_due"])}' if a["followup_due"] else "")
            + "</div></div>"
            for a in items
        ) or '<p class="empty">—</p>'
        cols.append(f'<div class="col"><h3>{esc(status)} <span class="colcount">{len(items)}</span></h3>{cards}</div>')
    howto = (
        '<div class="howto"><b>Move an application</b><br>'
        "<code>scripts/runtime/application-status &lt;id&gt; applied|interview|offer|rejected "
        "[--followup YYYY-MM-DD]</code> — or ask Terra.</div>"
    )
    return '<h2>Application pipeline</h2><div class="board">' + "".join(cols) + "</div>" + howto


def dept_section(dept: str) -> str:
    title, blurb, schedule = DEPARTMENTS[dept]
    receipt = read_json(STATE_ROOT / dept / "outbox" / "receipt.json")
    state, label = dept_status(receipt)
    parts = [f'<h1>{esc(title)} <span class="pill p-{state}">{esc(label)}</span></h1><div class="sub">{esc(blurb)} · {esc(schedule)}</div>']
    if dept == "career":
        parts.append(application_board_html())
    parts.append(access_section_html(dept))
    if receipt:
        parts.append("<h2>Agent pipeline (last run)</h2>" + pipeline_html(receipt, dept) + route_legend_html())
        spend = receipt.get("budget_spent_cents_this_month", 0)
        parts.append(f'<div class="kv" style="max-width:320px">finished <b>{esc(age_label(receipt.get("finished_at", "")))}</b></div>'
                     f'<div class="kv" style="max-width:320px">month API spend <b>{esc(spend)}¢</b> (subscription CLI runs are free)</div>')
    latest = STATE_ROOT / dept / "outbox" / "latest.md"
    if latest.is_file():
        parts.append('<h2>Latest report</h2><div class="report">' + md_to_html(latest.read_text(encoding="utf-8")) + "</div>")
    else:
        parts.append('<h2>Latest report</h2><p class="empty">(never run on this host — trigger it with the "How to use" command below, or wait for its schedule)</p>')
    history = sorted((STATE_ROOT / dept / "outbox" / "history").glob("*.md"), reverse=True)[1:HISTORY_LIMIT + 1]
    if history:
        items = "".join(
            f"<details><summary>{esc(p.stem)}</summary><div class=\"report\">{md_to_html(p.read_text(encoding='utf-8'))}</div></details>"
            for p in history
        )
        parts.append("<h2>Previous runs</h2>" + items)
    howto = {
        "ceo": "Run now: <code>scripts/runtime/deptctl run ceo</code> on the VPS. Arrives automatically every Monday 08:00 on Telegram.",
        "career": "Run now: <code>scripts/runtime/deptctl run career</code>. Full list lands in <code>.runtime/departments/career/jobs.csv</code> (opens in Excel). Edit targets in <code>docs/departments/career-profile.md</code>.",
        "career-cv": "1. Paste a job description into <code>.runtime/departments/career/selected-job.txt</code> on the VPS.<br>2. Run <code>scripts/runtime/deptctl run career-cv</code>.<br>3. Tailored CV + gap notes appear here. Master CV lives at <code>/opt/deploy-root/data/private/career/cv-master.md</code> (never in Git).",
        "marketing": "Run now: <code>scripts/runtime/deptctl run marketing</code>. Reads the Signal Engine GitHub mirror (auto-pulled). You post manually — nothing is ever published for you.",
        "platform-ops": "Run now: <code>scripts/runtime/deptctl run platform-ops</code>. Daily digest of timers, disk, public surface, wrapper logs — arrives every morning 08:15 on Telegram.",
        "engineering": "Run now: <code>scripts/runtime/deptctl run engineering</code>. Prefetch writes a read-only 7-day git digest; the lead reports shipped work, doc drift, open loops.",
        "qa": "Run now: <code>scripts/runtime/deptctl run qa</code>. Prefetch runs the real unit suite + wrapper syntax checks; the auditor reviews receipts and cross-checks department reports.",
        "finance": "Run now: <code>scripts/runtime/deptctl run finance</code>. Reads every department receipt (spend + routes) against the cost-model note.",
        "cybersecurity": "Run now: <code>scripts/runtime/deptctl run cybersecurity</code>. Prefetch re-verifies the standing invariants; the auditor reports per-invariant verdicts.",
        "research-intel": "Run now: <code>scripts/runtime/deptctl run research-intel</code>. Prefetch pulls public HN signals (untrusted input); analyst maps them to marketing/career/engineering.",
        "website": "Run now: <code>scripts/runtime/deptctl run website</code>. Produces a review package: exact copy + preview steps. <b>Production deploys stay yours.</b>",
        "documentation": "Run now: <code>scripts/runtime/deptctl run documentation</code>. Proposes exact old→new doc fixes from the repo digest; nothing is applied automatically.",
        "legal-compliance": "Run now: <code>scripts/runtime/deptctl run legal-compliance</code>. Reviews approval files vs the gate classes; monthly by schedule.",
    }[dept]
    parts.append(f'<div class="howto"><b>How to use</b><br>{howto}</div>')
    return "".join(parts)


def email_card(compact: bool = False) -> str:
    receipts = sorted(globmod.glob(EMAIL_RECEIPTS_GLOB), key=lambda p: Path(p).stat().st_mtime)[-12:]
    ticks = [t for t in (read_json(Path(p)) for p in receipts) if t]
    if not ticks:
        return '<div class="card"><h3>Email ops</h3><div class="kv empty">(no tick receipts on this host yet — the worker ticks every ~5 minutes on the VPS)</div></div>'
    counts = [t.get("runtime_counts", {}) for t in ticks]
    latest = ticks[-1]
    model_state = latest.get("recurring_model_use_state", {})
    state = "ok" if model_state.get("active") else "stale"
    rows = {
        "last tick": age_label(latest.get("created_at", "")),
        "messages seen (12 ticks)": sum(t.get("delta_sync", {}).get("messages_seen", 0) for t in ticks),
        "drafts created": sum(c.get("drafts_created", 0) for c in counts),
        "model calls": sum(c.get("model_calls", 0) for c in counts),
        "cost": f"{sum(c.get('actual_cost_cents', 0) for c in counts)}¢",
        "email sends": sum(c.get("email_sends", 0) for c in counts),
    }
    if not compact:
        rows["message moves"] = sum(c.get("message_moves", 0) for c in counts)
        rows["local model calls"] = sum(c.get("local_ollama_fast_calls", 0) for c in counts)
        rows["AI brain"] = "ACTIVE" if model_state.get("active") else f"off — {model_state.get('reason', '?')}"
    kv = "".join(f'<div class="kv">{esc(k)} <b>{esc(v)}</b></div>' for k, v in rows.items())
    inner = f'<h3>Email ops <span class="pill p-{state}">{"brain active" if model_state.get("active") else "deterministic"}</span></h3>{kv}'
    return f'<a class="card" href="#email">{inner}</a>' if compact else f'<div class="card">{inner}</div>'


def email_section() -> str:
    return (
        "<h1>Email ops — the 24/7 employee</h1>"
        '<div class="sub">Reads Outlook every ~5 minutes on the VPS, classifies with a local model, files into AI Agent folders, writes unsent reply drafts. It can never send.</div>'
        + email_card()
        + '<div class="howto"><b>How it works</b><br>'
        "Classification runs on the free local model (qwen3.5 on the VPS). Reply drafts use the capped API and appear in your Outlook Drafts for review. "
        "Stop the AI part any time: <code>python3 services/orchestrator/phase122c3_outlook_recurring_model_use_policy.py disable --reason ...</code> — the agent falls back to deterministic rules, never off entirely. "
        "If drafts stop appearing, the write token is stale — refresh via the Phase 122C1A path.</div>"
    )


FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def strip_frontmatter(text: str) -> tuple[str, dict[str, str]]:
    """Strip a leading '---...---' YAML-ish frontmatter block; return (body, {key: value})."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return text, {}
    meta = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return text[match.end():], meta


def collect_memory():
    notes = sorted((ORG_MEMORY / "notes").glob("*.md")) if (ORG_MEMORY / "notes").is_dir() else []
    inbox = sorted(STATE_ROOT.glob("memory/inbox/*.md"), reverse=True)[:15]
    parsed = {p.stem: strip_frontmatter(p.read_text(encoding="utf-8")) for p in notes}
    texts = {stem: body for stem, (body, _meta) in parsed.items()}
    note_meta = {stem: meta for stem, (_body, meta) in parsed.items()}
    return texts, inbox, note_meta


def graph_data(texts: dict[str, str], inbox, note_meta: dict[str, dict] | None = None) -> dict:
    note_meta = note_meta or {}
    nodes = [
        {
            "id": stem, "label": stem, "type": "note",
            "group": note_meta.get(stem, {}).get("type", ""),
            "date": note_meta.get(stem, {}).get("date", ""),
            "href": f"note-{stem}",
        }
        for stem in texts
    ]
    edges = []
    for stem, text in texts.items():
        for raw_target in WIKILINK_RE.findall(text):
            target = wikilink_slug(raw_target)
            if target in texts:
                edges.append([stem, target])
    dept_configs = {}
    for cfg_path in sorted(CONFIG_DIR.glob("*.json")):
        cfg = read_json(cfg_path) or {}
        dept_configs[cfg_path.stem] = json.dumps(cfg.get("inputs", []))
    for dept, inputs_blob in dept_configs.items():
        nodes.append({"id": f"dept:{dept}", "label": dept, "type": "dept", "group": "department", "href": f"dept-{dept}" if dept in DEPARTMENTS else ""})
        for stem in texts:
            if stem in inputs_blob or "org-memory/notes/*.md" in inputs_blob:
                edges.append([f"dept:{dept}", stem])
    for p in inbox:
        source = p.stem.split("-")[0]
        nodes.append({"id": f"inbox:{p.stem}", "label": p.stem, "type": "inbox", "group": "inbox", "href": "memory"})
        if f"dept:{source}" in {n["id"] for n in nodes}:
            edges.append([f"dept:{source}", f"inbox:{p.stem}"])
    return {"nodes": nodes, "edges": edges}


GRAPH_GROUPS = ["fact", "entity", "pattern", "decision", "department"]


def memory_section() -> str:
    texts, inbox, note_meta = collect_memory()
    backlinks: dict[str, list[str]] = {}
    for stem, text in texts.items():
        for raw_target in WIKILINK_RE.findall(text):
            backlinks.setdefault(wikilink_slug(raw_target), []).append(stem)
    cards = []
    for stem, text in texts.items():
        links = backlinks.get(stem, [])
        link_html = (
            '<div class="backlinks">linked from: '
            + ", ".join(f"<a href='#note-{esc(l)}'>{esc(l)}</a>" for l in sorted(set(links)))
            + "</div>"
            if links else ""
        )
        cards.append(f'<div class="card note-card" id="note-{esc(stem)}"><div class="report">{md_to_html(text)}</div>{link_html}</div>')
    inbox_html = "".join(
        f"<details><summary>{esc(p.stem)}</summary><div class=\"report\">{md_to_html(strip_frontmatter(p.read_text(encoding='utf-8'))[0])}</div></details>"
        for p in inbox
    ) or '<p class="empty">(empty — departments propose notes here after their runs)</p>'
    # <-escape so no note/label content can ever break out of the <script> JSON blocks
    graph_json = json.dumps(graph_data(texts, inbox, note_meta)).replace("<", "\\u003c")
    dept_blurbs = json.dumps({d: {"title": t[0], "blurb": t[1]} for d, t in DEPARTMENTS.items()}).replace("<", "\\u003c")
    dates = sorted({m.get("date", "") for m in note_meta.values() if m.get("date")})
    chips = "".join(f'<span class="gchip" data-group="{esc(g)}">{esc(g)}</span>' for g in GRAPH_GROUPS)
    slider = (
        '<div class="gtime">timeline cutoff <input type="range" id="graph-date">'
        f'<span id="graph-date-label">{esc(dates[-1])}</span></div>'
        if dates else ""
    )
    return (
        "<h1>Org memory</h1>"
        '<div class="sub">The company\'s brain, live: departments (blue) read and write memory notes (purple); amber nodes are fresh proposals awaiting curation. Drag nodes, click one to open it.</div>'
        '<div class="chips">' + chips + "</div>"
        '<input type="text" id="graph-search" class="gsearch" placeholder="Search nodes by name…">'
        + slider
        + '<div class="graph-wrap"><canvas id="graph"></canvas>'
        f'<script type="application/json" id="graph-data">{graph_json}</script>'
        f'<script type="application/json" id="dept-blurbs">{dept_blurbs}</script>'
        '<div class="panel" id="graph-panel"><button class="pclose" id="graph-panel-close">&times;</button>'
        '<h3 id="graph-panel-title"></h3><div id="graph-panel-meta"></div><div id="graph-panel-body"></div></div>'
        "</div>"
        '<div class="legend"><span class="lg-dept">departments</span><span class="lg-note">curated notes</span><span class="lg-inbox">inbox proposals</span>'
        '<span class="lg-fact">fact</span><span class="lg-entity">entity</span><span class="lg-pattern">pattern</span><span class="lg-decision">decision</span></div>'
        "<h2>Inbox — proposed by departments, awaiting your curation</h2>" + inbox_html
        + "<h2>Curated notes</h2>" + ("".join(cards) or '<p class="empty">(no notes yet — curate an inbox proposal above to start the company\'s memory)</p>')
        + '<div class="howto"><b>How to curate</b><br>Review inbox proposals, fold the good ones into <code>org-memory/notes/</code> (any editor, or open the folder in Obsidian — the graph there matches this one), delete the rest, commit. Ask Claude Code: <i>"curate the memory inbox"</i>.</div>'
    )


WEEKDAY_RE = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*\b", re.IGNORECASE)
WEEKDAY_ORDER = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def schedule_day_key(schedule_display: str) -> str:
    """Group key for a Hermes cron row: a weekday name if present, else 'daily/other'."""
    match = WEEKDAY_RE.search(schedule_display or "")
    return match.group(1).capitalize() if match else "Daily / other"


def schedule_section() -> str:
    jobs_by_day: dict[str, list[str]] = {}
    for bot, store in HERMES_CRON_STORES.items():
        jobs = read_json(store) or []
        for job in jobs if isinstance(jobs, list) else jobs.get("jobs", []):
            status = job.get("last_status") or "—"
            pill = {"ok": "ok", "error": "err"}.get(status, "none")
            schedule_display = job.get("schedule_display", "")
            row = (
                f'<tr><td>{esc(bot)}</td><td>{esc(job.get("name", ""))}</td>'
                f'<td><span class="pill p-{pill}">{esc(status)}</span></td>'
                f'<td>{esc(schedule_display)}</td>'
                f'<td>{esc((job.get("next_run_at") or "")[:16])}</td></tr>'
            )
            jobs_by_day.setdefault(schedule_day_key(schedule_display), []).append(row)
    if jobs_by_day:
        ordered_days = sorted(jobs_by_day, key=lambda d: WEEKDAY_ORDER.index(d) if d in WEEKDAY_ORDER else len(WEEKDAY_ORDER))
        body = "".join(
            f'<tr><td class="sched-day" colspan="5">{esc(day)}</td></tr>' + "".join(jobs_by_day[day])
            for day in ordered_days
        )
        table = '<table class="jobs"><tr><th>bot</th><th>job</th><th>status</th><th>schedule</th><th>next run</th></tr>' + body + "</table>"
    else:
        table = '<p class="empty">(no Hermes cron stores on this host)</p>'
    timers = run_cmd(["systemctl", "--user", "list-timers", "--no-pager"])
    return (
        "<h1>Schedule</h1><div class='sub'>Everything that runs by itself, across both bots.</div>"
        "<h2>Hermes cron jobs</h2>" + table
        + "<h2>systemd timers</h2>" + (f"<pre>{esc(timers)}</pre>" if timers else '<p class="empty">(no systemd timers on this host)</p>')
        + '<div class="howto"><b>Manage jobs</b><br>Message the bot on Telegram: <i>"stop reminder founder-os-dept-ceo-brief"</i> pauses a job; Hermes replies with options. Or on the VPS: <code>hermes cron list</code>.</div>'
    )


def task_card_html(path: Path, dept: str, done: bool = False) -> str:
    body, meta = strip_frontmatter(path.read_text(encoding="utf-8"))
    first_line = next((line.strip() for line in body.splitlines() if line.strip()), path.stem)
    age = age_label(meta.get("created", "")) if meta.get("created") else "—"
    from_line = f'<div class="tfrom">from {esc(meta["from"])} · {esc(age)}</div>' if meta.get("from") else f'<div class="tfrom">{esc(age)}</div>'
    card = f'<a class="taskcard" href="#dept-{esc(dept)}">{inline_md(first_line)}{from_line}</a>'
    if done:
        return f"<details><summary>{esc(first_line)}</summary>{card}</details>"
    return card


def tasks_section() -> str:
    columns = []
    for dept in DEPARTMENTS:
        open_tasks = sorted((STATE_ROOT / dept / "tasks").glob("*.md")) if (STATE_ROOT / dept / "tasks").is_dir() else []
        done_tasks = sorted((STATE_ROOT / dept / "tasks" / "done").glob("*.md"), reverse=True) if (STATE_ROOT / dept / "tasks" / "done").is_dir() else []
        if not open_tasks and not done_tasks:
            continue
        title, _blurb, _schedule = DEPARTMENTS[dept]
        body = "".join(task_card_html(p, dept) for p in open_tasks) or '<p class="empty">(no open tasks)</p>'
        if done_tasks:
            body += "<details><summary>" + f"{len(done_tasks)} done" + "</summary>" + "".join(task_card_html(p, dept, done=True) for p in done_tasks) + "</details>"
        columns.append(f'<div class="col"><h3>{esc(title)}</h3>{body}</div>')
    board = f'<div class="board">{"".join(columns)}</div>' if columns else '<p class="empty">(no tasks yet — the CEO brief and you create task files under <code>.runtime/departments/&lt;dept&gt;/tasks/</code>)</p>'
    return (
        "<h1>Tasks</h1>"
        '<div class="sub">Company kanban: open actions per department, done ones collapsed below. File-based — no queue infra.</div>'
        + board
    )


def help_section() -> str:
    return """<h1>Help — how to run your company</h1>
<div class="sub">Agent Terrarium is your private agency of AI departments on the VPS. This console is the window; Telegram is the doorbell.</div>
<h2>What happens without you</h2>
<div class="report">
<p>&bull; <b>Every ~5 min</b> — Email agent reads Outlook, classifies with local AI, files messages, drafts replies (never sends).</p>
<p>&bull; <b>Daily 07:45</b> — this console refreshes itself on the VPS.</p>
<p>&bull; <b>Mon 08:00</b> — CEO brief arrives on Telegram (Terra bot).</p>
<p>&bull; <b>Mon 08:30</b> — Career shortlist + application plan arrives on Telegram.</p>
<p>&bull; <b>Thu 08:00</b> — 3 LinkedIn drafts arrive on Telegram.</p>
<p>&bull; <b>Every 15 min</b> — Nava syncs your Second Brain vault (separate bot, separate world).</p>
</div>
<h2>Commands you actually use</h2>
<div class="report">
<p><code>scripts/runtime/founderos-console</code> — open this console (Mac). <code>--cached</code> skips the refresh.</p>
<p><code>scripts/runtime/deptctl run &lt;ceo|career|career-cv|marketing&gt;</code> — run a department now (VPS).</p>
<p><code>scripts/runtime/deptctl run &lt;dept&gt; --dry-run</code> — test without model calls.</p>
<p>CV tailoring: paste a job description into <code>.runtime/departments/career/selected-job.txt</code>, then <code>deptctl run career-cv</code>.</p>
</div>
<h2>The brains and the bill</h2>
<div class="report">
<p>Departments think with your subscription CLIs (claude → codex → opencode, in that order) at zero marginal cost; if none respond they fall back to the capped API ($20/mo ledger), then the free local model. Every receipt records which brain answered.</p>
</div>
<h2>Boundaries (always on)</h2>
<div class="report">
<p>No emails sent, nothing posted, no applications submitted, nothing deployed — ever — without you doing it. All outputs are drafts and reports. The Second Brain vault belongs to Nava; this company only keeps its own <a class="memlink" href="#memory">org memory</a>. This console is never served publicly; it travels to your Mac over scp.</p>
</div>"""


def build_console() -> Path:
    nav_links = "".join(
        f'<a href="#dept-{esc(d)}"><span class="dot d-{dept_status(read_json(STATE_ROOT / d / "outbox" / "receipt.json"))[0]}" data-live-dot="{esc(d)}"></span>{esc(t[0])}</a>'
        for d, t in DEPARTMENTS.items()
    )
    page = f"""<!doctype html><html><head><meta charset="utf-8">
<title>Agent Terrarium Console</title><style>{CSS}</style></head><body>
<nav>
  <div class="brand"><span class="mark">N</span><span class="bt">Agent Terrarium<small>company console</small></span></div>
  <a href="#overview">Overview</a>
  <div class="group">Departments</div>
  {nav_links}
  <a href="#email">Email ops</a>
  <div class="group">Company</div>
  <a href="#tasks">Tasks</a>
  <a href="#memory">Org memory</a>
  <a href="#schedule">Schedule</a>
  <a href="#help">Help</a>
</nav>
<main>
<section id="overview" class="default">{overview_section()}</section>
{"".join(f'<section id="dept-{d}">{dept_section(d)}</section>' for d in DEPARTMENTS)}
<section id="email">{email_section()}</section>
<section id="tasks">{tasks_section()}</section>
<section id="memory">{memory_section()}</section>
<section id="schedule">{schedule_section()}</section>
<section id="help">{help_section()}</section>
</main>
<script>{JS}</script>
<script>{LIVE_JS}</script>
</body></html>"""
    out = STATE_ROOT / "console" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build_console())
