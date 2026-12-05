"""ORBIT FastAPI Backend Application.

Integrates Modules A through L behind clean REST endpoints backed by SQLAlchemy
(PostgreSQL / SQLite), Fernet credential encryption, Harbor v0.25.0 CLI, and
Docker sandbox isolation.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from orbit import __version__
from orbit.benchmark import (
    BenchmarkExecutionEngine,
    ModelPerformanceIntelligence,
    ModelRecommendationService,
)
from orbit.config import get_settings
from orbit.db import get_db, init_db
from orbit.db.models import (
    BaselineCommitRecord,
    BudgetAllocationRecord,
    EvaluationResultRecord,
    ExecutionEventRecord,
    HarborPackageRecord,
    ModelBenchmarkResultRecord,
    ModelPricingRecord,
    ModelRegistryRecord,
    ReferencePatchRecord,
    RepositoryAnalysisRecord,
    RepositoryRecord,
    RoutingDecisionRecord,
    TaskCandidateRecord,
    TaskContractRecord,
    TestSuiteRecord,
    UsageRecord,
    ValidationReportRecord,
    WorkflowRecord,
    WorkflowTaskRecord,
)
from orbit.harbor_pkg import HarborCLIRunner, HarborPackageBuilder
from orbit.outcome_intel import (
    BudgetOptimizationEngine,
    OutcomeExecutionEngine,
    ProjectPlannerEngine,
)
from orbit.outcome_intel.optimizer import CURRENCY_TO_USD
from orbit.providers import ProviderAdapter, get_provider_status
from orbit.repo_intel import RepositoryIntelligenceEngine
from orbit.schemas.domain import (
    ModelRegistrationRequest,
    ProjectPlanRequest,
    ReferencePatchSpec,
    RepoAnalyzeRequest,
    TaskCandidateSpec,
    TaskContractSpec,
    TestSuiteSpec,
)
from orbit.security import SecretCipher
from orbit.task_factory import (
    ReferenceImplementationGenerator,
    TaskContractGenerator,
    TaskDiscoveryEngine,
    TestGenerationEngine,
)
from orbit.verification import DockerSandboxRunner, SelfAuditingVerificationEngine
from orbit.verification.sandbox import SandboxResult

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Seed default model catalog metadata & published list pricing (no fake benchmarks)
    from orbit.db.session import SessionLocal

    with SessionLocal() as db:
        ModelPerformanceIntelligence().ensure_default_models(db)
    yield


settings = get_settings()
app = FastAPI(
    title="ORBIT — Autonomous Coding Benchmark Factory & Outcome Intelligence API",
    version=__version__,
    lifespan=lifespan,
)

from orbit.api.orchestration_router import router as orchestration_router
from orbit.api.projects_router import router as projects_router
from orbit.outcome_intel.model_router import MultiModelRouter

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


from collections import defaultdict, deque
import time

_RATE_LIMIT_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_MUTATING_LIMIT_PER_MIN = 120


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    """Enforce optional API auth, sliding-window rate limits on mutating routes, and safe error redaction."""
    path = request.url.path
    # 1. Optional API-key auth boundary when ORBIT_API_AUTH_TOKEN is configured
    token = get_settings().orbit_api_auth_token
    if token and path.startswith("/api/") and path != "/api/health" and request.method != "OPTIONS":
        hdr_key = request.headers.get("X-Orbit-API-Key", "")
        auth = request.headers.get("Authorization", "")
        bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if hdr_key != token and bearer != token:
            return JSONResponse(
                status_code=401,
                content={"detail": "Unauthorized: valid X-Orbit-API-Key or Bearer token required."},
            )

    # 2. Sliding-window rate limit on mutating API calls
    if path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        client_ip = request.client.host if request.client else "local"
        now = time.monotonic()
        bucket = _RATE_LIMIT_BUCKETS[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= _MUTATING_LIMIT_PER_MIN:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded for mutating API endpoints. Retry shortly."},
            )
        bucket.append(now)

    try:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response
    except Exception as exc:
        logger.exception("Unhandled API error on %s %s", request.method, path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Check server logs for redacted diagnostics."},
        )


app.include_router(projects_router)
app.include_router(orchestration_router)


class GenerateTasksRequest(BaseModel):
    max_tasks: int = Field(default=4, ge=1, le=12)
    model_id: str | None = None
    provider: str | None = None


class RunHarborRequest(BaseModel):
    agents: list[Literal["oracle", "nop"]] = Field(default_factory=lambda: ["oracle", "nop"])


class FactoryRequest(BaseModel):
    repo_url: str = Field(pattern=r"^https://github\.com/pallets/click(?:\.git)?/?$")
    baseline_commit: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    max_tasks: int = Field(default=4, ge=1, le=4)
    run_harbor: bool = Field(default=False, description="Also execute real `harbor run` (oracle + nop) for verified packages.")


_FACTORY_PROGRESS: dict[str, Any] = {
    "running": False,
    "stage": "idle",
    "repo_url": "",
    "baseline_commit": "",
    "current_task": None,
    "completed_tasks": 0,
    "total_tasks": 0,
    "message": "Ready to run Coding Task Factory pipeline.",
}


def _safe_package_location(raw_dir: str) -> str:
    """Return a workspace-relative package path without exposing arbitrary host filesystem prefixes."""
    try:
        p = Path(raw_dir).resolve()
        base = settings.orbit_data_dir.resolve()
        if p.is_relative_to(base):
            return p.relative_to(base).as_posix()
        pkg_base = settings.orbit_packages_dir.resolve()
        if p.is_relative_to(pkg_base):
            return f"harbor_packages/{p.relative_to(pkg_base).as_posix()}"
        return p.name
    except Exception:
        return Path(raw_dir).name


def _derive_verification_status(val: ValidationReportRecord) -> str:
    if val.overall_passed:
        return "VERIFIED"
    gates = val.gates_json or []
    if any(g.get("status") == "failed" for g in gates):
        return "FAILED"
    return "INCONCLUSIVE"


@app.get("/api/v1/task-factory/status")
def factory_pipeline_status() -> dict[str, Any]:
    return dict(_FACTORY_PROGRESS)


@app.post("/api/v1/task-factory/generate")
def run_task_factory(req: FactoryRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    _FACTORY_PROGRESS.update(
        {
            "running": True,
            "stage": "analyzing_repository",
            "repo_url": "https://github.com/pallets/click",
            "baseline_commit": req.baseline_commit,
            "current_task": None,
            "completed_tasks": 0,
            "total_tasks": req.max_tasks,
            "message": "Checking out verified baseline commit and running baseline test suite in isolated Docker...",
        }
    )
    try:
        analysis = analyze_repository(
            RepoAnalyzeRequest(
                repo_url="https://github.com/pallets/click",
                baseline_commit=req.baseline_commit,
                run_baseline_tests=True,
            ),
            db,
        )
        _FACTORY_PROGRESS.update(
            {
                "stage": "generating_tasks",
                "message": "Discovering orthogonal coding tasks, contracts, reference patches, and pytest suites...",
            }
        )
        generated = generate_tasks(analysis["repository_id"], GenerateTasksRequest(max_tasks=req.max_tasks), db)
        summary = analysis["baseline_test_summary"]
        baseline = SandboxResult(
            analysis["baseline_test_status"],
            summary["exit_code"],
            summary["stdout"],
            summary["stderr"],
            summary["duration_sec"],
        )
        _FACTORY_PROGRESS["total_tasks"] = len(generated["tasks"])
        results = []
        for idx, candidate in enumerate(generated["tasks"], start=1):
            task_id = candidate["task_contract_id"]
            slug = candidate["slug"]
            _FACTORY_PROGRESS.update(
                {
                    "stage": "verifying_task",
                    "current_task": slug,
                    "message": f"Running 7-gate Docker verification ({idx}/{len(generated['tasks'])}): {slug}",
                }
            )
            logger.info("Verifying %s (%s) at %s", slug, task_id, analysis["baseline_commit"])
            report = _verify_task(task_id, db, baseline, analysis["baseline_commit"])
            package = None
            harbor_execution = None
            if report["overall_passed"] and analysis["baseline_test_status"] == "passed":
                _FACTORY_PROGRESS.update(
                    {
                        "stage": "exporting_harbor",
                        "message": f"Exporting & linting Harbor v0.25.0 package ({idx}/{len(generated['tasks'])}): {slug}",
                    }
                )
                package = build_harbor_package(task_id, db)
                if req.run_harbor and package.get("schema_valid"):
                    _FACTORY_PROGRESS.update(
                        {
                            "stage": "running_harbor",
                            "message": f"Executing real Harbor v0.25.0 CLI (oracle + nop) for {slug}...",
                        }
                    )
                    harbor_execution = run_harbor_package(task_id, RunHarborRequest(), db)
            _FACTORY_PROGRESS["completed_tasks"] = idx
            results.append(
                {
                    "task_id": task_id,
                    "slug": slug,
                    "verification_status": report["verification_status"],
                    "verification": report,
                    "package": package,
                    "harbor_execution": harbor_execution,
                }
            )
        _FACTORY_PROGRESS.update(
            {
                "running": False,
                "stage": "completed",
                "current_task": None,
                "message": f"Pipeline finished: {sum(1 for r in results if r['verification']['overall_passed'])}/{len(results)} task(s) VERIFIED.",
            }
        )
        return {"analysis": analysis, "tasks": results}
    except Exception as exc:
        _FACTORY_PROGRESS.update(
            {
                "running": False,
                "stage": "error",
                "message": f"Pipeline error: {exc}",
            }
        )
        raise


@app.get("/api/v1/task-factory/tasks/{task_id}/verification")
def task_verification(task_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    report = get_task_detail(task_id, db)["validation_report"]
    if report is None:
        raise HTTPException(status_code=404, detail="Verification has not run for this task.")
    return report


@app.get("/api/v1/task-factory/harbor-packages")
@app.get("/api/v1/task-factory/packages")
def factory_packages(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    pkgs = db.query(HarborPackageRecord).order_by(HarborPackageRecord.created_at.desc()).all()
    contracts = {c.id: c.slug for c in db.query(TaskContractRecord).all()}
    return [
        {
            "task_id": p.task_contract_id,
            "task_slug": contracts.get(p.task_contract_id, ""),
            "package_id": p.id,
            "harbor_version": p.harbor_version,
            "package_dir": _safe_package_location(p.package_dir),
            "package_location": _safe_package_location(p.package_dir),
            "schema_valid": p.schema_valid,
            "oracle_status": p.oracle_status,
            "oracle_reward": p.oracle_reward,
            "nop_status": p.nop_status,
            "nop_reward": p.nop_reward,
            "reproducibility_verified": p.reproducibility_verified,
        }
        for p in pkgs
    ]


class RunBenchmarkRequest(BaseModel):
    task_contract_id: str
    model_ids: list[str]
    max_retries: int = Field(default=1, ge=0, le=3)


class V1BenchmarkRunRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1, description="Verified task contract IDs to benchmark")
    model_ids: list[str] = Field(min_length=1, description="Registered model IDs to benchmark")
    repeats: int = Field(default=1, ge=1, le=5, description="Repeats per (model, task) for consistency measurement")
    max_retries: int = Field(default=1, ge=0, le=3)
    use_streaming: bool = Field(default=True, description="Stream responses to measure Time-To-First-Token (TTFT)")


class ModelRecommendRequest(BaseModel):
    task_description: str = Field(..., min_length=3)
    task_category: str = Field(default="feature_extension")
    task_difficulty: Literal["easy", "medium", "hard"] = Field(default="medium")
    max_budget_usd: float | None = Field(default=None, gt=0)
    available_models: list[str] | None = None
    max_latency_ms: float | None = Field(default=None, gt=0)
    include_synthetic: bool = Field(default=False)
    only_configured_providers: bool = Field(default=False)


_BENCHMARK_PROGRESS: dict[str, Any] = {
    "running": False,
    "batch_id": None,
    "completed_runs": 0,
    "total_runs": 0,
    "current_model": None,
    "current_task": None,
    "current_repeat": 0,
    "message": "Ready to execute model benchmarks.",
    "recent_logs": [],
}


class SimulateWorkflowStepRequest(BaseModel):
    task_key: str | None = None
    force_fail: bool = False
    failure_category: str = "test_failure"


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    harbor_runner = HarborCLIRunner()
    harbor_ok, harbor_ver = harbor_runner.get_version()
    sandbox = DockerSandboxRunner()
    docker_ok, docker_info = sandbox.is_docker_available()
    return {
        "status": "ok",
        "version": __version__,
        "harbor": {"installed": harbor_ok, "version": harbor_ver, "required": "0.25.x"},
        "docker": {"available": docker_ok, "info": docker_info},
        "providers": get_provider_status(),
    }


@app.get("/api/v1/model-routing")
def get_model_routing() -> dict[str, Any]:
    """Return the active multi-model routing table (shown in the Architecture View)."""
    router = MultiModelRouter()
    return router.routing_summary()


# =====================================================================
# MODULES A: REPOSITORY INTELLIGENCE ENGINE
# =====================================================================


@app.get("/api/repositories")
def list_repositories(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    repos = db.query(RepositoryRecord).order_by(RepositoryRecord.created_at.desc()).all()
    out = []
    for r in repos:
        latest_baseline = (
            db.query(BaselineCommitRecord)
            .filter(BaselineCommitRecord.repository_id == r.id)
            .order_by(BaselineCommitRecord.created_at.desc())
            .first()
        )
        latest_analysis = (
            db.query(RepositoryAnalysisRecord)
            .filter(RepositoryAnalysisRecord.repository_id == r.id)
            .order_by(RepositoryAnalysisRecord.created_at.desc())
            .first()
        )
        task_count = (
            db.query(TaskContractRecord).filter(TaskContractRecord.repository_id == r.id).count()
        )
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "repo_url": r.repo_url,
                "default_branch": r.default_branch,
                "baseline_commit": latest_baseline.commit_sha if latest_baseline else "",
                "commit_message": latest_baseline.commit_message if latest_baseline else "",
                "baseline_verified": latest_baseline.verified if latest_baseline else False,
                "baseline_test_status": latest_baseline.baseline_test_status if latest_baseline else "not_run",
                "analysis_id": latest_analysis.id if latest_analysis else None,
                "languages": latest_analysis.languages if latest_analysis else {},
                "frameworks": latest_analysis.frameworks if latest_analysis else [],
                "total_files": (latest_analysis.metadata_json or {}).get("total_files", 0)
                if latest_analysis
                else 0,
                "total_symbols": (latest_analysis.metadata_json or {}).get("total_symbols", 0)
                if latest_analysis
                else 0,
                "task_count": task_count,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


@app.post("/api/repositories/analyze")
def analyze_repository(req: RepoAnalyzeRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    engine = RepositoryIntelligenceEngine()
    try:
        checkout_info = engine.clone_and_checkout(req.repo_url, req.baseline_commit)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    analysis_data = engine.analyze_local_repo(
        checkout_info["local_path"],
        repo_url=req.repo_url,
        baseline_commit=checkout_info["commit_sha"],
    )

    repo_name = req.name or req.repo_url.rstrip("/").split("/")[-1].removesuffix(".git")
    repo_rec = (
        db.query(RepositoryRecord)
        .filter(RepositoryRecord.repo_url == req.repo_url)
        .first()
    )
    if not repo_rec:
        repo_rec = RepositoryRecord(
            name=repo_name,
            repo_url=req.repo_url,
            local_path=checkout_info["local_path"],
            default_branch=checkout_info["default_branch"],
        )
        db.add(repo_rec)
        db.flush()
    else:
        repo_rec.local_path = checkout_info["local_path"]

    baseline_test_status = "not_run"
    baseline_test_summary: dict[str, Any] = {}
    if req.run_baseline_tests:
        sb = DockerSandboxRunner()
        res = sb.run_pytest_in_sandbox(checkout_info["local_path"], pytest_targets=["tests"])
        baseline_test_status = res.status
        baseline_test_summary = {
            "command": "python -m pytest -q --tb=short tests",
            "runner_image": sb.BASE_IMAGE_TAG,
            "environment": res.stdout.split("Processing /tmp/project", 1)[0][:1800],
            "exit_code": res.exit_code,
            "duration_sec": res.duration_sec,
            "stdout": res.stdout[-1500:],
            "stderr": res.stderr[-1500:],
        }

    baseline_rec = BaselineCommitRecord(
        repository_id=repo_rec.id,
        commit_sha=checkout_info["commit_sha"],
        commit_message=checkout_info["commit_message"],
        commit_date=checkout_info["commit_date"],
        verified=True,
        baseline_test_status=baseline_test_status,
        baseline_test_summary=baseline_test_summary,
    )
    db.add(baseline_rec)

    analysis_rec = RepositoryAnalysisRecord(
        repository_id=repo_rec.id,
        baseline_commit_sha=checkout_info["commit_sha"],
        status="completed",
        languages=analysis_data["languages"],
        frameworks=analysis_data["frameworks"],
        source_dirs=analysis_data["source_dirs"],
        test_dirs=analysis_data["test_dirs"],
        dependencies=analysis_data["dependencies"],
        file_inventory=analysis_data["file_inventory"],
        symbol_index=analysis_data["symbol_index"],
        module_graph=analysis_data["module_graph"],
        test_command=analysis_data["test_command"],
        metadata_json=analysis_data["metadata_json"],
    )
    db.add(analysis_rec)
    db.commit()

    return {
        "repository_id": repo_rec.id,
        "analysis_id": analysis_rec.id,
        "name": repo_rec.name,
        "repo_url": repo_rec.repo_url,
        "baseline_commit": checkout_info["commit_sha"],
        "commit_message": checkout_info["commit_message"],
        "commit_date": checkout_info["commit_date"],
        "languages": analysis_rec.languages,
        "frameworks": analysis_rec.frameworks,
        "source_dirs": analysis_rec.source_dirs,
        "test_dirs": analysis_rec.test_dirs,
        "dependencies": analysis_rec.dependencies,
        "test_command": analysis_rec.test_command,
        "metadata": analysis_rec.metadata_json,
        "baseline_test_status": baseline_test_status,
        "baseline_test_summary": baseline_test_summary,
    }


@app.get("/api/repositories/{repo_id}/analysis")
def get_repository_analysis(repo_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    analysis = (
        db.query(RepositoryAnalysisRecord)
        .filter(RepositoryAnalysisRecord.repository_id == repo_id)
        .order_by(RepositoryAnalysisRecord.created_at.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=404, detail="No analysis found for repository")
    baseline = (
        db.query(BaselineCommitRecord)
        .filter(BaselineCommitRecord.repository_id == repo_id)
        .order_by(BaselineCommitRecord.created_at.desc())
        .first()
    )
    return {
        "repository": {
            "id": repo.id,
            "name": repo.name,
            "repo_url": repo.repo_url,
            "baseline_commit": analysis.baseline_commit_sha,
            "commit_message": baseline.commit_message if baseline else "",
            "baseline_test_status": baseline.baseline_test_status if baseline else "not_run",
        },
        "analysis_id": analysis.id,
        "status": analysis.status,
        "languages": analysis.languages,
        "frameworks": analysis.frameworks,
        "source_dirs": analysis.source_dirs,
        "test_dirs": analysis.test_dirs,
        "dependencies": analysis.dependencies,
        "test_command": analysis.test_command,
        "metadata": analysis.metadata_json,
        "file_inventory": analysis.file_inventory[:200],
        "module_graph": analysis.module_graph,
        "top_symbols": {
            fp: syms[:15] for fp, syms in list((analysis.symbol_index or {}).items())[:15]
        },
    }


# =====================================================================
# MODULES B, C, D, E: AUTONOMOUS TASK FACTORY
# =====================================================================


@app.post("/api/repositories/{repo_id}/generate-tasks")
def generate_tasks(
    repo_id: str, req: GenerateTasksRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    analysis = (
        db.query(RepositoryAnalysisRecord)
        .filter(RepositoryAnalysisRecord.repository_id == repo_id)
        .order_by(RepositoryAnalysisRecord.created_at.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=400, detail="Run repository analysis before generating tasks.")

    discovery = TaskDiscoveryEngine()
    contract_gen = TaskContractGenerator()
    ref_gen = ReferenceImplementationGenerator()
    test_gen = TestGenerationEngine()

    candidates = discovery.discover_candidates(
        {
            "symbol_index": analysis.symbol_index,
            "module_graph": analysis.module_graph,
            "file_inventory": analysis.file_inventory,
        },
        max_tasks=req.max_tasks,
    )

    created_tasks: list[dict[str, Any]] = []
    skipped_duplicates: list[dict[str, Any]] = []

    for cand in candidates:
        existing_contract = (
            db.query(TaskContractRecord).filter(TaskContractRecord.slug == cand.slug).first()
        )
        if existing_contract:
            if existing_contract.repository_id != repo.id or existing_contract.baseline_commit_sha != analysis.baseline_commit_sha:
                raise HTTPException(status_code=409, detail="This task slug already belongs to a different repository baseline.")
            created_tasks.append(
                {
                    "task_contract_id": existing_contract.id,
                    "slug": existing_contract.slug,
                    "title": existing_contract.title,
                    "status": "already_exists",
                }
            )
            continue

        cand_rec = TaskCandidateRecord(
            repository_id=repo.id,
            analysis_id=analysis.id,
            slug=cand.slug,
            title=cand.title,
            task_type=cand.task_type,
            difficulty=cand.difficulty,
            target_files=cand.target_files,
            target_symbols=cand.target_symbols,
            rationale=cand.rationale,
            similarity_score=cand.similarity_score,
            status=cand.status,
            rejection_reason=cand.rejection_reason,
        )
        db.add(cand_rec)
        db.flush()

        if cand.status != "accepted":
            skipped_duplicates.append(cand.model_dump())
            continue

        contract = contract_gen.generate_contract(
            cand, repo.local_path, model_id=req.model_id, provider=req.provider
        )
        contract_rec = TaskContractRecord(
            candidate_id=cand_rec.id,
            repository_id=repo.id,
            baseline_commit_sha=analysis.baseline_commit_sha,
            slug=contract.slug,
            title=contract.title,
            task_type=contract.task_type,
            difficulty=contract.difficulty,
            contract_json=contract.model_dump(),
            generation_source=contract.generation_source,
            status="draft",
        )
        db.add(contract_rec)
        db.flush()

        patch = ref_gen.generate_reference_patch(
            contract, repo.local_path, model_id=req.model_id, provider=req.provider
        )
        patch_rec = ReferencePatchRecord(
            task_contract_id=contract_rec.id,
            unified_diff=patch.unified_diff,
            files_modified=patch.files_modified,
            repair_attempts=patch.repair_attempts,
            applies_cleanly=patch.applies_cleanly,
            verified=patch.verified,
            logs=patch.logs,
        )
        db.add(patch_rec)

        suite = test_gen.generate_tests(contract)
        suite_rec = TestSuiteRecord(
            task_contract_id=contract_rec.id,
            test_file_path=suite.test_file_path,
            test_code=suite.test_code,
            fail_to_pass_tests=suite.fail_to_pass_tests,
            pass_to_pass_tests=suite.pass_to_pass_tests,
            criterion_mapping=suite.criterion_mapping,
        )
        db.add(suite_rec)
        db.flush()

        created_tasks.append(
            {
                "task_contract_id": contract_rec.id,
                "slug": contract_rec.slug,
                "title": contract_rec.title,
                "task_type": contract_rec.task_type,
                "difficulty": contract_rec.difficulty,
                "patch_applies_cleanly": patch.applies_cleanly,
                "fail_to_pass_count": len(suite.fail_to_pass_tests),
                "pass_to_pass_count": len(suite.pass_to_pass_tests),
                "status": "generated",
            }
        )

    db.commit()
    return {
        "repository_id": repo.id,
        "generated_count": len(created_tasks),
        "duplicate_count": len(skipped_duplicates),
        "tasks": created_tasks,
        "duplicates": skipped_duplicates,
    }


@app.get("/api/v1/task-factory/tasks")
@app.get("/api/tasks")
def list_tasks(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    contracts = db.query(TaskContractRecord).order_by(TaskContractRecord.created_at.desc()).all()
    items = []
    for c in contracts:
        patch = (
            db.query(ReferencePatchRecord)
            .filter(ReferencePatchRecord.task_contract_id == c.id)
            .order_by(ReferencePatchRecord.created_at.desc())
            .first()
        )
        suite = (
            db.query(TestSuiteRecord)
            .filter(TestSuiteRecord.task_contract_id == c.id)
            .order_by(TestSuiteRecord.created_at.desc())
            .first()
        )
        val = (
            db.query(ValidationReportRecord)
            .filter(ValidationReportRecord.task_contract_id == c.id)
            .order_by(ValidationReportRecord.created_at.desc())
            .first()
        )
        pkg = (
            db.query(HarborPackageRecord)
            .filter(HarborPackageRecord.task_contract_id == c.id)
            .order_by(HarborPackageRecord.created_at.desc())
            .first()
        )
        items.append(
            {
                "id": c.id,
                "repository_id": c.repository_id,
                "slug": c.slug,
                "title": c.title,
                "task_type": c.task_type,
                "difficulty": c.difficulty,
                "baseline_commit_sha": c.baseline_commit_sha,
                "generation_source": c.generation_source,
                "status": c.status,
                "requirements_count": len((c.contract_json or {}).get("requirements", [])),
                "criteria_count": len((c.contract_json or {}).get("acceptance_criteria", [])),
                "affected_files": (c.contract_json or {}).get("affected_files", []),
                "patch_status": (
                    "applies_cleanly" if (patch and patch.applies_cleanly) else ("failed" if patch else "missing")
                ),
                "test_count": len(suite.fail_to_pass_tests) if suite else 0,
                "validation_passed": val.overall_passed if val else None,
                "validation_mode": val.execution_mode if val else None,
                "mutation_score": val.mutation_score if val else None,
                "alignment_score": val.alignment_score if val else None,
                "harbor_schema_valid": pkg.schema_valid if pkg else None,
                "harbor_oracle_status": pkg.oracle_status if pkg else "not_built",
                "harbor_nop_status": pkg.nop_status if pkg else "not_built",
                "created_at": c.created_at.isoformat(),
            }
        )
    return items


@app.get("/api/v1/task-factory/tasks/{task_id}")
@app.get("/api/tasks/{task_id}")
def get_task_detail(task_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    c = db.query(TaskContractRecord).filter(TaskContractRecord.id == task_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Task contract not found")
    patch = (
        db.query(ReferencePatchRecord)
        .filter(ReferencePatchRecord.task_contract_id == c.id)
        .order_by(ReferencePatchRecord.created_at.desc())
        .first()
    )
    suite = (
        db.query(TestSuiteRecord)
        .filter(TestSuiteRecord.task_contract_id == c.id)
        .order_by(TestSuiteRecord.created_at.desc())
        .first()
    )
    val = (
        db.query(ValidationReportRecord)
        .filter(ValidationReportRecord.task_contract_id == c.id)
        .order_by(ValidationReportRecord.created_at.desc())
        .first()
    )
    pkg = (
        db.query(HarborPackageRecord)
        .filter(HarborPackageRecord.task_contract_id == c.id)
        .order_by(HarborPackageRecord.created_at.desc())
        .first()
    )
    return {
        "id": c.id,
        "slug": c.slug,
        "title": c.title,
        "task_type": c.task_type,
        "difficulty": c.difficulty,
        "baseline_commit_sha": c.baseline_commit_sha,
        "status": c.status,
        "contract": c.contract_json,
        "reference_patch": {
            "id": patch.id,
            "files_modified": patch.files_modified,
            "applies_cleanly": patch.applies_cleanly,
            "verified": patch.verified,
            "unified_diff": patch.unified_diff,
            "logs": patch.logs,
        }
        if patch
        else None,
        "test_suite": {
            "id": suite.id,
            "test_file_path": suite.test_file_path,
            "fail_to_pass_tests": suite.fail_to_pass_tests,
            "pass_to_pass_tests": suite.pass_to_pass_tests,
            "criterion_mapping": suite.criterion_mapping,
            "test_code": suite.test_code,
        }
        if suite
        else None,
        "validation_report": {
            "id": val.id,
            "overall_passed": val.overall_passed,
            "verification_status": _derive_verification_status(val),
            "execution_mode": val.execution_mode,
            "gates": val.gates_json,
            "mutation_score": val.mutation_score,
            "alignment_score": val.alignment_score,
            "needs_human_review": val.needs_human_review,
            "rejection_reasons": val.rejection_reasons,
        }
        if val
        else None,
        "harbor_package": {
            "id": pkg.id,
            "harbor_version": pkg.harbor_version,
            "package_dir": _safe_package_location(pkg.package_dir),
            "package_location": _safe_package_location(pkg.package_dir),
            "schema_valid": pkg.schema_valid,
            "schema_errors": pkg.schema_errors,
            "oracle_status": pkg.oracle_status,
            "oracle_reward": pkg.oracle_reward,
            "nop_status": pkg.nop_status,
            "nop_reward": pkg.nop_reward,
            "reproducibility_verified": pkg.reproducibility_verified,
            "execution_logs": pkg.execution_logs,
        }
        if pkg
        else None,
    }


# =====================================================================
# MODULES F & G: 7-GATE VERIFICATION & HARBOR v0.25.0 PACKAGING/EXECUTION
# =====================================================================


@app.post("/api/tasks/{task_id}/verify")
def verify_task(task_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return _verify_task(task_id, db)


def _verify_task(task_id: str, db: Session, baseline: SandboxResult | None = None,
                 baseline_sha: str | None = None) -> dict[str, Any]:
    c = db.query(TaskContractRecord).filter(TaskContractRecord.id == task_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Task contract not found")
    if baseline is not None and c.baseline_commit_sha != baseline_sha:
        raise HTTPException(status_code=409, detail="Baseline test result belongs to another commit.")
    repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == c.repository_id).first()
    patch = (
        db.query(ReferencePatchRecord)
        .filter(ReferencePatchRecord.task_contract_id == c.id)
        .order_by(ReferencePatchRecord.created_at.desc())
        .first()
    )
    suite = (
        db.query(TestSuiteRecord)
        .filter(TestSuiteRecord.task_contract_id == c.id)
        .order_by(TestSuiteRecord.created_at.desc())
        .first()
    )
    if not (repo and patch and suite):
        raise HTTPException(status_code=400, detail="Missing repository, patch, or test suite.")

    verifier = SelfAuditingVerificationEngine()
    report = verifier.verify_task(
        task_contract_id=c.id,
        contract=TaskContractSpec.model_validate(c.contract_json),
        patch=ReferencePatchSpec(
            task_slug=c.slug,
            unified_diff=patch.unified_diff,
            files_modified=patch.files_modified,
            applies_cleanly=patch.applies_cleanly,
        ),
        test_suite=TestSuiteSpec(
            task_slug=c.slug,
            test_file_path=suite.test_file_path,
            test_code=suite.test_code,
            fail_to_pass_tests=suite.fail_to_pass_tests,
            pass_to_pass_tests=suite.pass_to_pass_tests,
            criterion_mapping=suite.criterion_mapping,
        ),
        repo_local_path=RepositoryIntelligenceEngine().clone_and_checkout(
            repo.repo_url, c.baseline_commit_sha
        )["local_path"],
        baseline_result=baseline,
    )

    val_rec = ValidationReportRecord(
        task_contract_id=c.id,
        overall_passed=report.overall_passed,
        execution_mode=report.execution_mode,
        gates_json=[g.model_dump() for g in report.gates],
        mutation_score=report.mutation_score,
        alignment_score=report.alignment_score,
        needs_human_review=report.needs_human_review,
        rejection_reasons=report.rejection_reasons,
    )
    db.add(val_rec)
    c.status = report.verification_status
    patch.verified = report.overall_passed
    db.commit()
    return report.model_dump()


@app.post("/api/tasks/{task_id}/build-harbor")
def build_harbor_package(task_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    c = db.query(TaskContractRecord).filter(TaskContractRecord.id == task_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Task contract not found")
    latest = (db.query(ValidationReportRecord)
              .filter_by(task_contract_id=c.id)
              .order_by(ValidationReportRecord.created_at.desc()).first())
    if latest is None or not latest.overall_passed:
        raise HTTPException(status_code=409, detail="The latest verification must pass before Harbor export.")
    repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == c.repository_id).first()
    patch = (
        db.query(ReferencePatchRecord)
        .filter(ReferencePatchRecord.task_contract_id == c.id)
        .order_by(ReferencePatchRecord.created_at.desc())
        .first()
    )
    suite = (
        db.query(TestSuiteRecord)
        .filter(TestSuiteRecord.task_contract_id == c.id)
        .order_by(TestSuiteRecord.created_at.desc())
        .first()
    )
    if not (repo and patch and suite):
        raise HTTPException(status_code=400, detail="Missing repository, patch, or test suite.")

    builder = HarborPackageBuilder()
    built = builder.build_package(
        contract=TaskContractSpec.model_validate(c.contract_json),
        patch=ReferencePatchSpec(
            task_slug=c.slug,
            unified_diff=patch.unified_diff,
            files_modified=patch.files_modified,
            applies_cleanly=patch.applies_cleanly,
        ),
        test_suite=TestSuiteSpec(
            task_slug=c.slug,
            test_file_path=suite.test_file_path,
            test_code=suite.test_code,
            fail_to_pass_tests=suite.fail_to_pass_tests,
            pass_to_pass_tests=suite.pass_to_pass_tests,
            criterion_mapping=suite.criterion_mapping,
        ),
        repo_url=repo.repo_url,
        baseline_commit=c.baseline_commit_sha,
    )

    runner = HarborCLIRunner()
    lint_res = runner.lint_task(built["package_dir"])
    schema_errors = list(built["schema_errors"])
    if not lint_res["passed"]:
        schema_errors.extend(
            f"harbor lint [{f.get('rule')}]: {f.get('message')}" for f in lint_res.get("findings", [])
        )
    schema_valid = built["schema_valid"] and lint_res["passed"]

    pkg_rec = HarborPackageRecord(
        task_contract_id=c.id,
        harbor_version=built["harbor_version"],
        package_dir=built["package_dir"],
        schema_valid=schema_valid,
        schema_errors=schema_errors,
        execution_logs={"harbor_lint": lint_res, "files": built["files"]},
    )
    db.add(pkg_rec)
    db.commit()
    return {
        "id": pkg_rec.id,
        "task_slug": c.slug,
        "harbor_version": pkg_rec.harbor_version,
        "package_dir": _safe_package_location(pkg_rec.package_dir),
        "package_location": _safe_package_location(pkg_rec.package_dir),
        "schema_valid": pkg_rec.schema_valid,
        "schema_errors": pkg_rec.schema_errors,
        "harbor_lint": lint_res,
        "files": built["files"],
    }


@app.post("/api/v1/task-factory/tasks/{task_id}/run-harbor")
@app.post("/api/tasks/{task_id}/run-harbor")
def run_harbor_package(
    task_id: str, req: RunHarborRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pkg = (
        db.query(HarborPackageRecord)
        .filter(HarborPackageRecord.task_contract_id == task_id)
        .order_by(HarborPackageRecord.created_at.desc())
        .first()
    )
    if not pkg:
        raise HTTPException(status_code=400, detail="Build the Harbor package first via /build-harbor.")

    runner = HarborCLIRunner()
    logs = dict(pkg.execution_logs or {})
    results: dict[str, Any] = {}

    for agent in req.agents:
        summary = runner.run_task(pkg.package_dir, agent=agent)
        results[agent] = summary.model_dump()
        logs[f"run_{agent}"] = summary.model_dump()
        if agent == "oracle":
            pkg.oracle_status = summary.status
            pkg.oracle_reward = summary.reward
        elif agent == "nop":
            pkg.nop_status = summary.status
            pkg.nop_reward = summary.reward

    pkg.reproducibility_verified = (
        pkg.oracle_status == "passed"
        and (pkg.oracle_reward is not None and pkg.oracle_reward >= 1.0)
        and (pkg.nop_reward is not None and pkg.nop_reward == 0.0)
    )
    pkg.execution_logs = logs
    db.commit()
    return {
        "package_id": pkg.id,
        "harbor_version": pkg.harbor_version,
        "oracle_status": pkg.oracle_status,
        "oracle_reward": pkg.oracle_reward,
        "nop_status": pkg.nop_status,
        "nop_reward": pkg.nop_reward,
        "reproducibility_verified": pkg.reproducibility_verified,
        "runs": results,
    }


@app.get("/api/verifications")
def list_verifications(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    contracts = db.query(TaskContractRecord).order_by(TaskContractRecord.created_at.desc()).all()
    rows = []
    for c in contracts:
        val = (
            db.query(ValidationReportRecord)
            .filter(ValidationReportRecord.task_contract_id == c.id)
            .order_by(ValidationReportRecord.created_at.desc())
            .first()
        )
        pkg = (
            db.query(HarborPackageRecord)
            .filter(HarborPackageRecord.task_contract_id == c.id)
            .order_by(HarborPackageRecord.created_at.desc())
            .first()
        )
        rows.append(
            {
                "task_id": c.id,
                "slug": c.slug,
                "title": c.title,
                "task_type": c.task_type,
                "difficulty": c.difficulty,
                "validation": {
                    "overall_passed": val.overall_passed,
                    "verification_status": _derive_verification_status(val),
                    "execution_mode": val.execution_mode,
                    "mutation_score": val.mutation_score,
                    "alignment_score": val.alignment_score,
                    "needs_human_review": val.needs_human_review,
                    "rejection_reasons": val.rejection_reasons,
                    "gates": val.gates_json,
                }
                if val
                else None,
                "harbor": {
                    "harbor_version": pkg.harbor_version,
                    "package_dir": _safe_package_location(pkg.package_dir),
                    "package_location": _safe_package_location(pkg.package_dir),
                    "schema_valid": pkg.schema_valid,
                    "schema_errors": pkg.schema_errors,
                    "oracle_status": pkg.oracle_status,
                    "oracle_reward": pkg.oracle_reward,
                    "nop_status": pkg.nop_status,
                    "nop_reward": pkg.nop_reward,
                    "reproducibility_verified": pkg.reproducibility_verified,
                    "harbor_lint": (pkg.execution_logs or {}).get("harbor_lint"),
                }
                if pkg
                else None,
            }
        )
    return rows


# =====================================================================
# MODULES H & I: BENCHMARKS & MODEL PERFORMANCE INTELLIGENCE
# =====================================================================


@app.get("/api/v1/models")
@app.get("/api/models")
def list_models(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)
    models = db.query(ModelRegistryRecord).order_by(ModelRegistryRecord.model_id.asc()).all()
    pricing = intel.get_latest_pricing(db)
    provider_status = get_provider_status()
    return [
        {
            "id": m.id,
            "model_id": m.model_id,
            "display_name": m.display_name,
            "provider": m.provider,
            "capabilities": m.capabilities,
            "context_window": m.context_window,
            "avg_latency_ms": m.avg_latency_ms,
            "privacy_tier": m.privacy_tier,
            "input_cost_per_1m_usd": pricing.get(m.model_id, (0.0, 0.0))[0],
            "output_cost_per_1m_usd": pricing.get(m.model_id, (0.0, 0.0))[1],
            "pricing_basis": "local_free" if m.provider == "ollama" else "published_list_estimate",
            "credentials_configured": bool(m.encrypted_api_key)
            or provider_status.get(m.provider, {}).get("configured", False),
            "env_var": provider_status.get(m.provider, {}).get("env_var", ""),
            "enabled": m.enabled,
        }
        for m in models
    ]


@app.get("/api/v1/models/discover/{provider}")
def discover_provider_models(provider: str) -> dict[str, Any]:
    return ProviderAdapter().discover_models(provider)


@app.get("/api/v1/models/leaderboard")
def get_models_leaderboard(
    include_synthetic: bool = Query(default=False),
    category: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)
    return intel.compute_leaderboard(
        db,
        include_synthetic=include_synthetic,
        category=category,
        difficulty=difficulty,
    )


@app.get("/api/v1/models/recommend")
def recommend_model_get(
    task_description: str = Query(..., min_length=3),
    task_category: str = Query(default="feature_extension"),
    task_difficulty: Literal["easy", "medium", "hard"] = Query(default="medium"),
    max_budget_usd: float | None = Query(default=None, gt=0),
    max_latency_ms: float | None = Query(default=None, gt=0),
    available_models: str | None = Query(default=None, description="Comma-separated model IDs"),
    include_synthetic: bool = Query(default=False),
    only_configured_providers: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    avail_list = [m.strip() for m in available_models.split(",") if m.strip()] if available_models else None
    return ModelRecommendationService().recommend(
        db,
        task_description=task_description,
        task_category=task_category,
        task_difficulty=task_difficulty,
        max_budget_usd=max_budget_usd,
        available_models=avail_list,
        max_latency_ms=max_latency_ms,
        include_synthetic=include_synthetic,
        only_configured_providers=only_configured_providers,
    )


@app.post("/api/v1/models/recommend")
def recommend_model_post(
    req: ModelRecommendRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ModelRecommendationService().recommend(
        db,
        task_description=req.task_description,
        task_category=req.task_category,
        task_difficulty=req.task_difficulty,
        max_budget_usd=req.max_budget_usd,
        available_models=req.available_models,
        max_latency_ms=req.max_latency_ms,
        include_synthetic=req.include_synthetic,
        only_configured_providers=req.only_configured_providers,
    )


@app.get("/api/v1/models/{model_id:path}/performance")
def get_single_model_performance(
    model_id: str,
    include_synthetic: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)
    return intel.compute_model_performance_detail(
        db, model_id=model_id, include_synthetic=include_synthetic
    )


@app.get("/api/v1/analytics/model-performance")
def get_model_performance_analytics(
    include_synthetic: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)
    return intel.compute_analytics(db, include_synthetic=include_synthetic)


@app.get("/api/v1/benchmarks/status")
def get_benchmark_status() -> dict[str, Any]:
    return dict(_BENCHMARK_PROGRESS)


@app.post("/api/v1/benchmarks/run")
def run_v1_benchmarks(
    req: V1BenchmarkRunRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)

    # Validate that every requested task exists and is VERIFIED
    for tid in req.task_ids:
        c = db.query(TaskContractRecord).filter(TaskContractRecord.id == tid).first()
        if not c:
            raise HTTPException(status_code=404, detail=f"Task contract '{tid}' not found.")
        latest_val = (
            db.query(ValidationReportRecord)
            .filter(ValidationReportRecord.task_contract_id == c.id)
            .order_by(ValidationReportRecord.created_at.desc())
            .first()
        )
        if c.status != "VERIFIED" and not (latest_val and latest_val.overall_passed):
            raise HTTPException(
                status_code=409,
                detail=f"Task '{c.slug}' is not VERIFIED. Only verified tasks may be benchmarked.",
            )

    logs: list[str] = []

    def _on_progress(state: dict[str, Any]) -> None:
        if state.get("message"):
            logs.append(str(state["message"]))
        _BENCHMARK_PROGRESS.update(state)
        _BENCHMARK_PROGRESS["recent_logs"] = logs[-25:]

    executor = BenchmarkExecutionEngine()
    try:
        return executor.run_benchmark_batch(
            db,
            task_ids=req.task_ids,
            model_ids=req.model_ids,
            repeats=req.repeats,
            max_retries=req.max_retries,
            use_streaming=req.use_streaming,
            progress_cb=_on_progress,
        )
    except Exception as exc:
        _BENCHMARK_PROGRESS.update({"running": False, "message": f"Benchmark batch failed: {exc}"})
        raise


def _serialize_benchmark_row(
    r: ModelBenchmarkResultRecord,
    slug_map: dict[str, str],
    include_logs: bool = False,
) -> dict[str, Any]:
    ev = r.evaluation_json or {}
    outcome = ev.get(
        "outcome_classification",
        "correct" if r.task_success else ("partially_correct" if r.test_pass_rate > 0 else "failed"),
    )
    payload: dict[str, Any] = {
        "id": r.id,
        "batch_id": ev.get("batch_id"),
        "repeat_index": ev.get("repeat_index", 1),
        "model_id": r.model_id,
        "model_version": ev.get("model_version", r.model_id),
        "provider": r.provider,
        "task_id": r.task_contract_id,
        "task_slug": ev.get("task_slug") or slug_map.get(r.task_contract_id, ""),
        "task_category": r.task_category,
        "task_difficulty": r.task_difficulty,
        "is_synthetic": r.is_synthetic,
        "input_tokens": r.input_tokens,
        "output_tokens": r.output_tokens,
        "inference_cost_usd": r.inference_cost_usd,
        "cost_source": ev.get("cost_source", "pricing_table_estimate"),
        "execution_duration_sec": r.execution_duration_sec,
        "ttft_sec": ev.get("ttft_sec"),
        "compile_passed": ev.get("compile_passed", r.task_success or r.test_pass_rate > 0),
        "tests_passed": ev.get("tests_passed"),
        "tests_total": ev.get("tests_total"),
        "test_pass_rate": r.test_pass_rate,
        "regression_failures": r.regression_failures,
        "retries": r.retries,
        "task_success": r.task_success,
        "outcome_classification": outcome,
        "final_score": ev.get("final_score", 1.0 if r.task_success else 0.0),
        "error_details": ev.get("error_details", ""),
        "created_at": r.created_at.isoformat(),
    }
    if include_logs:
        payload["evaluation_details"] = ev
    return payload


@app.get("/api/v1/benchmarks")
def list_v1_benchmarks(
    model_id: str | None = Query(default=None),
    task_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    include_synthetic: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(ModelBenchmarkResultRecord)
    if not include_synthetic:
        q = q.filter(ModelBenchmarkResultRecord.is_synthetic.is_(False))
    if model_id:
        q = q.filter(ModelBenchmarkResultRecord.model_id == model_id)
    if task_id:
        q = q.filter(ModelBenchmarkResultRecord.task_contract_id == task_id)
    if category:
        q = q.filter(ModelBenchmarkResultRecord.task_category == category)
    if difficulty:
        q = q.filter(ModelBenchmarkResultRecord.task_difficulty == difficulty)

    rows = q.order_by(ModelBenchmarkResultRecord.created_at.desc()).all()
    slug_map = {c.id: c.slug for c in db.query(TaskContractRecord).all()}
    serialized = [_serialize_benchmark_row(r, slug_map) for r in rows]
    if outcome:
        serialized = [item for item in serialized if item["outcome_classification"] == outcome]

    total = len(serialized)
    page = serialized[offset : offset + limit]
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "includes_synthetic": include_synthetic,
        "items": page,
    }


@app.get("/api/v1/benchmarks/{benchmark_id}")
def get_v1_benchmark_detail(benchmark_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = (
        db.query(ModelBenchmarkResultRecord)
        .filter(ModelBenchmarkResultRecord.id == benchmark_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Benchmark result not found.")
    slug_map = {c.id: c.slug for c in db.query(TaskContractRecord).all()}
    return _serialize_benchmark_row(row, slug_map, include_logs=True)


@app.post("/api/models")
def register_model(req: ModelRegistrationRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    cipher = SecretCipher()
    existing = (
        db.query(ModelRegistryRecord)
        .filter(ModelRegistryRecord.model_id == req.model_id)
        .first()
    )
    encrypted_key = cipher.encrypt(req.api_key) if req.api_key else ""
    if existing:
        existing.display_name = req.display_name
        existing.provider = req.provider
        existing.capabilities = req.capabilities
        existing.context_window = req.context_window
        existing.avg_latency_ms = req.avg_latency_ms
        existing.privacy_tier = req.privacy_tier
        if encrypted_key:
            existing.encrypted_api_key = encrypted_key
    else:
        existing = ModelRegistryRecord(
            model_id=req.model_id,
            display_name=req.display_name,
            provider=req.provider,
            capabilities=req.capabilities,
            context_window=req.context_window,
            avg_latency_ms=req.avg_latency_ms,
            privacy_tier=req.privacy_tier,
            encrypted_api_key=encrypted_key,
        )
        db.add(existing)
        db.flush()

    db.add(
        ModelPricingRecord(
            model_id=existing.model_id,
            input_cost_per_1m_usd=req.input_cost_per_1m_usd,
            output_cost_per_1m_usd=req.output_cost_per_1m_usd,
        )
    )
    db.commit()
    return {"id": existing.id, "model_id": existing.model_id, "key_stored_encrypted": bool(existing.encrypted_api_key)}


@app.post("/api/benchmarks/run")
def run_live_benchmarks(req: RunBenchmarkRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    contract = db.query(TaskContractRecord).filter(TaskContractRecord.id == req.task_contract_id).first()
    if not contract:
        raise HTTPException(status_code=404, detail="Task contract not found")
    repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == contract.repository_id).first()
    suite = (
        db.query(TestSuiteRecord)
        .filter(TestSuiteRecord.task_contract_id == contract.id)
        .order_by(TestSuiteRecord.created_at.desc())
        .first()
    )
    if not (repo and suite):
        raise HTTPException(status_code=400, detail="Repository or test suite missing.")

    executor = BenchmarkExecutionEngine()
    results = []
    for mid in req.model_ids:
        m = db.query(ModelRegistryRecord).filter(ModelRegistryRecord.model_id == mid).first()
        if not m:
            results.append({"model_id": mid, "status": "not_found"})
            continue
        results.append(
            executor.run_model_on_task(
                db,
                model_record=m,
                contract_record=contract,
                test_suite_record=suite,
                repo_local_path=repo.local_path,
                max_retries=req.max_retries,
            )
        )
    return {"task_slug": contract.slug, "results": results}


@app.post("/api/benchmarks/seed-demo")
def seed_synthetic_demo_benchmarks(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Explicitly labeled SYNTHETIC demonstration dataset (is_synthetic=True) for offline demoing.

    Never presented as live benchmark evidence; clearly tagged in DB and API responses.
    """
    intel = ModelPerformanceIntelligence()
    intel.ensure_default_models(db)
    contracts = db.query(TaskContractRecord).all()
    if not contracts:
        raise HTTPException(
            status_code=400,
            detail="Generate at least one repository task before seeding synthetic demo benchmarks.",
        )

    existing_syn = (
        db.query(ModelBenchmarkResultRecord)
        .filter(ModelBenchmarkResultRecord.is_synthetic.is_(True))
        .count()
    )
    if existing_syn > 0:
        return {"status": "already_seeded", "synthetic_records": existing_syn, "is_synthetic": True}

    # Realistic trade-off profiles demonstrating why cheap unreliable models lose to outcome-optimized routing
    # (model_id, provider, task_category, difficulty, trials, successes, in_tok, out_tok, cost, dur, retries)
    demo_matrix = [
        ("anthropic/claude-3-5-sonnet-20241022", "anthropic", "api_compatibility", "hard", 6, 6, 7800, 2600, 0.0624, 6.4, 0),
        ("anthropic/claude-3-5-sonnet-20241022", "anthropic", "edge_case_handling", "medium", 6, 5, 6500, 2100, 0.0510, 5.8, 0),
        ("anthropic/claude-3-5-sonnet-20241022", "anthropic", "feature_extension", "medium", 6, 5, 7000, 2300, 0.0555, 6.1, 0),
        ("anthropic/claude-3-5-sonnet-20241022", "anthropic", "refactoring_with_constraints", "hard", 5, 5, 9000, 2800, 0.0690, 7.2, 0),
        ("anthropic/claude-3-5-sonnet-20241022", "anthropic", "bug_fix", "easy", 5, 5, 4500, 1400, 0.0345, 4.1, 0),
        ("openai/gpt-4o", "openai", "api_compatibility", "hard", 6, 5, 7600, 2400, 0.0430, 5.2, 0),
        ("openai/gpt-4o", "openai", "edge_case_handling", "medium", 6, 5, 6400, 2000, 0.0360, 4.8, 0),
        ("openai/gpt-4o", "openai", "feature_extension", "medium", 6, 5, 6900, 2200, 0.0392, 5.0, 0),
        ("openai/gpt-4o", "openai", "refactoring_with_constraints", "hard", 5, 4, 8800, 2700, 0.0490, 6.0, 1),
        ("openai/gpt-4o", "openai", "bug_fix", "easy", 5, 5, 4400, 1300, 0.0240, 3.5, 0),
        ("gemini/gemini-2.5-flash", "gemini", "feature_extension", "medium", 6, 5, 6800, 2100, 0.0023, 2.4, 0),
        ("gemini/gemini-2.5-flash", "gemini", "bug_fix", "easy", 6, 6, 4300, 1200, 0.0014, 1.9, 0),
        ("gemini/gemini-2.5-flash", "gemini", "edge_case_handling", "medium", 6, 4, 6200, 1900, 0.0021, 2.5, 1),
        ("gemini/gemini-2.5-flash", "gemini", "api_compatibility", "hard", 6, 3, 7500, 2300, 0.0025, 2.8, 1),
        ("openai/gpt-4o-mini", "openai", "bug_fix", "easy", 6, 5, 4200, 1200, 0.00135, 1.8, 0),
        ("openai/gpt-4o-mini", "openai", "feature_extension", "medium", 6, 4, 6700, 2000, 0.0022, 2.2, 1),
        ("openai/gpt-4o-mini", "openai", "edge_case_handling", "medium", 6, 2, 6300, 1900, 0.0021, 2.3, 2),
        ("openai/gpt-4o-mini", "openai", "api_compatibility", "hard", 6, 1, 7400, 2200, 0.0024, 2.6, 2),
    ]

    contract_by_cat = {c.task_type: c for c in contracts}
    fallback_contract = contracts[0]
    inserted = 0

    for mid, prov, cat, diff, trials, succ, in_t, out_t, cost, dur, ret in demo_matrix:
        tc = contract_by_cat.get(cat, fallback_contract)
        for i in range(trials):
            ok = i < succ
            db.add(
                ModelBenchmarkResultRecord(
                    model_id=mid,
                    provider=prov,
                    task_contract_id=tc.id,
                    task_category=cat,
                    task_difficulty=diff,
                    is_synthetic=True,
                    input_tokens=in_t,
                    output_tokens=out_t,
                    inference_cost_usd=cost,
                    execution_duration_sec=dur,
                    test_pass_rate=1.0 if ok else 0.35,
                    regression_failures=0 if ok else 1,
                    retries=0 if ok else ret,
                    task_success=ok,
                    evaluation_json={
                        "label": "SYNTHETIC_DEMO_DATA",
                        "note": "Explicitly labeled synthetic benchmark seed for offline budget-optimizer demonstration.",
                    },
                )
            )
            inserted += 1

    db.commit()
    return {"status": "seeded", "synthetic_records": inserted, "is_synthetic": True}


