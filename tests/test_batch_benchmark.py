import unittest
from proofgap.batch_benchmark import experiment, summarize


class BenchmarkTests(unittest.TestCase):
    def test_paired_deterministic_budgeted_trials(self):
        rows = list(experiment(19, 3, (1,12)))
        self.assertEqual(rows, list(experiment(19, 3, (1,12))))
        self.assertEqual(len(rows), 3*3*2*5)
        for i in range(0,len(rows),5):
            group = rows[i:i+5]
            self.assertEqual(len({r['ground_truth'] for r in group}), 1)
            self.assertEqual(len({r['blocked_batches'] for r in group}), 1)
            self.assertEqual(len({r['policy'] for r in group}), 5)
            self.assertTrue(all(r['reads'] <= r['budget'] for r in group))
        self.assertTrue(all(r['false_verified']==0 for r in summarize(rows)))
