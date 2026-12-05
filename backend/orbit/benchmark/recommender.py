"""Phase 6: Empirical Model Selection & Cold-Start-Aware Recommendation Service.

Recommends the highest-value model for a given task using ONLY measured empirical
benchmark results (never LLM-invented rankings). Explicitly identifies cold-start
conditions and quantifies uncertainty when observations are scarce.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import (
    ModelPerformanceIntelligence,
    _outcome_of,
    beta_posterior_mean,
    wilson_interval,
)
from orbit.db.models import ModelBenchmarkResultRecord, ModelRegistryRecord
from orbit.providers.llm import compute_cost_usd, get_provider_status

_DIFFICULTY_TOKENS: dict[str, tuple[int, int]] = {
    "easy": (3500, 1000),
    "medium": (6000, 1800),
    "hard": (9000, 2600),
}


class ModelRecommendationService:
    """Selects optimal AI coding models strictly from measured benchmark data."""

    def __init__(self, intelligence: ModelPerformanceIntelligence | None = None) -> None:
        self.intel = intelligence or ModelPerformanceIntelligence()

    def recommend(
        self,
        db: Session,
        *,
        task_description: str,
        task_category: str,
        task_difficulty: str = "medium",
        max_budget_usd: float | None = None,
        available_models: list[str] | None = None,
        max_latency_ms: float | None = None,
        include_synthetic: bool = False,
        only_configured_providers: bool = False,
        tenant_id: str = "default",
    ) -> dict[str, Any]:
        self.intel.ensure_default_models(db, tenant_id=tenant_id)
        models = (
            db.query(ModelRegistryRecord)
            .filter(ModelRegistryRecord.tenant_id == tenant_id, ModelRegistryRecord.enabled.is_(True))
            .all()
        )
        if available_models:
            allow = set(available_models)
            models = [m for m in models if m.model_id in allow]

        provider_status = get_provider_status()
        if only_configured_providers:
            models = [
                m
                for m in models
                if bool(m.encrypted_api_key) or provider_status.get(m.provider, {}).get("configured", False)
            ]

        if not models:
            return {
                "recommended_model": None,
                "is_cold_start": True,
                "confidence_level": "cold_start",
                "estimated_cost_usd": None,
                "cost_basis": "none",
                "estimated_success_probability": None,
                "supporting_evidence": {},
                "alternatives": [],
                "explanation": "No eligible models matched the filter criteria.",
            }

        pricing = self.intel.get_latest_pricing(db)
        rows = [
            r
            for r in self.intel._query_benchmark_rows(
                db, tenant_id=tenant_id, include_synthetic=include_synthetic
            )
            if _outcome_of(r) not in {"infrastructure_failure", "inconclusive"}
        ]

        est_in, est_out = _DIFFICULTY_TOKENS.get(task_difficulty, (6000, 1800))
        candidates: list[dict[str, Any]] = []

        for m in models:
            m_all = [r for r in rows if r.model_id == m.model_id]
            m_cat = [r for r in m_all if r.task_category == task_category]
            m_exact = [r for r in m_cat if r.task_difficulty == task_difficulty]

            in_rate, out_rate = pricing.get(m.model_id, (None, None))
            fallback_cost, _ = compute_cost_usd(m.model_id, est_in, est_out, in_rate, out_rate)

            if m_exact:
                ev_rows = m_exact
                ev_scope = "exact_category_and_difficulty"
            elif m_cat:
                ev_rows = m_cat
                ev_scope = "category_match"
            elif m_all:
                ev_rows = m_all
                ev_scope = "overall_benchmark_history"
            else:
                ev_rows = []
                ev_scope = "cold_start_no_observations"

            n = len(ev_rows)
            if n > 0:
                succ = sum(1 for r in ev_rows if _outcome_of(r) == "correct")
                obs_rate = round(succ / n, 4)
                post_prob = beta_posterior_mean(succ, n)
                ci_lo, ci_hi = wilson_interval(succ, n)
                avg_pass_rate = round(sum(r.test_pass_rate for r in ev_rows) / n, 4)
                avg_cost = round(sum(r.inference_cost_usd for r in ev_rows) / n, 6)
                avg_dur_ms = round((sum(r.execution_duration_sec for r in ev_rows) / n) * 1000.0, 1)
                cost_basis = "empirical_average"
                # Expected cost per success (penalizing low reliability)
                eff_p = max(0.08, post_prob)
                exp_cost_success = round(avg_cost / eff_p, 6)
                if n >= 4 and ev_scope in {"exact_category_and_difficulty", "category_match"}:
                    confidence = "high"
                elif n >= 2:
                    confidence = "medium"
                else:
                    confidence = "low"
                est_prob: float | None = post_prob
            else:
                obs_rate = None
                post_prob = None
                ci_lo, ci_hi = 0.0, 1.0
                avg_pass_rate = None
                avg_cost = fallback_cost
                avg_dur_ms = m.avg_latency_ms
                cost_basis = "pricing_table_cold_start_estimate"
                exp_cost_success = round(fallback_cost / 0.5, 6)
                confidence = "cold_start"
                est_prob = None

            within_budget = True if max_budget_usd is None else (avg_cost <= max_budget_usd)
            within_latency = True if max_latency_ms is None else (avg_dur_ms <= max_latency_ms)
            configured = bool(m.encrypted_api_key) or provider_status.get(m.provider, {}).get("configured", False)

            candidates.append(
                {
                    "model_id": m.model_id,
                    "display_name": m.display_name,
                    "provider": m.provider,
                    "credentials_configured": configured,
                    "evidence_scope": ev_scope,
                    "sample_count": n,
                    "observed_completion_rate": obs_rate,
                    "estimated_success_probability": est_prob,
                    "ci_95": [ci_lo, ci_hi],
                    "avg_test_pass_rate": avg_pass_rate,
                    "estimated_cost_usd": avg_cost,
                    "expected_cost_per_success_usd": exp_cost_success,
                    "cost_basis": cost_basis,
                    "estimated_latency_ms": avg_dur_ms,
                    "within_budget": within_budget,
                    "within_latency": within_latency,
                    "confidence_level": confidence,
                }
            )

        # Filter by budget and latency constraints first (keep unconstrained fallback if none fit)
        feasible = [c for c in candidates if c["within_budget"] and c["within_latency"]]
        constraint_warning = ""
        if not feasible:
            feasible = list(candidates)
            constraint_warning = (
                " No model strictly met both budget and latency constraints; showing closest alternatives."
            )

        empirical_feasible = [c for c in feasible if c["sample_count"] > 0]
        if empirical_feasible:
            # Rank empirically measured models by:
            # 1) Highest posterior success probability (primary reliability),
            # 2) Highest avg test pass rate,
            # 3) Lowest expected cost per success!
            empirical_feasible.sort(
                key=lambda c: (
                    -(c["estimated_success_probability"] or 0.0),
                    -(c["avg_test_pass_rate"] or 0.0),
                    c["expected_cost_per_success_usd"],
                )
            )
            chosen = empirical_feasible[0]
            alts = [c for c in empirical_feasible[1:] + [c for c in feasible if c["sample_count"] == 0]][:4]
            is_cold_start = False
            explanation = (
                f"Recommended {chosen['display_name']} based on {chosen['sample_count']} verified "
                f"benchmark run(s) ({chosen['evidence_scope']}): observed completion="
                f"{round((chosen['observed_completion_rate'] or 0.0) * 100, 1)}%, "
                f"posterior P(success)={round((chosen['estimated_success_probability'] or 0.0) * 100, 1)}% "
                f"(95% CI [{round(chosen['ci_95'][0]*100)}%, {round(chosen['ci_95'][1]*100)}%]), "
                f"empirical avg cost=${chosen['estimated_cost_usd']:.5f} "
                f"(E[cost/success]=${chosen['expected_cost_per_success_usd']:.5f})."
                + constraint_warning
            )
        else:
            # Explicit cold-start recommendation (prefer configured providers + lowest estimated cost)
            feasible.sort(key=lambda c: (not c["credentials_configured"], c["estimated_cost_usd"]))
            chosen = feasible[0]
            alts = feasible[1:5]
            is_cold_start = True
            explanation = (
                f"COLD-START RECOMMENDATION ({chosen['display_name']}): Zero measured benchmark runs exist "
                f"for category '{task_category}' / difficulty '{task_difficulty}'. Selected lowest estimated-cost "
                f"eligible model (${chosen['estimated_cost_usd']:.5f} estimated from published pricing table). "
                "Success probability is withheld until real benchmarks are recorded."
                + constraint_warning
            )

        return {
            "task_description": task_description,
            "task_category": task_category,
            "task_difficulty": task_difficulty,
            "recommended_model": {
                "model_id": chosen["model_id"],
                "display_name": chosen["display_name"],
                "provider": chosen["provider"],
                "credentials_configured": chosen["credentials_configured"],
            },
            "is_cold_start": is_cold_start,
            "confidence_level": chosen["confidence_level"],
            "estimated_cost_usd": chosen["estimated_cost_usd"],
            "expected_cost_per_success_usd": chosen["expected_cost_per_success_usd"],
            "cost_basis": chosen["cost_basis"],
            "estimated_success_probability": chosen["estimated_success_probability"],
            "supporting_evidence": {
                "evidence_scope": chosen["evidence_scope"],
                "sample_count": chosen["sample_count"],
                "observed_completion_rate": chosen["observed_completion_rate"],
                "avg_test_pass_rate": chosen["avg_test_pass_rate"],
                "ci_95": chosen["ci_95"],
                "estimated_latency_ms": chosen["estimated_latency_ms"],
            },
            "alternatives": alts,
            "explanation": explanation,
        }
