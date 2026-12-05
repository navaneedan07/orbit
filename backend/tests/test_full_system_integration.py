"""Prompt 5 Section 12: 15-Point Full System Integration Test Suite.

Tests every subsystem boundary, concurrency safety, interrupted workflow recovery,
safe patch approval + atomic rollback, SSE streaming, auth boundaries, and end-to-end
orchestration. Each test clearly documents whether it uses real infrastructure or
mocked/demo execution.
"""

from __future__ import annotations

import concurrent.futures
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from orbit.benchmark.intelligence import ModelPerformanceIntelligence
from orbit.config import get_settings
from orbit.db.models import (
    Base,
    BudgetReservationRecord,
    ExecutionPlanRecord,
    HarborPackageRecord,
    ModelBenchmarkResultRecord,
    OptimizationScenarioRecord,
    PatchApprovalRecord,
    ProjectRecord,
    RepositoryAnalysisRecord,
    RepositoryRecord,
    TaskCandidateRecord,
    TaskContractRecord,
    UnifiedWorkflowRunRecord,
    UsageRecord,
    ValidationReportRecord,
)
from orbit.orchestration.budget_guard import BudgetExhaustedError, TransactionalBudgetGuard
from orbit.orchestration.patch_manager import SafePatchApprovalManager
from orbit.orchestration.recovery import FailureRecoveryPolicy
from orbit.orchestration.workflow_orchestrator import WORKFLOW_STAGES, UnifiedWorkflowOrchestrator
from orbit.providers.llm import ProviderInfrastructureError, ProviderRateLimitError


def _make_test_db(tmp_path: Path, name: str = "integration.db"):
    db_file = tmp_path / name
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    return engine, Session


def _seed_verified_factory_and_benchmarks(db) -> tuple[RepositoryRecord, TaskContractRecord]:
    """Seed realistic verified Task Factory, Harbor, and measured Benchmark records."""
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)

    repo = RepositoryRecord(
        name="click",
        repo_url="https://github.com/pallets/click",
        local_path="/tmp/click_test",
        default_branch="main",
    )
    db.add(repo)
    db.flush()

    ra = RepositoryAnalysisRecord(
        repository_id=repo.id,
        baseline_commit_sha="08b803cf32ceb2ae6a772c62d5da42757a897d44",
    )
    db.add(ra)
    db.flush()

    cand = TaskCandidateRecord(
        repository_id=repo.id,
        analysis_id=ra.id,
        slug="click-int-range-step-validation",
        title="Add step increment validation to IntRange",
        task_type="feature_extension",
        difficulty="medium",
        status="accepted",
    )
    db.add(cand)
    db.flush()

    contract = TaskContractRecord(
        candidate_id=cand.id,
        repository_id=repo.id,
        baseline_commit_sha="08b803cf32ceb2ae6a772c62d5da42757a897d44",
        slug="click-int-range-step-validation",
        title="Add step increment validation to IntRange",
        task_type="feature_extension",
        difficulty="medium",
        contract_json={"requirements": ["Validate step parameter"]},
        status="VERIFIED",
    )
    db.add(contract)
    db.flush()

    val = ValidationReportRecord(
        task_contract_id=contract.id,
        overall_passed=True,
        execution_mode="docker",
        mutation_score=1.0,
        alignment_score=1.0,
    )
    db.add(val)

    pkg = HarborPackageRecord(
        task_contract_id=contract.id,
        package_dir="/tmp/harbor/click-int-range-step-validation",
        schema_valid=True,
        oracle_status="passed",
        nop_status="failed_as_expected",
        reproducibility_verified=True,
    )
    db.add(pkg)

    for mid, prov, ok, cost, dur in [
        ("gemini/gemini-2.5-flash", "gemini", True, 0.0019, 14.0),
        ("gemini/gemini-2.5-flash", "gemini", True, 0.0021, 15.0),
        ("groq/openai/gpt-oss-120b", "groq", True, 0.0031, 19.0),
        ("groq/openai/gpt-oss-120b", "groq", False, 0.0033, 21.0),
    ]:
        db.add(
            ModelBenchmarkResultRecord(
                task_contract_id=contract.id,
                model_id=mid,
                provider=prov,
                task_category="feature_extension",
                task_difficulty="medium",
                task_success=ok,
                test_pass_rate=1.0 if ok else 0.25,
                regression_failures=0,
                input_tokens=4200,
                output_tokens=1500,
                inference_cost_usd=cost,
                execution_duration_sec=dur,
                evaluation_json={"outcome_classification": "correct" if ok else "failed"},
                is_synthetic=False,
            )
        )
    db.commit()
    return repo, contract


