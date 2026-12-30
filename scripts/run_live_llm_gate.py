"""Run a REAL free LLM agent (Ollama / Gemini free tier / Groq) through ProofGap Gate.

Examples:
    python -m scripts.run_live_llm_gate --provider ollama --model qwen2.5:1.5b
    set GEMINI_API_KEY=... && python -m scripts.run_live_llm_gate --provider gemini
"""
from __future__ import annotations

import argparse
from pathlib import Path
import os

from proofgap.live_agent import call_free_llm, execute_live_agent_gate
from proofgap.store import PlatformStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a live free LLM agent through ProofGap AI")
    parser.add_argument("--provider", choices=["ollama", "gemini", "openai_compat"], default="ollama")
    parser.add_argument("--model", default=None)
    parser.add_argument("--budget", type=int, default=12)
    args = parser.parse_args()

    db_path = Path(os.environ.get("PROOFGAP_PLATFORM_DB", "data/proofgap-platform.db"))
    store = PlatformStore(db_path)

    rec = execute_live_agent_gate(
        store,
        plan_provider=lambda prompt: call_free_llm(prompt, provider=args.provider, model=args.model),
        budget=args.budget,
    )
    print(f"[{rec['gate_action']}] {rec['summary']}")
    print(f"Tool trace: {rec['report']['tool_trace']}")
    print(f"Witnesses:  {rec['report']['witnesses'][:5]}")
    print(f"Receipt ID: {rec['id']} | entry_hash={rec['entry_hash'][:24]}...")


if __name__ == "__main__":
    main()
