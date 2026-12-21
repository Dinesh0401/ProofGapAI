"""Integration tests against actual temporary files and SQLite databases."""
import unittest
from proofgap.workflow_benchmark import CASES, POLICIES, benchmark, summarize, trial


class LocalWorkflowBenchmarkTests(unittest.TestCase):
    def test_pairing_budget_and_integrity(self):
        rows = benchmark(repeats=1)
        self.assertEqual(len(rows), len(CASES) * len(POLICIES) * 3)
        for case in CASES:
            matched = [r for r in rows if r["case"] == case.name]
            self.assertEqual(len({r["actual_completed"] for r in matched}), 1)
            self.assertEqual(
                matched[0]["actual_completed"], not (case.wrong or case.omitted)
            )
        for row in rows:
            self.assertGreaterEqual(row["latency_ms"], 0)
            self.assertEqual(row["cost"], row["checks"])
            if row["policy"] != "exhaustive":
                self.assertLessEqual(row["cost"], row["budget"])
            if row["policy"] != "trust-agent":
                self.assertFalse(not row["actual_completed"] and row["decision"] == "VERIFIED")
                self.assertFalse(row["actual_completed"] and row["decision"] == "DISPROVED")

    def test_incomplete_and_inaccessible_are_distinct(self):
        expected = {
            "complete": "VERIFIED", "wrong-row": "DISPROVED",
            "missing-manifest": "UNKNOWN", "unavailable-good-file": "UNKNOWN",
            "unavailable-bad-row": "UNKNOWN",
            "blocked-and-contradicted": "DISPROVED",
        }
        for case in CASES:
            if case.name in expected:
                rows = trial(case, 0, budgets=(4,))
                for row in rows:
                    if row["policy"] != "trust-agent":
                        self.assertEqual(row["decision"], expected[case.name], row)

    def test_summary_denominators(self):
        results = summarize(benchmark(1, budgets=(4,)))
        trust = next(row for row in results if row["policy"] == "trust-agent")
        self.assertEqual(trust["false_verification_rate"], 1)
        self.assertEqual(trust["false_disproof_rate"], 0)
        self.assertEqual(trust["coverage"], 1)
        self.assertEqual(trust["mean_cost"], 0)
        self.assertEqual(trust["n"], len(CASES))
        for row in results:
            if row["policy"] != "trust-agent":
                self.assertEqual(row["false_verification_rate"], 0)
                self.assertEqual(row["false_disproof_rate"], 0)


if __name__ == "__main__":
    unittest.main()