# ---------------------------------------------------------------------
# Test 1: Concurrent Transactional Budget Enforcement (Zero Overspend!)
# [REAL_CONCURRENCY_STRESS]
# ---------------------------------------------------------------------
def test_concurrent_budget_reservations_never_overspend(tmp_path: Path):
    engine, Session = _make_test_db(tmp_path, "concurrency.db")
    try:
        with Session() as db:
            proj = ProjectRecord(
                name="Concurrency Stress Project",
                total_budget_amount=1.00,
                currency="USD",
                exchange_rate_to_usd=1.0,
                total_budget_usd=1.00,
            )
            db.add(proj)
            db.flush()
            scen = OptimizationScenarioRecord(
                project_id=proj.id,
                scenario_type="balanced",
                total_budget_usd=1.00,
            )
            db.add(scen)
            db.flush()
            plan = ExecutionPlanRecord(
                project_id=proj.id,
                scenario_id=scen.id,
                scenario_type="balanced",
                approved=True,
                budget_cap_usd=1.00,
                spent_usd=0.0,
            )
            db.add(plan)
            db.commit()
            proj_id, plan_id = proj.id, plan.id

        guard = TransactionalBudgetGuard()

        def _worker(idx: int) -> str:
            with Session() as s:
                try:
                    res = guard.reserve_budget(
                        s,
                        project_id=proj_id,
                        plan_id=plan_id,
                        task_id=None,
                        model_id="gemini/gemini-2.5-flash",
                        estimated_max_cost_usd=0.40,
                        idempotency_key=f"concurrent-req-{idx}",
                    )
                    return f"reserved:{res.id}"
                except BudgetExhaustedError:
                    return "rejected"

        # 8 concurrent workers each request $0.40 against a $1.00 hard cap -> MAX 2 can succeed ($0.80 <= $1.00)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(_worker, range(8)))

        reserved_ids = [o.split(":")[1] for o in outcomes if o.startswith("reserved:")]
        rejected_cnt = sum(1 for o in outcomes if o == "rejected")
        assert len(reserved_ids) == 2
        assert rejected_cnt == 6

        # Idempotency retry returns same reservation without double-reserving
        with Session() as db:
            dup = guard.reserve_budget(
                db,
                project_id=proj_id,
                plan_id=plan_id,
                task_id=None,
                model_id="gemini/gemini-2.5-flash",
                estimated_max_cost_usd=0.40,
                idempotency_key="concurrent-req-0",
            ) if outcomes[0].startswith("reserved:") else None
            if dup:
                assert dup.id == outcomes[0].split(":")[1]

            # Settle one reservation with actual cost $0.25 and release the second -> UsageRecord logged
            settlement = guard.settle_reservation(
                db,
                reservation_id=reserved_ids[0],
                actual_cost_usd=0.25,
                input_tokens=3000,
                output_tokens=1000,
                duration_sec=2.1,
                provider="gemini",
            )
            assert settlement["plan_spent_usd"] == 0.25
            guard.release_reservation(db, reservation_id=reserved_ids[1], reason="Cancelled peer task")

            ledger = guard.get_budget_ledger(db, plan_id)
            assert ledger["actual_spent_usd"] == 0.25
            assert ledger["active_reserved_usd"] == 0.0
            assert ledger["available_for_new_tasks_usd"] == 0.75
            assert db.query(UsageRecord).count() == 1
    finally:
        engine.dispose()


