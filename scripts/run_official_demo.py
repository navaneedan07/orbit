"""ORBIT Forge — Official Reproducible End-to-End Hackathon Demonstration Script.

Demonstrates all 15 required capabilities against a real supported repository
(`pallets/click` pinned at verified baseline commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)
and real persisted Docker, Harbor v0.25.0, and Gemini/Groq benchmark evidence.

Usage:
    # Run the official live end-to-end workflow against http://127.0.0.1:8000:
    .venv\\Scripts\\python.exe scripts\\run_official_demo.py

    # Reset previous demo workflows/projects cleanly (preserves verified Click tasks & real benchmarks):
    .venv\\Scripts\\python.exe scripts\\run_official_demo.py --reset

    # Run in explicitly labeled demo execution mode when external API quotas are unavailable:
    .venv\\Scripts\\python.exe scripts\\run_official_demo.py --mode demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def reset_demo_workflows() -> None:
    """Safely remove prior demo projects/workflows while preserving verified Click tasks & real benchmarks."""
    from orbit.db import init_db
    from orbit.db.models import (
        BudgetReservationRecord,
        EngineeringTaskRecord,
        ExecutionPlanRecord,
        OptimizationScenarioRecord,
        PatchApprovalRecord,
        ProjectAnalysisRecord,
        ProjectExecutionEventRecord,
        ProjectOutcomeReportRecord,
        ProjectRecord,
        ProjectRequirementRecord,
        UnifiedWorkflowRunRecord,
    )
    from orbit.db.session import SessionLocal

    init_db()
    with SessionLocal() as db:
        for model in (
            UnifiedWorkflowRunRecord,
            PatchApprovalRecord,
            BudgetReservationRecord,
            ProjectOutcomeReportRecord,
            ProjectExecutionEventRecord,
            ExecutionPlanRecord,
            OptimizationScenarioRecord,
            EngineeringTaskRecord,
            ProjectRequirementRecord,
            ProjectAnalysisRecord,
            ProjectRecord,
        ):
            db.query(model).delete()
        db.commit()
    print("[RESET] Cleared prior demo projects/workflows. Preserved verified Click tasks, Harbor packages, and real benchmarks.")


def run_demo(api_base: str, mode: str) -> dict:
    c = httpx.Client(timeout=180.0)

    print("=" * 72)
    print("ORBIT FORGE — OFFICIAL END-TO-END DEMONSTRATION (pallets/click)")
    print("=" * 72)

    # Step 1: Health, Harbor & Provider Diagnostics
    health = c.get(f"{api_base}/api/health").json()
    print(f"\n[1] Platform Health: status={health['status']} | version={health['version']} | docker={health.get('docker_available')} | harbor={health.get('harbor_version')}")
    print(f"    Configured Providers: {health.get('providers')}")

    # Step 2: Verified Click Repository Baseline & Task Factory Evidence
    repos = c.get(f"{api_base}/api/repositories").json()
    tasks = c.get(f"{api_base}/api/v1/task-factory/tasks").json()
    pkgs = c.get(f"{api_base}/api/v1/task-factory/packages").json()
    verified_tasks = [t for t in tasks if t.get("status") == "VERIFIED"]
    oracle_pkgs = [p for p in pkgs if p.get("oracle_status") == "passed"]
    print(f"\n[2] Repository & Task Factory: repos={len(repos)} | verified_tasks={len(verified_tasks)} | harbor_oracle_passed={len(oracle_pkgs)}")
    for vt in verified_tasks:
        print(f"    - {vt['slug']} ({vt['task_type']} / {vt['difficulty']}) | mutation={vt.get('mutation_score')} | oracle={vt.get('harbor_oracle_status')} | nop={vt.get('harbor_nop_status')}")

    # Step 3: Empirical Model Performance Intelligence (Real Runs Only)
    lb = c.get(f"{api_base}/api/v1/models/leaderboard?include_synthetic=false").json()
    print(f"\n[3] Model Intelligence Leaderboard (real_runs={lb['total_evaluated_runs']}, includes_synthetic={lb['includes_synthetic']}):")
    for row in lb.get("leaderboard", []):
        print(
            f"    - {row['model_id']:28s} | valid={row['valid_runs']} (infra_excl={row['infrastructure_failures_excluded']}) "
            f"| completion={row['task_completion_rate']} | cost/success=${row['avg_cost_per_success_usd']} | dur={row['avg_duration_sec']}s"
        )

    # Step 4: Launch Unified 16-Stage Workflow on pallets/click (advances Stages 1..10 -> pauses at Plan Approval Gate)
    wf = c.post(
        f"{api_base}/api/v1/orchestrator/workflows",
        json={
            "name": "pallets/click CLI Validation & Reliability Upgrade (Official Demo)",
            "repo_url": "https://github.com/pallets/click",
            "baseline_commit": "08b803cf32ceb2ae6a772c62d5da42757a897d44",
            "description": (
                "Upgrade pallets/click CLI parameter validation, prefix matching, HelpFormatter safety, "
                "and regression test coverage within a fixed ₹2,500 AI budget."
            ),
            "prd_text": (
                "- IntRange Step Validation: Support step-increment validation in click.IntRange with boundary checks.\n"
                "- Choice Prefix Matching: Add unambiguous case-aware prefix matching to click.Choice.\n"
                "- HelpFormatter Empty-Safety: Harden write_dl against empty rows and deterministic sorting.\n"
                "- Regression & Edge-Case Verification: Verify zero regressions across the Click pytest suite.\n"
            ),
            "technical_constraints": [
                "Hard ₹2,500 budget cap",
                "Zero regressions in existing Click pytest suite",
                "Independent verification (verifier != implementer)",
                "Explicit human approval before applying generated patches",
            ],
            "preferred_stack": ["Python", "Click", "Pytest", "Docker"],
            "deadline_days": 5,
            "total_budget_amount": 2500,
            "currency": "INR",
            "execution_mode": mode,
            "only_configured_providers": True,
            "auto_advance_to_approval": True,
        },
    ).json()

    wf_id = wf["workflow_id"]
    proj_id = wf["project"]["id"]
    print(f"\n[4] Unified 16-Stage Workflow Created: id={wf_id} | stage={wf['current_stage']} ({wf['completed_stages_count']}/16) | status={wf['status']}")
    print(f"    Decomposed Tasks: {wf['task_counts']['total']} | Scenarios Generated: {len(wf['scenarios'])}")
    for sc in wf["scenarios"]:
        print(
            f"    * {sc['scenario_type']:18s} | feasible={sc['feasible']} | proj_cost=${sc['projected_cost_usd']:.5f} "
            f"| reserve=${sc['verification_reserve_usd']:.4f} | P_done={sc['expected_completion_prob']*100:.1f}%"
        )

    # Step 5: Explicitly Approve Balanced Execution Plan
    bal = next(s for s in wf["scenarios"] if s["scenario_type"] == "balanced")
    approved = c.post(f"{api_base}/api/v1/projects/{proj_id}/plans/{bal['plan_id']}/approve").json()
    print(f"\n[5] Approved Balanced Plan: plan_id={approved['plan_id']} | cap=${approved['budget_cap_usd']:.4f} USD")

    # Step 6: Execute Task 1 & Advance through Independent Verification, Spend Reconciliation, Replan Check & Outcome
    done_snap = c.post(
        f"{api_base}/api/v1/orchestrator/workflows/{wf_id}/advance",
        json={"run_until_gate": True, "max_exec_steps": 1, "execution_mode_override": mode},
    ).json()
    print(f"\n[6] Workflow Execution & Reconciliation: status={done_snap['status']} | stages={done_snap['completed_stages_count']}/16")
    print(
        f"    Budget Ledger: actual_spent=${done_snap['budget_ledger'].get('actual_spent_usd', 0):.6f} "
        f"| active_reserved=${done_snap['budget_ledger'].get('active_reserved_usd', 0):.6f} "
        f"| available=${done_snap['budget_ledger'].get('available_for_new_tasks_usd', 0):.4f}"
    )

    # Step 7: Inspect Staged Patch in Approval Center, Approve to Isolated Staging, Verify Original Repo Untouched
    patches = done_snap.get("patch_approvals", [])
    if patches:
        pa = patches[0]
        applied = c.post(
            f"{api_base}/api/v1/orchestrator/patches/{pa['id']}/decide",
            json={"approve": True, "apply_to_staging": True, "review_notes": "Approved during official demo"},
        ).json()
        print(
            f"\n[7] Patch Approval Gate: id={applied['id']} | status={applied['status']} "
            f"| impl={applied['implementer_model_id']} | verifier={applied['verifier_model_id']} "
            f"| original_repo_untouched={applied['original_repo_untouched']} | rollback_ready={applied['has_rollback_snapshot']}"
        )

    # Step 8: Outcome Report & Data Consistency Audit
    out = c.get(f"{api_base}/api/v1/projects/{proj_id}/outcome").json()
    aud = c.get(f"{api_base}/api/v1/orchestrator/audit").json()
    print(f"\n[8] Independent Outcome Report: status={out['outcome_status']} | {out['quality_summary']}")
    print(f"    Data Consistency Audit: ok={aud['data_consistency_ok']} | orphans={aud['orphan_checks']}")
    print("\n" + "=" * 72)
    print("OFFICIAL DEMO COMPLETE. Open http://localhost:3000 to inspect live state.")
    print("=" * 72)
    return {
        "workflow_id": wf_id,
        "project_id": proj_id,
        "outcome": out,
        "audit": aud,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ORBIT Forge Official Demo")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="ORBIT FastAPI base URL")
    parser.add_argument("--mode", choices=["live", "demo"], default="live", help="Execution mode (live or demo)")
    parser.add_argument("--reset", action="store_true", help="Reset prior demo projects/workflows first")
    args = parser.parse_args()

    if args.reset:
        reset_demo_workflows()
    summary = run_demo(args.api, args.mode)
    out_file = ROOT / "submission" / "official_demo_run.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
