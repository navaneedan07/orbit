"""Module I: Empirical Model Performance Intelligence & Analytics (Phases 4 & 5).

Computes trustworthy, raw-metric-first empirical model analytics strictly from measured
benchmark runs:
- Excludes infrastructure_failure and inconclusive outcomes from model failure rates
  (while reporting infra failure counts transparently).
- Computes completion rate, test pass rate, regression rate, cross-repeat consistency,
  average cost per successful task, average latency & TTFT, retry frequency, and
  Beta-Binomial posterior + 95% Wilson intervals.
- Never invents rankings when data is insufficient: returns explicit
  "Insufficient benchmark data" notices.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from sqlalchemy.orm import Session

from orbit.db.models import (
    ModelBenchmarkResultRecord,
    ModelPricingRecord,
    ModelRegistryRecord,
)
from orbit.schemas.domain import ModelCapabilityProfile

# Default catalog of real models with published list pricing (NO fabricated benchmark scores)
DEFAULT_MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "model_id": "gemini/gemini-2.5-flash",
        "display_name": "Gemini 2.5 Flash",
        "provider": "gemini",
        "capabilities": ["coding", "testing", "debugging", "refactoring", "documentation"],
        "context_window": 1000000,
        "avg_latency_ms": 1800.0,
        "input_cost_per_1m_usd": 0.15,
        "output_cost_per_1m_usd": 0.60,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "gemini/gemini-2.5-flash-lite",
        "display_name": "Gemini 2.5 Flash-Lite",
        "provider": "gemini",
        "capabilities": ["coding", "testing", "debugging", "documentation"],
        "context_window": 1000000,
        "avg_latency_ms": 1100.0,
        "input_cost_per_1m_usd": 0.075,
        "output_cost_per_1m_usd": 0.30,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "gemini/gemini-2.5-pro",
        "display_name": "Gemini 2.5 Pro",
        "provider": "gemini",
        "capabilities": ["architecture", "coding", "debugging", "testing", "security_review", "refactoring"],
        "context_window": 1000000,
        "avg_latency_ms": 3800.0,
        "input_cost_per_1m_usd": 1.25,
        "output_cost_per_1m_usd": 10.00,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "groq/openai/gpt-oss-120b",
        "display_name": "GPT-OSS 120B (Groq)",
        "provider": "groq",
        "capabilities": ["architecture", "coding", "debugging", "testing", "refactoring"],
        "context_window": 131072,
        "avg_latency_ms": 1400.0,
        "input_cost_per_1m_usd": 0.15,
        "output_cost_per_1m_usd": 0.75,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "groq/openai/gpt-oss-20b",
        "display_name": "GPT-OSS 20B (Groq)",
        "provider": "groq",
        "capabilities": ["coding", "testing", "debugging"],
        "context_window": 131072,
        "avg_latency_ms": 900.0,
        "input_cost_per_1m_usd": 0.10,
        "output_cost_per_1m_usd": 0.50,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "groq/qwen/qwen3.8-27b",
        "display_name": "Qwen 3.8 27B (Groq)",
        "provider": "groq",
        "capabilities": ["coding", "testing", "debugging", "refactoring"],
        "context_window": 131072,
        "avg_latency_ms": 1300.0,
        "input_cost_per_1m_usd": 0.29,
        "output_cost_per_1m_usd": 0.59,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "openai/gpt-4o",
        "display_name": "GPT-4o",
        "provider": "openai",
        "capabilities": ["architecture", "coding", "debugging", "testing", "security_review", "refactoring"],
        "context_window": 128000,
        "avg_latency_ms": 2600.0,
        "input_cost_per_1m_usd": 2.50,
        "output_cost_per_1m_usd": 10.00,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "openai/gpt-4o-mini",
        "display_name": "GPT-4o Mini",
        "provider": "openai",
        "capabilities": ["coding", "testing", "debugging", "documentation"],
        "context_window": 128000,
        "avg_latency_ms": 1100.0,
        "input_cost_per_1m_usd": 0.15,
        "output_cost_per_1m_usd": 0.60,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "anthropic/claude-3-5-sonnet-20241022",
        "display_name": "Claude 3.5 Sonnet",
        "provider": "anthropic",
        "capabilities": ["architecture", "coding", "debugging", "testing", "security_review", "refactoring"],
        "context_window": 200000,
        "avg_latency_ms": 2900.0,
        "input_cost_per_1m_usd": 3.00,
        "output_cost_per_1m_usd": 15.00,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "openrouter/anthropic/claude-3.5-sonnet",
        "display_name": "Claude 3.5 Sonnet (OpenRouter)",
        "provider": "openrouter",
        "capabilities": ["architecture", "coding", "debugging", "testing", "security_review", "refactoring"],
        "context_window": 200000,
        "avg_latency_ms": 3200.0,
        "input_cost_per_1m_usd": 3.00,
        "output_cost_per_1m_usd": 15.00,
        "privacy_tier": "cloud",
    },
    {
        "model_id": "ollama/qwen2.5-coder:7b",
        "display_name": "Qwen 2.5 Coder 7B (Local Ollama)",
        "provider": "ollama",
        "capabilities": ["coding", "testing", "debugging"],
        "context_window": 32768,
        "avg_latency_ms": 4000.0,
        "input_cost_per_1m_usd": 0.0,
        "output_cost_per_1m_usd": 0.0,
        "privacy_tier": "local",
    },
]


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval for binomial proportion."""
    if total <= 0:
        return (0.0, 1.0)
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def beta_posterior_mean(successes: int, total: int, alpha_prior: float = 1.5, beta_prior: float = 1.5) -> float:
    """Confidence-aware Beta-Binomial posterior mean (avoids overclaiming from tiny n)."""
    return round((alpha_prior + successes) / (alpha_prior + beta_prior + total), 4)