# ---------------------------------------------------------------------
# Test 2: Safe Patch Approval, Isolated Staging Apply & Atomic Rollback
# [REAL_FILESYSTEM_ISOLATION]
# ---------------------------------------------------------------------
def test_patch_approval_isolated_apply_and_atomic_rollback(tmp_path: Path):
    engine, Session = _make_test_db(tmp_path, "patches.db")
    try:
        with Session() as db:
            proj = ProjectRecord(
                name="Patch Safety Test",
                total_budget_amount=10.0,
                currency="USD",
                exchange_rate_to_usd=1.0,
                total_budget_usd=10.0,
            )
            db.add(proj)
            db.flush()
            scen = OptimizationScenarioRecord(project_id=proj.id, scenario_type="balanced", total_budget_usd=10.0)
            db.add(scen)
            db.flush()
            plan = ExecutionPlanRecord(
                project_id=proj.id,
                scenario_id=scen.id,
                scenario_type="balanced",
                approved=True,
                budget_cap_usd=10.0,
            )
            db.add(plan)
            db.commit()

            pm = SafePatchApprovalManager()
            staged = pm.stage_patch(
                db,
                project_id=proj.id,
                plan_id=plan.id,
                task_id=None,
                event_id=None,
                implementer_model_id="groq/openai/gpt-oss-120b",
                verifier_model_id="gemini/gemini-2.5-flash",
                verification_passed=True,
                target_files=["src/click/types.py"],
                patch_diff="def validate_step(val, step): return val % step == 0\n",
            )
            assert staged.status == "pending_approval"

            # Path traversal must be rejected
            bad = pm.stage_patch(
                db,
                project_id=proj.id,
                plan_id=plan.id,
                task_id=None,
                event_id=None,
                implementer_model_id="m1",
                verifier_model_id="m2",
                verification_passed=True,
                target_files=["../../escape.py"],
                patch_diff="bad",
            )
            with pytest.raises(ValueError, match="Unsafe target file path"):
                pm.decide_patch(db, approval_id=bad.id, approve=True, apply_to_staging=True)

            # Approve & apply cleanly to isolated staging workspace
            applied = pm.decide_patch(
                db,
                approval_id=staged.id,
                approve=True,
                apply_to_staging=True,
                review_notes="Looks clean",
            )
            assert applied["status"] == "applied"
            assert applied["original_repo_untouched"] is True
            assert applied["has_rollback_snapshot"] is True

            staged_file = (
                get_settings().orbit_data_dir / "staging_patches" / proj.id / "src/click/types.py"
            ).resolve()
            assert staged_file.exists()

            # Atomic rollback removes newly created staged file cleanly
            rolled = pm.rollback_patch(db, approval_id=staged.id, reason="Test rollback")
            assert rolled["status"] == "rolled_back"
            assert "src/click/types.py" in rolled["deleted_files"]
            assert not staged_file.exists()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------
# Test 3: Structured Failure Recovery & Bounded Retry Policy
# [REAL]
# ---------------------------------------------------------------------
def test_failure_recovery_classifies_all_modes_with_bounded_retries():
    policy = FailureRecoveryPolicy()

    c_rate = policy.classify_exception(ProviderRateLimitError("HTTP 429 rate limit exceeded"))
    assert c_rate.category == "rate_limit"
    assert c_rate.retryable is True
    assert c_rate.max_retries == 2
    assert policy.can_retry("rate_limit", 0) is True
    assert policy.can_retry("rate_limit", 2) is False  # Never retries indefinitely!

    c_timeout = policy.classify_exception(ProviderInfrastructureError("Request timed out after 60s"))
    assert c_timeout.category == "provider_timeout"
    assert c_timeout.retryable is True

    c_budget = policy.classify_exception(
        BudgetExhaustedError("Budget cap exceeded", budget_cap_usd=1.0, spent_usd=0.9, active_reserved_usd=0.0, requested_usd=0.2)
    )
    assert c_budget.category == "budget_exhaustion"
    assert c_budget.retryable is False
    assert policy.can_retry("budget_exhaustion", 0) is False

    c_docker = policy.classify_exception(RuntimeError("Docker container exited with code 137"))
    assert c_docker.category == "container_failure"
    assert c_docker.max_retries == 1

    c_harbor = policy.classify_exception(RuntimeError("Harbor lint failed on task.toml"))
    assert c_harbor.category == "harbor_failure"

    c_patch = policy.classify_exception(RuntimeError("Conflicting patch does not apply cleanly"))
    assert c_patch.category == "conflicting_patch"
    assert c_patch.retryable is False


