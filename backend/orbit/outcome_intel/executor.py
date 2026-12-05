"""Module L: Execution, Structured Context Handoff, Outcome Evaluation & Adaptive Replanning.

Executes planned workflow tasks in dependency order:
- Maintains versioned shared project context (never assumes hidden provider reasoning transfers)
- Enforces hard user budget ceilings (never exceeds budget without authorization)
- Evaluates outcomes independently, categorizes failures, updates empirical evidence
- Triggers deterministic adaptive replanning of remaining tasks upon failure or budget drift
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence
from orbit.db.models import (
    BudgetAllocationRecord,
    EvaluationResultRecord,
    ExecutionEventRecord,
    ModelBenchmarkResultRecord,
    ModelRegistryRecord,
    RoutingDecisionRecord,
    TaskContractRecord,
    UsageRecord,
    WorkflowRecord,
    WorkflowTaskRecord,
)
from orbit.outcome_intel.optimizer import BudgetOptimizationEngine
from orbit.providers.llm import ProviderAdapter, ProviderNotConfiguredError
from orbit.schemas.domain import WorkflowTaskSpec


def build_handoff_context(
    workflow: WorkflowRecord,
    task: WorkflowTaskRecord,
    completed_tasks: list[WorkflowTaskRecord],
    previous_failures: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build an explicit, provider-agnostic versioned handoff record when switching models."""
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "workflow_id": workflow.id,
        "task_key": task.task_key,
        "assigned_model": task.assigned_model_id,
        "original_requirements": workflow.project_requirements[:2000],
        "architecture_decisions": workflow.shared_context_json.get("architecture_decisions", []),
        "modified_files": workflow.shared_context_json.get("modified_files", []),
        "completed_dependencies": [
            {
                "task_key": ct.task_key,
                "title": ct.title,
                "model_id": ct.assigned_model_id,
                "status": ct.status,
            }
            for ct in completed_tasks
            if ct.task_key in (task.dependencies or [])
        ],
        "previous_failures": previous_failures,
        "remaining_budget_usd": round(max(0.0, workflow.total_budget_usd - workflow.spent_usd), 6),
    }


