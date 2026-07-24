---
type: pattern
department: cybersecurity
date: 2026-07-07
sensitivity: low
---

# Lesson: prompt injection surface
Departments consume untrusted text (job feeds, fetched pages, mirrored drafts) and their output rides to Telegram. Mitigations: tool-restricted CLIs (claude --disallowedTools, codex read-only), untrusted-inputs preamble on every prompt, no raw-input dumps on failure, private data separated from untrusted inputs where possible ([[career-data-boundary]]), memory proposals hand-curated ([[org-memory-system]]). The Telegram hop goes only to the founder — exfiltration requires their click.