# ---------------------------------------------------------------------
# Test 4: Full 16-Stage Orchestrator, Interrupted Workflow Resume, SSE & Auth
# [REAL_ORCHESTRATOR + DEMO_EXECUTION_MODE]
# ---------------------------------------------------------------------
def test_full_16_stage_orchestrator_resume_sse_and_auth_api(tmp_path: Path, monkeypatch):
    from orbit.api.main import app
    from orbit.db import get_db

    engine, Session = _make_test_db(tmp_path, "full_e2e.db")
    with Session() as seed_db:
        _seed_verified_factory_and_benchmarks(seed_db)

    def _override_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    # Point SSE generator's SessionLocal to our isolated test DB as well
    import orbit.api.orchestration_router as orch_router_mod

    monkeypatch.setattr(orch_router_mod, "SessionLocal", Session)
    app.dependency_overrides[get_db] = _override_db

    try:
        client = TestClient(app)

        # 1. Start unified 16-stage workflow (auto-advances stages 1..10 -> pauses at Stage 11 Plan Approval Gate!)
        r_create = client.post(
            "/api/v1/orchestrator/workflows",
            json={
                "name": "Click E2E Integration Test",
                "description": "Add validation and regression tests",
                "prd_text": (
                    "- IntRange Step Validation: Validate step increments cleanly.\n"
                    "- Choice Prefix Matching: Support unambiguous prefix matching.\n"
                ),
                "preferred_stack": ["Python", "Click", "Pytest"],
                "technical_constraints": ["Hard budget cap", "Zero regressions"],
                "deadline_days": 5,
                "total_budget_amount": 5000,
                "currency": "INR",
                "execution_mode": "demo",
                "only_configured_providers": False,
                "auto_advance_to_approval": True,
            },
        )
        assert r_create.status_code == 200, r_create.text
        snap = r_create.json()
        wf_id = snap["workflow_id"]
        proj_id = snap["project"]["id"]
        assert snap["status"] == "awaiting_approval"
        assert snap["current_stage"] == "plan_approved"
        assert snap["completed_stages_count"] == 10
        assert len(snap["scenarios"]) == 3

        # 2. Simulate an interrupted workflow mid-flight -> reset status to "paused" & verify safe resume!
        with Session() as db:
            wf_rec = db.query(UnifiedWorkflowRunRecord).filter(UnifiedWorkflowRunRecord.id == wf_id).first()
            wf_rec.status = "paused"
            db.commit()

        # Approve the balanced plan via API
        bal_plan_id = next(s["plan_id"] for s in snap["scenarios"] if s["scenario_type"] == "balanced")
        r_app = client.post(f"/api/v1/projects/{proj_id}/plans/{bal_plan_id}/approve")
        assert r_app.status_code == 200

        # 3. Resume interrupted workflow -> executes remaining stages 11..16 cleanly without re-running 1..10!
        r_res = client.post(
            f"/api/v1/orchestrator/workflows/{wf_id}/resume",
            json={"max_exec_steps": 10, "execution_mode_override": "demo"},
        )
        assert r_res.status_code == 200, r_res.text
        done_snap = r_res.json()
        assert done_snap["status"] == "completed"
        assert done_snap["completed_stages_count"] == 16
        assert done_snap["outcome"]["outcome_status"] == "fully_completed"
        assert done_snap["budget_ledger"]["actual_spent_usd"] > 0
        assert done_snap["budget_ledger"]["active_reserved_usd"] == 0.0
        assert len(done_snap["patch_approvals"]) >= 2

        # 4. Inspect Approval Center -> approve & apply first patch, then rollback
        r_ac = client.get("/api/v1/orchestrator/approvals")
        assert r_ac.status_code == 200
        assert r_ac.json()["counts"]["pending_patches"] >= 2
        first_patch_id = r_ac.json()["patches"][0]["id"]

        r_pa = client.post(
            f"/api/v1/orchestrator/patches/{first_patch_id}/decide",
            json={"approve": True, "apply_to_staging": True, "review_notes": "Approved in integration test"},
        )
        assert r_pa.status_code == 200
        assert r_pa.json()["status"] == "applied"

        r_rb = client.post(
            f"/api/v1/orchestrator/patches/{first_patch_id}/rollback",
            json={"reason": "Verify rollback"},
        )
        assert r_rb.status_code == 200
        assert r_rb.json()["status"] == "rolled_back"

        # 5. Verify SSE Live Monitoring stream emits valid real snapshot event
        r_sse = client.get(f"/api/v1/orchestrator/workflows/{wf_id}/stream?max_events=1&interval_sec=0.2")
        assert r_sse.status_code == 200
        assert "text/event-stream" in r_sse.headers["content-type"]
        assert "event: snapshot" in r_sse.text
        assert wf_id in r_sse.text

        # 6. Verify System Data Consistency & Security Audit reports 0 orphans
        r_aud = client.get("/api/v1/orchestrator/audit")
        assert r_aud.status_code == 200
        assert r_aud.json()["data_consistency_ok"] is True
        assert r_aud.json()["security_controls"]["original_repo_protected_from_auto_apply"] is True

        # 7. Verify Cancel workflow works safely on a new workflow
        r_wf2 = client.post(
            "/api/v1/orchestrator/workflows",
            json={
                "name": "Cancellable Workflow",
                "description": "Test safe cancel",
                "prd_text": "- Feature A: Build feature A.\n",
                "total_budget_amount": 100,
                "currency": "USD",
                "auto_advance_to_approval": False,
            },
        )
        wf2_id = r_wf2.json()["workflow_id"]
        r_can = client.post(f"/api/v1/orchestrator/workflows/{wf2_id}/cancel", json={"reason": "Test cancel"})
        assert r_can.status_code == 200
        assert r_can.json()["status"] == "cancelled"

        # 8. Verify optional API-key auth boundary middleware when ORBIT_API_AUTH_TOKEN is enabled
        settings = get_settings()
        orig_token = settings.orbit_api_auth_token
        try:
            settings.orbit_api_auth_token = "test-secret-orbit-token"
            assert client.get("/api/health").status_code == 200  # Health stays public
            assert client.get("/api/v1/orchestrator/audit").status_code == 401  # Blocked without key
            assert (
                client.get(
                    "/api/v1/orchestrator/audit",
                    headers={"X-Orbit-API-Key": "test-secret-orbit-token"},
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/api/v1/orchestrator/audit",
                    headers={"Authorization": "Bearer test-secret-orbit-token"},
                ).status_code
                == 200
            )
        finally:
            settings.orbit_api_auth_token = orig_token
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


