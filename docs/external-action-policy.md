# External Action Policy

External actions are actions that can affect people, money, accounts, infrastructure, public content, or third-party systems outside the local repository.

## Default Position

Agent Terrarium does not perform external consequential actions by default. It may
draft candidates and proposals for review, but it must not send, publish,
deploy, buy, delete, scrape aggressively, or mutate remote systems unless a
specific approved phase and runbook grants a narrower exception.

## Always Allowed Locally

- Local file creation inside this repository.
- Local validation commands that do not contact production services.
- Drafting proposals, runbooks, reports, and candidate changes.
- Documenting future integration requirements.

## Approved Narrow Exceptions

- Phase 58 approved and rolled back one temporary GitHub label lifecycle in
  `example-owner/founder-os`.
- Phase 65C approves scoped `agent/<project>/<date-or-task>` branch pushes and
  draft PR metadata for registered GitHub repos only after exact approval
  packets, clean worktrees, permission evidence, runtime-only proof, and
  rollback.

## Blocked Without Separate Approval

- Sending email, messages, applications, invoices, or outreach.
- Publishing or editing public websites.
- Creating, deleting, or changing cloud resources.
- Rotating credentials or changing access policies.
- Running scans against systems not explicitly approved for testing.
- Making purchases or entering paid commitments.
- Pushing to `main`, merging, deploying, publishing, bypassing branch
  protection, force pushing, or mutating unregistered repos.

## Stop Conditions

Stop and request approval when the action can create external obligations, reveal private information, mutate production state, or be reasonably interpreted as speaking on behalf of the founder.
