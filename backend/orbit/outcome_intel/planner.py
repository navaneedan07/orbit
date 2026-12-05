"""Module J: AI Project Analyst & DAG Task Decomposer.

Decomposes high-level software project requirements (and optional existing repo analysis)
into a dependency-ordered engineering task DAG with complexity, capability requirements,
and token budgets. Uses an LLM ONLY for understanding & decomposition — never for
inventing model success rates or pricing.
"""

from __future__ import annotations

import re
from typing import Any

from orbit.providers.llm import ProviderAdapter, ProviderNotConfiguredError
from orbit.schemas.domain import WorkflowTaskSpec


class ProjectPlannerEngine:
    """Analyzes project requirements and decomposes them into a verified engineering task DAG."""

    def __init__(self, provider_adapter: ProviderAdapter | None = None) -> None:
        self.provider_adapter = provider_adapter or ProviderAdapter()

    def decompose_project(
        self,
        *,
        project_requirements: str,
        repo_analysis: dict[str, Any] | None = None,
        use_llm: bool = False,
        llm_model_id: str | None = None,
        llm_provider: str | None = None,
    ) -> list[WorkflowTaskSpec]:
        if use_llm and llm_model_id and llm_provider and self.provider_adapter.is_configured(llm_provider):
            try:
                repo_summary = (
                    f"Existing repo languages={repo_analysis.get('languages')}, "
                    f"frameworks={repo_analysis.get('frameworks')}"
                    if repo_analysis
                    else "Greenfield project"
                )
                data, _resp = self.provider_adapter.complete_json(
                    model_id=llm_model_id,
                    provider=llm_provider,
                    system_prompt=(
                        "You are a principal software architect. Decompose the project into 5-8 "
                        "concrete, dependency-ordered engineering tasks. Return JSON with key `tasks`, "
                        "each having: task_key, title, description, task_category "
                        "(feature_extension|bug_fix|edge_case_handling|api_compatibility|performance_optimization|refactoring_with_constraints), "
                        "complexity (low|medium|high), required_capabilities (list[str]), dependencies (list[str]), "
                        "estimated_input_tokens (int), estimated_output_tokens (int)."
                    ),
                    user_prompt=f"Requirements:\n{project_requirements}\n\nRepo context: {repo_summary}",
                )
                tasks = [WorkflowTaskSpec.model_validate(t) for t in data.get("tasks", [])]
                if tasks:
                    return self._validate_dag(tasks)
            except (ProviderNotConfiguredError, Exception):
                pass

        return self._validate_dag(self._deterministic_decompose(project_requirements, repo_analysis))

    def _deterministic_decompose(
        self, requirements: str, repo_analysis: dict[str, Any] | None
    ) -> list[WorkflowTaskSpec]:
        text = requirements.lower()
        tasks: list[WorkflowTaskSpec] = [
            WorkflowTaskSpec(
                task_key="T1-architecture",
                title="System architecture & domain schema design",
                description="Define service boundaries, API contracts, data models, and security invariants.",
                task_category="api_compatibility",
                complexity="high",
                required_capabilities=["architecture", "coding"],
                dependencies=[],
                estimated_input_tokens=8000,
                estimated_output_tokens=3000,
            )
        ]

        prev_backend_dep = ["T1-architecture"]

        if any(k in text for k in ("database", "postgres", "sql", "schema", "storage", "catalog", "e-commerce", "ecommerce")):
            tasks.append(
                WorkflowTaskSpec(
                    task_key="T2-database",
                    title="Database schema, migrations, and repository layer",
                    description="Implement relational models, Alembic migrations, indexes, and transactional data access.",
                    task_category="feature_extension",
                    complexity="medium",
                    required_capabilities=["coding", "debugging"],
                    dependencies=["T1-architecture"],
                    estimated_input_tokens=6500,
                    estimated_output_tokens=2800,
                )
            )
            prev_backend_dep.append("T2-database")

        if any(k in text for k in ("auth", "login", "jwt", "oauth", "rbac", "user", "session", "e-commerce")):
            tasks.append(
                WorkflowTaskSpec(
                    task_key="T3-auth",
                    title="Authentication, session management, and RBAC",
                    description="Implement password hashing, token issuance/rotation, tenant scoping, and role guards.",
                    task_category="edge_case_handling",
                    complexity="high",
                    required_capabilities=["coding", "security_review", "debugging"],
                    dependencies=list(prev_backend_dep),
                    estimated_input_tokens=7500,
                    estimated_output_tokens=3200,
                )
            )
            prev_backend_dep.append("T3-auth")

        tasks.append(
            WorkflowTaskSpec(
                task_key="T4-backend-api",
                title="Core backend API endpoints and business logic",
                description="Implement REST API handlers, input validation, error semantics, and domain workflows.",
                task_category="feature_extension",
                complexity="medium",
                required_capabilities=["coding", "debugging"],
                dependencies=list(prev_backend_dep),
                estimated_input_tokens=9000,
                estimated_output_tokens=4200,
            )
        )

        last_impl_deps = ["T4-backend-api"]

        if any(k in text for k in ("frontend", "ui", "dashboard", "react", "next", "web", "storefront", "e-commerce")):
            tasks.append(
                WorkflowTaskSpec(
                    task_key="T5-frontend",
                    title="Frontend UI views and typed API integration",
                    description="Build responsive interactive views, state management, and error/loading handling.",
                    task_category="feature_extension",
                    complexity="medium",
                    required_capabilities=["coding"],
                    dependencies=["T1-architecture", "T4-backend-api"],
                    estimated_input_tokens=8500,
                    estimated_output_tokens=4000,
                )
            )
            last_impl_deps.append("T5-frontend")

        tasks.append(
            WorkflowTaskSpec(
                task_key="T6-testing",
                title="Automated unit, integration, and edge-case test suite",
                description="Create comprehensive automated tests verifying acceptance criteria and zero regressions.",
                task_category="bug_fix",
                complexity="low",
                required_capabilities=["coding", "testing"],
                dependencies=list(last_impl_deps),
                estimated_input_tokens=7000,
                estimated_output_tokens=3500,
            )
        )

        if any(k in text for k in ("security", "audit", "hardening", "payment", "checkout", "e-commerce", "review")):
            tasks.append(
                WorkflowTaskSpec(
                    task_key="T7-security-review",
                    title="Security review, threat modeling, and edge-case hardening",
                    description="Audit auth boundaries, injection/CSRF risks, secret handling, and failure modes.",
                    task_category="refactoring_with_constraints",
                    complexity="high",
                    required_capabilities=["security_review", "debugging", "coding"],
                    dependencies=["T4-backend-api", "T6-testing"],
                    estimated_input_tokens=10000,
                    estimated_output_tokens=3000,
                )
            )

        # If analyzing an existing repo, refine token estimates slightly based on repo size
        if repo_analysis:
            total_files = repo_analysis.get("metadata_json", {}).get("total_files", 20)
            scale = min(1.5, max(1.0, total_files / 100.0))
            for t in tasks:
                t.estimated_input_tokens = int(t.estimated_input_tokens * scale)

        return tasks

    def _validate_dag(self, tasks: list[WorkflowTaskSpec]) -> list[WorkflowTaskSpec]:
        """Topologically sort tasks and verify acyclicity."""
        key_map = {t.task_key: t for t in tasks}
        # Drop unknown dangling deps gracefully
        for t in tasks:
            t.dependencies = [d for d in t.dependencies if d in key_map and d != t.task_key]

        ordered: list[WorkflowTaskSpec] = []
        visited: set[str] = set()
        visiting: set[str] = set()

        def _visit(k: str) -> None:
            if k in visited:
                return
            if k in visiting:
                raise ValueError(f"Cycle detected in task DAG involving {k}")
            visiting.add(k)
            for dep in key_map[k].dependencies:
                _visit(dep)
            visiting.remove(k)
            visited.add(k)
            ordered.append(key_map[k])

        for t in tasks:
            _visit(t.task_key)
        return ordered