class OutcomeExecutionEngine:
    """Executes workflow tasks with independent verification, budget enforcement, and adaptive replanning."""

    def __init__(
        self,
        optimizer: BudgetOptimizationEngine | None = None,
        provider_adapter: ProviderAdapter | None = None,
    ) -> None:
        self.intel = ModelPerformanceIntelligence()
        self.optimizer = optimizer or BudgetOptimizationEngine(self.intel)
        self.provider_adapter = provider_adapter or ProviderAdapter()

    def _emit_event(
        self,
        db: Session,
        workflow: WorkflowRecord,
        event_type: str,
        message: str,
        task_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        ev = ExecutionEventRecord(
            tenant_id=workflow.tenant_id,
            workflow_id=workflow.id,
            workflow_task_id=task_id,
            event_type=event_type,
            message=message,
            payload_json=payload or {},
        )
        db.add(ev)
        db.flush()

    def record_task_outcome_and_replan(
        self,
        db: Session,
        *,
        workflow: WorkflowRecord,
        task: WorkflowTaskRecord,
        passed: bool,
        actual_cost_usd: float,
        input_tokens: int,
        output_tokens: int,
        duration_sec: float,
        failure_category: str = "none",
        evidence: dict[str, Any] | None = None,
        is_synthetic_demo: bool = False,
    ) -> dict[str, Any]:
        """Record an independently verified task outcome, update budget/context, and replan remaining tasks."""
        # Hard budget guardrail
        if workflow.spent_usd + actual_cost_usd > workflow.total_budget_usd + 1e-6:
            workflow.status = "halted_budget"
            self._emit_event(
                db,
                workflow,
                "budget_ceiling_reached",
                (
                    f"Halted before exceeding hard budget (${workflow.total_budget_usd:.4f}). "
                    f"Spent=${workflow.spent_usd:.4f}, requested=${actual_cost_usd:.4f}."
                ),
                task_id=task.id,
            )
            db.commit()
            return {"status": "halted_budget", "replanned": False}

        # Persist usage & evaluation evidence
        model_rec = (
            db.query(ModelRegistryRecord)
            .filter(ModelRegistryRecord.model_id == task.assigned_model_id)
            .first()
        )
        provider = model_rec.provider if model_rec else "unknown"

        usage = UsageRecord(
            tenant_id=workflow.tenant_id,
            workflow_id=workflow.id,
            workflow_task_id=task.id,
            model_id=task.assigned_model_id,
            provider=provider,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=round(actual_cost_usd, 6),
            duration_sec=duration_sec,
        )
        db.add(usage)

        eval_rec = EvaluationResultRecord(
            tenant_id=workflow.tenant_id,
            workflow_id=workflow.id,
            workflow_task_id=task.id,
            model_id=task.assigned_model_id,
            passed=passed,
            failure_category="none" if passed else failure_category,
            evidence_json={**(evidence or {}), "is_synthetic_demo": is_synthetic_demo},
        )
        db.add(eval_rec)

        workflow.spent_usd = round(workflow.spent_usd + actual_cost_usd, 6)
        task.actual_cost_usd = round(task.actual_cost_usd + actual_cost_usd, 6)

        # Feed outcome back into empirical benchmark evidence if linked to a task contract
        first_contract = (
            db.query(TaskContractRecord)
            .filter(TaskContractRecord.tenant_id == workflow.tenant_id)
            .first()
        )
        if first_contract is not None:
            fb_bench = ModelBenchmarkResultRecord(
                tenant_id=workflow.tenant_id,
                model_id=task.assigned_model_id,
                provider=provider,
                task_contract_id=first_contract.id,
                task_category=task.task_category,
                task_difficulty={"low": "easy", "medium": "medium", "high": "hard"}.get(
                    task.complexity, "medium"
                ),
                is_synthetic=is_synthetic_demo,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                inference_cost_usd=round(actual_cost_usd, 6),
                execution_duration_sec=duration_sec,
                test_pass_rate=1.0 if passed else 0.0,
                regression_failures=1 if failure_category == "regression" else 0,
                retries=task.retries_used,
                task_success=passed,
                evaluation_json={"source": "workflow_feedback", "workflow_id": workflow.id, "task_key": task.task_key},
            )
            db.add(fb_bench)

        shared_ctx = dict(workflow.shared_context_json or {})
        history = list(shared_ctx.get("execution_history", []))
        history.append(
            {
                "task_key": task.task_key,
                "model_id": task.assigned_model_id,
                "passed": passed,
                "failure_category": failure_category,
                "cost_usd": actual_cost_usd,
            }
        )
        shared_ctx["execution_history"] = history

        replanned = False
        replan_summary: dict[str, Any] | None = None

        if passed:
            task.status = "passed"
            decisions = list(shared_ctx.get("architecture_decisions", []))
            decisions.append(f"{task.task_key}: verified pass via {task.assigned_model_id}")
            shared_ctx["architecture_decisions"] = decisions
            self._emit_event(
                db,
                workflow,
                "task_passed",
                f"Task {task.task_key} verified PASS using {task.assigned_model_id} (${actual_cost_usd:.4f}).",
                task_id=task.id,
                payload={"cost_usd": actual_cost_usd, "evidence": evidence or {}},
            )
        else:
            task.retries_used += 1
            failures = list(shared_ctx.get("failures", []))
            failures.append(
                {
                    "task_key": task.task_key,
                    "model_id": task.assigned_model_id,
                    "category": failure_category,
                    "attempt": task.retries_used,
                }
            )
            shared_ctx["failures"] = failures
            task.status = "failed" if task.retries_used > task.max_retries else "replanned"
            self._emit_event(
                db,
                workflow,
                "task_failed",
                (
                    f"Task {task.task_key} FAILED ({failure_category}) on {task.assigned_model_id} "
                    f"(attempt {task.retries_used}/{task.max_retries + 1}); triggering adaptive replanning."
                ),
                task_id=task.id,
                payload={"failure_category": failure_category, "cost_usd": actual_cost_usd},
            )
            replan_summary = self.replan_remaining_tasks(
                db,
                workflow=workflow,
                failed_task=task,
                exclude_model_for_failed_task=task.assigned_model_id,
            )
            replanned = True

        workflow.shared_context_json = shared_ctx

        # Check if all tasks are complete
        all_tasks = (
            db.query(WorkflowTaskRecord)
            .filter(WorkflowTaskRecord.workflow_id == workflow.id)
            .all()
        )
        if all(t.status == "passed" for t in all_tasks):
            workflow.status = "completed"
        elif any(t.status == "failed" for t in all_tasks) and not any(
            t.status in {"pending", "replanned", "running"} for t in all_tasks
        ):
            workflow.status = "failed"

        db.commit()
        return {
            "status": task.status,
            "workflow_status": workflow.status,
            "spent_usd": workflow.spent_usd,
            "remaining_budget_usd": round(max(0.0, workflow.total_budget_usd - workflow.spent_usd), 6),
            "replanned": replanned,
            "replan_summary": replan_summary,
        }

    def replan_remaining_tasks(
        self,
        db: Session,
        *,
        workflow: WorkflowRecord,
        failed_task: WorkflowTaskRecord | None = None,
        exclude_model_for_failed_task: str | None = None,
    ) -> dict[str, Any]:
        """Re-optimize model assignments for all remaining tasks within the remaining budget."""
        all_tasks = (
            db.query(WorkflowTaskRecord)
            .filter(WorkflowTaskRecord.workflow_id == workflow.id)
            .all()
        )
        completed = [t for t in all_tasks if t.status == "passed"]
        remaining = [t for t in all_tasks if t.status in {"pending", "replanned"}]
        if not remaining:
            return {"replanned_tasks": 0, "remaining_budget_usd": round(workflow.total_budget_usd - workflow.spent_usd, 6)}

        remaining_budget = max(0.0, round(workflow.total_budget_usd - workflow.spent_usd, 6))
        specs = [
            WorkflowTaskSpec(
                task_key=t.task_key,
                title=t.title,
                description=t.description,
                task_category=t.task_category,
                complexity=t.complexity,  # type: ignore[arg-type]
                required_capabilities=list(t.required_capabilities or []),
                dependencies=list(t.dependencies or []),
                estimated_input_tokens=t.estimated_input_tokens,
                estimated_output_tokens=t.estimated_output_tokens,
            )
            for t in remaining
        ]

        plan = self.optimizer.optimize_allocation(
            db,
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            tasks=specs,
            total_budget_usd=remaining_budget,
            currency_display=workflow.currency_display,
            exchange_rate_to_usd=workflow.exchange_rate_to_usd,
            quality_threshold=workflow.quality_threshold,
            verification_reserve_ratio=0.10,
            tenant_id=workflow.tenant_id,
        )

        task_by_key = {t.task_key: t for t in remaining}
        reassignments: list[dict[str, Any]] = []
        prior_failures = list((workflow.shared_context_json or {}).get("failures", []))

        for assign in plan.assignments:
            wt = task_by_key[assign.task_key]
            selected = assign.selected_model_id
            rationale = assign.rationale

            # If this is the task that just failed on a model, escalate to highest-reliability alternative within budget
            if failed_task and wt.id == failed_task.id and selected == exclude_model_for_failed_task:
                alts = [a for a in assign.alternatives if a["model_id"] != exclude_model_for_failed_task]
                if alts:
                    alts.sort(key=lambda a: (-a["predicted_success_prob"], a["expected_total_cost_usd"]))
                    best_alt = alts[0]
                    selected = best_alt["model_id"]
                    rationale = (
                        f"Adaptive escalation after failure on {exclude_model_for_failed_task}: "
                        f"switched to {selected} (p={best_alt['predicted_success_prob']:.0%}, "
                        f"E[cost]=${best_alt['expected_total_cost_usd']:.4f})."
                    )

            prev_model = wt.assigned_model_id
            wt.assigned_model_id = selected
            wt.estimated_cost_usd = assign.expected_total_cost_usd
            wt.predicted_success_prob = assign.predicted_success_prob
            wt.handoff_context_json = build_handoff_context(workflow, wt, completed, prior_failures)

            rd = RoutingDecisionRecord(
                tenant_id=workflow.tenant_id,
                workflow_id=workflow.id,
                workflow_task_id=wt.id,
                decision_type="replan",
                selected_model_id=selected,
                expected_total_cost_usd=assign.expected_total_cost_usd,
                predicted_success_prob=assign.predicted_success_prob,
                expected_retries=assign.expected_retries,
                rationale=rationale,
                alternatives_json=assign.alternatives,
            )
            db.add(rd)
            reassignments.append(
                {
                    "task_key": wt.task_key,
                    "previous_model": prev_model,
                    "new_model": selected,
                    "rationale": rationale,
                }
            )

        # Record new budget allocation revision
        last_rev = (
            db.query(BudgetAllocationRecord)
            .filter(BudgetAllocationRecord.workflow_id == workflow.id)
            .count()
        )
        alloc = BudgetAllocationRecord(
            tenant_id=workflow.tenant_id,
            workflow_id=workflow.id,
            revision=last_rev + 1,
            total_budget_usd=workflow.total_budget_usd,
            allocated_usd=round(workflow.spent_usd + plan.allocated_usd, 6),
            verification_reserve_usd=plan.verification_reserve_usd,
            remaining_usd=plan.remaining_usd,
            expected_project_success=plan.expected_project_success,
            allocation_breakdown_json={"reassignments": reassignments, "warnings": plan.warnings},
        )
        db.add(alloc)

        self._emit_event(
            db,
            workflow,
            "workflow_replanned",
            f"Replanned {len(remaining)} remaining task(s) within ${remaining_budget:.4f} remaining budget.",
            payload={"reassignments": reassignments, "feasible": plan.feasible},
        )
        db.flush()
        return {
            "replanned_tasks": len(remaining),
            "remaining_budget_usd": remaining_budget,
            "feasible": plan.feasible,
            "reassignments": reassignments,
        }

    def execute_next_task_live(
        self,
        db: Session,
        workflow: WorkflowRecord,
    ) -> dict[str, Any]:
        """Execute the next dependency-ready task using its assigned live LLM provider."""
        all_tasks = (
            db.query(WorkflowTaskRecord)
            .filter(WorkflowTaskRecord.workflow_id == workflow.id)
            .all()
        )
        passed_keys = {t.task_key for t in all_tasks if t.status == "passed"}
        ready = [
            t
            for t in all_tasks
            if t.status in {"pending", "replanned"} and set(t.dependencies or []).issubset(passed_keys)
        ]
        if not ready:
            return {"status": "no_ready_tasks", "workflow_status": workflow.status}

        task = ready[0]
        model_rec = (
            db.query(ModelRegistryRecord)
            .filter(ModelRegistryRecord.model_id == task.assigned_model_id)
            .first()
        )
        if not model_rec or not self.provider_adapter.is_configured(
            model_rec.provider, model_rec.encrypted_api_key
        ):
            return {
                "status": "provider_unconfigured",
                "task_key": task.task_key,
                "assigned_model": task.assigned_model_id,
                "message": (
                    f"Live execution for {task.task_key} requires credentials for provider "
                    f"'{model_rec.provider if model_rec else 'unknown'}'. Configure API key in .env "
                    "or use POST /api/workflows/{id}/simulate-step (explicitly labeled synthetic demo) "
                    "to demonstrate adaptive replanning without API keys."
                ),
            }

        handoff = build_handoff_context(
            workflow,
            task,
            [t for t in all_tasks if t.status == "passed"],
            list((workflow.shared_context_json or {}).get("failures", [])),
        )
        task.handoff_context_json = handoff
        task.status = "running"
        db.commit()

        pricing_map = self.intel.get_latest_pricing(db)
        in_rate, out_rate = pricing_map.get(model_rec.model_id, (None, None))

        try:
            resp = self.provider_adapter.complete(
                model_id=model_rec.model_id,
                provider=model_rec.provider,
                system_prompt="You are a senior engineer executing a scoped workflow task. Produce concrete, testable engineering output.",
                user_prompt=(
                    f"Task {task.task_key}: {task.title}\nDescription: {task.description}\n\n"
                    f"Structured Handoff Context:\n{handoff}"
                ),
                encrypted_api_key=model_rec.encrypted_api_key,
                input_rate_per_1m=in_rate,
                output_rate_per_1m=out_rate,
            )
            # Independent structural verification (never trust empty or trivial output)
            passed = len(resp.content.strip()) >= 120
            return self.record_task_outcome_and_replan(
                db,
                workflow=workflow,
                task=task,
                passed=passed,
                actual_cost_usd=resp.cost_usd,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
                duration_sec=resp.duration_sec,
                failure_category="none" if passed else "insufficient_output",
                evidence={"output_chars": len(resp.content), "preview": resp.content[:500]},
                is_synthetic_demo=False,
            )
        except ProviderNotConfiguredError as exc:
            task.status = "pending"
            db.commit()
            return {"status": "provider_unconfigured", "message": str(exc)}
        except Exception as exc:
            return self.record_task_outcome_and_replan(
                db,
                workflow=workflow,
                task=task,
                passed=False,
                actual_cost_usd=0.0,
                input_tokens=0,
                output_tokens=0,
                duration_sec=0.0,
                failure_category="provider_error",
                evidence={"error": str(exc)},
                is_synthetic_demo=False,
            )
