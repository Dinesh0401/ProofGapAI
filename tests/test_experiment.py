from proofgap.experiment import trial

def test_paired_reproducibility():
    assert trial(42)==trial(42)
    assert len(trial(42))==5
    assert len({r['false_claim'] for r in trial(42)})==1

def test_budget_and_safety():
    for seed in range(10):
        for signal in ('aligned','random','inverted'):
            for row in trial(seed,signal=signal):
                assert row['cost']<=5
                assert not (row['false_claim'] and row['decision']=='VERIFIED')
                assert not (not row['false_claim'] and row['decision']=='DISPROVED')

def test_missing():
    assert all(r['decision']=='UNKNOWN' for r in trial(42,missing=1))
