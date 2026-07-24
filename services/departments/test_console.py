"""Console 2.0 tests (stdlib only, no network)."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import console


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (console.STATE_ROOT, console.EMAIL_RECEIPTS_GLOB, console.HERMES_CRON_STORES, console.ORG_MEMORY, console.run_cmd)
        self._orig_apps = console.applications.APPLICATIONS_ROOT
        console.STATE_ROOT = Path(self.tmp.name) / "departments"
        console.EMAIL_RECEIPTS_GLOB = str(Path(self.tmp.name) / "email" / "*tick*.json")
        console.HERMES_CRON_STORES = {"primary": Path(self.tmp.name) / "missing-jobs.json"}
        console.ORG_MEMORY = Path(self.tmp.name) / "org-memory"
        console.applications.APPLICATIONS_ROOT = Path(self.tmp.name) / "applications"
        console.run_cmd = lambda argv: ""

    def tearDown(self):
        (console.STATE_ROOT, console.EMAIL_RECEIPTS_GLOB, console.HERMES_CRON_STORES, console.ORG_MEMORY, console.run_cmd) = self._orig
        console.applications.APPLICATIONS_ROOT = self._orig_apps
        self.tmp.cleanup()

    def seed_department(self, dept: str):
        outbox = console.STATE_ROOT / dept / "outbox"
        (outbox / "history").mkdir(parents=True)
        (outbox / "receipt.json").write_text(
            json.dumps(
                {
                    "finished_at": "2026-07-06T10:00:00+00:00",
                    "steps": [
                        {"role": "analyst", "route": "cli", "backend": "cli:codex", "output_chars": 10, "duration_seconds": 4.2},
                        {"role": "writer", "route": "cli", "backend": "cli:claude", "output_chars": 42, "duration_seconds": 9.1},
                    ],
                    "budget_spent_cents_this_month": 3,
                }
            ),
            encoding="utf-8",
        )
        (outbox / "latest.md").write_text("# Report\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- bullet **bold**\n", encoding="utf-8")
        (outbox / "history" / "2026-07-06T10-00.md").write_text("# Report v1\nolder run\n", encoding="utf-8")
        (outbox / "history" / "2026-07-01T10-00.md").write_text("# Report v0\noldest run\n", encoding="utf-8")

    def test_builds_with_no_data_at_all(self):
        page = console.build_console().read_text(encoding="utf-8")
        for expected in ("Agent Terrarium", "never run", "no tick receipts", "no Hermes cron stores", "Help", "Org memory"):
            self.assertIn(expected, page)

    def test_waiting_strip_outcome_tiles_and_pipeline_board(self):
        (console.applications.APPLICATIONS_ROOT / "career-apply-x").mkdir(parents=True)
        console.applications.write_status(console.applications.APPLICATIONS_ROOT / "career-apply-x", "applied")
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn("Waiting on you", page)
        self.assertIn('data-wait="approvals"', page)
        self.assertIn('data-wait="followups"', page)
        self.assertIn('data-pulse="apps"', page)
        self.assertIn("Application pipeline", page)
        self.assertIn("applications in play", page)

    def test_department_page_shows_pipeline_history_and_report(self):
        self.seed_department("ceo")
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn("cli:claude", page)
        self.assertIn("cli:codex", page)
        self.assertIn("9.1s", page)
        self.assertIn("<b>bold</b>", page)
        self.assertIn("Previous runs", page)
        self.assertIn("oldest run", page)

    def test_html_escapes_untrusted_report_text(self):
        self.seed_department("ceo")
        (console.STATE_ROOT / "ceo" / "outbox" / "latest.md").write_text("<script>alert(1)</script>", encoding="utf-8")
        page = console.build_console().read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", page)

    def test_memory_notes_render_with_wiki_links_and_inbox(self):
        notes = console.ORG_MEMORY / "notes"
        notes.mkdir(parents=True)
        (notes / "alpha.md").write_text("# Alpha\nSee [[beta]].\n", encoding="utf-8")
        (notes / "beta.md").write_text("# Beta\nStandalone.\n", encoding="utf-8")
        inbox = console.STATE_ROOT / "memory" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "career-2026-07-06.md").write_text("# proposals\n- new market fact\n", encoding="utf-8")
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn('class="memlink"', page)
        self.assertIn("linked from", page)
        self.assertIn("new market fact", page)

    def test_cron_table_reads_jobs(self):
        store = Path(self.tmp.name) / "jobs.json"
        store.write_text(
            json.dumps([{"name": "j1", "last_status": "ok", "schedule_display": "every 15m", "next_run_at": "2026-07-07T08:00:00"}]),
            encoding="utf-8",
        )
        console.HERMES_CRON_STORES = {"primary": store}
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn("j1", page)
        self.assertIn("every 15m", page)

    def test_wikilink_with_spaces_renders_link_and_graph_edge(self):
        notes = console.ORG_MEMORY / "notes"
        notes.mkdir(parents=True)
        (notes / "job-market-observations.md").write_text("# Job market observations\nStuff.\n", encoding="utf-8")
        (notes / "alpha.md").write_text("# Alpha\nSee [[job market observations]] for more.\n", encoding="utf-8")
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn('href="#note-job-market-observations"', page)
        graph_json = json.loads(re.search(r'<script type="application/json" id="graph-data">(.*?)</script>', page, re.DOTALL).group(1))
        edges = graph_json["edges"]
        self.assertIn(["alpha", "job-market-observations"], edges)

    def test_frontmatter_stripped_from_rendered_note_and_group_set(self):
        notes = console.ORG_MEMORY / "notes"
        notes.mkdir(parents=True)
        (notes / "alpha.md").write_text(
            "---\ntype: fact\ndepartment: ceo\ndate: 2026-07-06\nsensitivity: low\n---\n\n# Alpha\nBody text.\n",
            encoding="utf-8",
        )
        page = console.build_console().read_text(encoding="utf-8")
        self.assertNotIn("sensitivity: low", page)
        self.assertIn("Body text", page)
        graph_json = json.loads(re.search(r'<script type="application/json" id="graph-data">(.*?)</script>', page, re.DOTALL).group(1))
        alpha_node = next(n for n in graph_json["nodes"] if n["id"] == "alpha")
        self.assertEqual(alpha_node["group"], "fact")
        self.assertEqual(alpha_node["date"], "2026-07-06")

    def test_dept_node_group_is_department(self):
        page = console.build_console().read_text(encoding="utf-8")
        graph_json = json.loads(re.search(r'<script type="application/json" id="graph-data">(.*?)</script>', page, re.DOTALL).group(1))
        dept_node = next(n for n in graph_json["nodes"] if n["id"] == "dept:documentation")
        self.assertEqual(dept_node["group"], "department")

    def test_graph_legend_and_type_chips_present(self):
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn('class="legend"', page)
        self.assertIn('lg-fact', page)
        self.assertIn('lg-entity', page)
        self.assertIn('lg-pattern', page)
        self.assertIn('lg-decision', page)
        for group in ("fact", "entity", "pattern", "decision", "department"):
            self.assertIn(f'data-group="{group}"', page)

    def test_kanban_renders_open_task_card_and_done_collapsed(self):
        tasks_dir = console.STATE_ROOT / "ceo" / "tasks"
        tasks_dir.mkdir(parents=True)
        (tasks_dir / "20260706-090000-0.md").write_text(
            "---\nfrom: ceo\ncreated: 2026-07-06T09:00:00+00:00\n---\n\nFollow up with recruiter\n",
            encoding="utf-8",
        )
        done_dir = tasks_dir / "done"
        done_dir.mkdir()
        (done_dir / "20260701-090000-0.md").write_text(
            "---\nfrom: ceo\ncreated: 2026-07-01T09:00:00+00:00\n---\n\nSend weekly digest\n",
            encoding="utf-8",
        )
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn('id="tasks"', page)
        self.assertIn("Follow up with recruiter", page)
        self.assertIn("from ceo", page)
        self.assertIn("Send weekly digest", page)
        self.assertIn("<details>", page)

    def test_kanban_no_tasks_empty_state(self):
        page = console.build_console().read_text(encoding="utf-8")
        self.assertIn("no tasks yet", page)

    def test_dept_page_shows_access_section_with_input_source_and_invariant(self):
        # Showcase adaptation: ceo.json is held-back IP; documentation.json is the
        # single shipped config, so exercise the access section against it.
        page = console.dept_section("documentation")
        self.assertIn("<h2>Access</h2>", page)
        self.assertIn("README.md", page)
        self.assertIn("No external effects — reads only; all outward actions are fail-closed behind approval.", page)

    def test_access_section_labels_private_career_path_without_content(self):
        # Showcase adaptation: the career-cv config is held-back IP, so test the
        # private-path labeling helper directly with a synthetic private glob.
        label = console.input_source_label(
            {"type": "files", "glob": console.PRIVATE_PATH_PREFIX + "career/cv-master.md"}
        )
        self.assertEqual(
            label, console.PRIVATE_PATH_PREFIX + "career/cv-master.md (private, never in Git)"
        )


if __name__ == "__main__":
    unittest.main()
