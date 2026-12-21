import unittest
from proofgap.batch import inspect_batch
from proofgap.batch_history import collect_audit, fit_history, HistoricalAudit
from proofgap.batch_policy import RiskPlanner
from proofgap.history_benchmark import evaluate


class HistoryTests(unittest.TestCase):
    def audit(self, values, before=None):
        return collect_audit(before or {1: False,2: False,3:False},
                             lambda ids: [(k,values[k]) for k in ids if k in values],
                             targets={1,2,3}, size=1)

    def test_complete_joint_patterns_and_missing_exclusion(self):
        failed = self.audit({1:False,2:False,3:True})
        clean = self.audit({1:True,2:True,3:True})
        missing = self.audit({1:True,2:False})
        self.assertEqual(failed.outcomes,(False,False,True))
        self.assertEqual(missing.outcomes,(True,False,None))
        model = fit_history([failed]*8+[clean,missing],smoothing=4)
        self.assertEqual((model.complete,model.excluded),(9,1))
        risks = RiskPlanner(model.hypotheses,[1,2,3]).risks([1,2,3])
        self.assertAlmostEqual(risks[1],9/13)
        self.assertAlmostEqual(risks[3],1/13)

    def test_incompatible_and_malformed_audits(self):
        a = self.audit({1:True,2:True,3:True})
        for other in [HistoricalAudit(a.contract,(True,True,1)), HistoricalAudit((),()),
                      HistoricalAudit(a.contract,(True,))]:
            with self.assertRaises(ValueError):
                fit_history([a,other])
        with self.assertRaises(ValueError):
            fit_history([self.audit({})])

    def test_training_is_not_evidence(self):
        model = fit_history([self.audit({1:False,2:True,3:True})]*10)
        for policy in ['history-risk','history-explore']:
            run = inspect_batch({1:False,2:False,3:False}, lambda ids: [],
                                targets={1,2,3},size=1,budget=3,policy=policy,history=model)
            self.assertEqual(run['assessment']['decision'],'UNKNOWN')
            self.assertEqual(run['spent'],3)
            with self.assertRaises(ValueError):
                inspect_batch({1:False,2:False,3:False}, lambda ids: [],
                              targets={1,2,3},size=2,budget=3,policy=policy,history=model)

    def test_exploration_and_reproducibility(self):
        model = fit_history([self.audit({1:False,2:True,3:True})])
        kwargs = dict(targets={1,2,3},size=1,budget=3,policy='history-explore',
                      history=model,exploration=1,seed=5)
        call = lambda: inspect_batch({1:False,2:False,3:False},
                                     lambda ids: [(k,True) for k in ids],**kwargs)
        self.assertEqual(call(),call())
        self.assertEqual(call()['assessment']['decision'],'VERIFIED')
        self.assertEqual([t['selection'] for t in call()['trace']],['explore']*3)

    def test_paired_independent_evaluation(self):
        rows = list(evaluate(15,16,2,(3,)))
        self.assertEqual(rows,list(evaluate(15,16,2,(3,))))
        self.assertEqual(len(rows),3*2*7)
        self.assertEqual({r['history_complete'] for r in rows},{120})
        self.assertEqual({r['history_excluded'] for r in rows},{20})
        for i in range(0,len(rows),7):
            self.assertEqual(len({r['ground_truth'] for r in rows[i:i+7]}),1)
        with self.assertRaises(ValueError):
            list(evaluate(15,15,1))
