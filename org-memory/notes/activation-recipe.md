---
type: pattern
department: ceo
date: 2026-07-07
sensitivity: low
---

# Department activation recipe
Five gates, every department, no exceptions: (1) one JSON config passing `deptctl test`; (2) local --dry-run sane; (3) live manual run on the VPS with verified report + receipt; (4) Hermes cron scheduled, wrapper installed as real file, one delivery to Telegram proven; (5) observable — console page, outbox read by [[dept-ceo]], `## Memory notes` flowing. ACTIVE = all five hold. Kill switch per department: [[console-kill-switches]]. Applied to all six departments 2026-07-07 ([[decision-log]]).
