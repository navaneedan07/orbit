"""Phase 10: Outcome Intelligence Engine & Budget Optimizer REST API Router.

Implements all 12+ structured REST endpoints under `/api/v1/projects`:
- POST /api/v1/projects
- GET  /api/v1/projects
- GET  /api/v1/projects/{project_id}
- POST /api/v1/projects/{project_id}/analyze
- POST /api/v1/projects/{project_id}/decompose
- GET  /api/v1/projects/{project_id}/intelligence
- GET  /api/v1/projects/{project_id}/tasks
- PUT  /api/v1/projects/{project_id}/tasks
- POST /api/v1/projects/{project_id}/optimize
- GET  /api/v1/projects/{project_id}/scenarios
- POST /api/v1/projects/{project_id}/plans/{plan_id}/approve
- POST /api/v1/projects/{project_id}/execute
- GET  /api/v1/projects/{project_id}/execution
- GET  /api/v1/projects/{project_id}/outcome
- POST /api/v1/projects/{project_id}/replan
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence
from orbit.db import get_db
from orbit.db.models import (
    EngineeringTaskRecord,
    ExecutionPlanRecord,
    OptimizationScenarioRecord,
    ProjectAnalysisRecord,
    ProjectExecutionEventRecord,
    ProjectOutcomeReportRecord,
    ProjectRecord,
    ProjectRequirementRecord,
)
from orbit.outcome_intel.decomposer import (
    CircularDependencyError,
    InvalidDependencyError,
    ProjectDecomposerEngine,
    SUPPORTED_TASK_TYPES,
)
from orbit.outcome_intel.project_intel import (
    CURRENCY_TO_USD,
    ProjectIntelligenceEngine,
    convert_to_usd,
    save_controlled_import,
)
from orbit.outcome_intel.project_runner import ProjectExecutionRunner
from orbit.outcome_intel.scenario_optimizer import ScenarioOptimizerEngine
from orbit.providers.llm import ProviderNotConfiguredError, get_provider_status

router = APIRouter(prefix="/api/v1/projects", tags=["Outcome Intelligence"])


# =====================================================================
# Request Schemas
# =====================================================================


class UploadedFileSpec(BaseModel):
    path: str = Field(min_length=1, max_length=255)
    content: str = Field(default="")


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    repo_url: str | None = Field(default=None, max_length=512)
    baseline_commit: str | None = Field(default=None, max_length=64)
    uploaded_files: list[UploadedFileSpec] | None = Field(
        default=None,
        description="Controlled backend file upload/import (never arbitrary host paths).",
    )
    description: str = Field(default="", max_length=12000)
    prd_text: str = Field(default="", max_length=60000)
    technical_constraints: list[str] = Field(default_factory=list)
    preferred_stack: list[str] = Field(default_factory=list)
    deadline_days: int = Field(default=7, ge=1, le=365)
    total_budget_amount: float = Field(gt=0, le=10_000_000)
    currency: Literal["USD", "INR", "EUR", "GBP"] = "INR"


class EditableTaskItem(BaseModel):
    task_key: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=2, max_length=255)
    description: str = Field(default="")
    task_category: str = Field(default="feature_development")
    difficulty: Literal["easy", "medium", "hard"] | None = None
    required_capabilities: list[str] = Field(default_factory=list)
    expected_output: str = Field(default="")
    acceptance_criteria: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    relevant_files: list[str] = Field(default_factory=list)
    estimated_input_tokens: int | None = Field(default=None, ge=100, le=500_000)
    estimated_output_tokens: int | None = Field(default=None, ge=50, le=200_000)
    verification_strategy: str = Field(default="automated_pytest_and_independent_review")


class UpdateTasksRequest(BaseModel):
    tasks: list[EditableTaskItem] = Field(min_length=1, max_length=50)


class OptimizeProjectRequest(BaseModel):
    total_budget_amount: float | None = Field(default=None, gt=0, le=10_000_000)
    currency: Literal["USD", "INR", "EUR", "GBP"] | None = None
    deadline_days: int | None = Field(default=None, ge=1, le=365)
    only_configured_providers: bool = Field(default=False)
    allowed_providers: list[str] | None = Field(default=None)
    include_synthetic: bool = Field(default=False)


class ExecuteProjectRequest(BaseModel):
    task_key: str | None = Field(default=None)
    execution_mode: Literal["live", "demo"] = Field(default="live")
    run_all_ready_in_wave: bool = Field(default=False)
    simulate_failure: bool = Field(default=False)
    cost_multiplier: float = Field(default=1.0, ge=0.1, le=20.0)


class ReplanDecisionRequest(BaseModel):
    approve: bool = Field(default=True)
    new_budget_amount: float | None = Field(default=None, gt=0, le=10_000_000)
    reason: str = Field(default="", max_length=500)


# =====================================================================
# Serializers (never expose raw host filesystem paths)
# =====================================================================


def _serialize_project(p: ProjectRecord) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "repo_url": p.repo_url,
        "baseline_commit": p.baseline_commit,
        "has_imported_workspace": bool(p.imported_workspace_id),
        "imported_workspace_id": p.imported_workspace_id,
        "description": p.description,
        "prd_text": p.prd_text,
        "technical_constraints": p.technical_constraints_json or [],
        "preferred_stack": p.preferred_stack_json or [],
        "deadline_days": p.deadline_days,
        "total_budget_amount": p.total_budget_amount,
        "currency": p.currency,
        "exchange_rate_to_usd": p.exchange_rate_to_usd,
        "total_budget_usd": p.total_budget_usd,
        "status": p.status,
        "created_at": p.created_at.isoformat(),
    }


def _serialize_analysis(a: ProjectAnalysisRecord) -> dict[str, Any]:
    return {
        "id": a.id,
        "project_id": a.project_id,
        "languages": a.languages_json or {},
        "frameworks": a.frameworks_json or [],
        "directory_structure": a.directory_structure_json or {},
        "architecture_summary": a.architecture_summary,
        "dependencies": a.dependencies_json or {},
        "important_modules": a.important_modules_json or [],
        "existing_tests": a.existing_tests_json or {},
        "build_deploy_config": a.build_deploy_config_json or [],
        "tech_debt_indicators": a.tech_debt_indicators_json or [],
        "existing_functionality": a.existing_functionality_json or [],
        "missing_functionality": a.missing_functionality_json or [],
        "prompt_injection_warnings": a.prompt_injection_warnings_json or [],
        "created_at": a.created_at.isoformat(),
    }


def _serialize_task(t: EngineeringTaskRecord) -> dict[str, Any]:
    return {
        "id": t.id,
        "project_id": t.project_id,
        "task_key": t.task_key,
        "title": t.title,
        "description": t.description,
        "task_category": t.task_category,
        "benchmark_category": t.benchmark_category,
        "difficulty": t.difficulty,
        "complexity_level": t.complexity_level,
        "complexity_score": t.complexity_score,
        "risk_profile": t.risk_profile_json or {},
        "required_capabilities": t.required_capabilities_json or [],
        "expected_output": t.expected_output,
        "acceptance_criteria": t.acceptance_criteria_json or [],
        "dependencies": t.dependencies_json or [],
        "parallel_group": t.parallel_group,
        "relevant_files": t.relevant_files_json or [],
        "estimated_input_tokens": t.estimated_input_tokens,
        "estimated_output_tokens": t.estimated_output_tokens,
        "estimated_cost_usd": t.estimated_cost_usd,
        "estimated_duration_sec": t.estimated_duration_sec,
        "verification_strategy": t.verification_strategy,
        "status": t.status,
    }


def _get_project_or_404(db: Session, project_id: str) -> ProjectRecord:
    proj = db.query(ProjectRecord).filter(ProjectRecord.id == project_id).first()
    if not proj:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return proj


# =====================================================================
# Endpoints
# =====================================================================


@router.post("")
def create_project(req: CreateProjectRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if req.repo_url and not req.repo_url.startswith(("https://github.com/", "https://gitlab.com/")):
        raise HTTPException(
            status_code=400,
            detail="repo_url must be a valid https://github.com/ or https://gitlab.com/ URL.",
        )

    workspace_id: str | None = None
    if req.uploaded_files:
        try:
            workspace_id, _ = save_controlled_import(
                [{"path": f.path, "content": f.content} for f in req.uploaded_files]
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    budget_usd, rate = convert_to_usd(req.total_budget_amount, req.currency)
    project = ProjectRecord(
        name=req.name.strip(),
        repo_url=req.repo_url.strip() if req.repo_url else None,
        baseline_commit=req.baseline_commit.strip() if req.baseline_commit else None,
        imported_workspace_id=workspace_id,
        description=req.description.strip(),
        prd_text=req.prd_text.strip(),
        technical_constraints_json=req.technical_constraints,
        preferred_stack_json=req.preferred_stack,
        deadline_days=req.deadline_days,
        total_budget_amount=float(req.total_budget_amount),
        currency=req.currency,
        exchange_rate_to_usd=rate,
        total_budget_usd=budget_usd,
        status="created",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.get("")
def list_projects(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total = db.query(ProjectRecord).count()
    rows = (
        db.query(ProjectRecord)
        .order_by(ProjectRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "supported_currencies": list(CURRENCY_TO_USD.keys()),
        "projects": [_serialize_project(p) for p in rows],
    }


@router.get("/{project_id}")
def get_project(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    return _serialize_project(proj)


@router.post("/{project_id}/analyze")
def analyze_project(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    engine = ProjectIntelligenceEngine()
    try:
        analysis, reqs = engine.analyze_project(db, proj)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "project": _serialize_project(proj),
        "intelligence": _serialize_analysis(analysis),
        "requirements": [
            {
                "id": r.id,
                "req_code": r.req_code,
                "title": r.title,
                "description": r.description,
                "priority": r.priority,
                "status": r.status,
            }
            for r in reqs
        ],
    }


@router.get("/{project_id}/intelligence")
def get_project_intelligence(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    analysis = (
        db.query(ProjectAnalysisRecord)
        .filter(ProjectAnalysisRecord.project_id == proj.id)
        .order_by(ProjectAnalysisRecord.created_at.desc())
        .first()
    )
    reqs = (
        db.query(ProjectRequirementRecord)
        .filter(ProjectRequirementRecord.project_id == proj.id)
        .order_by(ProjectRequirementRecord.req_code.asc())
        .all()
    )
    return {
        "project": _serialize_project(proj),
        "intelligence": _serialize_analysis(analysis) if analysis else None,
        "requirements": [
            {
                "id": r.id,
                "req_code": r.req_code,
                "title": r.title,
                "description": r.description,
                "priority": r.priority,
                "status": r.status,
            }
            for r in reqs
        ],
    }


@router.post("/{project_id}/decompose")
def decompose_project(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    analysis = (
        db.query(ProjectAnalysisRecord)
        .filter(ProjectAnalysisRecord.project_id == proj.id)
        .order_by(ProjectAnalysisRecord.created_at.desc())
        .first()
    )
    reqs = (
        db.query(ProjectRequirementRecord)
        .filter(ProjectRequirementRecord.project_id == proj.id)
        .order_by(ProjectRequirementRecord.req_code.asc())
        .all()
    )
    if not analysis or not reqs:
        analysis, reqs = ProjectIntelligenceEngine().analyze_project(db, proj)

    decomposer = ProjectDecomposerEngine()
    try:
        tasks, waves = decomposer.decompose_project(db, proj, analysis, reqs)
    except (CircularDependencyError, InvalidDependencyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "project_id": proj.id,
        "task_count": len(tasks),
        "waves_count": len(waves),
        "execution_waves": waves,
        "supported_task_types": list(SUPPORTED_TASK_TYPES),
        "tasks": [_serialize_task(t) for t in tasks],
    }


@router.get("/{project_id}/tasks")
def get_project_tasks(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    tasks = (
        db.query(EngineeringTaskRecord)
        .filter(EngineeringTaskRecord.project_id == proj.id)
        .order_by(EngineeringTaskRecord.parallel_group.asc(), EngineeringTaskRecord.task_key.asc())
        .all()
    )
    waves_map: dict[int, list[str]] = {}
    for t in tasks:
        waves_map.setdefault(int(t.parallel_group or 0), []).append(t.task_key)
    return {
        "project_id": proj.id,
        "task_count": len(tasks),
        "execution_waves": [waves_map[k] for k in sorted(waves_map.keys())],
        "tasks": [_serialize_task(t) for t in tasks],
    }


@router.put("/{project_id}/tasks")
def update_project_tasks(
    project_id: str, req: UpdateTasksRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Allow users to inspect and edit the engineering task DAG before optimization."""
    proj = _get_project_or_404(db, project_id)
    analysis = (
        db.query(ProjectAnalysisRecord)
        .filter(ProjectAnalysisRecord.project_id == proj.id)
        .order_by(ProjectAnalysisRecord.created_at.desc())
        .first()
    )
    raw_tasks = [item.model_dump() for item in req.tasks]
    for t in raw_tasks:
        if t["task_category"] not in SUPPORTED_TASK_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported task_category '{t['task_category']}'. Must be one of {SUPPORTED_TASK_TYPES}.",
            )
    try:
        tasks, waves = ProjectDecomposerEngine().persist_task_graph(
            db, project=proj, analysis=analysis, raw_tasks=raw_tasks
        )
    except CircularDependencyError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": str(exc), "cycle_path": exc.cycle_path},
        ) from exc
    except InvalidDependencyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "project_id": proj.id,
        "task_count": len(tasks),
        "execution_waves": waves,
        "tasks": [_serialize_task(t) for t in tasks],
    }