@app.get("/api/benchmarks/profiles")
def get_benchmark_profiles(
    include_synthetic: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    intel = ModelPerformanceIntelligence()
    profiles = intel.compute_profiles(db, include_synthetic=include_synthetic)
    real_count = (
        db.query(ModelBenchmarkResultRecord)
        .filter(ModelBenchmarkResultRecord.is_synthetic.is_(False))
        .count()
    )
    synthetic_count = (
        db.query(ModelBenchmarkResultRecord)
        .filter(ModelBenchmarkResultRecord.is_synthetic.is_(True))
        .count()
    )
    return {
        "real_benchmark_count": real_count,
        "synthetic_demo_count": synthetic_count,
        "includes_synthetic": include_synthetic and synthetic_count > 0,
        "profiles": [p.model_dump() for p in profiles],
    }


# =====================================================================
# MODULES J, K, L: OUTCOME INTELLIGENCE, BUDGET PLANNER & EXECUTION
# =====================================================================


@app.post("/api/workflows/plan")
def create_workflow_plan(req: ProjectPlanRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo_analysis_dict = None
    if req.repository_id:
        analysis = (
            db.query(RepositoryAnalysisRecord)
            .filter(RepositoryAnalysisRecord.repository_id == req.repository_id)
            .order_by(RepositoryAnalysisRecord.created_at.desc())
            .first()
        )
        if analysis:
            repo_analysis_dict = {
                "languages": analysis.languages,
                "frameworks": analysis.frameworks,
                "metadata_json": analysis.metadata_json,
            }

    rate = CURRENCY_TO_USD.get(req.currency, 1.0)
    budget_usd = round(req.total_budget * rate, 6)

    planner = ProjectPlannerEngine()
    task_specs = planner.decompose_project(
        project_requirements=req.project_requirements,
        repo_analysis=repo_analysis_dict,
        use_llm=req.use_llm_decomposition,
    )

    wf = WorkflowRecord(
        name=req.name,
        project_requirements=req.project_requirements,
        repository_id=req.repository_id,
        total_budget_usd=budget_usd,
        currency_display=req.currency,
        exchange_rate_to_usd=rate,
        quality_threshold=req.quality_threshold,
        constraints_json={
            "max_latency_ms": req.max_latency_ms,
            "allowed_providers": req.allowed_providers,
            "privacy_tier": req.privacy_tier,
            "verification_reserve_ratio": req.verification_reserve_ratio,
        },
        shared_context_json={"architecture_decisions": [], "modified_files": [], "failures": []},
        status="planned",
    )
    db.add(wf)
    db.flush()

    optimizer = BudgetOptimizationEngine()
    plan = optimizer.optimize_allocation(
        db,
        workflow_id=wf.id,
        workflow_name=wf.name,
        tasks=task_specs,
        total_budget_usd=budget_usd,
        currency_display=req.currency,
        exchange_rate_to_usd=rate,
        quality_threshold=req.quality_threshold,
        verification_reserve_ratio=req.verification_reserve_ratio,
        max_latency_ms=req.max_latency_ms,
        allowed_providers=req.allowed_providers,
        privacy_tier=req.privacy_tier,
    )
    wf.reserved_verification_usd = plan.verification_reserve_usd

    assign_by_key = {a.task_key: a for a in plan.assignments}
    for spec in task_specs:
        a = assign_by_key[spec.task_key]
        wt = WorkflowTaskRecord(
            workflow_id=wf.id,
            task_key=spec.task_key,
            title=spec.title,
            description=spec.description,
            task_category=spec.task_category,
            complexity=spec.complexity,
            required_capabilities=spec.required_capabilities,
            dependencies=spec.dependencies,
            estimated_input_tokens=spec.estimated_input_tokens,
            estimated_output_tokens=spec.estimated_output_tokens,
            assigned_model_id=a.selected_model_id,
            estimated_cost_usd=a.expected_total_cost_usd,
            predicted_success_prob=a.predicted_success_prob,
            status="pending",
        )
        db.add(wt)
        db.flush()

        db.add(
            RoutingDecisionRecord(
                workflow_id=wf.id,
                workflow_task_id=wt.id,
                decision_type="initial",
                selected_model_id=a.selected_model_id,
                expected_total_cost_usd=a.expected_total_cost_usd,
                predicted_success_prob=a.predicted_success_prob,
                expected_retries=a.expected_retries,
                rationale=a.rationale,
                alternatives_json=a.alternatives,
            )
        )

    db.add(
        BudgetAllocationRecord(
            workflow_id=wf.id,
            revision=1,
            total_budget_usd=plan.total_budget_usd,
            allocated_usd=plan.allocated_usd,
            verification_reserve_usd=plan.verification_reserve_usd,
            remaining_usd=plan.remaining_usd,
            expected_project_success=plan.expected_project_success,
            allocation_breakdown_json={
                "warnings": plan.warnings,
                "assignments": [a.model_dump() for a in plan.assignments],
            },
        )
    )
    db.add(
        ExecutionEventRecord(
            workflow_id=wf.id,
            event_type="workflow_planned",
            message=(
                f"Decomposed '{wf.name}' into {len(task_specs)} DAG tasks and allocated "
                f"${plan.allocated_usd:.4f} / ${plan.total_budget_usd:.4f} "
                f"(reserve ${plan.verification_reserve_usd:.4f})."
            ),
            payload_json={"feasible": plan.feasible, "expected_project_success": plan.expected_project_success},
        )
    )
    db.commit()
    return plan.model_dump()


@app.get("/api/workflows")
def list_workflows(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    wfs = db.query(WorkflowRecord).order_by(WorkflowRecord.created_at.desc()).all()
    out = []
    for wf in wfs:
        tasks = db.query(WorkflowTaskRecord).filter(WorkflowTaskRecord.workflow_id == wf.id).all()
        out.append(
            {
                "id": wf.id,
                "name": wf.name,
                "status": wf.status,
                "total_budget_usd": wf.total_budget_usd,
                "currency_display": wf.currency_display,
                "exchange_rate_to_usd": wf.exchange_rate_to_usd,
                "spent_usd": wf.spent_usd,
                "remaining_usd": round(max(0.0, wf.total_budget_usd - wf.spent_usd), 6),
                "reserved_verification_usd": wf.reserved_verification_usd,
                "task_count": len(tasks),
                "passed_count": sum(1 for t in tasks if t.status == "passed"),
                "failed_count": sum(1 for t in tasks if t.status == "failed"),
                "created_at": wf.created_at.isoformat(),
            }
        )
    return out


@app.get("/api/workflows/{workflow_id}")
def get_workflow_detail(workflow_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    wf = db.query(WorkflowRecord).filter(WorkflowRecord.id == workflow_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")

    tasks = (
        db.query(WorkflowTaskRecord)
        .filter(WorkflowTaskRecord.workflow_id == wf.id)
        .order_by(WorkflowTaskRecord.created_at.asc())
        .all()
    )
    routing = (
        db.query(RoutingDecisionRecord)
        .filter(RoutingDecisionRecord.workflow_id == wf.id)
        .order_by(RoutingDecisionRecord.created_at.asc())
        .all()
    )
    allocs = (
        db.query(BudgetAllocationRecord)
        .filter(BudgetAllocationRecord.workflow_id == wf.id)
        .order_by(BudgetAllocationRecord.revision.asc())
        .all()
    )
    events = (
        db.query(ExecutionEventRecord)
        .filter(ExecutionEventRecord.workflow_id == wf.id)
        .order_by(ExecutionEventRecord.created_at.asc())
        .all()
    )
    evals = (
        db.query(EvaluationResultRecord)
        .filter(EvaluationResultRecord.workflow_id == wf.id)
        .order_by(EvaluationResultRecord.created_at.asc())
        .all()
    )
    usage = (
        db.query(UsageRecord)
        .filter(UsageRecord.workflow_id == wf.id)
        .order_by(UsageRecord.created_at.asc())
        .all()
    )

    latest_alloc = allocs[-1] if allocs else None
    return {
        "workflow": {
            "id": wf.id,
            "name": wf.name,
            "project_requirements": wf.project_requirements,
            "status": wf.status,
            "total_budget_usd": wf.total_budget_usd,
            "currency_display": wf.currency_display,
            "exchange_rate_to_usd": wf.exchange_rate_to_usd,
            "spent_usd": wf.spent_usd,
            "remaining_usd": round(max(0.0, wf.total_budget_usd - wf.spent_usd), 6),
            "reserved_verification_usd": wf.reserved_verification_usd,
            "quality_threshold": wf.quality_threshold,
            "shared_context": wf.shared_context_json,
            "budget_utilization_pct": round(
                (wf.spent_usd / wf.total_budget_usd) * 100.0, 2
            )
            if wf.total_budget_usd > 0
            else 0.0,
        },
        "tasks": [
            {
                "id": t.id,
                "task_key": t.task_key,
                "title": t.title,
                "description": t.description,
                "task_category": t.task_category,
                "complexity": t.complexity,
                "required_capabilities": t.required_capabilities,
                "dependencies": t.dependencies,
                "assigned_model_id": t.assigned_model_id,
                "estimated_cost_usd": t.estimated_cost_usd,
                "actual_cost_usd": t.actual_cost_usd,
                "predicted_success_prob": t.predicted_success_prob,
                "retries_used": t.retries_used,
                "max_retries": t.max_retries,
                "status": t.status,
                "handoff_context": t.handoff_context_json,
            }
            for t in tasks
        ],
        "routing_decisions": [
            {
                "id": rd.id,
                "workflow_task_id": rd.workflow_task_id,
                "decision_type": rd.decision_type,
                "selected_model_id": rd.selected_model_id,
                "expected_total_cost_usd": rd.expected_total_cost_usd,
                "predicted_success_prob": rd.predicted_success_prob,
                "expected_retries": rd.expected_retries,
                "rationale": rd.rationale,
                "created_at": rd.created_at.isoformat(),
            }
            for rd in routing
        ],
        "budget_allocations": [
            {
                "revision": a.revision,
                "total_budget_usd": a.total_budget_usd,
                "allocated_usd": a.allocated_usd,
                "verification_reserve_usd": a.verification_reserve_usd,
                "remaining_usd": a.remaining_usd,
                "expected_project_success": a.expected_project_success,
                "breakdown": a.allocation_breakdown_json,
            }
            for a in allocs
        ],
        "events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "message": e.message,
                "payload": e.payload_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
        "evaluations": [
            {
                "id": ev.id,
                "workflow_task_id": ev.workflow_task_id,
                "model_id": ev.model_id,
                "passed": ev.passed,
                "failure_category": ev.failure_category,
                "evidence": ev.evidence_json,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in evals
        ],
        "usage_summary": {
            "total_calls": len(usage),
            "total_input_tokens": sum(u.input_tokens for u in usage),
            "total_output_tokens": sum(u.output_tokens for u in usage),
            "total_cost_usd": round(sum(u.cost_usd for u in usage), 6),
        },
        "latest_expected_project_success": latest_alloc.expected_project_success if latest_alloc else 0.0,
    }


@app.post("/api/workflows/{workflow_id}/execute-step")
def execute_workflow_step_live(workflow_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    wf = db.query(WorkflowRecord).filter(WorkflowRecord.id == workflow_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return OutcomeExecutionEngine().execute_next_task_live(db, wf)


@app.post("/api/workflows/{workflow_id}/simulate-step")
def simulate_workflow_step_demo(
    workflow_id: str, req: SimulateWorkflowStepRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Explicitly labeled SYNTHETIC DEMO execution step to demonstrate failure recovery & adaptive replanning."""
    wf = db.query(WorkflowRecord).filter(WorkflowRecord.id == workflow_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")

    all_tasks = (
        db.query(WorkflowTaskRecord)
        .filter(WorkflowTaskRecord.workflow_id == wf.id)
        .order_by(WorkflowTaskRecord.created_at.asc())
        .all()
    )
    passed_keys = {t.task_key for t in all_tasks if t.status == "passed"}

    if req.task_key:
        target = next((t for t in all_tasks if t.task_key == req.task_key), None)
    else:
        target = next(
            (
                t
                for t in all_tasks
                if t.status in {"pending", "replanned"} and set(t.dependencies or []).issubset(passed_keys)
            ),
            None,
        )
    if not target:
        return {"status": "no_ready_tasks", "workflow_status": wf.status}

    pricing = ModelPerformanceIntelligence().get_latest_pricing(db)
    in_r, out_r = pricing.get(target.assigned_model_id, (1.0, 3.0))
    step_cost = round(
        (target.estimated_input_tokens / 1_000_000.0) * in_r
        + (target.estimated_output_tokens / 1_000_000.0) * out_r,
        6,
    )

    engine = OutcomeExecutionEngine()
    res = engine.record_task_outcome_and_replan(
        db,
        workflow=wf,
        task=target,
        passed=not req.force_fail,
        actual_cost_usd=step_cost,
        input_tokens=target.estimated_input_tokens,
        output_tokens=target.estimated_output_tokens,
        duration_sec=2.4,
        failure_category="none" if not req.force_fail else req.failure_category,
        evidence={
            "label": "SYNTHETIC_DEMO_EXECUTION",
            "simulated_outcome": "fail" if req.force_fail else "pass",
        },
        is_synthetic_demo=True,
    )
    return {**res, "task_key": target.task_key, "is_synthetic_demo": True}
