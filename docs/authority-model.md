# Authority Model

Agent Terrarium uses explicit autonomy levels. A higher level includes the risk of the lower levels, but it does not automatically grant permission in every repository, system, or context.

## Levels

- Level 0 - Read-only inspection and reporting.
- Level 1 - Candidate, proposal, and report writing.
- Level 2 - Branch creation and commits in approved repositories.
- Level 3 - PR/proposal-ready changes, no merge.
- Level 4 - Controlled external read/write actions only after explicit
  approval, scoped authority, validation, logs, and rollback.
- Level 5 - Higher-autonomy external consequential actions only after mature
  controls and separate approval.

## Initial Department Assignments

- CEO / Founder Office: Level 1.
- Platform Ops: Level 1.
- Cybersecurity / Governance OS: Level 1.
- Career OS: Level 1, with future external read-only discovery only.
- Private knowledge management: Level 1.
- Website OS: Level 1 by default, with Phase 65C scoped draft branch and draft
  PR authority only after exact approval packets.
- Engineering OS: Level 2 only in approved repositories later.
- QA / Evaluation OS: Level 1.
- Release OS: Level 1.
- Documentation / Knowledge OS: Level 1.

## Standing Rules

- `main` is not mutated silently.
- VPS-generated work must use an approved development mirror plus branch,
  push, review, merge, and deploy.
- Level 2 work requires an approved repository list before it is active.
- Level 4 and Level 5 actions require explicit approval for the specific
  action, not a general policy assumption.
- Phase 65C permits only scoped draft branch push and draft PR metadata for
  registered GitHub repos. It does not permit merge, deploy, publication, or
  production mutation.
- Any department must stop when it encounters secrets, private personal data outside its scope, production credentials, destructive commands, or ambiguous external impact.

## Universal Blocked Actions

No department may silently edit `main`, develop inside the VPS deployment clone,
deploy production without approval, access secrets without explicit
authorization, mutate canonical memory directly, mutate the private knowledge vault
directly, or use private knowledge base content in Website OS without
explicit review.
