import unittest
from proofgap.batch import inspect_batch, run_demo


class BatchTests(unittest.TestCase):
    def test_order_tradeoff(self):
        for scenario, costs in [('spillover', [1, 11, 1]), ('partial', [12, 10, 2])]:
            runs = run_demo(scenario)['runs']
            self.assertEqual([r['spent'] for r in runs], costs)
            self.assertTrue(all(r['assessment']['decision'] == 'DISPROVED' for r in runs))
        witness = run_demo('spillover', 1)['runs'][0]['witnesses'][0]
        self.assertEqual(witness, dict(id=501, group='protected', before=False,
                                       expected=False, observed=True))

    def test_missing_and_budget(self):
        for scenario, budget, unknown in [('restricted', 12, 50), ('clean', 0, 600),
                                           ('clean', 11, 50), ('clean', 12, 0)]:
            for r in run_demo(scenario, budget)['runs']:
                self.assertEqual(len(r['assessment']['unresolved']), unknown)
                self.assertEqual(r['assessment']['decision'], 'UNKNOWN' if unknown else 'VERIFIED')
                self.assertLessEqual(r['spent'], budget)

    def test_invalid_reader(self):
        for rows in [[(1, 1)], [(1, True), (1, True)], [(2, True)], []]:
            r = inspect_batch({1: False}, lambda ids: rows, targets={1}, budget=1,
                              policy='targets-first')
            self.assertEqual(r['assessment']['decision'], 'UNKNOWN')

    def test_existing_protected_state_and_noncontiguous_ids(self):
        before = {7: True, 44: False, 81: True}
        r = inspect_batch(before, lambda ids: [(k, True) for k in ids],
                          targets={44}, budget=2, policy='protected-first')
        self.assertEqual(r['assessment']['decision'], 'VERIFIED')