def _outcome_of(row: ModelBenchmarkResultRecord) -> str:
    ev = row.evaluation_json or {}
    if "outcome_classification" in ev:
        return str(ev["outcome_classification"])
    if row.task_success:
        return "correct"
    if row.test_pass_rate > 0:
        return "partially_correct"
    return "failed"


def _compute_consistency(rows: list[ModelBenchmarkResultRecord]) -> float | None:
    """Measure agreement rate across repeated attempts on the same task_contract_id."""
    by_task: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by_task[r.task_contract_id].append(bool(r.task_success))
    repeated = [outcomes for outcomes in by_task.values() if len(outcomes) >= 2]
    if not repeated:
        return None
    scores = []
    for outcomes in repeated:
        maj = max(outcomes.count(True), outcomes.count(False))
        scores.append(maj / len(outcomes))
    return round(sum(scores) / len(scores), 4)


def _summarize_model_rows(
    model_id: str,
    reg: ModelRegistryRecord | None,
    all_rows: list[ModelBenchmarkResultRecord],
) -> dict[str, Any]:
    """Aggregate raw empirical metrics while excluding infrastructure failures from model error rates."""
    breakdown: dict[str, int] = {
        "correct": 0,
        "partially_correct": 0,
        "failed": 0,
        "infrastructure_failure": 0,
        "inconclusive": 0,
    }
    valid_rows: list[ModelBenchmarkResultRecord] = []
    for r in all_rows:
        oc = _outcome_of(r)
        breakdown[oc] = breakdown.get(oc, 0) + 1
        if oc not in {"infrastructure_failure", "inconclusive"}:
            valid_rows.append(r)

    n_valid = len(valid_rows)
    n_total = len(all_rows)
    successes = sum(1 for r in valid_rows if _outcome_of(r) == "correct")

    if n_valid == 0:
        return {
            "model_id": model_id,
            "display_name": reg.display_name if reg else model_id,
            "provider": reg.provider if reg else (all_rows[0].provider if all_rows else "unknown"),
            "total_runs": n_total,
            "valid_runs": 0,
            "infrastructure_failures_excluded": breakdown["infrastructure_failure"],
            "inconclusive_excluded": breakdown["inconclusive"],
            "outcome_breakdown": breakdown,
            "sufficient_data": False,
            "task_completion_rate": None,
            "posterior_success_rate": None,
            "ci_95": [0.0, 1.0],
            "avg_test_pass_rate": None,
            "regression_rate": None,
            "consistency_rate": None,
            "avg_cost_per_attempt_usd": None,
            "avg_cost_per_success_usd": None,
            "total_spend_usd": round(sum(r.inference_cost_usd for r in all_rows), 6),
            "avg_duration_sec": None,
            "avg_ttft_sec": None,
            "avg_retries": None,
            "composite_score": None,
            "contains_synthetic_data": any(r.is_synthetic for r in all_rows),
        }

    completion_rate = round(successes / n_valid, 4)
    posterior = beta_posterior_mean(successes, n_valid)
    ci_lo, ci_hi = wilson_interval(successes, n_valid)
    avg_pass_rate = round(sum(r.test_pass_rate for r in valid_rows) / n_valid, 4)
    reg_runs = sum(1 for r in valid_rows if r.regression_failures > 0)
    regression_rate = round(reg_runs / n_valid, 4)
    consistency = _compute_consistency(valid_rows)

    total_valid_cost = sum(r.inference_cost_usd for r in valid_rows)
    avg_cost = round(total_valid_cost / n_valid, 6)
    avg_cost_per_success = round(total_valid_cost / successes, 6) if successes > 0 else None
    avg_dur = round(sum(r.execution_duration_sec for r in valid_rows) / n_valid, 3)
    ttfts = [
        float((r.evaluation_json or {}).get("ttft_sec"))
        for r in valid_rows
        if (r.evaluation_json or {}).get("ttft_sec") is not None
    ]
    avg_ttft = round(sum(ttfts) / len(ttfts), 3) if ttfts else None
    avg_retries = round(sum(r.retries for r in valid_rows) / n_valid, 2)

    # Transparent composite score (displayed strictly alongside raw metrics):
    # 55% completion_rate + 25% avg_test_pass_rate + 10% (1 - regression_rate) + 10% consistency (or completion_rate)
    cons_term = consistency if consistency is not None else completion_rate
    composite = round(
        0.55 * completion_rate
        + 0.25 * avg_pass_rate
        + 0.10 * (1.0 - regression_rate)
        + 0.10 * cons_term,
        4,
    )

    return {
        "model_id": model_id,
        "display_name": reg.display_name if reg else model_id,
        "provider": reg.provider if reg else valid_rows[0].provider,
        "total_runs": n_total,
        "valid_runs": n_valid,
        "infrastructure_failures_excluded": breakdown["infrastructure_failure"],
        "inconclusive_excluded": breakdown["inconclusive"],
        "outcome_breakdown": breakdown,
        "sufficient_data": n_valid >= 2,
        "task_completion_rate": completion_rate,
        "posterior_success_rate": posterior,
        "ci_95": [ci_lo, ci_hi],
        "avg_test_pass_rate": avg_pass_rate,
        "regression_rate": regression_rate,
        "consistency_rate": consistency,
        "avg_cost_per_attempt_usd": avg_cost,
        "avg_cost_per_success_usd": avg_cost_per_success,
        "total_spend_usd": round(total_valid_cost, 6),
        "avg_duration_sec": avg_dur,
        "avg_ttft_sec": avg_ttft,
        "avg_retries": avg_retries,
        "composite_score": composite,
        "contains_synthetic_data": any(r.is_synthetic for r in valid_rows),
    }


