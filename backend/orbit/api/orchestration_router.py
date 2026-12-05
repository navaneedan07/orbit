"""Prompt 5: Unified Workflow Orchestrator, Live SSE Monitor, Approval Center & Security Audit API.

Endpoints mounted under `/api/v1/orchestrator`:
- POST /api/v1/orchestrator/workflows
- GET  /api/v1/orchestrator/workflows
- GET  /api/v1/orchestrator/workflows/{workflow_id}
- POST /api/v1/orchestrator/workflows/{workflow_id}/advance
- POST /api/v1/orchestrator/workflows/{workflow_id}/resume
- POST /api/v1/orchestrator/workflows/{workflow_id}/cancel
- GET  /api/v1/orchestrator/workflows/{workflow_id}/stream   (Server-Sent Events live stream)
- GET  /api/v1/orchestrator/approvals                        (Unified Approval Center)
- POST /api/v1/orchestrator/patches/{approval_id}/decide
- POST /api/v1/orchestrator/patches/{approval_id}/rollback
- GET  /api/v1/orchestrator/audit                            (Data Consistency & Security Audit)
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from orbit.config import get_settings
from orbit.db import get_db
from orbit.db.models import (
    BudgetReservationRecord,
    ExecutionPlanRecord,
    HarborPackageRecord,
    ModelBenchmarkResultRecord,
    PatchApprovalRecord,
    ProjectRecord,
    TaskContractRecord,
    UnifiedWorkflowRunRecord,
)
from orbit.db.session import SessionLocal
from orbit.orchestration.patch_manager import SafePatchApprovalManager
from orbit.orchestration.workflow_orchestrator import UnifiedWorkflowOrchestrator
from orbit.providers.llm import get_provider_status

router = APIRouter(prefix="/api/v1/orchestrator", tags=["Unified Orchestration & Live Monitor"])


class CreateUnifiedWorkflowRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    project_id: str | None = Field(default=None)
    repo_url: str | None = Field(default=None, max_length=512)
    baseline_commit: str | None = Field(default=None, max_length=64)
    description: str = Field(default="", max_length=12000)
    prd_text: str = Field(default="", max_length=60000)
    technical_constraints: list[str] = Field(default_factory=list)
    preferred_stack: list[str] = Field(default_factory=list)
    deadline_days: int = Field(default=7, ge=1, le=365)
    total_budget_amount: float = Field(default=5000.0, gt=0, le=10_000_000)
    currency: Literal["USD", "INR", "EUR", "GBP"] = "INR"
    execution_mode: Literal["live", "demo"] = "live"
    only_configured_providers: bool = True
    auto_advance_to_approval: bool = True


class AdvanceWorkflowRequest(BaseModel):
    run_until_gate: bool = True
    max_exec_steps: int = Field(default=1, ge=1, le=12)
    execution_mode_override: Literal["live", "demo"] | None = None
    simulate_failure: bool = False
    cost_multiplier: float = Field(default=1.0, ge=0.1, le=20.0)


class ResumeWorkflowRequest(BaseModel):
    max_exec_steps: int = Field(default=1, ge=1, le=12)
    execution_mode_override: Literal["live", "demo"] | None = None


class CancelWorkflowRequest(BaseModel):
    reason: str = Field(default="Cancelled by user.", max_length=400)


class PatchDecisionRequest(BaseModel):
    approve: bool
    apply_to_staging: bool = True
    review_notes: str = Field(default="", max_length=500)


class PatchRollbackRequest(BaseModel):
    reason: str = Field(default="Rolled back by engineer.", max_length=400)


@router.post("/workflows")
def create_unified_workflow(
    req: CreateUnifiedWorkflowRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    if req.repo_url and not req.repo_url.startswith(("https://github.com/", "https://gitlab.com/")):
        raise HTTPException(status_code=400, detail="repo_url must start with https://github.com/ or https://gitlab.com/.")

    orch = UnifiedWorkflowOrchestrator()
    try:
        run = orch.create_workflow(
            db,
            name=req.name,
            repo_url=req.repo_url,
            baseline_commit=req.baseline_commit,
            description=req.description,
            prd_text=req.prd_text,
            technical_constraints=req.technical_constraints,
            preferred_stack=req.preferred_stack,
            deadline_days=req.deadline_days,
            total_budget_amount=req.total_budget_amount,
            currency=req.currency,
            execution_mode=req.execution_mode,
            only_configured_providers=req.only_configured_providers,
            project_id=req.project_id,
        )
        if req.auto_advance_to_approval:
            return orch.advance_workflow(db, run.id, run_until_gate=True)
        return orch.get_workflow_snapshot(db, run.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/workflows")
def list_unified_workflows(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total = db.query(UnifiedWorkflowRunRecord).count()
    rows = (
        db.query(UnifiedWorkflowRunRecord)
        .order_by(UnifiedWorkflowRunRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "workflows": [
            {
                "workflow_id": r.id,
                "name": r.name,
                "project_id": r.project_id,
                "plan_id": r.plan_id,
                "status": r.status,
                "current_stage": r.current_stage,
                "completed_stages_count": sum(
                    1 for v in (r.stage_checkpoints_json or {}).values() if v.get("completed")
                ),
                "total_stages_count": 16,
                "created_at": r.created_at.isoformat(),
                "updated_at": r.updated_at.isoformat() if r.updated_at else r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/workflows/{workflow_id}")
def get_unified_workflow(workflow_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    orch = UnifiedWorkflowOrchestrator()
    try:
        return orch.get_workflow_snapshot(db, workflow_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workflows/{workflow_id}/advance")
def advance_unified_workflow(
    workflow_id: str,
    req: AdvanceWorkflowRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    body = req or AdvanceWorkflowRequest()
    orch = UnifiedWorkflowOrchestrator()
    try:
        return orch.advance_workflow(
            db,
            workflow_id,
            run_until_gate=body.run_until_gate,
            max_exec_steps=body.max_exec_steps,
            execution_mode_override=body.execution_mode_override,
            simulate_failure=body.simulate_failure,
            cost_multiplier=body.cost_multiplier,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/workflows/{workflow_id}/resume")
def resume_unified_workflow(
    workflow_id: str,
    req: ResumeWorkflowRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    body = req or ResumeWorkflowRequest()
    orch = UnifiedWorkflowOrchestrator()
    try:
        return orch.resume_workflow(
            db,
            workflow_id,
            max_exec_steps=body.max_exec_steps,
            execution_mode_override=body.execution_mode_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/workflows/{workflow_id}/cancel")
def cancel_unified_workflow(
    workflow_id: str,
    req: CancelWorkflowRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    body = req or CancelWorkflowRequest()
    orch = UnifiedWorkflowOrchestrator()
    try:
        return orch.cancel_workflow(db, workflow_id, reason=body.reason)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/workflows/{workflow_id}/stream")
async def stream_workflow_events(
    workflow_id: str,
    max_events: int = Query(default=20, ge=1, le=200),
    interval_sec: float = Query(default=1.5, ge=0.2, le=10.0),
) -> StreamingResponse:
    """Server-Sent Events (SSE) live monitoring stream sourced strictly from persisted DB state."""
    orch = UnifiedWorkflowOrchestrator()

    async def _generator():
        last_fingerprint = ""
        sent = 0
        while sent < max_events:
            with SessionLocal() as session:
                try:
                    snap = orch.get_workflow_snapshot(session, workflow_id)
                except ValueError:
                    yield f"event: error\ndata: {json.dumps({'error': 'Workflow not found'})}\n\n"
                    break

            fp = json.dumps(
                {
                    "status": snap["status"],
                    "stage": snap["current_stage"],
                    "done": snap["completed_stages_count"],
                    "events": len(snap["events"]),
                    "patches": len(snap["patch_approvals"]),
                    "spent": (snap.get("active_plan") or {}).get("actual_spent_usd", 0),
                },
                sort_keys=True,
            )
            if fp != last_fingerprint or sent == 0:
                last_fingerprint = fp
                yield f"event: snapshot\ndata: {json.dumps(snap)}\n\n"
                sent += 1
            if snap["status"] in {"completed", "cancelled"} and sent >= 1:
                break
            await asyncio.sleep(interval_sec)

    return StreamingResponse(
        _generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/approvals")
def get_approval_center(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Unified Approval Center aggregating pending execution plans, replans, and code patches."""
    projects = {p.id: p for p in db.query(ProjectRecord).all()}

    # 1. Projects with unapproved plans (only where no plan is approved yet)
    all_plans = db.query(ExecutionPlanRecord).order_by(ExecutionPlanRecord.created_at.desc()).all()
    approved_projects = {p.project_id for p in all_plans if p.approved}
    pending_plan_choices = [
        {
            "plan_id": pl.id,
            "project_id": pl.project_id,
            "project_name": projects[pl.project_id].name if pl.project_id in projects else pl.project_id,
            "scenario_type": pl.scenario_type,
            "budget_cap_usd": pl.budget_cap_usd,
            "verification_reserve_usd": pl.verification_reserve_usd,
            "created_at": pl.created_at.isoformat(),
        }
        for pl in all_plans
        if pl.project_id not in approved_projects and pl.status == "draft"
    ][:15]

    # 2. Active plans awaiting adaptive replan approval
    pending_replans = [
        {
            "plan_id": pl.id,
            "project_id": pl.project_id,
            "project_name": projects[pl.project_id].name if pl.project_id in projects else pl.project_id,
            "scenario_type": pl.scenario_type,
            "revision": pl.revision,
            "pending_replan": pl.pending_replan_json,
        }
        for pl in all_plans
        if pl.pending_replan_json is not None or pl.status == "awaiting_replan_approval"
    ]

    # 3. Code patches awaiting human approval (or applied & eligible for rollback)
    pm = SafePatchApprovalManager()
    patches = (
        db.query(PatchApprovalRecord)
        .order_by(PatchApprovalRecord.created_at.desc())
        .limit(40)
        .all()
    )
    patch_items = [
        {
            **pm.serialize(pa),
            "project_name": projects[pa.project_id].name if pa.project_id in projects else pa.project_id,
        }
        for pa in patches
    ]

    return {
        "counts": {
            "pending_plans": len(pending_plan_choices),
            "pending_replans": len(pending_replans),
            "pending_patches": sum(1 for p in patch_items if p["status"] == "pending_approval"),
            "applied_patches_rollbackable": sum(1 for p in patch_items if p["status"] == "applied"),
        },
        "pending_plans": pending_plan_choices,
        "pending_replans": pending_replans,
        "patches": patch_items,
    }


