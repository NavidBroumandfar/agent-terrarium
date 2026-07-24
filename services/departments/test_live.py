import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approvals  # noqa: E402
import live  # noqa: E402


class LiveStatusTests(unittest.TestCase):
    def test_build_status_reads_receipts_and_crons(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            outbox = root / "ceo" / "outbox"
            outbox.mkdir(parents=True)
            (outbox / "receipt.json").write_text(json.dumps(
                {"finished_at": "2026-07-07T06:00:00+00:00",
                 "steps": [{"role": "x", "route": "cli", "backend": "cli:claude"}]}
            ))
            cron = root / "jobs.json"
            cron.write_text(json.dumps({"jobs": [
                {"name": "founder-os-dept-ceo-brief", "schedule": "0 8 * * 1",
                 "last_status": "ok", "last_run_at": "t", "next_run_at": "t2", "paused_at": None},
                {"name": "unrelated-job", "schedule": "* * * * *"},
            ]}))
            status = live.build_status(root, {"primary": cron})
        self.assertIn("ceo", status["departments"])
        self.assertEqual(status["departments"]["ceo"]["finished_at"], "2026-07-07T06:00:00+00:00")
        names = [c["name"] for c in status["crons"]]
        self.assertEqual(names, ["founder-os-dept-ceo-brief"])
        self.assertFalse(status["crons"][0]["paused"])

    def test_build_status_tolerates_missing_everything(self):
        with tempfile.TemporaryDirectory() as td:
            status = live.build_status(Path(td), {"primary": Path(td) / "absent.json"})
        self.assertEqual(status["crons"], [])
        self.assertTrue(all(d["finished_at"] == "" for d in status["departments"].values()))

    def test_build_status_counts_pending_approvals(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            approvals = root / "approvals"
            pending = approvals / "pending"
            pending.mkdir(parents=True)
            (pending / "a.json").write_text("{}")
            (pending / "b.json").write_text("{}")
            status = live.build_status(root / "state", {}, approvals)
        self.assertEqual(status["pending_approvals"], 2)


class HandleActionTests(unittest.TestCase):
    def _paths(self, repo: Path) -> dict:
        return {
            "repo": repo,
            "state_root": repo / ".runtime" / "departments",
            "approvals_root": repo / ".runtime" / "approvals",
        }

    def _make_pending(self, paths: dict, approval_id: str, phrase: str = "yes really do it") -> Path:
        pending_dir = paths["approvals_root"] / "pending"
        pending_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "id": approval_id,
            "class": "send_email",
            "summary": "Send the followup email",
            "effect": "Sends one email to a real inbox",
            "phrase": phrase,
            "created_at": "2026-07-07T00:00:00+00:00",
        }
        path = pending_dir / f"{approval_id}.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def test_approve_external_phraseless_record_never_approvable(self):
        # A pending record lacking a phrase must fail closed — "" == "" must not open the gate.
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            pending_path = self._make_pending(paths, "act0", phrase="")
            status, result = live.handle_action(
                {"action": "approve_external", "id": "act0", "phrase": ""}, paths
            )
            self.assertEqual(status, 403)
            self.assertFalse(result["ok"])
            self.assertTrue(pending_path.is_file())
            self.assertFalse((paths["approvals_root"] / "approved" / "act0.json").exists())

    def test_approve_external_phrase_mismatch_stays_pending(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            pending_path = self._make_pending(paths, "act1")
            status, result = live.handle_action(
                {"action": "approve_external", "id": "act1", "phrase": "wrong phrase"}, paths
            )
            self.assertEqual(status, 403)
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "phrase mismatch")
            self.assertTrue(pending_path.is_file())
            self.assertFalse((paths["approvals_root"] / "approved" / "act1.json").exists())

    def test_approve_external_correct_phrase_moves_to_approved(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            pending_path = self._make_pending(paths, "act2", phrase="ship it now")
            status, result = live.handle_action(
                {"action": "approve_external", "id": "act2", "phrase": "ship it now"}, paths
            )
            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])
            self.assertFalse(pending_path.exists())
            approved_path = paths["approvals_root"] / "approved" / "act2.json"
            self.assertTrue(approved_path.is_file())
            approved = json.loads(approved_path.read_text())
            self.assertIn("approved_at", approved)

    def test_approve_with_no_executor_reports_none(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            self._make_pending(paths, "act3", phrase="go")
            status, result = live.handle_action({"action": "approve_external", "id": "act3", "phrase": "go"}, paths)
            self.assertEqual(status, 200)
            self.assertEqual(result["executed"]["status"], "none")

    def test_career_apply_executor_is_allowlisted(self):
        self.assertIn("scripts/vps/founder-os-career-apply-package.sh", live.APPROVAL_EXECUTORS)

    def test_run_executor_refuses_non_allowlisted_script(self):
        with tempfile.TemporaryDirectory() as td:
            out = live.run_executor("scripts/vps/evil.sh", Path(td))
            self.assertEqual(out["status"], "refused")

    def test_run_executor_refuses_path_escape(self):
        with tempfile.TemporaryDirectory() as td:
            out = live.run_executor("../../etc/passwd", Path(td))
            self.assertEqual(out["status"], "refused")

    def test_approve_external_path_traversal_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            status, result = live.handle_action(
                {"action": "approve_external", "id": "../../etc/passwd", "phrase": "x"}, paths
            )
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])

    def test_memory_reject_path_traversal_filename_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            status, result = live.handle_action(
                {"action": "memory", "op": "reject", "file": "../../secrets.md"}, paths
            )
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])

    def test_unknown_action_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            status, result = live.handle_action({"action": "delete_everything"}, paths)
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])

    def test_run_action_rejects_unknown_department(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self._paths(Path(td))
            status, result = live.handle_action({"action": "run", "department": "not-a-real-dept"}, paths)
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])


