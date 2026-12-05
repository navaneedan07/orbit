"""Phases 3 & 4: Requirements Decomposition Engine & Evidence-Based Task Intelligence Estimator.

Converts project requirements and Project Intelligence Reports into a validated,
dependency-aware engineering task DAG across 8 supported task types:
- feature_development
- bug_fixing
- refactoring
- testing
- documentation
- security_improvements
- performance_optimization
- integration_work

Detects circular dependencies, rejects invalid task references, prevents concurrent edits
to overlapping files in the same parallel wave, and estimates task complexity & risk from
repository evidence + real measured benchmark variance (never LLM self-reporting alone).
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence, _outcome_of
from orbit.db.models import (
    EngineeringTaskRecord,
    ModelBenchmarkResultRecord,
    ProjectAnalysisRecord,
    ProjectRecord,
    ProjectRequirementRecord,
)

SUPPORTED_TASK_TYPES = (
    "feature_development",
    "bug_fixing",
    "refactoring",
    "testing",
    "documentation",
    "security_improvements",
    "performance_optimization",
    "integration_work",
)

# Map the 8 engineering task types onto verified ORBIT benchmark categories
TASK_TYPE_TO_BENCHMARK_CATEGORY: dict[str, str] = {
    "feature_development": "feature_extension",
    "bug_fixing": "bug_fix",
    "refactoring": "refactoring_with_constraints",
    "testing": "edge_case_handling",
    "documentation": "api_compatibility",
    "security_improvements": "api_compatibility",
    "performance_optimization": "performance_optimization",
    "integration_work": "feature_extension",
}

TASK_TYPE_CAPABILITIES: dict[str, list[str]] = {
    "feature_development": ["coding", "testing"],
    "bug_fixing": ["debugging", "coding", "testing"],
    "refactoring": ["refactoring", "coding", "testing"],
    "testing": ["testing", "coding"],
    "documentation": ["documentation", "coding"],
    "security_improvements": ["coding", "debugging", "testing"],
    "performance_optimization": ["coding", "debugging", "refactoring"],
    "integration_work": ["coding", "testing"],
}


class CircularDependencyError(ValueError):
    """Raised when the task dependency graph contains a cycle."""

    def __init__(self, message: str, cycle_path: list[str]) -> None:
        super().__init__(message)
        self.cycle_path = cycle_path


class InvalidDependencyError(ValueError):
    """Raised when a task depends on an unknown or self-referencing task key."""


def _find_cycle_path(adj: dict[str, list[str]], nodes: list[str]) -> list[str]:
    """Return one explicit cycle path [a, b, ..., a] for actionable diagnostics."""
    state: dict[str, int] = {n: 0 for n in nodes}  # 0=unvisited, 1=visiting, 2=visited
    stack: list[str] = []

    def _dfs(u: str) -> list[str] | None:
        state[u] = 1
        stack.append(u)
        for v in adj.get(u, []):
            if state.get(v, 0) == 1:
                idx = stack.index(v)
                return stack[idx:] + [v]
            if state.get(v, 0) == 0:
                found = _dfs(v)
                if found:
                    return found
        stack.pop()
        state[u] = 2
        return None

    for n in nodes:
        if state[n] == 0:
            found = _dfs(n)
            if found:
                return found
    return []


def validate_and_schedule_dag(tasks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[list[str]]]:
    """Validate DAG acyclicity & references and assign conflict-free parallel waves.

    Two tasks are placed in the same parallel_group ONLY if:
    1. Neither depends on the other (directly or transitively), AND
    2. Their `relevant_files` sets are disjoint (preventing concurrent patch conflicts).
    """
    if not tasks:
        return [], []

    keys = [str(t["task_key"]).strip() for t in tasks]
    if len(set(keys)) != len(keys):
        raise InvalidDependencyError("Duplicate task_key values detected in task graph.")
    key_set = set(keys)
    by_key = {str(t["task_key"]).strip(): t for t in tasks}

    in_degree: dict[str, int] = {k: 0 for k in keys}
    dependents: dict[str, list[str]] = defaultdict(list)

    for t in tasks:
        k = str(t["task_key"]).strip()
        deps = [str(d).strip() for d in (t.get("dependencies") or []) if str(d).strip()]
        t["dependencies"] = deps
        for d in deps:
            if d == k:
                raise CircularDependencyError(f"Task '{k}' cannot depend on itself.", [k, k])
            if d not in key_set:
                raise InvalidDependencyError(f"Task '{k}' references unknown dependency '{d}'.")
            dependents[d].append(k)
            in_degree[k] += 1

    # Kahn's topological sort for cycle detection + earliest dependency wave
    queue: deque[str] = deque([k for k in keys if in_degree[k] == 0])
    topo_order: list[str] = []
    earliest_wave: dict[str, int] = {k: 0 for k in keys}

    while queue:
        u = queue.popleft()
        topo_order.append(u)
        for v in dependents[u]:
            earliest_wave[v] = max(earliest_wave[v], earliest_wave[u] + 1)
            in_degree[v] -= 1
            if in_degree[v] == 0:
                queue.append(v)

    if len(topo_order) != len(keys):
        cycle = _find_cycle_path(dependents, keys)
        raise CircularDependencyError(
            f"Circular dependency detected in task graph: {' -> '.join(cycle)}",
            cycle_path=cycle,
        )

    # Assign final parallel_group respecting BOTH dependency wave AND file-conflict isolation
    wave_files: dict[int, set[str]] = defaultdict(set)
    wave_tasks: dict[int, list[str]] = defaultdict(list)
    assigned_wave: dict[str, int] = {}

    for k in topo_order:
        t = by_key[k]
        min_wave = 0
        for d in t.get("dependencies", []):
            min_wave = max(min_wave, assigned_wave[d] + 1)
        rel_files = {str(f).strip() for f in (t.get("relevant_files") or []) if str(f).strip()}

        w = min_wave
        while rel_files and (rel_files & wave_files[w]):
            w += 1
        assigned_wave[k] = w
        wave_files[w].update(rel_files)
        wave_tasks[w].append(k)
        t["parallel_group"] = w

    waves = [wave_tasks[w] for w in sorted(wave_tasks.keys())]
    ordered_tasks = [by_key[k] for k in topo_order]
    return ordered_tasks, waves


def _classify_task_type(title: str, description: str) -> str:
    text = f"{title} {description}".lower()
    if any(k in text for k in ("security", "auth", "rbac", "oauth", "jwt", "xss", "csrf", "encrypt", "secret", "vulnerability")):
        return "security_improvements"
    if any(k in text for k in ("payment", "stripe", "razorpay", "webhook", "third-party", "external api", "integrat", "email service")):
        return "integration_work"
    if any(k in text for k in ("bug", "fix", "crash", "broken", "defect", "regression", "error handling")):
        return "bug_fixing"
    if any(k in text for k in ("refactor", "cleanup", "decouple", "modular", "tech debt", "migrate")):
        return "refactoring"
    if any(k in text for k in ("performance", "cache", "redis", "latency", "optimize", "index", "scale")):
        return "performance_optimization"
    if any(k in text for k in ("test", "pytest", "e2e", "coverage", "qa", "verification")):
        return "testing"
    if any(k in text for k in ("doc", "readme", "openapi", "swagger", "runbook", "guide")):
        return "documentation"
    return "feature_development"


def _infer_relevant_files(
    task_key: str,
    task_category: str,
    title: str,
    analysis: ProjectAnalysisRecord | None,
) -> list[str]:
    """Ground task file targets in analyzed repo modules when available, else clean module paths."""
    modules = list((analysis.important_modules_json or []) if analysis else [])
    if modules:
        title_words = {
            w.lower()
            for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", title)
            if w.lower() not in {"implement", "update", "build", "create", "add", "with"}
        }
        matched = [
            m["path"]
            for m in modules
            if any(w in m["path"].lower() or w in " ".join(m.get("key_symbols", [])).lower() for w in title_words)
        ]
        if matched:
            return matched[:3]
        # Deterministic slice so unrelated tasks don't unnecessarily collide on file 0
        idx = abs(hash(task_key)) % len(modules)
        return [modules[idx]["path"]]

    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:28] or task_key.lower()
    if task_category == "testing":
        return [f"tests/test_{slug}.py"]
    if task_category == "documentation":
        return [f"docs/{slug}.md"]
    if task_category == "security_improvements":
        return [f"backend/app/security/{slug}.py", f"tests/test_{slug}_security.py"]
    if task_category == "integration_work":
        return [f"backend/app/integrations/{slug}.py", f"tests/test_{slug}_integration.py"]
    if task_category == "performance_optimization":
        return [f"backend/app/performance/{slug}.py"]
    return [f"backend/app/modules/{slug}.py", f"tests/test_{slug}.py"]


class TaskIntelligenceEstimator:
    """Phase 4: Evidence-based complexity, risk, token, and duration estimator.

    Uses repository analysis metrics + actual measured benchmark history (never LLM
    self-reporting alone) and records explicit evidence and confidence levels.
    """

    def __init__(self, intel: ModelPerformanceIntelligence | None = None) -> None:
        self.intel = intel or ModelPerformanceIntelligence()

    def estimate_task(
        self,
        db: Session,
        *,
        task: dict[str, Any],
        analysis: ProjectAnalysisRecord | None,
        all_tasks_count: int,
        dependents_count: int,
        tenant_id: str = "default",
    ) -> dict[str, Any]:
        """Compute risk_profile, complexity_score, complexity_level, difficulty, tokens, duration."""
        text = f"{task.get('title', '')} {task.get('description', '')}".lower()
        cat = str(task.get("task_category", "feature_development"))
        bench_cat = TASK_TYPE_TO_BENCHMARK_CATEGORY.get(cat, "feature_extension")
        rel_files = list(task.get("relevant_files") or [])
        deps = list(task.get("dependencies") or [])

        evidence: list[str] = []

        # 1. Codebase complexity from repository AST / LOC evidence
        modules = {m["path"]: m for m in ((analysis.important_modules_json or []) if analysis else []) if "path" in m}
        matched_mods = [modules[f] for f in rel_files if f in modules]
        if matched_mods:
            avg_cc = sum(m.get("max_complexity", 5) for m in matched_mods) / len(matched_mods)
            avg_loc = sum(m.get("loc", 150) for m in matched_mods) / len(matched_mods)
            codebase_complexity = round(min(1.0, 0.25 + (avg_cc / 40.0) * 0.45 + (avg_loc / 1200.0) * 0.30), 3)
            evidence.append(
                f"Static repo analysis on {len(matched_mods)} file(s): avg max cyclomatic complexity={avg_cc:.1f}, avg LOC={avg_loc:.0f}."
            )
        else:
            codebase_complexity = 0.45 if cat in {"feature_development", "integration_work", "refactoring"} else 0.30
            evidence.append("Greenfield or unindexed target module; baseline structural complexity applied.")

        # 2. Affected file count
        affected_file_count = max(1, len(rel_files))

        # 3. Dependency complexity (fan-in + fan-out in DAG)
        dep_complexity = round(min(1.0, (len(deps) * 0.18) + (dependents_count * 0.15)), 3)
        if deps or dependents_count:
            evidence.append(f"DAG coupling: {len(deps)} upstream dep(s), {dependents_count} downstream dependent(s).")

        # 4. Security sensitivity
        sec_keywords = ("auth", "jwt", "oauth", "rbac", "payment", "stripe", "razorpay", "billing", "password", "secret", "encrypt", "sql", "security", "webhook")
        sec_hits = [kw for kw in sec_keywords if kw in text]
        security_sensitivity = round(
            min(1.0, (0.65 if cat == "security_improvements" else 0.15) + 0.12 * len(sec_hits)),
            3,
        )
        if sec_hits:
            evidence.append(f"Security-sensitive domain terms detected: {', '.join(sec_hits[:5])}.")

        # 5. Test coverage requirement
        test_cov_req = round(
            min(
                1.0,
                0.55
                + (0.25 if security_sensitivity >= 0.5 else 0.0)
                + (0.15 if cat in {"testing", "bug_fixing", "integration_work"} else 0.0),
            ),
            3,
        )

        # 6. Regression risk (higher on existing repos with many tests or high-fan-out modules)
        existing_tests_n = int(((analysis.existing_tests_json or {}).get("test_files_count", 0)) if analysis else 0)
        regression_risk = round(
            min(
                1.0,
                0.20
                + (0.25 if existing_tests_n > 0 else 0.05)
                + (0.25 if cat in {"refactoring", "bug_fixing", "performance_optimization"} else 0.10)
                + dep_complexity * 0.25,
            ),
            3,
        )

        # 7. Implementation uncertainty grounded in REAL measured benchmark history (no synthetic rows)
        real_rows = [
            r
            for r in db.query(ModelBenchmarkResultRecord)
            .filter(
                ModelBenchmarkResultRecord.tenant_id == tenant_id,
                ModelBenchmarkResultRecord.is_synthetic.is_(False),
            )
            .all()
            if _outcome_of(r) not in {"infrastructure_failure", "inconclusive"}
        ]
        cat_rows = [r for r in real_rows if r.task_category == bench_cat]
        sample_rows = cat_rows if cat_rows else real_rows

        if sample_rows:
            pass_rate = sum(1 for r in sample_rows if _outcome_of(r) == "correct") / len(sample_rows)
            # Uncertainty rises as empirical pass rate drops or sample count is small
            sample_penalty = max(0.0, 0.20 - 0.02 * len(sample_rows))
            impl_uncertainty = round(min(0.95, max(0.15, (1.0 - pass_rate) * 0.75 + sample_penalty)), 3)
            confidence = "high" if len(cat_rows) >= 4 else ("medium" if len(sample_rows) >= 3 else "low")
            evidence.append(
                f"Real benchmark history ({'category=' + bench_cat if cat_rows else 'overall'}, n={len(sample_rows)}): "
                f"observed completion rate={pass_rate:.0%}."
            )
        else:
            impl_uncertainty = 0.72
            confidence = "low"
            evidence.append("No real benchmark history in database (cold-start uncertainty applied).")

        # Composite complexity score
        complexity_score = round(
            min(
                1.0,
                0.22 * codebase_complexity
                + 0.12 * min(1.0, affected_file_count / 5.0)
                + 0.14 * dep_complexity
                + 0.18 * impl_uncertainty
                + 0.16 * regression_risk
                + 0.18 * security_sensitivity,
            ),
            3,
        )

        if complexity_score >= 0.60 or security_sensitivity >= 0.70 or cat in {"security_improvements", "performance_optimization"}:
            complexity_level = "high"
            difficulty = "hard"
            required_reasoning = "high"
        elif complexity_score >= 0.36:
            complexity_level = "medium"
            difficulty = "medium"
            required_reasoning = "medium"
        else:
            complexity_level = "low"
            difficulty = "easy"
            required_reasoning = "low"

        # Token & duration estimates calibrated from complexity + measured benchmark averages
        base_in = {"low": 3800, "medium": 6800, "high": 11500}[complexity_level]
        base_out = {"low": 1400, "medium": 2600, "high": 4400}[complexity_level]
        est_in = int(base_in + (affected_file_count - 1) * 1400)
        est_out = int(base_out + (affected_file_count - 1) * 550)

        measured_durs = [r.execution_duration_sec for r in sample_rows if r.execution_duration_sec > 0]
        if measured_durs:
            avg_measured_dur = sum(measured_durs) / len(measured_durs)
            scale = {"low": 0.85, "medium": 1.15, "high": 1.55}[complexity_level]
            est_dur = round(max(12.0, avg_measured_dur * scale), 1)
        else:
            est_dur = {"low": 25.0, "medium": 45.0, "high": 75.0}[complexity_level]

        # Preliminary baseline single-attempt cost estimate (re-computed per model during optimization)
        est_cost = round((est_in / 1_000_000.0) * 0.15 + (est_out / 1_000_000.0) * 0.60, 6)

        risk_profile = {
            "codebase_complexity": codebase_complexity,
            "affected_file_count": affected_file_count,
            "dependency_complexity": dep_complexity,
            "test_coverage_requirement": test_cov_req,
            "implementation_uncertainty": impl_uncertainty,
            "regression_risk": regression_risk,
            "security_sensitivity": security_sensitivity,
            "required_reasoning": required_reasoning,
            "confidence": confidence,
            "benchmark_sample_count": len(sample_rows),
            "evidence": evidence,
        }

        return {
            "benchmark_category": bench_cat,
            "difficulty": difficulty,
            "complexity_level": complexity_level,
            "complexity_score": complexity_score,
            "risk_profile": risk_profile,
            "estimated_input_tokens": est_in,
            "estimated_output_tokens": est_out,
            "estimated_cost_usd": est_cost,
            "estimated_duration_sec": est_dur,
        }


class ProjectDecomposerEngine:
    """Phase 3: Decomposes project intelligence & requirements into a validated task DAG."""

    def __init__(self, estimator: TaskIntelligenceEstimator | None = None) -> None:
        self.estimator = estimator or TaskIntelligenceEstimator()

    def decompose_project(
        self,
        db: Session,
        project: ProjectRecord,
        analysis: ProjectAnalysisRecord | None,
        requirements: list[ProjectRequirementRecord],
    ) -> tuple[list[EngineeringTaskRecord], list[list[str]]]:
        """Generate, validate, estimate, and persist a dependency-aware task DAG."""
        raw_tasks: list[dict[str, Any]] = []
        is_greenfield = not bool(project.repo_url or project.imported_workspace_id)

        # Foundation / architecture bootstrap task if greenfield or missing core build files
        foundation_key: str | None = None
        if is_greenfield or not (analysis and analysis.build_deploy_config_json):
            foundation_key = "T-01"
            raw_tasks.append(
                {
                    "task_key": foundation_key,
                    "title": "Project architecture, schema & workspace bootstrap",
                    "description": (
                        f"Establish core project layout, database schema/models, configuration management, "
                        f"and Dockerized test harness for {project.name}."
                    ),
                    "task_category": "feature_development",
                    "required_capabilities": ["architecture", "coding", "testing"],
                    "expected_output": "Runnable application skeleton, schema migrations, and passing smoke tests.",
                    "acceptance_criteria": [
                        "Application boots cleanly with environment-driven configuration",
                        "Core data schema/migrations apply cleanly with zero errors",
                        "Baseline test runner executes successfully inside isolated container",
                    ],
                    "dependencies": [],
                    "relevant_files": ["backend/app/main.py", "backend/app/models.py", "pyproject.toml"],
                    "verification_strategy": "automated_pytest_and_independent_review",
                }
            )

        # Convert each requirement into a concrete engineering task
        core_task_keys: list[str] = []
        auth_key: str | None = None
        for req in requirements[:10]:
            idx = len(raw_tasks) + 1
            t_key = f"T-{idx:02d}"
            t_cat = _classify_task_type(req.title, req.description)
            deps: list[str] = [foundation_key] if foundation_key else []

            # Wire natural engineering dependencies (e.g., checkout/orders depend on auth/catalog if present)
            text_l = f"{req.title} {req.description}".lower()
            if auth_key and any(k in text_l for k in ("order", "checkout", "payment", "cart", "admin", "dashboard", "billing", "subscription")):
                if auth_key not in deps:
                    deps.append(auth_key)

            rel_files = _infer_relevant_files(t_key, t_cat, req.title, analysis)
            raw_tasks.append(
                {
                    "task_key": t_key,
                    "title": req.title,
                    "description": f"[{req.req_code}] {req.description}",
                    "task_category": t_cat,
                    "required_capabilities": list(TASK_TYPE_CAPABILITIES.get(t_cat, ["coding", "testing"])),
                    "expected_output": f"Verified implementation and automated tests fulfilling {req.req_code}: {req.title}.",
                    "acceptance_criteria": [
                        f"Requirement {req.req_code} behavior implemented and verified by automated tests",
                        "Edge cases and invalid input validation handled with structured errors",
                        "No regressions introduced in existing or upstream test suites",
                    ],
                    "dependencies": deps,
                    "relevant_files": rel_files,
                    "verification_strategy": (
                        "security_audit_and_automated_pytest"
                        if t_cat == "security_improvements"
                        else "automated_pytest_and_independent_review"
                    ),
                }
            )
            core_task_keys.append(t_key)
            if auth_key is None and any(k in text_l for k in ("auth", "login", "user", "account", "rbac")):
                auth_key = t_key

        # Add high-severity tech-debt / bug-fix task if repo analysis surfaced real issues
        if analysis and analysis.tech_debt_indicators_json:
            high_debt = [d for d in analysis.tech_debt_indicators_json if d.get("severity") == "high"]
            if high_debt:
                t_key = f"T-{len(raw_tasks) + 1:02d}"
                raw_tasks.append(
                    {
                        "task_key": t_key,
                        "title": f"Remediate high-severity technical debt ({high_debt[0].get('kind', 'refactoring')})",
                        "description": f"Address detected static-analysis issue in {high_debt[0].get('file')}: {high_debt[0].get('detail')}",
                        "task_category": "refactoring",
                        "required_capabilities": ["refactoring", "coding", "testing"],
                        "expected_output": "Cleaner modular code passing all regression tests.",
                        "acceptance_criteria": [
                            "Targeted complexity/debt metric reduced below threshold",
                            "Existing behavior preserved with 0 regression failures",
                        ],
                        "dependencies": [foundation_key] if foundation_key else [],
                        "relevant_files": [str(high_debt[0].get("file", "src/core.py"))],
                        "verification_strategy": "automated_pytest_and_independent_review",
                    }
                )
                core_task_keys.append(t_key)

        # Ensure Security Hardening, End-to-End Testing, and Documentation gates exist
        existing_cats = {t["task_category"] for t in raw_tasks}
        if "security_improvements" not in existing_cats:
            t_key = f"T-{len(raw_tasks) + 1:02d}"
            raw_tasks.append(
                {
                    "task_key": t_key,
                    "title": "Security hardening, input validation & secret hygiene",
                    "description": "Audit authentication boundaries, sanitize untrusted inputs, enforce rate limits, and verify zero hardcoded secrets.",
                    "task_category": "security_improvements",
                    "required_capabilities": ["coding", "debugging", "testing"],
                    "expected_output": "Security controls and negative security tests passing.",
                    "acceptance_criteria": [
                        "All API inputs validated with strict schemas",
                        "No plaintext secrets or unsafe filesystem paths exposed",
                        "Authorization checks verified by negative tests",
                    ],
                    "dependencies": core_task_keys[:2] if core_task_keys else ([foundation_key] if foundation_key else []),
                    "relevant_files": ["backend/app/security/hardening.py", "tests/test_security.py"],
                    "verification_strategy": "security_audit_and_automated_pytest",
                }
            )
            core_task_keys.append(t_key)

        if "testing" not in existing_cats:
            t_key = f"T-{len(raw_tasks) + 1:02d}"
            raw_tasks.append(
                {
                    "task_key": t_key,
                    "title": "Integration, edge-case & regression verification suite",
                    "description": "Implement end-to-end integration tests, edge-case assertions, and regression checks covering all project requirements.",
                    "task_category": "testing",
                    "required_capabilities": ["testing", "coding"],
                    "expected_output": "Automated integration and regression test suite passing in isolated container.",
                    "acceptance_criteria": [
                        "End-to-end user journeys verified deterministically",
                        "Edge cases and error paths covered by automated assertions",
                        "Zero regression failures across the full suite",
                    ],
                    "dependencies": list(core_task_keys),
                    "relevant_files": ["tests/test_e2e_integration.py"],
                    "verification_strategy": "isolated_docker_pytest_runner",
                }
            )
            qa_key = t_key
        else:
            qa_key = next(t["task_key"] for t in raw_tasks if t["task_category"] == "testing")

        if "documentation" not in existing_cats:
            t_key = f"T-{len(raw_tasks) + 1:02d}"
            raw_tasks.append(
                {
                    "task_key": t_key,
                    "title": "API documentation, deployment guide & operational runbook",
                    "description": "Document API endpoints, environment variables, architecture, and deployment instructions.",
                    "task_category": "documentation",
                    "required_capabilities": ["documentation", "coding"],
                    "expected_output": "Up-to-date README, API docs, and deployment instructions.",
                    "acceptance_criteria": [
                        "All public API routes and env vars documented accurately",
                        "Setup and verification commands tested and reproducible",
                    ],
                    "dependencies": [qa_key],
                    "relevant_files": ["docs/DEPLOYMENT_RUNBOOK.md"],
                    "verification_strategy": "independent_reviewer_verification",
                }
            )

        return self.persist_task_graph(db, project=project, analysis=analysis, raw_tasks=raw_tasks)

    def persist_task_graph(
        self,
        db: Session,
        *,
        project: ProjectRecord,
        analysis: ProjectAnalysisRecord | None,
        raw_tasks: list[dict[str, Any]],
    ) -> tuple[list[EngineeringTaskRecord], list[list[str]]]:
        """Validate DAG, run evidence-based estimation, and persist EngineeringTaskRecord rows."""
        ordered_tasks, waves = validate_and_schedule_dag(raw_tasks)

        # Count downstream dependents for each task for DAG coupling estimation
        dependents_count: dict[str, int] = defaultdict(int)
        for t in ordered_tasks:
            for d in t.get("dependencies", []):
                dependents_count[d] += 1

        # Clear existing tasks for this project before persisting the updated DAG
        db.query(EngineeringTaskRecord).filter(EngineeringTaskRecord.project_id == project.id).delete()
        db.flush()

        persisted: list[EngineeringTaskRecord] = []
        for t in ordered_tasks:
            est = self.estimator.estimate_task(
                db,
                task=t,
                analysis=analysis,
                all_tasks_count=len(ordered_tasks),
                dependents_count=dependents_count[t["task_key"]],
                tenant_id=project.tenant_id,
            )
            rec = EngineeringTaskRecord(
                tenant_id=project.tenant_id,
                project_id=project.id,
                task_key=t["task_key"],
                title=t["title"],
                description=t.get("description", ""),
                task_category=t.get("task_category", "feature_development"),
                benchmark_category=est["benchmark_category"],
                difficulty=t.get("difficulty") or est["difficulty"],
                complexity_level=est["complexity_level"],
                complexity_score=est["complexity_score"],
                risk_profile_json=est["risk_profile"],
                required_capabilities_json=t.get("required_capabilities")
                or list(TASK_TYPE_CAPABILITIES.get(t.get("task_category", "feature_development"), ["coding", "testing"])),
                expected_output=t.get("expected_output", ""),
                acceptance_criteria_json=t.get("acceptance_criteria") or [],
                dependencies_json=t.get("dependencies") or [],
                parallel_group=int(t.get("parallel_group", 0)),
                relevant_files_json=t.get("relevant_files") or [],
                estimated_input_tokens=int(t.get("estimated_input_tokens") or est["estimated_input_tokens"]),
                estimated_output_tokens=int(t.get("estimated_output_tokens") or est["estimated_output_tokens"]),
                estimated_cost_usd=est["estimated_cost_usd"],
                estimated_duration_sec=est["estimated_duration_sec"],
                verification_strategy=t.get("verification_strategy", "automated_pytest_and_independent_review"),
                status="pending",
            )
            db.add(rec)
            persisted.append(rec)

        project.status = "decomposed"
        db.commit()
        for rec in persisted:
            db.refresh(rec)
        return persisted, waves
