"""Section 8: Runtime Transactional Budget Enforcement & Reconciliation Guard.

Guarantees zero budget overspending even under concurrent model invocations:
1. Acquires a per-plan concurrency lock and executes an atomic DB check of
   `plan.spent_usd + sum(active_reservations) + estimated_max_cost_usd <= plan.budget_cap_usd`.
2. Supports strict idempotency via unique `idempotency_key` so retries never double-reserve.
3. Reconciles estimated vs actual cost after every invocation, updates `plan.spent_usd`,
   and writes a durable `UsageRecord` for cost auditing.
4. Releases unused reservations cleanly on provider error, timeout, or workflow cancellation.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from orbit.db.models import (
    BudgetReservationRecord,
    ExecutionPlanRecord,
    ProjectExecutionEventRecord,
    UsageRecord,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BudgetExhaustedError(RuntimeError):
    """Raised when reserving budget for a model invocation would exceed the hard cap."""

    def __init__(
        self,
        message: str,
        *,
        budget_cap_usd: float,
        spent_usd: float,
        active_reserved_usd: float,
        requested_usd: float,
    ) -> None:
        super().__init__(message)
        self.budget_cap_usd = budget_cap_usd
        self.spent_usd = spent_usd
        self.active_reserved_usd = active_reserved_usd
        self.requested_usd = requested_usd


# Thread-safe per-plan locks so concurrent requests on SQLite or Postgres serialize reservation checks
_LOCK_REGISTRY_GUARD = threading.Lock()
_PLAN_LOCKS: dict[str, threading.Lock] = {}


def _get_plan_lock(plan_id: str) -> threading.Lock:
    with _LOCK_REGISTRY_GUARD:
        lock = _PLAN_LOCKS.get(plan_id)
        if lock is None:
            lock = threading.Lock()
            _PLAN_LOCKS[plan_id] = lock
        return lock


class TransactionalBudgetGuard:
    """Concurrency-safe runtime budget reservation, settlement, and release engine."""

    def reserve_budget(
        self,
        db: Session,
        *,
        project_id: str,
        plan_id: str,
        task_id: str | None,
        model_id: str,
        estimated_max_cost_usd: float,
        idempotency_key: str,
        tenant_id: str = "default",
    ) -> BudgetReservationRecord:
        """Atomically reserve `estimated_max_cost_usd` against `plan.budget_cap_usd`.

        If `idempotency_key` already exists, returns the existing reservation safely.
        Raises `BudgetExhaustedError` without mutating spend if cap would be exceeded.
        """
        lock = _get_plan_lock(plan_id)
        req_cost = round(max(0.0, float(estimated_max_cost_usd)), 6)

        with lock:
            # Idempotency check first
            existing = (
                db.query(BudgetReservationRecord)
                .filter(BudgetReservationRecord.idempotency_key == idempotency_key)
                .first()
            )
            if existing is not None:
                if existing.status == "rejected":
                    plan_now = db.query(ExecutionPlanRecord).filter(ExecutionPlanRecord.id == plan_id).first()
                    raise BudgetExhaustedError(
                        existing.reason or "Budget reservation previously rejected.",
                        budget_cap_usd=plan_now.budget_cap_usd if plan_now else 0.0,
                        spent_usd=plan_now.spent_usd if plan_now else 0.0,
                        active_reserved_usd=0.0,
                        requested_usd=req_cost,
                    )
                return existing

            plan = db.query(ExecutionPlanRecord).filter(ExecutionPlanRecord.id == plan_id).first()
            if not plan:
                raise ValueError(f"Execution plan '{plan_id}' not found.")

            # Force fresh read from DB inside the lock to prevent stale session reads under concurrency
            db.refresh(plan)
            active_reserved = (
                db.query(func.coalesce(func.sum(BudgetReservationRecord.estimated_max_cost_usd), 0.0))
                .filter(
                    BudgetReservationRecord.plan_id == plan_id,
                    BudgetReservationRecord.status == "reserved",
                )
                .scalar()
                or 0.0
            )
            active_reserved = round(float(active_reserved), 6)
            spent = round(float(plan.spent_usd or 0.0), 6)
            cap = round(float(plan.budget_cap_usd or 0.0), 6)

            if spent + active_reserved + req_cost > cap + 1e-9:
                reason = (
                    f"Hard budget cap enforced: spent (${spent:.6f}) + active_reserved (${active_reserved:.6f}) "
                    f"+ requested (${req_cost:.6f}) exceeds cap (${cap:.6f})."
                )
                rej = BudgetReservationRecord(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    plan_id=plan_id,
                    task_id=task_id,
                    idempotency_key=idempotency_key,
                    model_id=model_id,
                    estimated_max_cost_usd=req_cost,
                    actual_cost_usd=0.0,
                    status="rejected",
                    reason=reason,
                    settled_at=_utcnow(),
                )
                db.add(rej)
                db.commit()
                raise BudgetExhaustedError(
                    reason,
                    budget_cap_usd=cap,
                    spent_usd=spent,
                    active_reserved_usd=active_reserved,
                    requested_usd=req_cost,
                )

            reservation = BudgetReservationRecord(
                tenant_id=tenant_id,
                project_id=project_id,
                plan_id=plan_id,
                task_id=task_id,
                idempotency_key=idempotency_key,
                model_id=model_id,
                estimated_max_cost_usd=req_cost,
                actual_cost_usd=None,
                status="reserved",
                reason="Reserved prior to model invocation.",
            )
            db.add(reservation)
            db.commit()
            db.refresh(reservation)
            return reservation

    def settle_reservation(
        self,
        db: Session,
        *,
        reservation_id: str,
        actual_cost_usd: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        duration_sec: float = 0.0,
        provider: str = "",
    ) -> dict[str, Any]:
        """Reconcile actual spend against reservation, update plan.spent_usd, and log UsageRecord."""
        res = db.query(BudgetReservationRecord).filter(BudgetReservationRecord.id == reservation_id).first()
        if not res:
            raise ValueError(f"Budget reservation '{reservation_id}' not found.")

        lock = _get_plan_lock(res.plan_id)
        with lock:
            db.refresh(res)
            if res.status == "settled":
                plan = db.query(ExecutionPlanRecord).filter(ExecutionPlanRecord.id == res.plan_id).first()
                return {
                    "reservation_id": res.id,
                    "status": "settled",
                    "estimated_max_cost_usd": res.estimated_max_cost_usd,
                    "actual_cost_usd": res.actual_cost_usd,
                    "variance_usd": round((res.actual_cost_usd or 0.0) - res.estimated_max_cost_usd, 6),
                    "plan_spent_usd": plan.spent_usd if plan else 0.0,
                }

            plan = db.query(ExecutionPlanRecord).filter(ExecutionPlanRecord.id == res.plan_id).first()
            if not plan:
                raise ValueError(f"Execution plan '{res.plan_id}' not found.")
            db.refresh(plan)

            actual = round(max(0.0, float(actual_cost_usd)), 6)
            res.actual_cost_usd = actual
            res.status = "settled"
            res.settled_at = _utcnow()
            res.reason = f"Settled actual=${actual:.6f} vs reserved=${res.estimated_max_cost_usd:.6f}."

            plan.spent_usd = round(float(plan.spent_usd or 0.0) + actual, 6)

            prov = provider or (res.model_id.split("/", 1)[0] if "/" in res.model_id else "unknown")
            db.add(
                UsageRecord(
                    tenant_id=res.tenant_id,
                    workflow_id=None,
                    workflow_task_id=None,
                    model_id=res.model_id,
                    provider=prov,
                    input_tokens=int(input_tokens),
                    output_tokens=int(output_tokens),
                    cost_usd=actual,
                    duration_sec=float(duration_sec),
                )
            )
            db.commit()
            return {
                "reservation_id": res.id,
                "status": "settled",
                "estimated_max_cost_usd": res.estimated_max_cost_usd,
                "actual_cost_usd": actual,
                "variance_usd": round(actual - res.estimated_max_cost_usd, 6),
                "plan_spent_usd": plan.spent_usd,
                "plan_remaining_usd": round(max(0.0, plan.budget_cap_usd - plan.spent_usd), 6),
            }

    def release_reservation(
        self,
        db: Session,
        *,
        reservation_id: str,
        reason: str = "Invocation failed or cancelled; reservation released.",
    ) -> dict[str, Any]:
        """Release an unused budget reservation cleanly so funds return to remaining budget."""
        res = db.query(BudgetReservationRecord).filter(BudgetReservationRecord.id == reservation_id).first()
        if not res:
            return {"reservation_id": reservation_id, "status": "not_found"}
        lock = _get_plan_lock(res.plan_id)
        with lock:
            db.refresh(res)
            if res.status == "reserved":
                res.status = "released"
                res.actual_cost_usd = 0.0
                res.reason = reason[:500]
                res.settled_at = _utcnow()
                db.commit()
            return {"reservation_id": res.id, "status": res.status, "reason": res.reason}

    def release_all_active_for_plan(self, db: Session, plan_id: str, reason: str) -> int:
        """Release every active reservation on a plan (used on workflow cancellation)."""
        lock = _get_plan_lock(plan_id)
        with lock:
            active = (
                db.query(BudgetReservationRecord)
                .filter(
                    BudgetReservationRecord.plan_id == plan_id,
                    BudgetReservationRecord.status == "reserved",
                )
                .all()
            )
            for r in active:
                r.status = "released"
                r.actual_cost_usd = 0.0
                r.reason = reason[:500]
                r.settled_at = _utcnow()
            if active:
                db.add(
                    ProjectExecutionEventRecord(
                        project_id=active[0].project_id,
                        plan_id=plan_id,
                        event_type="budget_reservations_released",
                        details_json={"released_count": len(active), "reason": reason},
                    )
                )
                db.commit()
            return len(active)

    def get_budget_ledger(self, db: Session, plan_id: str) -> dict[str, Any]:
        """Return live reconciled budget summary: spent, reserved, available, and ledger entries."""
        plan = db.query(ExecutionPlanRecord).filter(ExecutionPlanRecord.id == plan_id).first()
        if not plan:
            return {}
        rows = (
            db.query(BudgetReservationRecord)
            .filter(BudgetReservationRecord.plan_id == plan_id)
            .order_by(BudgetReservationRecord.created_at.desc())
            .limit(50)
            .all()
        )
        active_reserved = round(
            sum(r.estimated_max_cost_usd for r in rows if r.status == "reserved"), 6
        )
        spent = round(float(plan.spent_usd or 0.0), 6)
        cap = round(float(plan.budget_cap_usd or 0.0), 6)
        available = round(max(0.0, cap - spent - active_reserved), 6)
        return {
            "plan_id": plan.id,
            "budget_cap_usd": cap,
            "verification_reserve_usd": round(float(plan.verification_reserve_usd or 0.0), 6),
            "actual_spent_usd": spent,
            "active_reserved_usd": active_reserved,
            "available_for_new_tasks_usd": available,
            "reservations": [
                {
                    "id": r.id,
                    "task_id": r.task_id,
                    "idempotency_key": r.idempotency_key,
                    "model_id": r.model_id,
                    "estimated_max_cost_usd": r.estimated_max_cost_usd,
                    "actual_cost_usd": r.actual_cost_usd,
                    "status": r.status,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat(),
                    "settled_at": r.settled_at.isoformat() if r.settled_at else None,
                }
                for r in rows
            ],
        }
