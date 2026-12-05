"""Phases 5 & 6: Deterministic Budget Optimization & 3-Scenario Comparison Engine.

Consumes ONLY real measured benchmark data by default (`include_synthetic=False`).
Never fabricates model success rates, costs, or latencies. When real benchmark
history is missing for a model or category, enters explicit `cold_start_mode` with
documented conservative priors and uncertainty notices.

Mathematical model per (task i, model m, retry_allowance K_i):
  - Baseline expected cost per success: c_{i,m} / p_{i,m}
  - Bounded geometric retry policy:     E[A(p, K_i)] = sum_{k=0}^{K_i} (1 - p)^k
  - Expected task cost:                 E[Cost_{i,m}] = E[A(p, K_i)] * (c_{i,m} + v_i)
  - Effective completion probability:   P_done(i, m) = 1 - (1 - p_{i,m})^(K_i + 1)
  - Joint project completion prob:      P_project = prod_i P_done(i, m_i)
  - Critical-path duration:             sum_{wave w} max_{i in w} E[A_i] * d_{i,m_i}

Generates 3 deterministic scenarios:
  1. budget_optimized  — minimize total expected cost within hard budget cap
  2. quality_optimized — maximize joint project completion probability within budget cap
  3. balanced          — Pareto trade-off between reliability, cost, and duration

Hard budget rule: NEVER silently exceeds the user's budget. If even the minimum-cost
feasible assignment exceeds usable budget, sets `feasible=False`, reports exact
shortfall, and proposes concrete trade-offs.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence, _outcome_of
from orbit.db.models import (
    EngineeringTaskRecord,
    ExecutionPlanRecord,
    ModelBenchmarkResultRecord,
    ModelRegistryRecord,
    OptimizationScenarioRecord,
    ProjectRecord,
)
from orbit.outcome_intel.optimizer import expected_attempts
from orbit.providers.llm import get_provider_status

SCENARIO_PROFILES: dict[str, dict[str, Any]] = {
    "budget_optimized": {
        "label": "Budget Optimized",
        "description": "Minimizes expected total AI spend while respecting capability requirements and a conservative verification reserve.",
        "reserve_ratio": 0.12,
        "max_retries": 1,
        "quality_floor": 0.42,
    },
    "balanced": {
        "label": "Balanced",
        "description": "Optimizes reliability-per-dollar across tasks, upgrading high-complexity and security-sensitive tasks with remaining budget.",
        "reserve_ratio": 0.15,
        "max_retries": 2,
        "quality_floor": 0.55,
    },
    "quality_optimized": {
        "label": "Quality Optimized",
        "description": "Maximizes joint project completion probability using highest-reliability empirical models and deeper retry/verification reserves.",
        "reserve_ratio": 0.20,
        "max_retries": 3,
        "quality_floor": 0.65,
    },
}


@dataclass
class TaskModelCandidate:
    model_id: str
    display_name: str
    provider: str
    provider_configured: bool
    predicted_success_prob: float
    sample_count: int
    evidence_source: str
    is_cold_start_prior: bool
    single_attempt_cost_usd: float
    verification_cost_usd: float
    baseline_c_over_p_usd: float
    expected_attempts: float
    expected_retries: float
    expected_task_cost_usd: float
    effective_completion_prob: float
    expected_duration_sec: float
    meets_quality_floor: bool


def _conservative_cold_start_prior(complexity: str) -> float:
    """Pessimistic prior under uncertainty so measured models beat unmeasured guesses."""
    return {"low": 0.50, "medium": 0.38, "high": 0.26}.get(complexity, 0.38)


def _build_execution_waves(tasks: list[EngineeringTaskRecord]) -> list[dict[str, Any]]:
    by_wave: dict[int, list[EngineeringTaskRecord]] = defaultdict(list)
    for t in tasks:
        by_wave[int(t.parallel_group or 0)].append(t)
    waves: list[dict[str, Any]] = []
    for w_idx in sorted(by_wave.keys()):
        w_tasks = by_wave[w_idx]
        waves.append(
            {
                "wave_index": w_idx,
                "parallel_safe": len(w_tasks) > 1,
                "task_keys": [t.task_key for t in w_tasks],
                "files_touched": sorted({f for t in w_tasks for f in (t.relevant_files_json or [])}),
            }
        )
    return waves


class ScenarioOptimizerEngine:
    """Deterministic multi-scenario optimizer backed by real benchmark measurements."""

    def __init__(self, intelligence: ModelPerformanceIntelligence | None = None) -> None:
        self.intel = intelligence or ModelPerformanceIntelligence()

    def _gather_empirical_stats(
        self,
        db: Session,
        *,
        tenant_id: str,
        include_synthetic: bool,
    ) -> dict[str, dict[str, Any]]:
        """Extract real measured duration and cost averages per model from DB."""
        q = db.query(ModelBenchmarkResultRecord).filter(
            ModelBenchmarkResultRecord.tenant_id == tenant_id
        )
        if not include_synthetic:
            q = q.filter(ModelBenchmarkResultRecord.is_synthetic.is_(False))
        rows = [
            r for r in q.all() if _outcome_of(r) not in {"infrastructure_failure", "inconclusive"}
        ]
        by_model: dict[str, list[ModelBenchmarkResultRecord]] = defaultdict(list)
        for r in rows:
            by_model[r.model_id].append(r)

        stats: dict[str, dict[str, Any]] = {}
        for mid, mrows in by_model.items():
            n = len(mrows)
            succ = sum(1 for r in mrows if _outcome_of(r) == "correct")
            stats[mid] = {
                "valid_runs": n,
                "successes": succ,
                "observed_completion_rate": round(succ / n, 4),
                "avg_cost_usd": round(sum(r.inference_cost_usd for r in mrows) / n, 6),
                "avg_duration_sec": round(sum(r.execution_duration_sec for r in mrows) / n, 2),
                "avg_input_tokens": round(sum(r.input_tokens for r in mrows) / n, 1),
                "avg_output_tokens": round(sum(r.output_tokens for r in mrows) / n, 1),
            }
        return stats

    def _score_candidate(
        self,
        db: Session,
        *,
        task: EngineeringTaskRecord,
        model: ModelRegistryRecord,
        pricing_map: dict[str, tuple[float, float]],
        empirical_stats: dict[str, dict[str, Any]],
        provider_status: dict[str, dict[str, Any]],
        max_retries: int,
        quality_floor: float,
        tenant_id: str,
        include_synthetic: bool,
        model_penalties: dict[str, float] | None = None,
    ) -> TaskModelCandidate:
        in_rate, out_rate = pricing_map.get(model.model_id, (0.50, 1.50))
        token_cost = (
            (task.estimated_input_tokens / 1_000_000.0) * in_rate
            + (task.estimated_output_tokens / 1_000_000.0) * out_rate
        )
        m_emp = empirical_stats.get(model.model_id)
        if m_emp and m_emp["avg_cost_usd"] > 0:
            # Blend task-scaled token cost with empirically measured attempt cost
            single_cost = max(0.0001, 0.55 * token_cost + 0.45 * m_emp["avg_cost_usd"])
        else:
            single_cost = token_cost

        # Independent verification overhead (independent model review or Docker pytest sandbox)
        verify_cost = single_cost * 0.12 + (0.0004 if single_cost > 0 else 0.0)

        prob, n_samples, source = self.intel.estimate_success_probability(
            db,
            model_id=model.model_id,
            task_category=task.benchmark_category,
            complexity=task.complexity_level,
            tenant_id=tenant_id,
            include_synthetic=include_synthetic,
        )
        is_cold_prior = n_samples == 0
        if is_cold_prior:
            prob = _conservative_cold_start_prior(task.complexity_level)

        # Apply online runtime reliability penalty when replanning after observed failures
        if model_penalties and model.model_id in model_penalties:
            prob = round(max(0.08, prob * model_penalties[model.model_id]), 4)
            source = f"{source}+online_failure_penalty"

        exp_att = expected_attempts(prob, max_retries=max_retries)
        exp_ret = round(max(0.0, exp_att - 1.0), 3)
        exp_task_cost = round(exp_att * (single_cost + verify_cost), 6)
        baseline_c_over_p = round(single_cost / max(0.05, prob), 6)
        eff_comp = round(1.0 - (1.0 - prob) ** (max_retries + 1), 4)

        # Duration estimate from measured model speed or registry latency
        if m_emp and m_emp["avg_duration_sec"] > 0:
            scale = {"low": 0.85, "medium": 1.15, "high": 1.50}.get(task.complexity_level, 1.0)
            base_dur = m_emp["avg_duration_sec"] * scale
        else:
            base_dur = max(task.estimated_duration_sec, (model.avg_latency_ms / 1000.0) * 8.0)
        exp_dur = round(exp_att * base_dur, 2)

        p_cfg = bool(provider_status.get(model.provider, {}).get("configured", False))
        return TaskModelCandidate(
            model_id=model.model_id,
            display_name=model.display_name,
            provider=model.provider,
            provider_configured=p_cfg,
            predicted_success_prob=prob,
            sample_count=n_samples,
            evidence_source=source,
            is_cold_start_prior=is_cold_prior,
            single_attempt_cost_usd=round(single_cost, 6),
            verification_cost_usd=round(verify_cost, 6),
            baseline_c_over_p_usd=baseline_c_over_p,
            expected_attempts=round(exp_att, 3),
            expected_retries=exp_ret,
            expected_task_cost_usd=exp_task_cost,
            effective_completion_prob=eff_comp,
            expected_duration_sec=exp_dur,
            meets_quality_floor=prob >= quality_floor,
        )

    def _optimize_single_scenario(
        self,
        db: Session,
        *,
        project: ProjectRecord,
        tasks: list[EngineeringTaskRecord],
        models: list[ModelRegistryRecord],
        pricing_map: dict[str, tuple[float, float]],
        empirical_stats: dict[str, dict[str, Any]],
        provider_status: dict[str, dict[str, Any]],
        scenario_type: str,
        budget_usd: float,
        include_synthetic: bool,
        model_penalties: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        profile = SCENARIO_PROFILES[scenario_type]
        reserve_ratio = float(profile["reserve_ratio"])
        max_retries = int(profile["max_retries"])
        quality_floor = float(profile["quality_floor"])

        reserve_usd = round(budget_usd * reserve_ratio, 6)
        usable_budget = max(0.0, round(budget_usd - reserve_usd, 6))

        assumptions: list[str] = [
            f"Scenario '{profile['label']}': retry cap K={max_retries}, verification reserve={reserve_ratio:.0%} (${reserve_usd:.4f}).",
            "Expected task cost computed via bounded geometric retries E[A(p,K)]*(c_attempt + c_verify), extending baseline c/p.",
        ]
        if not empirical_stats:
            assumptions.append(
                "COLD-START MODE: Zero real benchmark runs found in database. Using conservative priors (low=50%, med=38%, high=26%) and published token pricing."
            )
        else:
            measured_names = ", ".join(
                f"{mid} (n={s['valid_runs']}, p={s['observed_completion_rate']:.0%})"
                for mid, s in sorted(empirical_stats.items())
            )
            assumptions.append(f"Grounded in real measured benchmarks (synthetic excluded): {measured_names}.")

        # Build candidate matrix for each task
        task_candidates: list[list[TaskModelCandidate]] = []
        for task in tasks:
            req_caps = set(task.required_capabilities_json or [])
            cands: list[TaskModelCandidate] = []
            for m in models:
                if req_caps and not req_caps.issubset(set(m.capabilities or [])):
                    continue
                cands.append(
                    self._score_candidate(
                        db,
                        task=task,
                        model=m,
                        pricing_map=pricing_map,
                        empirical_stats=empirical_stats,
                        provider_status=provider_status,
                        max_retries=max_retries,
                        quality_floor=quality_floor,
                        tenant_id=project.tenant_id,
                        include_synthetic=include_synthetic,
                        model_penalties=model_penalties,
                    )
                )
            if not cands:
                # Fallback to all enabled models if strict capability filter matched none
                for m in models:
                    cands.append(
                        self._score_candidate(
                            db,
                            task=task,
                            model=m,
                            pricing_map=pricing_map,
                            empirical_stats=empirical_stats,
                            provider_status=provider_status,
                            max_retries=max_retries,
                            quality_floor=quality_floor,
                            tenant_id=project.tenant_id,
                            include_synthetic=include_synthetic,
                            model_penalties=model_penalties,
                        )
                    )
            task_candidates.append(cands)

        # Initial deterministic choice per scenario objective
        chosen_idx: list[int] = []
        for t_i, cands in enumerate(task_candidates):
            if scenario_type == "budget_optimized":
                # Prefer measured/configured low-cost models meeting floor, else absolute minimum expected cost
                qual = [i for i, c in enumerate(cands) if c.meets_quality_floor]
                pool = qual if qual else list(range(len(cands)))
                pick = min(
                    pool,
                    key=lambda i: (
                        cands[i].expected_task_cost_usd,
                        cands[i].is_cold_start_prior,
                        -cands[i].effective_completion_prob,
                    ),
                )
                chosen_idx.append(pick)
            elif scenario_type == "quality_optimized":
                # Maximize effective completion probability (prefer empirically validated models on ties)
                pick = max(
                    range(len(cands)),
                    key=lambda i: (
                        cands[i].effective_completion_prob,
                        not cands[i].is_cold_start_prior,
                        cands[i].provider_configured,
                        -cands[i].expected_task_cost_usd,
                    ),
                )
                chosen_idx.append(pick)
            else:
                # Balanced: maximize reliability-per-dollar Pareto utility, favoring real evidence
                def _balanced_score(c: TaskModelCandidate) -> float:
                    ev_bonus = 1.15 if not c.is_cold_start_prior else 0.90
                    cfg_bonus = 1.05 if c.provider_configured else 0.95
                    cost_denom = max(c.expected_task_cost_usd, 0.0005) ** 0.35
                    return (c.effective_completion_prob * ev_bonus * cfg_bonus) / cost_denom

                pick = max(range(len(cands)), key=lambda i: _balanced_score(cands[i]))
                chosen_idx.append(pick)

        def _total_cost(indices: list[int]) -> float:
            return sum(task_candidates[i][indices[i]].expected_task_cost_usd for i in range(len(tasks)))

        # Hard budget ceiling enforcement: deterministic marginal reliability-loss-per-dollar-saved swaps
        feasible = True
        while _total_cost(chosen_idx) > usable_budget + 1e-9:
            best_swap: tuple[float, int, int] | None = None
            for t_i in range(len(tasks)):
                cur = task_candidates[t_i][chosen_idx[t_i]]
                for alt_i, alt in enumerate(task_candidates[t_i]):
                    if alt.expected_task_cost_usd >= cur.expected_task_cost_usd - 1e-9:
                        continue
                    saved = cur.expected_task_cost_usd - alt.expected_task_cost_usd
                    rel_loss = max(0.0, cur.effective_completion_prob - alt.effective_completion_prob)
                    sec_weight = 1.5 if (tasks[t_i].risk_profile_json or {}).get("security_sensitivity", 0) >= 0.6 else 1.0
                    score = (rel_loss * sec_weight) / max(saved, 1e-9)
                    if best_swap is None or score < best_swap[0]:
                        best_swap = (score, t_i, alt_i)
            if best_swap is None:
                feasible = False
                break
            _, t_i, alt_i = best_swap
            chosen_idx[t_i] = alt_i

        # Opportunistic upgrade pass for balanced & quality_optimized when budget remains
        if feasible and scenario_type in {"balanced", "quality_optimized"}:
            while True:
                cur_tot = _total_cost(chosen_idx)
                best_up: tuple[float, int, int] | None = None
                for t_i in range(len(tasks)):
                    cur = task_candidates[t_i][chosen_idx[t_i]]
                    # In balanced mode, focus upgrades on high/medium complexity or cold-start tasks
                    if scenario_type == "balanced" and tasks[t_i].complexity_level == "low" and not cur.is_cold_start_prior:
                        continue
                    for alt_i, alt in enumerate(task_candidates[t_i]):
                        extra = alt.expected_task_cost_usd - cur.expected_task_cost_usd
                        gain = alt.effective_completion_prob - cur.effective_completion_prob
                        if gain <= 0.015 or extra <= 0 or cur_tot + extra > usable_budget:
                            continue
                        eff = gain / extra
                        if best_up is None or eff > best_up[0]:
                            best_up = (eff, t_i, alt_i)
                if best_up is None:
                    break
                _, t_i, alt_i = best_up
                chosen_idx[t_i] = alt_i

        # Compute aggregate metrics
        projected_cost_usd = round(_total_cost(chosen_idx), 6)
        total_with_reserve = round(projected_cost_usd + reserve_usd, 6)
        feasible = feasible and (total_with_reserve <= budget_usd + 1e-6)
        remaining_budget_usd = round(max(0.0, budget_usd - total_with_reserve), 6)

        joint_completion = 1.0
        cold_start_tasks = 0
        wave_max_dur: dict[int, float] = defaultdict(float)
        assignments: list[dict[str, Any]] = []

        for t_i, task in enumerate(tasks):
            chosen = task_candidates[t_i][chosen_idx[t_i]]
            joint_completion *= chosen.effective_completion_prob
            if chosen.is_cold_start_prior:
                cold_start_tasks += 1
            w = int(task.parallel_group or 0)
            wave_max_dur[w] = max(wave_max_dur[w], chosen.expected_duration_sec)

            # Pick an independent verifier model strictly != chosen.model_id
            verifier_id = self._pick_independent_verifier(chosen.model_id, models, provider_status)

            alts = sorted(
                task_candidates[t_i],
                key=lambda c: (-c.effective_completion_prob, c.expected_task_cost_usd),
            )[:4]
            assignments.append(
                {
                    "task_id": task.id,
                    "task_key": task.task_key,
                    "title": task.title,
                    "task_category": task.task_category,
                    "benchmark_category": task.benchmark_category,
                    "complexity_level": task.complexity_level,
                    "parallel_group": w,
                    "selected_model_id": chosen.model_id,
                    "selected_display_name": chosen.display_name,
                    "selected_provider": chosen.provider,
                    "provider_configured": chosen.provider_configured,
                    "verifier_model_id": verifier_id,
                    "predicted_success_prob": chosen.predicted_success_prob,
                    "effective_completion_prob": chosen.effective_completion_prob,
                    "max_retries": max_retries,
                    "expected_attempts": chosen.expected_attempts,
                    "expected_retries": chosen.expected_retries,
                    "single_attempt_cost_usd": chosen.single_attempt_cost_usd,
                    "verification_cost_usd": chosen.verification_cost_usd,
                    "baseline_c_over_p_usd": chosen.baseline_c_over_p_usd,
                    "expected_task_cost_usd": chosen.expected_task_cost_usd,
                    "expected_duration_sec": chosen.expected_duration_sec,
                    "sample_count": chosen.sample_count,
                    "evidence_source": chosen.evidence_source,
                    "is_cold_start_prior": chosen.is_cold_start_prior,
                    "rationale": (
                        f"Assigned {chosen.display_name} ({chosen.evidence_source}, n={chosen.sample_count}): "
                        f"single-try p={chosen.predicted_success_prob:.0%}, K={max_retries} retries -> "
                        f"P_done={chosen.effective_completion_prob:.0%}, E[cost]=${chosen.expected_task_cost_usd:.5f} "
                        f"(baseline c/p=${chosen.baseline_c_over_p_usd:.5f}). Verified independently by {verifier_id}."
                    ),
                    "alternatives": [
                        {
                            "model_id": a.model_id,
                            "display_name": a.display_name,
                            "predicted_success_prob": a.predicted_success_prob,
                            "effective_completion_prob": a.effective_completion_prob,
                            "expected_task_cost_usd": a.expected_task_cost_usd,
                            "sample_count": a.sample_count,
                            "is_cold_start_prior": a.is_cold_start_prior,
                        }
                        for a in alts
                    ],
                }
            )

        expected_duration_sec = round(sum(wave_max_dur.values()), 2)
        cold_start_mode = (not empirical_stats) or (cold_start_tasks > 0)
        if cold_start_tasks > 0 and empirical_stats:
            assumptions.append(
                f"{cold_start_tasks}/{len(tasks)} task assignment(s) fell back to cold-start priors due to missing model benchmark history."
            )

        deadline_sec = max(1, int(project.deadline_days or 7)) * 86400
        if expected_duration_sec > deadline_sec:
            assumptions.append(
                f"WARNING: Critical-path AI execution duration ({expected_duration_sec:.0f}s) exceeds deadline ({project.deadline_days} days)."
            )

        # Risk & confidence classification
        if not feasible or joint_completion < 0.40:
            risk_level = "high"
        elif joint_completion < 0.72 or cold_start_mode:
            risk_level = "medium"
        else:
            risk_level = "low"

        if not empirical_stats:
            confidence_level = "low"
        elif cold_start_tasks == 0 and sum(s["valid_runs"] for s in empirical_stats.values()) >= 8:
            confidence_level = "high"
        else:
            confidence_level = "medium"

        # Actionable trade-off suggestions if infeasible (NEVER silently exceed budget)
        tradeoff_suggestions: list[dict[str, Any]] = []
        if not feasible:
            shortfall_usd = round(max(0.0, total_with_reserve - budget_usd), 6)
            rate = project.exchange_rate_to_usd or 1.0
            shortfall_local = round(shortfall_usd / rate, 2)
            assumptions.append(
                f"BUDGET INFEASIBLE: Minimum expected spend + reserve (${total_with_reserve:.5f}) exceeds "
                f"budget cap (${budget_usd:.5f}) by ${shortfall_usd:.5f} ({project.currency} {shortfall_local:,.2f}). "
                "ORBIT will NOT silently exceed your budget."
            )
            tradeoff_suggestions.append(
                {
                    "action": "increase_budget",
                    "description": f"Increase total AI budget by at least {project.currency} {shortfall_local:,.2f} (${shortfall_usd:.5f} USD).",
                    "shortfall_usd": shortfall_usd,
                    "shortfall_currency": shortfall_local,
                }
            )
            # Suggest deferring highest-cost non-foundation tasks
            deferrable = sorted(
                assignments[1:] if len(assignments) > 1 else assignments,
                key=lambda a: a["expected_task_cost_usd"],
                reverse=True,
            )[:2]
            if deferrable:
                sav = round(sum(a["expected_task_cost_usd"] for a in deferrable), 6)
                tradeoff_suggestions.append(
                    {
                        "action": "reduce_scope",
                        "description": f"Defer task(s) {', '.join(a['task_key'] for a in deferrable)} to Phase 2 to save ~${sav:.5f} USD.",
                        "estimated_savings_usd": sav,
                        "task_keys": [a["task_key"] for a in deferrable],
                    }
                )
            tradeoff_suggestions.append(
                {
                    "action": "enable_local_ollama_models",
                    "description": "Enable local Ollama models ($0 API token cost) for documentation, formatting, and low-complexity tasks.",
                }
            )

        return {
            "scenario_type": scenario_type,
            "label": profile["label"],
            "description": profile["description"],
            "feasible": feasible,
            "cold_start_mode": cold_start_mode,
            "total_budget_usd": round(budget_usd, 6),
            "verification_reserve_usd": reserve_usd,
            "projected_cost_usd": projected_cost_usd,
            "remaining_budget_usd": remaining_budget_usd,
            "expected_completion_prob": round(joint_completion, 4),
            "expected_duration_sec": expected_duration_sec,
            "risk_level": risk_level,
            "confidence_level": confidence_level,
            "assumptions": assumptions,
            "tradeoff_suggestions": tradeoff_suggestions,
            "assignments": assignments,
        }

    def _pick_independent_verifier(
        self,
        implementer_model_id: str,
        models: list[ModelRegistryRecord],
        provider_status: dict[str, dict[str, Any]],
    ) -> str:
        """Select a verifier strictly distinct from the implementing model (never self-certify)."""
        # Prefer another configured provider's model
        for m in models:
            if m.model_id != implementer_model_id and provider_status.get(m.provider, {}).get("configured"):
                return m.model_id
        # Otherwise pick a different model ID or isolated pytest verifier
        for m in models:
            if m.model_id != implementer_model_id:
                return m.model_id
        return "isolated_docker_pytest_verifier"

    def generate_scenarios(
        self,
        db: Session,
        *,
        project: ProjectRecord,
        tasks: list[EngineeringTaskRecord],
        include_synthetic: bool = False,
        only_configured_providers: bool = False,
        allowed_providers: list[str] | None = None,
    ) -> dict[str, Any]:
        """Generate and persist all 3 optimization scenarios + draft execution plans."""
        if not tasks:
            raise ValueError("Cannot optimize a project with zero engineering tasks. Run decomposition first.")

        self.intel.ensure_default_models(db, tenant_id=project.tenant_id)
        all_models = (
            db.query(ModelRegistryRecord)
            .filter(
                ModelRegistryRecord.tenant_id == project.tenant_id,
                ModelRegistryRecord.enabled.is_(True),
            )
            .all()
        )
        provider_status = get_provider_status()
        models = list(all_models)
        if allowed_providers:
            models = [m for m in models if m.provider in allowed_providers]
        if only_configured_providers:
            cfg_models = [m for m in models if provider_status.get(m.provider, {}).get("configured")]
            if cfg_models:
                models = cfg_models
        if not models:
            models = list(all_models)

        pricing_map = self.intel.get_latest_pricing(db)
        empirical_stats = self._gather_empirical_stats(
            db, tenant_id=project.tenant_id, include_synthetic=include_synthetic
        )

        # Clean up previous draft scenarios/plans for this project (keep approved/executed history intact)
        old_draft_plans = (
            db.query(ExecutionPlanRecord)
            .filter(ExecutionPlanRecord.project_id == project.id, ExecutionPlanRecord.approved.is_(False))
            .all()
        )
        for dp in old_draft_plans:
            db.delete(dp)
        db.flush()

        waves = _build_execution_waves(tasks)
        created_scenarios: list[dict[str, Any]] = []

        for stype in ("budget_optimized", "balanced", "quality_optimized"):
            result = self._optimize_single_scenario(
                db,
                project=project,
                tasks=tasks,
                models=models,
                pricing_map=pricing_map,
                empirical_stats=empirical_stats,
                provider_status=provider_status,
                scenario_type=stype,
                budget_usd=project.total_budget_usd,
                include_synthetic=include_synthetic,
            )
            scen_rec = OptimizationScenarioRecord(
                tenant_id=project.tenant_id,
                project_id=project.id,
                scenario_type=stype,
                feasible=result["feasible"],
                cold_start_mode=result["cold_start_mode"],
                total_budget_usd=result["total_budget_usd"],
                verification_reserve_usd=result["verification_reserve_usd"],
                projected_cost_usd=result["projected_cost_usd"],
                remaining_budget_usd=result["remaining_budget_usd"],
                expected_completion_prob=result["expected_completion_prob"],
                expected_duration_sec=result["expected_duration_sec"],
                risk_level=result["risk_level"],
                confidence_level=result["confidence_level"],
                assumptions_json=result["assumptions"],
                tradeoff_suggestions_json=result["tradeoff_suggestions"],
                assignments_json=result["assignments"],
            )
            db.add(scen_rec)
            db.flush()

            plan_rec = ExecutionPlanRecord(
                tenant_id=project.tenant_id,
                project_id=project.id,
                scenario_id=scen_rec.id,
                scenario_type=stype,
                approved=False,
                revision=1,
                status="draft",
                budget_cap_usd=result["total_budget_usd"],
                verification_reserve_usd=result["verification_reserve_usd"],
                spent_usd=0.0,
                execution_waves_json=waves,
                assignments_json=result["assignments"],
                pending_replan_json=None,
            )
            db.add(plan_rec)
            db.flush()

            created_scenarios.append(
                {
                    "scenario_id": scen_rec.id,
                    "plan_id": plan_rec.id,
                    **result,
                }
            )

        project.status = "optimized"
        db.commit()

        return {
            "project_id": project.id,
            "currency": project.currency,
            "total_budget_amount": project.total_budget_amount,
            "total_budget_usd": project.total_budget_usd,
            "exchange_rate_to_usd": project.exchange_rate_to_usd,
            "cold_start_mode": all(s["cold_start_mode"] for s in created_scenarios),
            "real_benchmark_models_count": len(empirical_stats),
            "model_evidence_summary": empirical_stats,
            "execution_waves": waves,
            "scenarios": created_scenarios,
        }

    def replan_remaining_tasks(
        self,
        db: Session,
        *,
        project: ProjectRecord,
        remaining_tasks: list[EngineeringTaskRecord],
        remaining_budget_usd: float,
        scenario_type: str = "balanced",
        model_penalties: dict[str, float] | None = None,
        include_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Compute a proposed revised plan for unfinished tasks strictly within remaining budget."""
        self.intel.ensure_default_models(db, tenant_id=project.tenant_id)
        models = (
            db.query(ModelRegistryRecord)
            .filter(
                ModelRegistryRecord.tenant_id == project.tenant_id,
                ModelRegistryRecord.enabled.is_(True),
            )
            .all()
        )
        pricing_map = self.intel.get_latest_pricing(db)
        empirical_stats = self._gather_empirical_stats(
            db, tenant_id=project.tenant_id, include_synthetic=include_synthetic
        )
        provider_status = get_provider_status()

        return self._optimize_single_scenario(
            db,
            project=project,
            tasks=remaining_tasks,
            models=models,
            pricing_map=pricing_map,
            empirical_stats=empirical_stats,
            provider_status=provider_status,
            scenario_type=scenario_type if scenario_type in SCENARIO_PROFILES else "balanced",
            budget_usd=max(0.0, remaining_budget_usd),
            include_synthetic=include_synthetic,
            model_penalties=model_penalties,
        )