# ---------------------------------------------------------------------
# Test 5: Optimizer Boundary Cases (Zero Budget, All Failing Models)
# [REAL_DETERMINISTIC_BOUNDARY]
# ---------------------------------------------------------------------
def test_optimizer_boundary_zero_budget_and_all_models_failing(tmp_path: Path):
    from orbit.outcome_intel.decomposer import ProjectDecomposerEngine
    from orbit.outcome_intel.project_intel import ProjectIntelligenceEngine
    from orbit.outcome_intel.scenario_optimizer import ScenarioOptimizerEngine

    engine, Session = _make_test_db(tmp_path, "boundary.db")
    try:
        with Session() as db:
            _, contract = _seed_verified_factory_and_benchmarks(db)
            # Mark all benchmark rows as failed to verify all-models-failing boundary
            for row in db.query(ModelBenchmarkResultRecord).all():
                row.task_success = False
                row.test_pass_rate = 0.0
                row.evaluation_json = {"outcome_classification": "failed"}
            db.commit()

            proj = ProjectRecord(
                name="Zero Budget Boundary",
                description="Test zero remaining budget and all-failing model history",
                prd_text="- Core API: Implement endpoint.\n",
                total_budget_amount=0.0,
                currency="USD",
                exchange_rate_to_usd=1.0,
                total_budget_usd=0.0,
                deadline_days=3,
            )
            db.add(proj)
            db.commit()
            db.refresh(proj)

            analysis, reqs = ProjectIntelligenceEngine().analyze_project(db, proj)
            tasks, _ = ProjectDecomposerEngine().decompose_project(db, proj, analysis, reqs)

            # With $0.00 budget and cloud-only providers, every scenario MUST be infeasible and never silently overspend
            opt = ScenarioOptimizerEngine().generate_scenarios(
                db,
                project=proj,
                tasks=tasks,
                allowed_providers=["gemini", "groq"],
                include_synthetic=False,
            )
            for s in opt["scenarios"]:
                assert s["feasible"] is False
                assert s["remaining_budget_usd"] == 0.0
                assert len(s["tradeoff_suggestions"]) >= 1
                assert s["risk_level"] == "high"
    finally:
        engine.dispose()
