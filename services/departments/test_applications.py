import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import applications  # noqa: E402


class ApplicationTrackingTests(unittest.TestCase):
    def test_status_roundtrip_pipeline_and_counts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = root / "career-apply-acme"
            applications.write_status(a, "packaged")
            applications.write_status(a, "applied", followup_due="2020-01-01", note="via portal")
            board = applications.pipeline(root)
            self.assertEqual([x["id"] for x in board["applied"]], ["career-apply-acme"])
            self.assertEqual(board["packaged"], [])
            record = applications.read_status(a)
            self.assertEqual(len(record["events"]), 2)
            self.assertIn("via portal", record["events"][-1]["action"])
            counts = applications.outcome_counts(root)
            self.assertEqual(counts["applications_active"], 1)
            self.assertEqual(counts["applications_this_week"], 1)
            self.assertEqual(counts["followups_due"], 1)  # 2020 date is overdue

    def test_invalid_status_refused(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                applications.write_status(Path(td) / "x", "ghosted")

    def test_empty_root_is_all_empty(self):
        with tempfile.TemporaryDirectory() as td:
            counts = applications.outcome_counts(Path(td) / "missing")
            self.assertEqual(counts["applications_active"], 0)
            self.assertEqual(counts["followups_due"], 0)


if __name__ == "__main__":
    unittest.main()
