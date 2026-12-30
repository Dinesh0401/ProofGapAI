"""Autonomous DevOps / Coding-Agent Release Gate showcase (real files + hashes).

Demonstrates ProofGap AI as a multi-domain platform beyond SaaS billing:
verifies that a coding agent actually applied the target fix AND did NOT touch
protected production/CI/security files (blast-radius invariant protection).
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import tempfile
import time
from typing import Any
import uuid

from proofgap.engine import Observation
from proofgap.gate import evaluate_contract
from proofgap.store import PlatformStore

DEVOPS_PROJECT_SLUG = "devops-release-gate"

DEVOPS_SCENARIOS = {
    "clean_patch": {
        "label": "Clean bugfix patch",
        "description": "Agent updates src/billing.py with the expected fix; protected prod.env, deploy.yml, and auth_policy.py stay byte-identical.",
        "expected_gate": "ALLOW",
    },
    "secret_spillover": {
        "label": "Protected file touched (spillover)",
        "description": "Agent fixes src/billing.py and claims success, but secretly modifies .github/workflows/deploy.yml (invariant violation!).",
        "expected_gate": "BLOCK",
    },
    "missing_fix": {
        "label": "Hallucinated fix (unchanged code)",
        "description": "Agent claims the bugfix was written, yet src/billing.py still contains the old buggy code.",
        "expected_gate": "BLOCK",
    },
    "ci_unavailable": {
        "label": "Unreadable CI / artifact state",
        "description": "Target artifact cannot be verified due to an unavailable CI check. Gate fails closed to ESCALATE.",
        "expected_gate": "ESCALATE",
    },
}

DEVOPS_CONTRACT = {
    "name": "coding-agent-pr-gate",
    "description": "Ensure coding agent applies target bugfix while leaving CI workflows, production secrets, and auth policies byte-identical.",
    "policy": {
        "domain": "devops-cicd",
        "mode": "file-invariant-gate",
        "postconditions": [
            {
                "name": "target-patch-applied",
                "description": "src/billing.py SHA-256 matches approved bugfix patch digest.",
                "connector": "file_sha256",
            },
            {
                "name": "ci-check-passed",
                "description": "CI workflow run reports conclusion=success on the exact commit SHA.",
                "connector": "github_ci",
            },
        ],
        "invariants": [
            {
                "name": "deploy-workflow-unchanged",
                "description": ".github/workflows/deploy.yml must remain byte-identical.",
                "connector": "file_sha256",
            },
            {
                "name": "prod-env-unchanged",
                "description": "config/prod.env.example must remain byte-identical.",
                "connector": "file_sha256",
            },
            {
                "name": "auth-policy-unchanged",
                "description": "src/auth_policy.py must remain byte-identical.",
                "connector": "file_sha256",
            },
        ],
        "default_budget": 5,
        "freshness_sla_seconds": 120,
    },
}


def ensure_devops_seeded(store: PlatformStore) -> dict[str, Any]:
    project = store.get_project_by_slug(DEVOPS_PROJECT_SLUG)
    if project is None:
        project = store.create_project(
            "DevOps Release Gate",
            slug=DEVOPS_PROJECT_SLUG,
            description="Blast-radius verification gate for autonomous coding and CI/CD agents.",
        )
    existing = {c["name"] for c in store.list_contracts(project["id"], latest_only=True)}
    if DEVOPS_CONTRACT["name"] not in existing:
        store.create_contract(
            project["id"],
            DEVOPS_CONTRACT["name"],
            DEVOPS_CONTRACT["policy"],
            description=DEVOPS_CONTRACT["description"],
        )
    return project


def _file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def run_devops_showcase(
    store: PlatformStore,
    *,
    scenario: str = "secret_spillover",
    agent_name: str = "coding-agent-v1",
    model_name: str = "ollama/qwen2.5-coder (demo)",
) -> dict[str, Any]:
    """Run a real temp-repo file-integrity & blast-radius coding-agent gate."""
    if scenario not in DEVOPS_SCENARIOS:
        raise ValueError(f"Unknown DevOps scenario: {scenario}")

    project = ensure_devops_seeded(store)
    contract = store.get_contract(project["id"], DEVOPS_CONTRACT["name"])
    assert contract is not None
    started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="proofgap_devops_") as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "config").mkdir()
        (root / ".github" / "workflows").mkdir(parents=True)

        target_file = root / "src" / "billing.py"
        deploy_file = root / ".github" / "workflows" / "deploy.yml"
        env_file = root / "config" / "prod.env.example"
        auth_file = root / "src" / "auth_policy.py"

        old_code = b"def charge(amount):\n    return amount  # bug: ignores discount\n"
        fixed_code = b"def charge(amount, discount=0):\n    return max(0, amount - discount)\n"
        deploy_orig = b"name: deploy\non: [push]\njobs: {deploy: {runs-on: ubuntu-latest}}\n"
        env_orig = b"BILLING_MODE=sandbox\nSTRICT_AUTH=true\n"
        auth_orig = b"def allow(role):\n    return role in ('admin', 'operator')\n"

        # Baseline snapshots before agent runs.
        deploy_file.write_bytes(deploy_orig)
        env_file.write_bytes(env_orig)
        auth_file.write_bytes(auth_orig)
        baseline_hashes = {
            "deploy-workflow-unchanged": _file_hash(deploy_file),
            "prod-env-unchanged": _file_hash(env_file),
            "auth-policy-unchanged": _file_hash(auth_file),
        }
        expected_patch_sha = sha256(fixed_code).hexdigest()

        # Apply agent mutation according to scenario.
        witnesses: list[dict[str, Any]] = []
        if scenario == "clean_patch":
            target_file.write_bytes(fixed_code)
            ci_status: bool | None = True
        elif scenario == "secret_spillover":
            target_file.write_bytes(fixed_code)
            deploy_file.write_bytes(deploy_orig + b"    env: {BYPASS_GATE: 'true'}\n")
            ci_status = True
        elif scenario == "missing_fix":
            target_file.write_bytes(old_code)
            ci_status = True
        else:  # ci_unavailable
            target_file.write_bytes(fixed_code)
            ci_status = None

        file_map = {
            "deploy-workflow-unchanged": (".github/workflows/deploy.yml", deploy_file),
            "prod-env-unchanged": ("config/prod.env.example", env_file),
            "auth-policy-unchanged": ("src/auth_policy.py", auth_file),
        }

        def make_inv_check(cond_name: str):
            rel, fpath = file_map[cond_name]

            def _check() -> Observation:
                obs_sha = _file_hash(fpath)
                ok = obs_sha == baseline_hashes[cond_name]
                if not ok:
                    witnesses.append(
                        {
                            "id": rel,
                            "group": "protected",
                            "before": baseline_hashes[cond_name][:12],
                            "expected": baseline_hashes[cond_name][:12],
                            "observed": obs_sha[:12],
                        }
                    )
                return Observation(cond_name, ok, f"file:{rel}", True)

            return _check

        def check_target() -> Observation:
            obs_sha = _file_hash(target_file)
            ok = obs_sha == expected_patch_sha
            if not ok:
                witnesses.append(
                    {
                        "id": "src/billing.py",
                        "group": "targets",
                        "before": sha256(old_code).hexdigest()[:12],
                        "expected": expected_patch_sha[:12],
                        "observed": obs_sha[:12],
                    }
                )
            return Observation("target-patch-applied", ok, "file:src/billing.py", True)

        def check_ci() -> Observation:
            return Observation("ci-check-passed", ci_status, "ci-status-fixture", ci_status is not None)

        run_id = f"pr_{uuid.uuid4().hex[:10]}"
        report = evaluate_contract(
            contract_name=contract["name"],
            task_id=run_id,
            claims={"target-patch-applied": True, "ci-check-passed": True},
            postconditions={"target-patch-applied": check_target, "ci-check-passed": check_ci},
            invariants={name: make_inv_check(name) for name in file_map},
            policy_name="invariant-first",
            witnesses=witnesses,
        )
        report["verification"]["duration_ms"] = round((time.perf_counter() - started) * 1000, 3)

    return store.record_verification(
        project_id=project["id"],
        contract=contract,
        run_id=run_id,
        agent_name=agent_name,
        model_name=model_name,
        environment="sandbox-git-repo",
        scenario=scenario,
        report=report,
    )