class CreateApprovalTests(unittest.TestCase):
    def _create(self, root: Path, **overrides):
        kwargs = dict(
            approval_id="career-apply-1", action_class="career-apply",
            summary="Apply to X", effect="Builds an apply package", phrase="package it up",
        )
        kwargs.update(overrides)
        return approvals.create_approval(root, **kwargs)

    def test_creates_schema_valid_record_and_payload(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self._create(root, payload_text="job description text")
            record = json.loads(path.read_text())
            for key in ("id", "class", "summary", "effect", "phrase", "created_at"):
                self.assertIn(key, record)
            payload = root / record["payload"]
            self.assertEqual(payload.read_text(), "job description text")
            # the created record passes the live gate with the right phrase
            paths = {"repo": root, "state_root": root / "state", "approvals_root": root}
            status, result = live.handle_action(
                {"action": "approve_external", "id": "career-apply-1", "phrase": "package it up"}, paths
            )
            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])

    def test_refuses_empty_phrase_bad_id_and_unlisted_executor(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(ValueError):
                self._create(root, phrase="  ")
            with self.assertRaises(ValueError):
                self._create(root, approval_id="../escape")
            with self.assertRaises(ValueError):
                self._create(root, executor="scripts/vps/not-allowlisted.sh")

    def test_refuses_duplicate_id(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._create(root)
            with self.assertRaises(ValueError):
                self._create(root)

    def test_one_click_internal_executor_approves_without_phrase(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._create(root, phrase="", one_click=True,
                         executor="scripts/vps/founder-os-career-apply-package.sh")
            paths = {"repo": root, "state_root": root / "state", "approvals_root": root}
            status, result = live.handle_action(
                {"action": "approve_external", "id": "career-apply-1", "phrase": ""}, paths
            )
            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])

    def test_one_click_refused_for_external_executor(self):
        # creator refuses it...
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                self._create(Path(td), phrase="", one_click=True,
                             executor="scripts/vps/founder-os-outlook-draft-write-proof.sh")
        # ...and the gate refuses a hand-crafted one too (defense in depth)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            paths = {"repo": root, "state_root": root / "state", "approvals_root": root}
            pending_dir = paths["approvals_root"] / "pending"
            pending_dir.mkdir(parents=True)
            (pending_dir / "sneaky.json").write_text(json.dumps({
                "id": "sneaky", "one_click": True, "phrase": "",
                "executor": "scripts/vps/founder-os-outlook-draft-write-proof.sh",
            }))
            status, result = live.handle_action(
                {"action": "approve_external", "id": "sneaky", "phrase": ""}, paths
            )
            self.assertEqual(status, 403)
            self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
