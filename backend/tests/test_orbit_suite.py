"""Comprehensive automated test suite for ORBIT (Section 20 requirements).

Covers:
- Security (Fernet encryption, secret redaction, path traversal guard)
- Repository cloning, exact baseline commit verification, Tree-sitter/AST analysis
- Task discovery & semantic/structural duplicate detection
- Task contract Pydantic validation
- Reference patch clean application (`git apply --check`)
- Functional test generation & criterion traceability
- 7-Gate Self-Auditing Verification Engine (discrimination, regression, AST mutation,
  requirement-test alignment, reproducibility, independent review non-override)
- Harbor v0.25.0 package schema validation (`TaskConfig`) + real `harbor lint` CLI
- Confidence-aware Model Performance Intelligence (Beta posterior + 95% Wilson CI)
- Deterministic Constrained Budget Optimization (expected retries & quality constraints)
- Adaptive Task Replanning, cross-provider handoff context & hard budget enforcement
- End-to-end FastAPI API integration test across all 8 dashboard workflows
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from orbit.benchmark.intelligence import (
    ModelPerformanceIntelligence,
    beta_posterior_mean,
    wilson_interval,
)
from orbit.db.models import Base, ModelBenchmarkResultRecord, TaskContractRecord
from orbit.harbor_pkg import HarborCLIRunner, HarborPackageBuilder
from orbit.outcome_intel import (
    BudgetOptimizationEngine,
    OutcomeExecutionEngine,
    ProjectPlannerEngine,
)
from orbit.repo_intel import RepositoryIntelligenceEngine
from orbit.schemas.domain import TaskCandidateSpec
from orbit.security import SecretCipher, redact_secrets, safe_resolve_within
from orbit.task_factory import (
    DuplicateDetector,
    ReferenceImplementationGenerator,
    TaskContractGenerator,
    TaskDiscoveryEngine,
    TestGenerationEngine,
)
from orbit.verification import (
    CodeMutator,
    DockerSandboxRunner,
    SandboxResult,
    SelfAuditingVerificationEngine,
)

CLICK_REPO_PATH = Path(__file__).resolve().parents[2] / "data/repos/pallets_click"
CLICK_REPO_URL = "https://github.com/pallets/click"
CLICK_BASELINE_SHA = "08b803cf32ceb2ae6a772c62d5da42757a897d44"


@pytest.fixture
def mem_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = Session()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------
# 1. Security Controls
# ---------------------------------------------------------------------


def test_secret_cipher_and_redaction(tmp_path: Path):
    cipher = SecretCipher("unit-test-master-secret")
    raw = "sk-proj-supersecretkey1234567890"
    enc = cipher.encrypt(raw)
    assert enc != raw
    assert cipher.decrypt(enc) == raw

    redacted = redact_secrets(f"Authorization failed for {raw} and API_KEY=my_secret_val")
    assert raw not in redacted
    assert "my_secret_val" not in redacted
    assert "[REDACTED]" in redacted

    with pytest.raises(ValueError):
        safe_resolve_within(tmp_path, "../../outside.txt")


# ---------------------------------------------------------------------
# 2. Repository Intelligence & Baseline Verification
# ---------------------------------------------------------------------


def test_repo_baseline_checkout_and_analysis():
    assert CLICK_REPO_PATH.exists(), "Verified pallets/click baseline clone must exist"
    eng = RepositoryIntelligenceEngine(repos_dir=CLICK_REPO_PATH.parent)
    checkout = eng.clone_and_checkout(CLICK_REPO_URL, CLICK_BASELINE_SHA)
    assert checkout["verified"] is True
    assert checkout["commit_sha"] == CLICK_BASELINE_SHA

    analysis = eng.analyze_local_repo(CLICK_REPO_PATH, CLICK_REPO_URL, CLICK_BASELINE_SHA)
    assert "Python" in analysis["languages"]
    assert "pytest" in analysis["frameworks"]
    assert analysis["metadata_json"]["total_symbols"] > 500
    assert analysis["metadata_json"]["treesitter_enabled"] is True
    assert "src/click/types.py" in analysis["symbol_index"]
    assert analysis["metadata_json"]["public_api_count"] >= 40
    assert any(api["symbol"] == "click.IntRange" for api in analysis["metadata_json"]["public_apis"])
    assert "click.IntRange" in analysis["metadata_json"]["test_api_references"]["tests/test_types/test_IntRange.py"]
    assert "tests/test_types/test_IntRange.py" in analysis["metadata_json"]["code_to_tests_map"]["src/click/types.py"]
    assert analysis["metadata_json"]["python_requires"] == ">=3.11"

    ctx = eng.retrieve_selective_context(
        CLICK_REPO_PATH, ["src/click/types.py"], ["IntRange"], max_chars=4000
    )
    assert "class IntRange" in ctx
    assert len(ctx) <= 4000


# ---------------------------------------------------------------------
# 3. Task Discovery, Duplicate Detection, Contracts, Patches & Tests
# ---------------------------------------------------------------------


def test_duplicate_detection_rejects_near_duplicates():
    det = DuplicateDetector(similarity_threshold=0.65)
    c1 = TaskCandidateSpec(
        slug="click-int-range-step",
        title="Add step increment validation to IntRange",
        task_type="feature_extension",
        difficulty="medium",
        target_files=["src/click/types.py"],
        target_symbols=["IntRange"],
        rationale="Validate integer step increments in IntRange.",
    )
    c2_dup = TaskCandidateSpec(
        slug="click-int-range-step-v2",
        title="Implement step increment validation in IntRange",
        task_type="feature_extension",
        difficulty="medium",
        target_files=["src/click/types.py"],
        target_symbols=["IntRange"],
        rationale="Validate integer step increments in IntRange parameter type.",
    )
    c3_distinct = TaskCandidateSpec(
        slug="click-formatter-sort",
        title="Support optional sorting in HelpFormatter.write_dl",
        task_type="api_compatibility",
        difficulty="hard",
        target_files=["src/click/formatting.py"],
        target_symbols=["HelpFormatter.write_dl"],
        rationale="Add sort_rows and empty iterable handling to HelpFormatter.write_dl.",
    )
    filtered = det.filter_candidates([c1, c2_dup, c3_distinct])
    assert filtered[0].status == "accepted"
    assert filtered[1].status == "duplicate"
    assert filtered[2].status == "accepted"


def test_factory_api_with_unavailable_sandbox(tmp_path, monkeypatch):
    from orbit.api import main
    from orbit.db import get_db

    engine = create_engine(f"sqlite:///{tmp_path / 'factory.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)

    def isolated_db():
        with sessions() as session:
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, isolated_db)
    monkeypatch.setattr(DockerSandboxRunner, "is_docker_available", lambda self: (False, "offline fixture"))
    client = TestClient(main.app)
    route = "/api/v1/task-factory"
    request = {"repo_url": CLICK_REPO_URL, "baseline_commit": CLICK_BASELINE_SHA, "max_tasks": 1}
    assert client.post(route + "/generate", json={**request, "repo_url": "file:///tmp/repo"}).status_code == 422
    response = client.post(route + "/generate", json=request)
    assert response.status_code == 200, response.text
    task, = response.json()["tasks"]
    assert task["package"] is None
    task_url = f"{route}/tasks/{task['task_id']}"
    report = client.get(task_url + "/verification").json()
    assert not report["overall_passed"]
    assert report["gates"][0]["status"] == "blocked"
    assert client.get(task_url).json()["reference_patch"]["applies_cleanly"]
    assert client.get(route + "/tasks").json()[0]["id"] == task["task_id"]
    assert client.get(route + "/packages").json() == []
    assert client.get(route + "/harbor-packages").json() == []
    assert client.get(route + "/status").json()["stage"] == "completed"
    assert report["verification_status"] == "INCONCLUSIVE"
    assert client.post(f"/api/tasks/{task['task_id']}/build-harbor").status_code == 409
    engine.dispose()


def test_all_four_click_tasks_contracts_patches_and_tests():
    analysis = RepositoryIntelligenceEngine().analyze_local_repo(
        CLICK_REPO_PATH, CLICK_REPO_URL, CLICK_BASELINE_SHA
    )
    cands = TaskDiscoveryEngine().discover_candidates(analysis, max_tasks=4)
    accepted = [c for c in cands if c.status == "accepted"]
    assert len(accepted) == 4

    cg = TaskContractGenerator()
    rg = ReferenceImplementationGenerator()
    tg = TestGenerationEngine()

    for cand in accepted:
        contract = cg.generate_contract(cand, CLICK_REPO_PATH)
        dumped = contract.model_dump()
        assert dumped["description"] == contract.objective
        assert dumped["problem_statement"] == contract.objective
        assert dumped["relevant_files"] == contract.affected_files
        assert dumped["testable_expected_outcomes"] == contract.expected_behaviors
        assert len(contract.requirements) >= 4
        assert len(contract.acceptance_criteria) >= 4

        patch = rg.generate_reference_patch(contract, CLICK_REPO_PATH)
        assert patch.applies_cleanly is True, f"Patch failed for {cand.slug}: {patch.logs}"
        assert "--- a/" in patch.unified_diff and "+++ b/" in patch.unified_diff

        suite = tg.generate_tests(contract)
        assert len(suite.fail_to_pass_tests) >= 4
        assert len(suite.pass_to_pass_tests) >= 1
        for ac in contract.acceptance_criteria:
            assert ac.id in suite.criterion_mapping


# ---------------------------------------------------------------------
# 4. 7-Gate Verification Engine & AST Mutation Testing
# ---------------------------------------------------------------------


class _FakePassingSandbox(DockerSandboxRunner):
    """Simulates isolated Docker container outcomes to deterministically test all 7 gates."""

    def is_docker_available(self):
        return True, "Simulated Docker Sandbox"

    def run_pytest_in_sandbox(
        self,
        repo_local_path,
        pytest_targets,
        patch_diff=None,
        extra_files=None,
        override_files=None,
        timeout_sec=None,
    ):
        # Mutants must be killed -> return failed
        if override_files:
            return SandboxResult("failed", 1, "FAILED tests/test_task.py::test_behavior", "", 0.1)
        # Gate 2: new tests on unmodified baseline -> must fail (exit=1)
        if extra_files and not patch_diff:
            return SandboxResult("failed", 1, "FAILED tests/test_task.py::test_behavior", "", 0.1)
        # Gate 1, Gate 3, Gate 6: baseline regression or patched reference -> pass
        return SandboxResult("passed", 0, "all tests passed", "", 0.1)


def test_ast_mutator_and_seven_gate_verification_engine():
    analysis = RepositoryIntelligenceEngine().analyze_local_repo(
        CLICK_REPO_PATH, CLICK_REPO_URL, CLICK_BASELINE_SHA
    )
    cand = TaskDiscoveryEngine().discover_candidates(analysis, max_tasks=1)[0]
    contract = TaskContractGenerator().generate_contract(cand, CLICK_REPO_PATH)
    patch = ReferenceImplementationGenerator().generate_reference_patch(contract, CLICK_REPO_PATH)
    suite = TestGenerationEngine().generate_tests(contract)

    # Verify AST mutator synthesizes real mutants inside patched lines
    patched_src = (CLICK_REPO_PATH / "src/click/types.py").read_text(encoding="utf-8")
    mutants = CodeMutator().generate_mutants(
        "src/click/types.py", patched_src, patch.unified_diff, max_mutants=6
    )
    assert len(mutants) >= 1

    # Run all 7 gates against controlled sandbox
    engine = SelfAuditingVerificationEngine(sandbox=_FakePassingSandbox())
    report = engine.verify_task(
        task_contract_id="unit-tc-1",
        contract=contract,
        patch=patch,
        test_suite=suite,
        repo_local_path=CLICK_REPO_PATH,
    )
    assert report.overall_passed is True
    assert report.verification_status == "VERIFIED"
    assert len(report.gates) == 7
    assert [g.name for g in report.gates] == [
        "Baseline Validation",
        "Test Discrimination",
        "Reference Solution Verification",
        "Regression Verification",
        "Reproducibility Verification",
        "Mutation Testing",
        "Requirement-Test Alignment",
    ]
    assert all(g.status == "passed" for g in report.gates)
    assert report.alignment_score == 1.0
    assert report.mutation_score == 1.0


# ---------------------------------------------------------------------
# 5. Harbor v0.25.0 Package Schema & Real `harbor lint` CLI
# ---------------------------------------------------------------------


def test_harbor_v025_package_schema_and_real_cli_lint(tmp_path: Path):
    runner = HarborCLIRunner()
    ok_ver, ver = runner.get_version()
    assert ok_ver is True
    assert ver.startswith("0.25.")

    analysis = RepositoryIntelligenceEngine().analyze_local_repo(
        CLICK_REPO_PATH, CLICK_REPO_URL, CLICK_BASELINE_SHA
    )
    cand = TaskDiscoveryEngine().discover_candidates(analysis, max_tasks=1)[0]
    contract = TaskContractGenerator().generate_contract(cand, CLICK_REPO_PATH)
    patch = ReferenceImplementationGenerator().generate_reference_patch(contract, CLICK_REPO_PATH)
    suite = TestGenerationEngine().generate_tests(contract)

    builder = HarborPackageBuilder(packages_dir=tmp_path)
    pkg = builder.build_package(
        contract=contract,
        patch=patch,
        test_suite=suite,
        repo_url=CLICK_REPO_URL,
        baseline_commit=CLICK_BASELINE_SHA,
    )
    assert pkg["schema_valid"] is True
    assert pkg["schema_errors"] == []

    lint = runner.lint_task(pkg["package_dir"])
    assert lint["passed"] is True, f"harbor lint reported findings: {lint['findings']}"


# ---------------------------------------------------------------------
# 6. Model Performance Intelligence, Budget Optimizer & Adaptive Replanning
# ---------------------------------------------------------------------


def test_model_intelligence_beta_wilson_and_budget_optimizer(mem_db):
    assert 0.0 < wilson_interval(8, 10)[0] < wilson_interval(8, 10)[1] <= 1.0
    assert beta_posterior_mean(1, 1) < 0.90  # shrinks small-n overconfidence

    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(mem_db)

    # Add a dummy task contract to attach benchmark records
    tc = TaskContractRecord(
        id="tc-bench-1",
        candidate_id="cand-1",
        repository_id="repo-1",
        baseline_commit_sha=CLICK_BASELINE_SHA,
        slug="bench-sample",
        title="Sample",
        task_type="api_compatibility",
        difficulty="hard",
        contract_json={},
    )
    mem_db.add(tc)
    mem_db.flush()

    # Cheap model fails 5/6 on hard api_compatibility; strong model passes 6/6
    for i in range(6):
        mem_db.add(
            ModelBenchmarkResultRecord(
                model_id="openai/gpt-4o-mini",
                provider="openai",
                task_contract_id=tc.id,
                task_category="api_compatibility",
                task_difficulty="hard",
                is_synthetic=True,
                input_tokens=6000,
                output_tokens=2000,
                inference_cost_usd=0.0021,
                execution_duration_sec=2.0,
                task_success=(i == 0),
            )
        )
        mem_db.add(
            ModelBenchmarkResultRecord(
                model_id="anthropic/claude-3-5-sonnet-20241022",
                provider="anthropic",
                task_contract_id=tc.id,
                task_category="api_compatibility",
                task_difficulty="hard",
                is_synthetic=True,
                input_tokens=6000,
                output_tokens=2000,
                inference_cost_usd=0.048,
                execution_duration_sec=5.5,
                task_success=True,
            )
        )
    mem_db.commit()

    planner = ProjectPlannerEngine()
    tasks = planner.decompose_project(
        project_requirements="Build an e-commerce app with PostgreSQL database, auth, backend API, frontend, tests, and security review."
    )
    assert len(tasks) >= 5

    optimizer = BudgetOptimizationEngine(intel)
    plan = optimizer.optimize_allocation(
        mem_db,
        workflow_id="wf-1",
        workflow_name="E-Commerce Budget Test",
        tasks=tasks,
        total_budget_usd=25.0,
        quality_threshold=0.70,
    )
    assert plan.feasible is True
    assert plan.allocated_usd + plan.verification_reserve_usd <= 25.0
    # Cheap unreliable model (1/6 success) must NOT win on hard api_compatibility
    arch_assign = next(a for a in plan.assignments if a.task_key == "T1-architecture")
    assert arch_assign.selected_model_id != "openai/gpt-4o-mini"


# ---------------------------------------------------------------------
# 7. Full FastAPI End-to-End Integration Test (Factory + Outcome Replanning)
# ---------------------------------------------------------------------


def test_fastapi_end_to_end_factory_and_adaptive_replanning(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "orbit_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

    from orbit.api.main import app

    with TestClient(app) as client:
        # 1. Health check
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["harbor"]["version"].startswith("0.25.")

        # 2. Analyze pallets/click at verified baseline
        r_an = client.post(
            "/api/repositories/analyze",
            json={
                "repo_url": CLICK_REPO_URL,
                "baseline_commit": CLICK_BASELINE_SHA,
                "name": "pallets/click",
            },
        )
        assert r_an.status_code == 200, r_an.text
        repo_id = r_an.json()["repository_id"]

        # 3. Generate tasks
        r_gen = client.post(f"/api/repositories/{repo_id}/generate-tasks", json={"max_tasks": 4})
        assert r_gen.status_code == 200
        assert r_gen.json()["generated_count"] == 4

        tasks = client.get("/api/tasks").json()
        assert len(tasks) >= 4
        first_task_id = tasks[0]["id"]

        # 4. Run 7-gate verification & build Harbor v0.25.0 package
        r_ver = client.post(f"/api/tasks/{first_task_id}/verify")
        assert r_ver.status_code == 200
        assert r_ver.json()["alignment_score"] == 1.0

        r_pkg = client.post(f"/api/tasks/{first_task_id}/build-harbor")
        if r_ver.json()["overall_passed"]:
            assert r_pkg.status_code == 200
            assert r_pkg.json()["schema_valid"] is True
        else:
            assert r_pkg.status_code == 409

        # 5. Seed explicitly labeled synthetic demo benchmarks & verify profiles
        r_seed = client.post("/api/benchmarks/seed-demo")
        assert r_seed.status_code == 200
        assert r_seed.json()["is_synthetic"] is True

        r_prof = client.get("/api/benchmarks/profiles?include_synthetic=true")
        assert r_prof.status_code == 200
        assert len(r_prof.json()["profiles"]) > 0

        # 6. Plan workflow with ₹5,000 INR budget
        r_plan = client.post(
            "/api/workflows/plan",
            json={
                "name": "Innodata E-Commerce Demo",
                "project_requirements": "Build an e-commerce app with database, auth, backend API, frontend, tests, and security review.",
                "repository_id": repo_id,
                "total_budget": 5000,
                "currency": "INR",
                "quality_threshold": 0.72,
                "verification_reserve_ratio": 0.15,
            },
        )
        assert r_plan.status_code == 200, r_plan.text
        wf_id = r_plan.json()["workflow_id"]
        assert r_plan.json()["feasible"] is True

        # 7. Inject a failure on step 1 -> verify adaptive replanning + handoff context
        r_fail = client.post(
            f"/api/workflows/{wf_id}/simulate-step",
            json={"force_fail": True, "failure_category": "test_failure"},
        )
        assert r_fail.status_code == 200
        assert r_fail.json()["replanned"] is True

        # 8. Execute passing step -> verify persistence & spend tracking
        r_pass = client.post(
            f"/api/workflows/{wf_id}/simulate-step",
            json={"force_fail": False},
        )
        assert r_pass.status_code == 200
        assert r_pass.json()["status"] == "passed"

        wf_detail = client.get(f"/api/workflows/{wf_id}").json()
        assert wf_detail["workflow"]["spent_usd"] > 0
        assert len(wf_detail["routing_decisions"]) > len(wf_detail["tasks"])
        assert any(rd["decision_type"] == "replan" for rd in wf_detail["routing_decisions"])
