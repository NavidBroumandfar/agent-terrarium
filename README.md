# Agent Operations Console

[![Agent Operations Console. Which actions need a person’s approval?](docs/visuals/cover.svg)](https://github.com/NavidBroumandfar/agent-terrarium/wiki)

[Project guide](https://github.com/NavidBroumandfar/agent-terrarium/wiki) · [Worked example](https://github.com/NavidBroumandfar/agent-terrarium/wiki/Walkthrough) · [Design decisions](https://github.com/NavidBroumandfar/agent-terrarium/wiki/Architecture)

I wanted an agent to spot stale documentation while I was away. It could compare the README with a digest of recent work, quote the outdated line and suggest a replacement. I wanted to decide whether to publish the correction.

That distinction shaped **Agent Terrarium**, the original project behind this console. The [documentation task](services/departments/configs/documentation.json) produces a report. A separate service handles actions that need permission. In one [test](services/departments/test_live.py), entering the wrong approval phrase leaves the request pending. Another checks that an unlisted program cannot run even if a request names it.

[Try the console](#reproduce-the-console) · [Read the runner](services/departments/engine.py) · [Inspect the approval rules](docs/external-action-policy.md)

<picture>
  <source media="(max-width: 760px)" srcset="docs/visuals/workflow-mobile.svg">
  <img width="100%" src="docs/visuals/workflow.svg" alt="The runner records what happened. An external action requires a separate approval check.">
</picture>

[Task runner](services/departments/engine.py) · [Model routing](docs/model-routing.md) · [Approval rules](docs/external-action-policy.md)

## Why I chose a small Python runner

I tried LangGraph and CrewAI in [controlled experiments](org-memory/notes/lesson-frameworks.md). The tasks I actually needed ran in sequence. A JSON file could describe what each role should read and do. A small Python loop made it easy to inspect the route each step took. I would revisit that choice for parallel roles that need shared checkpoints.

| Decision | Where to inspect it |
| :--- | :--- |
| Restrict the inputs a task may read. Pass their contents to the model as untrusted data. | [Input handling and task execution](services/departments/engine.py) |
| Define fallbacks for each route. If every route fails, record the failure and tell the operator. | [Router](services/departments/brain.py) · [Routing notes](docs/model-routing.md) |
| Keep the readable report separate from the receipt, which records hashes and step status. | [Runner tests](services/departments/test_departments.py) |
| Require an exact phrase for external actions and check which executor is allowed to run. | [Request writer](services/departments/approvals.py) · [Local approval service](services/departments/live.py) |

## Quickstart

Use a fresh checkout with Python 3 and Bash. The tests and demo use the Python standard library. The dry run skips model calls and writes local files under `.runtime/`.

```bash
git clone https://github.com/NavidBroumandfar/agent-terrarium.git
cd agent-terrarium
(cd services/departments && python3 -m unittest discover -p 'test_*.py')
scripts/runtime/deptctl run documentation --dry-run
```

Look for `"skipped": "dry_run"` in the output. The corresponding report and receipt live in `.runtime/departments/documentation/outbox/`. The public suite contains 95 tests. One skips because its private configuration is absent.

### Reproduce the console

```bash
python3 scripts/demo/seed_demo.py
scripts/runtime/deptctl console
```

Open the HTML file printed by the second command. The first command copies three [example configurations](examples/demo/) and creates synthetic state for 13 departments. The screenshots below use those examples.

![Console showing requests waiting for approval, outcomes and department status](docs/screenshots/console-overview.png)

<details>
<summary>Explore how departments share notes</summary>

The graph connects departments with the notes they use. Amber nodes are proposals waiting for review.

![Memory graph showing departments, curated notes and new proposals](docs/screenshots/console-memory-graph.png)

[How notes are organised](org-memory/notes/org-memory-system.md) · [Console generator](services/departments/console.py)

</details>

## What the public edition includes

I extracted the runner, router, console and approval service from a private system that ran 13 scheduled workflows. The original deployment scripts, operational prompts and private records stay outside this repository. The public edition is a July 2026 snapshot. Existing settings keep the `FOUNDER_OS_` prefix for compatibility.

Before configuring a live model, see the [example settings](.env.example), [authority model](docs/authority-model.md) and [secrets policy](docs/secrets-policy.md).

[MIT licence](LICENSE) · [Navid Broumandfar](https://navidbr.me)

[Original technical reference](https://github.com/NavidBroumandfar/agent-terrarium/blob/421dfbb2361e576634c463dc9c3e4002c1cf3506/README.md)