@router.post("/{project_id}/optimize")
def optimize_project(
    project_id: str,
    req: OptimizeProjectRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    body = req or OptimizeProjectRequest()

    if body.total_budget_amount is not None or body.currency is not None:
        new_cur = body.currency or proj.currency
        new_amt = body.total_budget_amount if body.total_budget_amount is not None else proj.total_budget_amount
        new_usd, rate = convert_to_usd(new_amt, new_cur)
        proj.currency = new_cur
        proj.total_budget_amount = float(new_amt)
        proj.exchange_rate_to_usd = rate
        proj.total_budget_usd = new_usd
    if body.deadline_days is not None:
        proj.deadline_days = body.deadline_days
    db.flush()

    tasks = (
        db.query(EngineeringTaskRecord)
        .filter(EngineeringTaskRecord.project_id == proj.id)
        .order_by(EngineeringTaskRecord.parallel_group.asc(), EngineeringTaskRecord.task_key.asc())
        .all()
    )
    if not tasks:
        raise HTTPException(
            status_code=400,
            detail="No engineering tasks found. Run POST /api/v1/projects/{id}/decompose first.",
        )

    optimizer = ScenarioOptimizerEngine()
    return optimizer.generate_scenarios(
        db,
        project=proj,
        tasks=tasks,
        include_synthetic=body.include_synthetic,
        only_configured_providers=body.only_configured_providers,
        allowed_providers=body.allowed_providers,
    )


@router.get("/{project_id}/scenarios")
def get_project_scenarios(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    scenarios = (
        db.query(OptimizationScenarioRecord)
        .filter(OptimizationScenarioRecord.project_id == proj.id)
        .order_by(OptimizationScenarioRecord.created_at.desc())
        .all()
    )
    # Return the latest set of scenarios (one per scenario_type)
    latest_by_type: dict[str, OptimizationScenarioRecord] = {}
    for s in scenarios:
        if s.scenario_type not in latest_by_type:
            latest_by_type[s.scenario_type] = s

    plans = (
        db.query(ExecutionPlanRecord)
        .filter(ExecutionPlanRecord.project_id == proj.id)
        .order_by(ExecutionPlanRecord.created_at.desc())
        .all()
    )
    plan_by_scenario = {pl.scenario_id: pl for pl in plans}

    intel = ModelPerformanceIntelligence()
    leaderboard = intel.compute_leaderboard(db, include_synthetic=False)

    items = []
    for stype in ("budget_optimized", "balanced", "quality_optimized"):
        s = latest_by_type.get(stype)
        if not s:
            continue
        pl = plan_by_scenario.get(s.id)
        items.append(
            {
                "scenario_id": s.id,
                "plan_id": pl.id if pl else None,
                "plan_approved": pl.approved if pl else False,
                "plan_status": pl.status if pl else "draft",
                "scenario_type": s.scenario_type,
                "feasible": s.feasible,
                "cold_start_mode": s.cold_start_mode,
                "total_budget_usd": s.total_budget_usd,
                "verification_reserve_usd": s.verification_reserve_usd,
                "projected_cost_usd": s.projected_cost_usd,
                "remaining_budget_usd": s.remaining_budget_usd,
                "expected_completion_prob": s.expected_completion_prob,
                "expected_duration_sec": s.expected_duration_sec,
                "risk_level": s.risk_level,
                "confidence_level": s.confidence_level,
                "assumptions": s.assumptions_json or [],
                "tradeoff_suggestions": s.tradeoff_suggestions_json or [],
                "assignments": s.assignments_json or [],
                "created_at": s.created_at.isoformat(),
            }
        )

    return {
        "project": _serialize_project(proj),
        "provider_status": get_provider_status(),
        "empirical_leaderboard": leaderboard,
        "scenarios": items,
    }


@router.post("/{project_id}/plans/{plan_id}/approve")
def approve_project_plan(
    project_id: str, plan_id: str, db: Session = Depends(get_db)
) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    runner = ProjectExecutionRunner()
    try:
        plan = runner.approve_plan(db, proj, plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "project_id": proj.id,
        "plan_id": plan.id,
        "scenario_type": plan.scenario_type,
        "approved": plan.approved,
        "approved_at": plan.approved_at.isoformat() if plan.approved_at else None,
        "status": plan.status,
        "budget_cap_usd": plan.budget_cap_usd,
        "verification_reserve_usd": plan.verification_reserve_usd,
        "execution_waves": plan.execution_waves_json or [],
        "assignments": plan.assignments_json or [],
    }


@router.post("/{project_id}/execute")
def execute_project(
    project_id: str,
    req: ExecuteProjectRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    body = req or ExecuteProjectRequest()
    runner = ProjectExecutionRunner()

    try:
        if body.run_all_ready_in_wave and not body.task_key:
            results = []
            for _ in range(12):
                step = runner.execute_step(
                    db,
                    project=proj,
                    execution_mode=body.execution_mode,
                    simulate_failure=body.simulate_failure,
                    cost_multiplier=body.cost_multiplier,
                )
                results.append(step)
                if step.get("status") in {
                    "awaiting_replan_approval",
                    "blocked",
                    "all_tasks_completed",
                    "no_ready_tasks",
                    "provider_error",
                    "completed",
                }:
                    break
            return {"steps_executed": len(results), "steps": results, "latest": results[-1] if results else None}

        return runner.execute_step(
            db,
            project=proj,
            task_key=body.task_key,
            execution_mode=body.execution_mode,
            simulate_failure=body.simulate_failure,
            cost_multiplier=body.cost_multiplier,
        )
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{project_id}/execution")
def get_project_execution(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    runner = ProjectExecutionRunner()
    plan = runner.get_active_plan(db, proj.id)
    tasks = (
        db.query(EngineeringTaskRecord)
        .filter(EngineeringTaskRecord.project_id == proj.id)
        .order_by(EngineeringTaskRecord.parallel_group.asc(), EngineeringTaskRecord.task_key.asc())
        .all()
    )
    events = (
        db.query(ProjectExecutionEventRecord)
        .filter(ProjectExecutionEventRecord.project_id == proj.id)
        .order_by(ProjectExecutionEventRecord.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "project": _serialize_project(proj),
        "active_plan": (
            {
                "id": plan.id,
                "scenario_id": plan.scenario_id,
                "scenario_type": plan.scenario_type,
                "approved": plan.approved,
                "approved_at": plan.approved_at.isoformat() if plan.approved_at else None,
                "revision": plan.revision,
                "status": plan.status,
                "budget_cap_usd": plan.budget_cap_usd,
                "verification_reserve_usd": plan.verification_reserve_usd,
                "spent_usd": plan.spent_usd,
                "remaining_budget_usd": round(max(0.0, plan.budget_cap_usd - plan.spent_usd), 6),
                "execution_waves": plan.execution_waves_json or [],
                "assignments": plan.assignments_json or [],
                "pending_replan": plan.pending_replan_json,
            }
            if plan
            else None
        ),
        "tasks": [_serialize_task(t) for t in tasks],
        "events": [
            {
                "id": ev.id,
                "task_id": ev.task_id,
                "event_type": ev.event_type,
                "model_id": ev.model_id,
                "verifier_model_id": ev.verifier_model_id,
                "input_tokens": ev.input_tokens,
                "output_tokens": ev.output_tokens,
                "actual_cost_usd": ev.actual_cost_usd,
                "duration_sec": ev.duration_sec,
                "verification_passed": ev.verification_passed,
                "patch_preview": (ev.patch_diff or "")[:1200],
                "details": ev.details_json or {},
                "created_at": ev.created_at.isoformat(),
            }
            for ev in events
        ],
    }


@router.post("/{project_id}/replan")
def replan_project(
    project_id: str,
    req: ReplanDecisionRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    runner = ProjectExecutionRunner()
    try:
        return runner.decide_replan(
            db,
            project=proj,
            approve=req.approve,
            new_budget_amount=req.new_budget_amount,
            reason=req.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{project_id}/outcome")
def get_project_outcome(
    project_id: str,
    refresh: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    proj = _get_project_or_404(db, project_id)
    runner = ProjectExecutionRunner()
    if refresh:
        try:
            report = runner.evaluate_project_outcome(db, proj)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        report = (
            db.query(ProjectOutcomeReportRecord)
            .filter(ProjectOutcomeReportRecord.project_id == proj.id)
            .order_by(ProjectOutcomeReportRecord.created_at.desc())
            .first()
        )
        if not report:
            try:
                report = runner.evaluate_project_outcome(db, proj)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "id": report.id,
        "project_id": report.project_id,
        "plan_id": report.plan_id,
        "currency": proj.currency,
        "exchange_rate_to_usd": proj.exchange_rate_to_usd,
        "outcome_status": report.outcome_status,
        "requirements_completed": report.requirements_completed,
        "requirements_total": report.requirements_total,
        "criteria_passed": report.criteria_passed,
        "criteria_total": report.criteria_total,
        "tests_passed_count": report.tests_passed_count,
        "regression_status": report.regression_status,
        "security_status": report.security_status,
        "build_status": report.build_status,
        "remaining_tasks": report.remaining_tasks_json or [],
        "projected_cost_usd": report.projected_cost_usd,
        "actual_cost_usd": report.actual_cost_usd,
        "budget_variance_usd": report.budget_variance_usd,
        "actual_duration_sec": report.actual_duration_sec,
        "quality_summary": report.quality_summary,
        "evidence": report.evidence_json or {},
        "created_at": report.created_at.isoformat(),
    }