@router.post("/patches/{approval_id}/decide")
def decide_patch_approval(
    approval_id: str,
    req: PatchDecisionRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    pm = SafePatchApprovalManager()
    try:
        return pm.decide_patch(
            db,
            approval_id=approval_id,
            approve=req.approve,
            apply_to_staging=req.apply_to_staging,
            review_notes=req.review_notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/patches/{approval_id}/rollback")
def rollback_applied_patch(
    approval_id: str,
    req: PatchRollbackRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    body = req or PatchRollbackRequest()
    pm = SafePatchApprovalManager()
    try:
        return pm.rollback_patch(db, approval_id=approval_id, reason=body.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/audit")
def system_integrity_and_security_audit(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Section 4 & 11: Real-time referential integrity and operational security posture report."""
    settings = get_settings()
    orphans = {
        "tasks_without_repository": db.query(TaskContractRecord)
        .filter(TaskContractRecord.repository_id.is_(None))
        .count(),
        "harbor_packages_without_task": db.query(HarborPackageRecord)
        .filter(HarborPackageRecord.task_contract_id.is_(None))
        .count(),
        "benchmarks_without_task": db.query(ModelBenchmarkResultRecord)
        .filter(ModelBenchmarkResultRecord.task_contract_id.is_(None))
        .count(),
        "plans_without_scenario": db.query(ExecutionPlanRecord)
        .filter(ExecutionPlanRecord.scenario_id.is_(None))
        .count(),
    }
    return {
        "data_consistency_ok": all(v == 0 for v in orphans.values()),
        "orphan_checks": orphans,
        "security_controls": {
            "docker_network_isolation": settings.orbit_docker_network,
            "docker_memory_limit": settings.orbit_docker_memory_limit,
            "docker_cpu_limit": settings.orbit_docker_cpu_limit,
            "exec_timeout_sec": settings.orbit_exec_timeout_sec,
            "api_auth_token_enforced": bool(settings.orbit_api_auth_token),
            "secret_encryption": "fernet_symmetric",
            "secret_redaction": True,
            "prompt_injection_scanning": True,
            "original_repo_protected_from_auto_apply": True,
            "transactional_budget_reservations": True,
            "independent_verification_enforced": True,
        },
        "provider_status": get_provider_status(),
        "active_budget_reservations": db.query(BudgetReservationRecord)
        .filter(BudgetReservationRecord.status == "reserved")
        .count(),
    }
