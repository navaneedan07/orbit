"""Prompt 5: Unified System Orchestration, Transactional Budget Guard, Failure Recovery & Patch Approvals.

Keeps package imports strictly acyclic: leaf guards (`budget_guard`, `patch_manager`, `recovery`)
import nothing from `outcome_intel`, while `UnifiedWorkflowOrchestrator` sits above all domain
modules and is exposed lazily on attribute access.
"""

from __future__ import annotations

from typing import Any

from orbit.orchestration.budget_guard import BudgetExhaustedError, TransactionalBudgetGuard
from orbit.orchestration.patch_manager import SafePatchApprovalManager
from orbit.orchestration.recovery import FailureClassification, FailureRecoveryPolicy

__all__ = [
    "BudgetExhaustedError",
    "FailureClassification",
    "FailureRecoveryPolicy",
    "SafePatchApprovalManager",
    "TransactionalBudgetGuard",
    "UnifiedWorkflowOrchestrator",
    "WORKFLOW_STAGES",
]


def __getattr__(name: str) -> Any:
    if name in {"UnifiedWorkflowOrchestrator", "WORKFLOW_STAGES"}:
        from orbit.orchestration import workflow_orchestrator as _wo

        return getattr(_wo, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
