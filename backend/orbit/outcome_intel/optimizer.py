"""Module K: Deterministic Constrained Budget Optimization Engine.

Solves:
    minimize  E[total_cost] = sum_i E[attempts(p_{i,m})] * (C_attempt(i, m) + C_verify(i, m))
    subject to:
        - required_capabilities(i) <= capabilities(m)
        - p_{i,m} >= quality_threshold (with graceful relaxation flagged if impossible)
        - sum_i E[total_cost(i, m)] <= total_budget_usd - verification_reserve_usd
        - latency, provider allowlist, and privacy tier constraints

Never lets an LLM invent model success rates or pricing; operates strictly on empirical
estimates from ModelPerformanceIntelligence and ModelPricingRecord.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence
from orbit.db.models import ModelRegistryRecord
from orbit.schemas.domain import (
    BudgetAllocationPlan,
    TaskRoutingAssignment,
    WorkflowTaskSpec,
)

CURRENCY_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "INR": 1.0 / 85.0,
    "EUR": 1.08,
}


@dataclass
class CandidateOption:
    model_id: str
    display_name: str
    provider: str
    predicted_success_prob: float
    sample_count: int
    evidence_source: str
    single_attempt_cost_usd: float
    expected_retries: float
    expected_total_cost_usd: float
    meets_quality: bool


def expected_attempts(success_prob: float, max_retries: int = 2) -> float:
    """Expected number of attempts under geometric retry policy capped at max_retries."""
    p = min(0.99, max(0.05, success_prob))
    q = 1.0 - p
    return sum(q**k for k in range(max_retries + 1))


class BudgetOptimizationEngine:
    """Deterministic constrained optimizer for outcome-driven AI budget allocation."""

    def __init__(self, intelligence: ModelPerformanceIntelligence | None = None) -> None:
        self.intel = intelligence or ModelPerformanceIntelligence()

    def optimize_allocation(
        self,
        db: Session,
        *,
        workflow_id: str,
        workflow_name: str,
        tasks: list[WorkflowTaskSpec],
        total_budget_usd: float,
        currency_display: str = "USD",
        exchange_rate_to_usd: float = 1.0,
        quality_threshold: float = 0.70,
        verification_reserve_ratio: float = 0.15,
        max_retries: int = 2,
        max_latency_ms: float | None = None,
        allowed_providers: list[str] | None = None,
        privacy_tier: str = "any",
        tenant_id: str = "default",
        include_synthetic_benchmarks: bool = True,
    ) -> BudgetAllocationPlan:
        self.intel.ensure_default_models(db, tenant_id=tenant_id)
        models = (
            db.query(ModelRegistryRecord)
            .filter(ModelRegistryRecord.tenant_id == tenant_id, ModelRegistryRecord.enabled.is_(True))
            .all()
        )
        pricing_map = self.intel.get_latest_pricing(db)

        # Filter models by global constraints (provider, privacy, latency)
        eligible_models: list[ModelRegistryRecord] = []
        for m in models:
            if allowed_providers and m.provider not in allowed_providers:
                continue
            if privacy_tier != "any" and m.privacy_tier != privacy_tier:
                continue
            if max_latency_ms is not None and m.avg_latency_ms > max_latency_ms:
                continue
            eligible_models.append(m)

        warnings: list[str] = []
        if not eligible_models:
            warnings.append("No models satisfied global provider/privacy/latency filters; falling back to all enabled models.")
            eligible_models = list(models)

        reserve_usd = round(total_budget_usd * verification_reserve_ratio, 6)
        usable_budget = max(0.0, round(total_budget_usd - reserve_usd, 6))

        # Build candidate matrix per task
        task_options: list[list[CandidateOption]] = []
        for task in tasks:
            opts: list[CandidateOption] = []
            req_caps = set(task.required_capabilities)

            for m in eligible_models:
                m_caps = set(m.capabilities or [])
                if not req_caps.issubset(m_caps):
                    continue
                opts.append(
                    self._score_option(
                        db,
                        task=task,
                        model=m,
                        pricing_map=pricing_map,
                        quality_threshold=quality_threshold,
                        max_retries=max_retries,
                        tenant_id=tenant_id,
                        include_synthetic=include_synthetic_benchmarks,
                    )
                )

            # Fallback if strict capability set excluded every model
            if not opts:
                warnings.append(
                    f"Task '{task.task_key}' required capabilities {sorted(req_caps)} unmatched; "
                    "evaluating all eligible models."
                )
                for m in eligible_models:
                    opts.append(
                        self._score_option(
                            db,
                            task=task,
                            model=m,
                            pricing_map=pricing_map,
                            quality_threshold=quality_threshold,
                            max_retries=max_retries,
                            tenant_id=tenant_id,
                            include_synthetic=include_synthetic_benchmarks,
                        )
                    )

            opts.sort(key=lambda o: (not o.meets_quality, o.expected_total_cost_usd, -o.predicted_success_prob))
            task_options.append(opts)

        # Deterministic constrained selection:
        # 1. Start with lowest-expected-cost option meeting quality_threshold per task
        #    (if none meets threshold for a task, pick highest predicted_success_prob).
        chosen_idx: list[int] = []
        for idx, opts in enumerate(task_options):
            qual = [i for i, o in enumerate(opts) if o.meets_quality]
            if qual:
                chosen_idx.append(qual[0])
            else:
                best_rel = max(range(len(opts)), key=lambda i: (opts[i].predicted_success_prob, -opts[i].expected_total_cost_usd))
                chosen_idx.append(best_rel)
                warnings.append(
                    f"Task '{tasks[idx].task_key}' had no model meeting quality threshold {quality_threshold:.0%}; "
                    f"selected highest-reliability model '{opts[best_rel].model_id}' ({opts[best_rel].predicted_success_prob:.0%})."
                )

        # 2. Enforce hard budget ceiling via deterministic marginal cost-saving swaps
        #    (prefer swaps with smallest reliability loss per dollar saved).
        def _total_cost(indices: list[int]) -> float:
            return sum(task_options[i][indices[i]].expected_total_cost_usd for i in range(len(tasks)))

        feasible = True
        while _total_cost(chosen_idx) > usable_budget:
            best_swap: tuple[float, int, int] | None = None
            for t_i in range(len(tasks)):
                cur = task_options[t_i][chosen_idx[t_i]]
                for alt_i, alt in enumerate(task_options[t_i]):
                    if alt.expected_total_cost_usd >= cur.expected_total_cost_usd - 1e-9:
                        continue
                    cost_saved = cur.expected_total_cost_usd - alt.expected_total_cost_usd
                    prob_loss = max(0.0, cur.predicted_success_prob - alt.predicted_success_prob)
                    # Penalize breaking quality threshold
                    penalty = 10.0 if (cur.meets_quality and not alt.meets_quality) else 0.0
                    score = (prob_loss + penalty) / max(cost_saved, 1e-9)
                    if best_swap is None or score < best_swap[0]:
                        best_swap = (score, t_i, alt_i)
            if best_swap is None:
                feasible = False
                warnings.append(
                    f"Minimum feasible expected cost (${_total_cost(chosen_idx):.4f}) exceeds "
                    f"usable budget (${usable_budget:.4f}) after verification reserve."
                )
                break
            _, t_i, alt_i = best_swap
            chosen_idx[t_i] = alt_i

        # 3. If budget remains and any task is below quality threshold or high complexity,
        #    opportunistically upgrade tasks with highest reliability gain per extra dollar.
        while True:
            cur_total = _total_cost(chosen_idx)
            best_upgrade: tuple[float, int, int] | None = None
            for t_i in range(len(tasks)):
                cur = task_options[t_i][chosen_idx[t_i]]
                if cur.meets_quality and tasks[t_i].complexity != "high":
                    continue
                for alt_i, alt in enumerate(task_options[t_i]):
                    extra_cost = alt.expected_total_cost_usd - cur.expected_total_cost_usd
                    gain = alt.predicted_success_prob - cur.predicted_success_prob
                    if gain <= 0.02 or extra_cost <= 0 or cur_total + extra_cost > usable_budget:
                        continue
                    efficiency = gain / extra_cost
                    if best_upgrade is None or efficiency > best_upgrade[0]:
                        best_upgrade = (efficiency, t_i, alt_i)
            if best_upgrade is None:
                break
            _, t_i, alt_i = best_upgrade
            chosen_idx[t_i] = alt_i

        # Assemble final structured plan
        assignments: list[TaskRoutingAssignment] = []
        allocated_usd = 0.0
        joint_success = 1.0

        for t_i, task in enumerate(tasks):
            chosen = task_options[t_i][chosen_idx[t_i]]
            allocated_usd += chosen.expected_total_cost_usd
            # Effective task completion probability across up to max_retries
            eff_task_success = 1.0 - (1.0 - chosen.predicted_success_prob) ** (max_retries + 1)
            joint_success *= eff_task_success

            alts_summary = [
                {
                    "model_id": o.model_id,
                    "predicted_success_prob": o.predicted_success_prob,
                    "expected_total_cost_usd": o.expected_total_cost_usd,
                    "expected_retries": o.expected_retries,
                    "meets_quality": o.meets_quality,
                }
                for o in task_options[t_i]
            ]
            rationale = (
                f"Selected {chosen.display_name} ({chosen.evidence_source}, n={chosen.sample_count}): "
                f"p={chosen.predicted_success_prob:.0%}, E[retries]={chosen.expected_retries:.2f}, "
                f"E[cost]=${chosen.expected_total_cost_usd:.4f} vs single-call ${chosen.single_attempt_cost_usd:.4f}."
            )
            assignments.append(
                TaskRoutingAssignment(
                    task_key=task.task_key,
                    title=task.title,
                    task_category=task.task_category,
                    complexity=task.complexity,
                    selected_model_id=chosen.model_id,
                    predicted_success_prob=chosen.predicted_success_prob,
                    expected_retries=chosen.expected_retries,
                    single_attempt_cost_usd=chosen.single_attempt_cost_usd,
                    expected_total_cost_usd=chosen.expected_total_cost_usd,
                    rationale=rationale,
                    alternatives=alts_summary,
                )
            )

        allocated_usd = round(allocated_usd, 6)
        remaining_usd = round(max(0.0, total_budget_usd - allocated_usd - reserve_usd), 6)

        return BudgetAllocationPlan(
            workflow_id=workflow_id,
            name=workflow_name,
            total_budget_usd=round(total_budget_usd, 6),
            currency_display=currency_display,
            exchange_rate_to_usd=exchange_rate_to_usd,
            verification_reserve_usd=reserve_usd,
            allocated_usd=allocated_usd,
            remaining_usd=remaining_usd,
            expected_project_success=round(joint_success, 4),
            feasible=feasible and (allocated_usd + reserve_usd <= total_budget_usd + 1e-6),
            warnings=warnings,
            assignments=assignments,
        )

    def _score_option(
        self,
        db: Session,
        *,
        task: WorkflowTaskSpec,
        model: ModelRegistryRecord,
        pricing_map: dict[str, tuple[float, float]],
        quality_threshold: float,
        max_retries: int,
        tenant_id: str,
        include_synthetic: bool,
    ) -> CandidateOption:
        in_rate, out_rate = pricing_map.get(model.model_id, (1.0, 3.0))
        single_cost = (
            (task.estimated_input_tokens / 1_000_000.0) * in_rate
            + (task.estimated_output_tokens / 1_000_000.0) * out_rate
        )
        # Verification / test-review overhead (8% of attempt cost + fixed minimal sandbox overhead)
        verify_overhead = single_cost * 0.08 + 0.0005

        prob, n_samples, source = self.intel.estimate_success_probability(
            db,
            model_id=model.model_id,
            task_category=task.task_category,
            complexity=task.complexity,
            tenant_id=tenant_id,
            include_synthetic=include_synthetic,
        )
        exp_att = expected_attempts(prob, max_retries=max_retries)
        exp_retries = round(max(0.0, exp_att - 1.0), 3)
        # Penalize residual failure risk if task still fails after max_retries
        residual_fail_prob = (1.0 - prob) ** (max_retries + 1)
        failure_rework_penalty = residual_fail_prob * (single_cost * 2.5)
        exp_total = round(exp_att * (single_cost + verify_overhead) + failure_rework_penalty, 6)

        return CandidateOption(
            model_id=model.model_id,
            display_name=model.display_name,
            provider=model.provider,
            predicted_success_prob=prob,
            sample_count=n_samples,
            evidence_source=source,
            single_attempt_cost_usd=round(single_cost, 6),
            expected_retries=exp_retries,
            expected_total_cost_usd=exp_total,
            meets_quality=prob >= quality_threshold,
        )
