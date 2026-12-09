from proofgap.experiment import trial

def test_fresh_policy():
    for missing in (0.,.3):
        rows=trial(20000,True,'aligned',missing,6,include_caav=True,include_partial=True)
        assert len(rows)==(12 if missing==0 else 11)
        assert len({r['policy'] for r in rows})==len(rows)
        assert all(r['cost']<=6 for r in rows)
        assert all(not (r['false_claim'] and r['decision']=='VERIFIED') for r in rows)