class ModelPerformanceIntelligence:
    """Manages model registry, pricing, and empirical multi-metric performance analytics."""

    def ensure_default_models(self, db: Session, tenant_id: str = "default") -> list[ModelRegistryRecord]:
        """Seed model registry metadata & published pricing (never seeds fake benchmark scores)."""
        created_or_existing: list[ModelRegistryRecord] = []
        for entry in DEFAULT_MODEL_CATALOG:
            existing = (
                db.query(ModelRegistryRecord)
                .filter(ModelRegistryRecord.model_id == entry["model_id"])
                .first()
            )
            if not existing:
                rec = ModelRegistryRecord(
                    tenant_id=tenant_id,
                    model_id=entry["model_id"],
                    display_name=entry["display_name"],
                    provider=entry["provider"],
                    capabilities=entry["capabilities"],
                    context_window=entry["context_window"],
                    avg_latency_ms=entry["avg_latency_ms"],
                    privacy_tier=entry["privacy_tier"],
                    enabled=True,
                )
                db.add(rec)
                db.flush()
                pricing = ModelPricingRecord(
                    model_id=rec.model_id,
                    input_cost_per_1m_usd=entry["input_cost_per_1m_usd"],
                    output_cost_per_1m_usd=entry["output_cost_per_1m_usd"],
                    currency="USD",
                )
                db.add(pricing)
                created_or_existing.append(rec)
            else:
                created_or_existing.append(existing)
        db.commit()
        return created_or_existing

    def get_latest_pricing(self, db: Session) -> dict[str, tuple[float, float]]:
        rows = db.query(ModelPricingRecord).order_by(ModelPricingRecord.effective_at.desc()).all()
        pricing: dict[str, tuple[float, float]] = {}
        for row in rows:
            if row.model_id not in pricing:
                pricing[row.model_id] = (row.input_cost_per_1m_usd, row.output_cost_per_1m_usd)
        return pricing

    def _query_benchmark_rows(
        self,
        db: Session,
        tenant_id: str = "default",
        include_synthetic: bool = False,
    ) -> list[ModelBenchmarkResultRecord]:
        q = db.query(ModelBenchmarkResultRecord).filter(
            ModelBenchmarkResultRecord.tenant_id == tenant_id
        )
        if not include_synthetic:
            q = q.filter(ModelBenchmarkResultRecord.is_synthetic.is_(False))
        return q.order_by(ModelBenchmarkResultRecord.created_at.desc()).all()

    def compute_profiles(
        self,
        db: Session,
        tenant_id: str = "default",
        include_synthetic: bool = False,
    ) -> list[ModelCapabilityProfile]:
        """Compute empirical capability profiles grouped by (model_id, task_category), excluding infra errors."""
        models = (
            db.query(ModelRegistryRecord)
            .filter(ModelRegistryRecord.tenant_id == tenant_id, ModelRegistryRecord.enabled.is_(True))
            .all()
        )
        model_map = {m.model_id: m for m in models}
        results = self._query_benchmark_rows(db, tenant_id=tenant_id, include_synthetic=include_synthetic)

        grouped: dict[tuple[str, str], list[ModelBenchmarkResultRecord]] = defaultdict(list)
        for r in results:
            if _outcome_of(r) in {"infrastructure_failure", "inconclusive"}:
                continue
            grouped[(r.model_id, r.task_category)].append(r)
            grouped[(r.model_id, "overall")].append(r)

        profiles: list[ModelCapabilityProfile] = []
        for (model_id, category), rows in sorted(grouped.items()):
            n = len(rows)
            successes = sum(1 for r in rows if _outcome_of(r) == "correct")
            obs_rate = round(successes / n, 4) if n else 0.0
            post_mean = beta_posterior_mean(successes, n)
            ci_lo, ci_hi = wilson_interval(successes, n)
            avg_cost = round(sum(r.inference_cost_usd for r in rows) / n, 6)
            avg_dur = round(sum(r.execution_duration_sec for r in rows) / n, 3)
            avg_ret = round(sum(r.retries for r in rows) / n, 2)
            eff_prob = max(0.05, post_mean)
            exp_cost_success = round(avg_cost / eff_prob, 6)
            reg = model_map.get(model_id)
            profiles.append(
                ModelCapabilityProfile(
                    model_id=model_id,
                    display_name=reg.display_name if reg else model_id,
                    provider=reg.provider if reg else rows[0].provider,
                    task_category=category,
                    sample_count=n,
                    observed_success_rate=obs_rate,
                    posterior_mean_success=post_mean,
                    ci_lower_95=ci_lo,
                    ci_upper_95=ci_hi,
                    avg_cost_per_attempt_usd=avg_cost,
                    expected_cost_per_success_usd=exp_cost_success,
                    avg_duration_sec=avg_dur,
                    avg_retries=avg_ret,
                    contains_synthetic_data=any(r.is_synthetic for r in rows),
                )
            )
        return profiles

    def compute_leaderboard(
        self,
        db: Session,
        tenant_id: str = "default",
        include_synthetic: bool = False,
        category: str | None = None,
        difficulty: str | None = None,
    ) -> dict[str, Any]:
        """Return multi-metric empirical leaderboard ranked transparently alongside raw metrics."""
        models = db.query(ModelRegistryRecord).filter(ModelRegistryRecord.tenant_id == tenant_id).all()
        model_map = {m.model_id: m for m in models}
        rows = self._query_benchmark_rows(db, tenant_id=tenant_id, include_synthetic=include_synthetic)
        if category:
            rows = [r for r in rows if r.task_category == category]
        if difficulty:
            rows = [r for r in rows if r.task_difficulty == difficulty]

        by_model: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
        for r in rows:
            by_model[r.model_id].append(r)

        entries = [
            _summarize_model_rows(mid, model_map.get(mid), mrows)
            for mid, mrows in by_model.items()
        ]
        entries.sort(
            key=lambda e: (
                e["valid_runs"] == 0,
                -(e["task_completion_rate"] or -1.0),
                -(e["avg_test_pass_rate"] or -1.0),
                e["avg_cost_per_success_usd"] if e["avg_cost_per_success_usd"] is not None else 9999.0,
            )
        )
        for idx, entry in enumerate(entries, start=1):
            entry["rank"] = idx if entry["valid_runs"] > 0 else None

        return {
            "total_evaluated_runs": len(rows),
            "includes_synthetic": include_synthetic and any(r.is_synthetic for r in rows),
            "filters": {"category": category, "difficulty": difficulty},
            "scoring_formula": (
                "Composite = 0.55*completion_rate + 0.25*avg_test_pass_rate + "
                "0.10*(1-regression_rate) + 0.10*consistency_rate. Infrastructure failures excluded."
            ),
            "status": "ok" if entries else "insufficient_benchmark_data",
            "message": None if entries else "Insufficient benchmark data",
            "leaderboard": entries,
        }

    def compute_model_performance_detail(
        self,
        db: Session,
        model_id: str,
        tenant_id: str = "default",
        include_synthetic: bool = False,
    ) -> dict[str, Any]:
        reg = db.query(ModelRegistryRecord).filter(ModelRegistryRecord.model_id == model_id).first()
        rows = [
            r
            for r in self._query_benchmark_rows(db, tenant_id=tenant_id, include_synthetic=include_synthetic)
            if r.model_id == model_id
        ]
        overall = _summarize_model_rows(model_id, reg, rows)

        by_cat: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
        by_diff: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
        for r in rows:
            by_cat[r.task_category].append(r)
            by_diff[r.task_difficulty].append(r)

        return {
            "model_id": model_id,
            "display_name": reg.display_name if reg else model_id,
            "provider": reg.provider if reg else (rows[0].provider if rows else "unknown"),
            "status": "ok" if overall["valid_runs"] > 0 else "insufficient_benchmark_data",
            "message": None if overall["valid_runs"] > 0 else "Insufficient benchmark data",
            "overall": overall,
            "by_category": {
                cat: _summarize_model_rows(model_id, reg, cat_rows)
                for cat, cat_rows in sorted(by_cat.items())
            },
            "by_difficulty": {
                diff: _summarize_model_rows(model_id, reg, diff_rows)
                for diff, diff_rows in sorted(by_diff.items())
            },
        }

    def compute_analytics(
        self,
        db: Session,
        tenant_id: str = "default",
        include_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Answer all Phase 5 intelligence questions strictly from measured data."""
        models = db.query(ModelRegistryRecord).filter(ModelRegistryRecord.tenant_id == tenant_id).all()
        model_map = {m.model_id: m for m in models}
        rows = self._query_benchmark_rows(db, tenant_id=tenant_id, include_synthetic=include_synthetic)
        valid_rows = [r for r in rows if _outcome_of(r) not in {"infrastructure_failure", "inconclusive"}]

        if not valid_rows:
            insufficient = {"status": "insufficient_benchmark_data", "message": "Insufficient benchmark data"}
            return {
                "total_runs": len(rows),
                "valid_runs": 0,
                "infrastructure_failures": len(rows),
                "includes_synthetic": False,
                "best_by_category": {
                    "bug_fix": insufficient,
                    "feature_extension": insufficient,
                    "edge_case_handling": insufficient,
                    "api_compatibility": insufficient,
                },
                "lowest_cost_per_success": insufficient,
                "highest_reliability": insufficient,
                "fastest_model": insufficient,
                "performance_by_difficulty": {},
                "cost_quality_tradeoff": [],
            }

        def _best_for_category(cat: str) -> dict[str, Any]:
            c_rows = [r for r in valid_rows if r.task_category == cat]
            if not c_rows:
                return {"status": "insufficient_benchmark_data", "message": "Insufficient benchmark data"}
            grouped: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
            for r in c_rows:
                grouped[r.model_id].append(r)
            summaries = [_summarize_model_rows(mid, model_map.get(mid), mrows) for mid, mrows in grouped.items()]
            summaries.sort(
                key=lambda s: (
                    -(s["task_completion_rate"] or 0.0),
                    -(s["avg_test_pass_rate"] or 0.0),
                    s["avg_cost_per_success_usd"] if s["avg_cost_per_success_usd"] is not None else 9999.0,
                )
            )
            top = summaries[0]
            if (top["task_completion_rate"] or 0.0) == 0.0 and (top["avg_test_pass_rate"] or 0.0) == 0.0:
                return {
                    "status": "no_passing_model",
                    "message": "No passing solution observed yet",
                    "sample_count": sum(s["valid_runs"] for s in summaries),
                    "all_models": summaries,
                }
            return {
                "status": "ok",
                "model_id": top["model_id"],
                "display_name": top["display_name"],
                "completion_rate": top["task_completion_rate"],
                "avg_test_pass_rate": top["avg_test_pass_rate"],
                "avg_cost_per_success_usd": top["avg_cost_per_success_usd"],
                "sample_count": top["valid_runs"],
                "all_models": summaries,
            }

        by_model: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
        for r in rows:
            by_model[r.model_id].append(r)
        overall_summaries = [
            _summarize_model_rows(mid, model_map.get(mid), mrows)
            for mid, mrows in by_model.items()
        ]
        valid_summaries = [s for s in overall_summaries if s["valid_runs"] > 0]

        with_success = [s for s in valid_summaries if s["avg_cost_per_success_usd"] is not None]
        lowest_cost = (
            min(with_success, key=lambda s: (s["avg_cost_per_success_usd"], -(s["task_completion_rate"] or 0.0)))
            if with_success
            else {"status": "insufficient_benchmark_data", "message": "No successful benchmark completions recorded yet."}
        )
        highest_rel = max(
            valid_summaries,
            key=lambda s: (
                s["task_completion_rate"] or 0.0,
                s["consistency_rate"] if s["consistency_rate"] is not None else (s["task_completion_rate"] or 0.0),
                -(s["regression_rate"] or 0.0),
            ),
        )
        fastest = min(valid_summaries, key=lambda s: s["avg_duration_sec"] or 9999.0)

        # Performance by difficulty
        perf_by_diff: dict[str, list[dict[str, Any]]] = {}
        for diff in ("easy", "medium", "hard"):
            d_rows = [r for r in valid_rows if r.task_difficulty == diff]
            if not d_rows:
                perf_by_diff[diff] = []
                continue
            d_by_m: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
            for r in d_rows:
                d_by_m[r.model_id].append(r)
            perf_by_diff[diff] = [
                _summarize_model_rows(mid, model_map.get(mid), mrows)
                for mid, mrows in sorted(d_by_m.items())
            ]

        # Pareto frontier (cost vs completion rate)
        tradeoff = []
        for s in valid_summaries:
            c = s["avg_cost_per_attempt_usd"] or 0.0
            q = s["task_completion_rate"] or 0.0
            dominated = any(
                (o["model_id"] != s["model_id"])
                and ((o["avg_cost_per_attempt_usd"] or 0.0) <= c)
                and ((o["task_completion_rate"] or 0.0) >= q)
                and (
                    ((o["avg_cost_per_attempt_usd"] or 0.0) < c)
                    or ((o["task_completion_rate"] or 0.0) > q)
                )
                for o in valid_summaries
            )
            tradeoff.append(
                {
                    "model_id": s["model_id"],
                    "display_name": s["display_name"],
                    "provider": s["provider"],
                    "avg_cost_per_attempt_usd": c,
                    "avg_cost_per_success_usd": s["avg_cost_per_success_usd"],
                    "task_completion_rate": q,
                    "avg_test_pass_rate": s["avg_test_pass_rate"],
                    "avg_duration_sec": s["avg_duration_sec"],
                    "valid_runs": s["valid_runs"],
                    "pareto_optimal": not dominated,
                }
            )

        return {
            "total_runs": len(rows),
            "valid_runs": len(valid_rows),
            "infrastructure_failures": len(rows) - len(valid_rows),
            "includes_synthetic": include_synthetic and any(r.is_synthetic for r in rows),
            "best_by_category": {
                "bug_fix": _best_for_category("bug_fix"),
                "feature_extension": _best_for_category("feature_extension"),
                "edge_case_handling": _best_for_category("edge_case_handling"),
                "api_compatibility": _best_for_category("api_compatibility"),
            },
            "lowest_cost_per_success": lowest_cost,
            "highest_reliability": highest_rel,
            "fastest_model": fastest,
            "performance_by_difficulty": perf_by_diff,
            "cost_quality_tradeoff": tradeoff,
        }

    def estimate_success_probability(
        self,
        db: Session,
        model_id: str,
        task_category: str,
        complexity: str = "medium",
        tenant_id: str = "default",
        include_synthetic: bool = True,
    ) -> tuple[float, int, str]:
        """Return (posterior_success_prob, sample_count, evidence_source) for deterministic routing."""
        all_rows = [
            r
            for r in self._query_benchmark_rows(db, tenant_id=tenant_id, include_synthetic=include_synthetic)
            if r.model_id == model_id and _outcome_of(r) not in {"infrastructure_failure", "inconclusive"}
        ]
        cat_rows = [r for r in all_rows if r.task_category == task_category]

        if cat_rows:
            s = sum(1 for r in cat_rows if _outcome_of(r) == "correct")
            p = beta_posterior_mean(s, len(cat_rows))
            adj = {"low": 0.05, "medium": 0.0, "high": -0.07}.get(complexity, 0.0)
            return (
                round(min(0.98, max(0.05, p + adj)), 4),
                len(cat_rows),
                "category_benchmark_evidence",
            )

        if all_rows:
            s = sum(1 for r in all_rows if _outcome_of(r) == "correct")
            p = beta_posterior_mean(s, len(all_rows))
            adj = {"low": 0.05, "medium": 0.0, "high": -0.08}.get(complexity, 0.0)
            return (
                round(min(0.98, max(0.05, p + adj)), 4),
                len(all_rows),
                "overall_benchmark_evidence",
            )

        base_prior = {"low": 0.62, "medium": 0.50, "high": 0.38}.get(complexity, 0.50)
        return base_prior, 0, "uninformative_prior_no_benchmarks"
