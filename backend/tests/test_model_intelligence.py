"""Phase 9 Automated Tests — Model Intelligence & Benchmark Engine.

Covers:
- Provider adapters, token/cost calculations, rate-limit & infra error handling
- Anti-leakage prompt isolation & SEARCH/REPLACE patch extraction + syntax checks
- 5-way transparent evaluation taxonomy (correct, partially_correct, failed,
  infrastructure_failure, inconclusive)
- Infrastructure failures excluded from model failure rates
- Multi-repeat consistency scoring & empirical leaderboard/analytics
- "Insufficient benchmark data" honesty on empty DB
- Cold-start vs empirical ModelRecommendationService
- Full /api/v1/benchmarks, /api/v1/models, and /api/v1/analytics REST API validation & persistence
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from orbit.benchmark import (
    BenchmarkExecutionEngine,
    ModelPerformanceIntelligence,
    ModelRecommendationService,
)
from orbit.benchmark.executor import (
    build_canonical_benchmark_prompt,
    classify_evaluation_outcome,
    extract_patch_from_model_output,
    parse_pytest_counts,
)
from orbit.db.models import (
    Base,
    ModelBenchmarkResultRecord,
    ModelRegistryRecord,
    RepositoryRecord,
    TaskCandidateRecord,
    TaskContractRecord,
    TestSuiteRecord,
    ValidationReportRecord,
)
from orbit.providers.llm import (
    LLMResponse,
    ProviderAdapter,
    ProviderInfrastructureError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    compute_cost_usd,
)
from orbit.schemas.domain import AcceptanceCriterion, TaskContractSpec
from orbit.verification.sandbox import DockerSandboxRunner, SandboxResult

CLICK_REPO_PATH = Path(__file__).resolve().parents[2] / "data/repos/pallets_click"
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
# 1. Provider Adapter & Cost Calculation Tests
# ---------------------------------------------------------------------


def test_cost_calculation_and_provider_unconfigured(monkeypatch):
    cost, src = compute_cost_usd("gemini/gemini-2.5-flash", 10_000, 2_000, 0.15, 0.60)
    assert cost == round((10_000 / 1e6) * 0.15 + (2_000 / 1e6) * 0.60, 6)
    assert src == "pricing_table_estimate"

    local_cost, local_src = compute_cost_usd("ollama/qwen2.5-coder:7b", 5_000, 1_000)
    assert local_cost == 0.0
    assert local_src == "local_free"

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    adapter = ProviderAdapter()
    monkeypatch.setattr(adapter, "_resolve_api_key", lambda prov, enc="": None)
    with pytest.raises(ProviderNotConfiguredError):
        adapter.complete(
            model_id="anthropic/claude-3-5-sonnet-20241022",
            provider="anthropic",
            system_prompt="sys",
            user_prompt="usr",
        )


def test_provider_rate_limit_and_infra_errors(monkeypatch):
    adapter = ProviderAdapter()
    monkeypatch.setattr(adapter, "_resolve_api_key", lambda prov, enc="": "dummy-key-1234567890")
    import litellm

    def _raise_429(**kwargs):
        raise RuntimeError("HTTP 429 Too Many Requests: rate limit exceeded for sk-secret123456789012345")

    monkeypatch.setattr(litellm, "completion", _raise_429)
    with pytest.raises(ProviderRateLimitError) as exc_info:
        adapter.complete(
            model_id="openai/gpt-4o",
            provider="openai",
            system_prompt="s",
            user_prompt="u",
            max_retries=0,
        )
    assert "sk-secret" not in str(exc_info.value)

    def _raise_timeout(**kwargs):
        raise TimeoutError("Request timed out after 90s")

    monkeypatch.setattr(litellm, "completion", _raise_timeout)
    with pytest.raises(ProviderInfrastructureError):
        adapter.complete(
            model_id="openai/gpt-4o",
            provider="openai",
            system_prompt="s",
            user_prompt="u",
            max_retries=0,
        )


# ---------------------------------------------------------------------
# 2. Task Isolation, Anti-Leakage & Patch Extraction
# ---------------------------------------------------------------------


def test_anti_leakage_and_search_replace_extraction(tmp_path: Path):
    contract = TaskContractSpec(
        slug="sample-task",
        title="Sample Task",
        task_type="bug_fix",
        difficulty="easy",
        objective="Fix edge case in helper.",
        requirements=["Return empty string for negative max_length."],
        constraints=["Keep existing behavior."],
        acceptance_criteria=[AcceptanceCriterion(id="AC-1", description="Handles negative lengths.")],
        affected_files=["src/helper.py"],
        expected_behaviors=["fn('x', -1) == ''"],
    )

    sys_p, usr_p = build_canonical_benchmark_prompt(contract, "def fn(s, n):\n    return s\n")
    assert "Fix edge case" in usr_p
    assert "test_orbit_" not in (sys_p + usr_p)

    # Anti-leakage guardrail must block hidden test leakage
    with pytest.raises(ValueError, match="Anti-leakage"):
        build_canonical_benchmark_prompt(contract, "# leaked test_orbit_secret.py")

    # Patch extraction validates target file allowlist & syntax
    (tmp_path / "src").mkdir()
    (tmp_path / "src/helper.py").write_text("def fn(s, n):\n    return s\n", encoding="utf-8")

    good_output = (
        "<<<FILE: src/helper.py>>>\n"
        "<<<SEARCH\n"
        "def fn(s, n):\n"
        "    return s\n"
        "===\n"
        "def fn(s, n):\n"
        "    if n <= 0:\n"
        "        return ''\n"
        "    return s\n"
        ">>>REPLACE\n"
    )
    diff, ok, err = extract_patch_from_model_output(good_output, tmp_path, ["src/helper.py"])
    assert ok is True and err == ""
    assert diff is not None and "if n <= 0:" in diff

    # Disallow editing non-target file
    bad_file_out = good_output.replace("src/helper.py", "tests/hidden.py")
    diff2, ok2, err2 = extract_patch_from_model_output(bad_file_out, tmp_path, ["src/helper.py"])
    assert diff2 is None and ok2 is False and "non-target" in err2

    # Syntax error fails compile check
    bad_syntax = good_output.replace("if n <= 0:", "if n <= 0")
    diff3, ok3, err3 = extract_patch_from_model_output(bad_syntax, tmp_path, ["src/helper.py"])
    assert diff3 is None and ok3 is False and "SyntaxError" in err3


# ---------------------------------------------------------------------
# 3. Transparent 5-Way Evaluation Logic
# ---------------------------------------------------------------------


def test_five_way_evaluation_classification_and_pytest_parser():
    assert parse_pytest_counts("3 passed, 2 failed in 0.42s") == (3, 2, 0)
    assert parse_pytest_counts("5 passed in 0.12s") == (5, 0, 0)

    assert classify_evaluation_outcome(
        compile_passed=True, f2p_status="passed", tests_passed=5, tests_total=5, regression_failures=0
    ) == ("correct", 1.0, 1.0)

    oc_part, sc_part, pr_part = classify_evaluation_outcome(
        compile_passed=True, f2p_status="failed", tests_passed=3, tests_total=5, regression_failures=0
    )
    assert oc_part == "partially_correct" and pr_part == 0.6 and 0.0 < sc_part < 1.0

    oc_reg, sc_reg, _ = classify_evaluation_outcome(
        compile_passed=True, f2p_status="passed", tests_passed=5, tests_total=5, regression_failures=2
    )
    assert oc_reg == "partially_correct" and sc_reg < 0.5

    assert classify_evaluation_outcome(
        compile_passed=False, f2p_status="setup_error", tests_passed=0, tests_total=5, regression_failures=0
    ) == ("failed", 0.0, 0.0)

    assert classify_evaluation_outcome(
        compile_passed=False,
        f2p_status="failed",
        tests_passed=0,
        tests_total=5,
        regression_failures=0,
        infra_error="429 rate limit",
    ) == ("infrastructure_failure", None, 0.0)

    assert classify_evaluation_outcome(
        compile_passed=True, f2p_status="failed", tests_passed=0, tests_total=0, regression_failures=0
    ) == ("inconclusive", None, 0.0)


# ---------------------------------------------------------------------
# 4. Benchmark Execution, Infra Failure Exclusion & Recommender
# ---------------------------------------------------------------------


def _seed_verified_task(db, tmp_path: Path) -> tuple[TaskContractRecord, TestSuiteRecord]:
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src/mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    repo = RepositoryRecord(name="demo", repo_url="https://github.com/pallets/click", local_path=str(tmp_path))
    db.add(repo)
    db.flush()
    cand = TaskCandidateRecord(
        repository_id=repo.id,
        analysis_id="an-1",
        slug="fix-add",
        title="Fix add",
        task_type="bug_fix",
        difficulty="easy",
        target_files=["src/mod.py"],
    )
    db.add(cand)
    db.flush()
    contract = TaskContractSpec(
        slug="fix-add",
        title="Fix add",
        task_type="bug_fix",
        difficulty="easy",
        objective="Return a + b instead of a - b.",
        requirements=["Return sum of a and b."],
        constraints=["Keep signature."],
        acceptance_criteria=[AcceptanceCriterion(id="AC-1", description="add(2, 3) == 5")],
        affected_files=["src/mod.py"],
        expected_behaviors=["add(2, 3) == 5"],
    )
    tc = TaskContractRecord(
        candidate_id=cand.id,
        repository_id=repo.id,
        baseline_commit_sha=CLICK_BASELINE_SHA,
        slug="fix-add",
        title="Fix add",
        task_type="bug_fix",
        difficulty="easy",
        contract_json=contract.model_dump(),
        status="VERIFIED",
    )
    db.add(tc)
    db.flush()
    db.add(ValidationReportRecord(task_contract_id=tc.id, overall_passed=True, alignment_score=1.0))
    suite = TestSuiteRecord(
        task_contract_id=tc.id,
        test_file_path="tests/test_orbit_add.py",
        test_code="def test_add():\n    assert True\n",
        fail_to_pass_tests=["tests/test_orbit_add.py::test_add"],
        pass_to_pass_tests=["tests/test_basic.py"],
        criterion_mapping={"AC-1": ["test_add"]},
    )
    db.add(suite)
    db.commit()
    return tc, suite


def test_benchmark_execution_infra_exclusion_and_recommender(mem_db, tmp_path: Path):
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(mem_db)

    # Cold-start check on empty DB
    empty_analytics = intel.compute_analytics(mem_db, include_synthetic=False)
    assert empty_analytics["valid_runs"] == 0
    assert empty_analytics["best_by_category"]["bug_fix"]["message"] == "Insufficient benchmark data"

    rec_cold = ModelRecommendationService(intel).recommend(
        mem_db,
        task_description="Fix parser edge case",
        task_category="bug_fix",
        task_difficulty="easy",
        include_synthetic=False,
    )
    assert rec_cold["is_cold_start"] is True
    assert rec_cold["confidence_level"] == "cold_start"
    assert rec_cold["estimated_success_probability"] is None

    # Mocked execution: Model A succeeds twice + 1 infra failure (excluded); Model B fails twice
    tc, suite = _seed_verified_task(mem_db, tmp_path)
    model_a = mem_db.query(ModelRegistryRecord).filter_by(model_id="gemini/gemini-2.5-flash").first()
    model_b = mem_db.query(ModelRegistryRecord).filter_by(model_id="groq/openai/gpt-oss-20b").first()

    good_patch_reply = (
        "<<<FILE: src/mod.py>>>\n<<<SEARCH\ndef add(a, b):\n    return a - b\n===\ndef add(a, b):\n    return a + b\n>>>REPLACE"
    )

    mock_adapter = MagicMock(spec=ProviderAdapter)
    mock_adapter.is_configured.return_value = True

    mock_sandbox = MagicMock(spec=DockerSandboxRunner)
    mock_sandbox.is_docker_available.return_value = (True, "Mock Docker")

    engine = BenchmarkExecutionEngine(provider_adapter=mock_adapter, sandbox=mock_sandbox)

    # 2 passing trials for Model A
    mock_adapter.complete.return_value = LLMResponse(
        model_id=model_a.model_id,
        provider="gemini",
        content=good_patch_reply,
        input_tokens=1000,
        output_tokens=200,
        cost_usd=0.00027,
        duration_sec=1.5,
        ttft_sec=0.35,
        cost_source="pricing_table_estimate",
    )
    mock_sandbox.run_pytest_in_sandbox.return_value = SandboxResult("passed", 0, "1 passed in 0.1s", "", 0.2)
    r1 = engine.run_model_on_task(
        mem_db, model_record=model_a, contract_record=tc, test_suite_record=suite, repo_local_path=tmp_path, max_retries=0, repeat_index=1
    )
    r2 = engine.run_model_on_task(
        mem_db, model_record=model_a, contract_record=tc, test_suite_record=suite, repo_local_path=tmp_path, max_retries=0, repeat_index=2
    )
    assert r1["outcome_classification"] == "correct"
    assert r2["outcome_classification"] == "correct"

    # 1 infrastructure failure for Model A -> MUST NOT lower its completion rate!
    mock_adapter.complete.side_effect = ProviderRateLimitError("429 quota")
    r_infra = engine.run_model_on_task(
        mem_db, model_record=model_a, contract_record=tc, test_suite_record=suite, repo_local_path=tmp_path, max_retries=0, repeat_index=3
    )
    assert r_infra["outcome_classification"] == "infrastructure_failure"

    # 2 failing trials for Model B
    mock_adapter.complete.side_effect = None
    mock_adapter.complete.return_value = LLMResponse(
        model_id=model_b.model_id,
        provider="groq",
        content=good_patch_reply,
        input_tokens=1000,
        output_tokens=200,
        cost_usd=0.00020,
        duration_sec=0.8,
        ttft_sec=0.20,
        cost_source="pricing_table_estimate",
    )
    mock_sandbox.run_pytest_in_sandbox.return_value = SandboxResult("failed", 1, "1 failed in 0.1s", "", 0.2)
    rb = engine.run_model_on_task(
        mem_db, model_record=model_b, contract_record=tc, test_suite_record=suite, repo_local_path=tmp_path, max_retries=0, repeat_index=1
    )
    assert rb["outcome_classification"] == "failed"

    # Verify leaderboard excludes infra failure from Model A's completion rate (stays 100%, consistency 100%)
    lb = intel.compute_leaderboard(mem_db, include_synthetic=False)
    row_a = next(e for e in lb["leaderboard"] if e["model_id"] == model_a.model_id)
    assert row_a["valid_runs"] == 2
    assert row_a["infrastructure_failures_excluded"] == 1
    assert row_a["task_completion_rate"] == 1.0
    assert row_a["consistency_rate"] == 1.0

    # Verify recommender selects Model A based on empirical evidence (not cold-start)
    rec = ModelRecommendationService(intel).recommend(
        mem_db,
        task_description="Fix addition bug",
        task_category="bug_fix",
        task_difficulty="easy",
        include_synthetic=False,
    )
    assert rec["is_cold_start"] is False
    assert rec["recommended_model"]["model_id"] == model_a.model_id
    assert rec["confidence_level"] == "medium"
    assert rec["estimated_success_probability"] is not None


# ---------------------------------------------------------------------
# 5. v1 Model Intelligence & Benchmarks API Validation & Persistence
# ---------------------------------------------------------------------


def test_v1_benchmarks_models_and_analytics_api(tmp_path: Path, monkeypatch):
    from orbit.api import main
    from orbit.db import get_db

    engine = create_engine(f"sqlite:///{tmp_path / 'mi_api.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)

    def _override_db():
        with sessions() as session:
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, _override_db)
    client = TestClient(main.app)

    # 1. Models list returns catalog with pricing basis and never leaks secrets
    r_models = client.get("/api/v1/models")
    assert r_models.status_code == 200
    models = r_models.json()
    assert len(models) >= 6
    assert all("encrypted_api_key" not in m and "api_key" not in m for m in models)

    # 2. Empty DB leaderboard & analytics report insufficient benchmark data
    r_lb = client.get("/api/v1/models/leaderboard")
    assert r_lb.status_code == 200
    assert r_lb.json()["message"] == "Insufficient benchmark data"

    r_an = client.get("/api/v1/analytics/model-performance")
    assert r_an.status_code == 200
    assert r_an.json()["valid_runs"] == 0

    # 3. Cold-start recommendation via GET & POST
    r_rec = client.post(
        "/api/v1/models/recommend",
        json={"task_description": "Fix bug in CLI parser", "task_category": "bug_fix", "task_difficulty": "easy"},
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["is_cold_start"] is True

    # 4. Validation rejects invalid benchmark run payload & missing task
    assert client.post("/api/v1/benchmarks/run", json={"task_ids": [], "model_ids": []}).status_code == 422
    assert (
        client.post(
            "/api/v1/benchmarks/run",
            json={"task_ids": ["nonexistent"], "model_ids": ["gemini/gemini-2.5-flash"]},
        ).status_code
        == 404
    )

    # 5. Paginated benchmarks list & 404 detail
    r_list = client.get("/api/v1/benchmarks?limit=10&offset=0")
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 0
    assert client.get("/api/v1/benchmarks/does-not-exist").status_code == 404

    # 6. Single model performance detail
    r_perf = client.get("/api/v1/models/gemini/gemini-2.5-flash/performance")
    assert r_perf.status_code == 200
    assert r_perf.json()["status"] == "insufficient_benchmark_data"

    engine.dispose()
