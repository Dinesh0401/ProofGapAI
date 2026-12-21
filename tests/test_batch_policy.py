import unittest
from proofgap.batch_policy import RiskPlanner, Hypothesis
from proofgap.batch import inspect_batch, run_demo


class RiskTests(unittest.TestCase):
    def test_posterior_reorders_correlated_batches(self):
        prior = (Hypothesis(frozenset({1, 2}), .6),
                 Hypothesis(frozenset({3}), .3), Hypothesis(frozenset(), .1))
        planner = RiskPlanner(prior, [1, 2, 3])
        self.assertAlmostEqual(planner.risks([2])[2], .6)
        planner.matched(1)
        self.assertAlmostEqual(planner.risks([3])[3], .75)
        self.assertEqual(planner.risks([2])[2], 0)
        for policy, expected in [('adaptive-risk', [1, 3]), ('static-risk', [1, 2])]:
            run = inspect_batch({k: False for k in range(1,4)},
                                lambda ids: [(k, True) for k in ids], targets={1,2,3},
                                size=1, budget=2, policy=policy, hypotheses=prior)
            self.assertEqual([t['ids'][0] for t in run['trace']], expected)
            self.assertEqual(run['assessment']['decision'], 'UNKNOWN')

    def test_unavailable_not_assumed_clean(self):
        prior = (Hypothesis(frozenset({1,2}), .6), Hypothesis(frozenset({3}), .4))
        run = inspect_batch({k: False for k in range(1,4)},
                            lambda ids: [] if ids == (1,) else [(ids[0], True)],
                            targets={1,2,3}, size=1, budget=2,
                            policy='adaptive-risk', hypotheses=prior)
        self.assertEqual([t['ids'][0] for t in run['trace']], [1,2])
        self.assertEqual(run['assessment']['decision'], 'UNKNOWN')

    def test_prior_mismatch_cannot_override_actual_state(self):
        for value, verdict in [(True,'VERIFIED'), (False,'DISPROVED')]:
            run = inspect_batch({1:False, 2:False}, lambda ids: [(k, True if k == 1 else value) for k in ids],
                                targets={1,2}, size=1, budget=2, policy='adaptive-risk',
                                hypotheses=[Hypothesis(frozenset({1}), 1.)])
            self.assertIsNone(run['trace'][1]['estimated_risk'])
            self.assertEqual(run['assessment']['decision'], verdict)

    def test_bad_priors(self):
        for worlds in [[], [Hypothesis(frozenset({9}),1.)],
                       [Hypothesis(frozenset(), float('nan'))],
                       [Hypothesis(frozenset(),0.)]]:
            with self.assertRaises(ValueError):
                RiskPlanner(worlds, [1,2])

    def test_all_demo_budgets(self):
        for scenario in ['spillover','partial','clean','restricted']:
            for budget in range(13):
                r = run_demo(scenario,budget)['runs'][-1]
                self.assertLessEqual(r['spent'], budget)
                self.assertEqual(r['assessment']['decision'] == 'VERIFIED',
                                 scenario == 'clean' and budget == 12)
                if r['assessment']['decision'] == 'DISPROVED':
                    self.assertTrue(r['witnesses'])
