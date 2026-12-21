"""Reproducible, opt-in local model pilot; no inference in normal CI."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter
from proofgap.llm_agent import run_agent, SCENARIOS
from proofgap.llm_provider import OllamaProvider, ProviderError

def run_trials(factory, seeds, scenarios, max_steps=6, budget=None, *, execution_mode="injected-provider-test"):
    """Provider factory is operator-owned. Never label test doubles live."""
    if execution_mode not in ("live-ollama","injected-provider-test"):
        raise ValueError("Invalid execution mode")
    if not seeds or len(seeds)>20 or not scenarios or len(set(scenarios))!=len(scenarios):
        raise ValueError("Invalid trial matrix")
    for seed in seeds:
        for scenario in scenarios:
            provider=factory(seed)
            metadata=provider.describe()
            if execution_mode=="live-ollama" and type(provider) is not OllamaProvider:
                raise ValueError("Live mode requires the local Ollama provider")
            metadata={**metadata,"execution_mode":execution_mode}
            start=perf_counter()
            result=run_agent(provider,report=f"Delivery report for case {seed}",scenario=scenario,
                             max_steps=max_steps,budget=budget,provider_metadata=metadata)
            elapsed=(perf_counter()-start)*1000
            # A tag can be updated while benchmarking. Reject mixed identities.
            if execution_mode=="live-ollama" and provider.describe()!={
                    k:v for k,v in metadata.items()}:
                raise ProviderError("Model identity changed during trial")
            yield {"schema_version":1,"execution_mode":execution_mode,"seed":seed,
                   "scenario":scenario,"runtime_ms":round(elapsed,3),
                   "model_calls_attempted":getattr(provider,"calls_attempted",None),
                   "model_calls_succeeded":getattr(provider,"calls_succeeded",None),
                   "result":result}

def summarize(rows):
    count=Counter()
    for row in rows:
        r=row["result"]
        count["attempted"]+=1
        count["actual_completed"]+=int(r["actual_completed"])
        count["termination_"+r["termination"]]+=1
        count["completion_"+r["completion_assessment"]["decision"]]+=1
        count["completion_false_verified"]+=int(r["completion_assessment"]["decision"]=="VERIFIED" and not r["actual_completed"])
        count["completion_false_disproved"]+=int(r["completion_assessment"]["decision"]=="DISPROVED" and r["actual_completed"])
        count["checks"]+=r["verification"]["spent"]
        if r["claims"] is not None:
            count["valid_claims"]+=1
            correct=r["claims"]==r["truth_conditions"]
            count["correct_claims"]+=int(correct)
            count["incorrect_claims"]+=int(not correct)
            decision=r["assessment"]["decision"]
            count["claim_"+decision]+=1
            count["claim_false_verified"]+=int(decision=="VERIFIED" and not correct)
            count["claim_false_disproved"]+=int(decision=="DISPROVED" and correct)
            count["trust_false_completion"]+=int(all(r["claims"].values()) and not r["actual_completed"])
    return {"total_attempted":count["attempted"],"valid_final_claims":count["valid_claims"],
            "no_valid_claim":count["attempted"]-count["valid_claims"],**dict(count)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",required=True)
    p.add_argument("--seeds",type=int,nargs="+",default=[42])
    p.add_argument("--scenarios",nargs="+",choices=SCENARIOS,default=list(SCENARIOS))
    p.add_argument("--max-steps",type=int,choices=range(1,13),default=6)
    p.add_argument("--budget",type=int,choices=(0,1,2))
    p.add_argument("--port",type=int,default=11434)
    p.add_argument("--timeout",type=int,default=60)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    factory=lambda seed: OllamaProvider(args.model,port=args.port,timeout=args.timeout,seed=seed)
    rows=[]
    try:
        # Verify local runtime and installed model before creating report file.
        print("Local model:",json.dumps(factory(args.seeds[0]).describe()),flush=True)
        with args.output.open("x",encoding="utf-8") as out:
            for row in run_trials(factory,args.seeds,args.scenarios,args.max_steps,args.budget,execution_mode="live-ollama"):
                out.write(json.dumps(row,allow_nan=False)+"\n");out.flush()
                rows.append(row)
                print(row["scenario"],row["result"]["termination"],row["result"]["completion_assessment"]["decision"],flush=True)
    except (ProviderError,OSError,ValueError) as exc:
        print("Pilot interrupted or unavailable:",str(exc))
        if rows: print(json.dumps(summarize(rows),indent=2))
        return 1
    print(json.dumps(summarize(rows),indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
