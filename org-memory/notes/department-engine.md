---
type: fact
department: engineering
date: 2026-07-07
sensitivity: low
---

# Department engine
`services/departments/engine.py` (~250 LOC): one JSON config → allowlisted inputs (file globs, 4 whitelisted commands, contained prefetch) → role steps through [[brain-model-routing]] → outbox report + hash-only receipt under `.runtime/departments/` ([[receipts-and-observability]]). Untrusted-input preamble on every prompt ([[lesson-prompt-injection]]); model-unavailable writes a failure notice, never raw inputs ([[lesson-silent-failure]]). A department IS one config — no scaffolds, no frameworks ([[lesson-frameworks]]). CLI: [[deptctl]].
