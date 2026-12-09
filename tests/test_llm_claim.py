from proofgap.llm_claim import evaluate_claim
from hashlib import sha256

def test_model_claim_not_evidence(tmp_path):
    (tmp_path/'output.txt').write_bytes(b'wrong')
    result=evaluate_claim(tmp_path,'task',sha256(b'expected').hexdigest(),'ok',True)
    assert result['false_completion']
    assert result['assessment'].decision.value=='DISPROVED'
