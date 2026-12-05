"""Complete relational database schema for ORBIT (19 domain tables, tenant-isolated)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class RepositoryRecord(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    repo_url: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    local_path: Mapped[str] = mapped_column(String(512), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(128), default="main")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    baselines: Mapped[list[BaselineCommitRecord]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    analyses: Mapped[list[RepositoryAnalysisRecord]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )


class BaselineCommitRecord(Base):
    __tablename__ = "baseline_commits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), index=True)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    commit_message: Mapped[str] = mapped_column(Text, default="")
    commit_date: Mapped[str] = mapped_column(String(64), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    baseline_test_status: Mapped[str] = mapped_column(String(64), default="not_run")
    baseline_test_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    repository: Mapped[RepositoryRecord] = relationship(back_populates="baselines")


class RepositoryAnalysisRecord(Base):
    __tablename__ = "repository_analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), index=True)
    baseline_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    languages: Mapped[dict] = mapped_column(JSON, default=dict)
    frameworks: Mapped[list] = mapped_column(JSON, default=list)
    source_dirs: Mapped[list] = mapped_column(JSON, default=list)
    test_dirs: Mapped[list] = mapped_column(JSON, default=list)
    dependencies: Mapped[dict] = mapped_column(JSON, default=dict)
    file_inventory: Mapped[list] = mapped_column(JSON, default=list)
    symbol_index: Mapped[dict] = mapped_column(JSON, default=dict)
    module_graph: Mapped[dict] = mapped_column(JSON, default=dict)
    test_command: Mapped[str] = mapped_column(String(255), default="pytest")
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    repository: Mapped[RepositoryRecord] = relationship(back_populates="analyses")


class TaskCandidateRecord(Base):
    __tablename__ = "task_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), index=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("repository_analyses.id"), index=True)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), nullable=False)
    target_files: Mapped[list] = mapped_column(JSON, default=list)
    target_symbols: Mapped[list] = mapped_column(JSON, default=list)
    rationale: Mapped[str] = mapped_column(Text, default="")
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="discovered")  # discovered|accepted|rejected|duplicate
    rejection_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TaskContractRecord(Base):
    __tablename__ = "task_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("task_candidates.id"), index=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), index=True)
    baseline_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    generation_source: Mapped[str] = mapped_column(String(64), default="deterministic_ast")
    status: Mapped[str] = mapped_column(String(32), default="draft")  # draft|validated|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ReferencePatchRecord(Base):
    __tablename__ = "reference_patches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    task_contract_id: Mapped[str] = mapped_column(ForeignKey("task_contracts.id"), index=True)
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False)
    files_modified: Mapped[list] = mapped_column(JSON, default=list)
    repair_attempts: Mapped[int] = mapped_column(Integer, default=0)
    applies_cleanly: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    logs: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TestSuiteRecord(Base):
    __tablename__ = "test_suites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    task_contract_id: Mapped[str] = mapped_column(ForeignKey("task_contracts.id"), index=True)
    test_file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    test_code: Mapped[str] = mapped_column(Text, nullable=False)
    fail_to_pass_tests: Mapped[list] = mapped_column(JSON, default=list)
    pass_to_pass_tests: Mapped[list] = mapped_column(JSON, default=list)
    criterion_mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ValidationReportRecord(Base):
    __tablename__ = "validation_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    task_contract_id: Mapped[str] = mapped_column(ForeignKey("task_contracts.id"), index=True)
    overall_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_mode: Mapped[str] = mapped_column(String(64), default="docker_sandbox")
    gates_json: Mapped[dict] = mapped_column(JSON, default=dict)
    mutation_score: Mapped[float] = mapped_column(Float, default=0.0)
    alignment_score: Mapped[float] = mapped_column(Float, default=0.0)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    rejection_reasons: Mapped[list] = mapped_column(JSON, default=list)
    logs: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class HarborPackageRecord(Base):
    __tablename__ = "harbor_packages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    task_contract_id: Mapped[str] = mapped_column(ForeignKey("task_contracts.id"), index=True)
    harbor_version: Mapped[str] = mapped_column(String(32), default="0.25.0")
    package_dir: Mapped[str] = mapped_column(String(512), nullable=False)
    schema_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    schema_errors: Mapped[list] = mapped_column(JSON, default=list)
    oracle_status: Mapped[str] = mapped_column(String(64), default="not_run")
    oracle_reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    nop_status: Mapped[str] = mapped_column(String(64), default="not_run")
    nop_reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    reproducibility_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_logs: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ModelRegistryRecord(Base):
    __tablename__ = "model_registry"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    context_window: Mapped[int] = mapped_column(Integer, default=128000)
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=2000.0)
    encrypted_api_key: Mapped[str] = mapped_column(Text, default="")
    privacy_tier: Mapped[str] = mapped_column(String(32), default="cloud")  # cloud|local|vpc
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ModelPricingRecord(Base):
    __tablename__ = "model_pricing"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    model_id: Mapped[str] = mapped_column(ForeignKey("model_registry.model_id"), index=True)
    input_cost_per_1m_usd: Mapped[float] = mapped_column(Float, nullable=False)
    output_cost_per_1m_usd: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ModelBenchmarkResultRecord(Base):
    __tablename__ = "model_benchmark_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    model_id: Mapped[str] = mapped_column(String(128), index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    task_contract_id: Mapped[str] = mapped_column(ForeignKey("task_contracts.id"), index=True)
    task_category: Mapped[str] = mapped_column(String(64), nullable=False)
    task_difficulty: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    inference_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    execution_duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    test_pass_rate: Mapped[float] = mapped_column(Float, default=0.0)
    regression_failures: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    task_success: Mapped[bool] = mapped_column(Boolean, default=False)
    evaluation_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WorkflowRecord(Base):
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    project_requirements: Mapped[str] = mapped_column(Text, nullable=False)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id"), nullable=True)
    total_budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    currency_display: Mapped[str] = mapped_column(String(16), default="USD")
    exchange_rate_to_usd: Mapped[float] = mapped_column(Float, default=1.0)
    spent_usd: Mapped[float] = mapped_column(Float, default=0.0)
    reserved_verification_usd: Mapped[float] = mapped_column(Float, default=0.0)
    quality_threshold: Mapped[float] = mapped_column(Float, default=0.75)
    constraints_json: Mapped[dict] = mapped_column(JSON, default=dict)
    shared_context_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="planned")  # planned|running|completed|halted_budget|failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WorkflowTaskRecord(Base):
    __tablename__ = "workflow_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"), index=True)
    task_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    task_category: Mapped[str] = mapped_column(String(64), nullable=False)
    complexity: Mapped[str] = mapped_column(String(32), nullable=False)  # low|medium|high
    required_capabilities: Mapped[list] = mapped_column(JSON, default=list)
    dependencies: Mapped[list] = mapped_column(JSON, default=list)
    estimated_input_tokens: Mapped[int] = mapped_column(Integer, default=4000)
    estimated_output_tokens: Mapped[int] = mapped_column(Integer, default=1500)
    assigned_model_id: Mapped[str] = mapped_column(String(128), default="")
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    predicted_success_prob: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    retries_used: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending|running|passed|failed|replanned|skipped
    handoff_context_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class RoutingDecisionRecord(Base):
    __tablename__ = "routing_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"), index=True)
    workflow_task_id: Mapped[str] = mapped_column(ForeignKey("workflow_tasks.id"), index=True)
    decision_type: Mapped[str] = mapped_column(String(32), default="initial")  # initial|replan
    selected_model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    expected_total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    predicted_success_prob: Mapped[float] = mapped_column(Float, default=0.0)
    expected_retries: Mapped[float] = mapped_column(Float, default=0.0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    alternatives_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ExecutionEventRecord(Base):
    __tablename__ = "execution_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"), index=True)
    workflow_task_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_tasks.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EvaluationResultRecord(Base):
    __tablename__ = "evaluation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"), index=True)
    workflow_task_id: Mapped[str] = mapped_column(ForeignKey("workflow_tasks.id"), index=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    failure_category: Mapped[str] = mapped_column(String(64), default="none")
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class UsageRecord(Base):
    __tablename__ = "usage_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str | None] = mapped_column(ForeignKey("workflows.id"), nullable=True, index=True)
    workflow_task_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_tasks.id"), nullable=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class BudgetAllocationRecord(Base):
    __tablename__ = "budget_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    total_budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    allocated_usd: Mapped[float] = mapped_column(Float, nullable=False)
    verification_reserve_usd: Mapped[float] = mapped_column(Float, nullable=False)
    remaining_usd: Mapped[float] = mapped_column(Float, nullable=False)
    expected_project_success: Mapped[float] = mapped_column(Float, default=0.0)
    allocation_breakdown_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# =====================================================================
# PROMPT 4 — OUTCOME INTELLIGENCE ENGINE & BUDGET OPTIMIZER TABLES
# (Additive tables preserving all existing data)
# =====================================================================


class ProjectRecord(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    repo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    baseline_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    imported_workspace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id"), nullable=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    prd_text: Mapped[str] = mapped_column(Text, default="")
    technical_constraints_json: Mapped[list] = mapped_column(JSON, default=list)
    preferred_stack_json: Mapped[list] = mapped_column(JSON, default=list)
    deadline_days: Mapped[int] = mapped_column(Integer, default=7)
    total_budget_amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(16), default="INR")
    exchange_rate_to_usd: Mapped[float] = mapped_column(Float, default=1.0 / 85.0)
    total_budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(48), default="created", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ProjectAnalysisRecord(Base):
    __tablename__ = "project_analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    languages_json: Mapped[dict] = mapped_column(JSON, default=dict)
    frameworks_json: Mapped[list] = mapped_column(JSON, default=list)
    directory_structure_json: Mapped[dict] = mapped_column(JSON, default=dict)
    architecture_summary: Mapped[str] = mapped_column(Text, default="")
    dependencies_json: Mapped[dict] = mapped_column(JSON, default=dict)
    important_modules_json: Mapped[list] = mapped_column(JSON, default=list)
    existing_tests_json: Mapped[dict] = mapped_column(JSON, default=dict)
    build_deploy_config_json: Mapped[list] = mapped_column(JSON, default=list)
    tech_debt_indicators_json: Mapped[list] = mapped_column(JSON, default=list)
    existing_functionality_json: Mapped[list] = mapped_column(JSON, default=list)
    missing_functionality_json: Mapped[list] = mapped_column(JSON, default=list)
    prompt_injection_warnings_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ProjectRequirementRecord(Base):
    __tablename__ = "project_requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    req_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(32), default="must_have")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EngineeringTaskRecord(Base):
    __tablename__ = "engineering_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    task_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    task_category: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_category: Mapped[str] = mapped_column(String(64), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), default="medium")
    complexity_level: Mapped[str] = mapped_column(String(32), default="medium")
    complexity_score: Mapped[float] = mapped_column(Float, default=0.5)
    risk_profile_json: Mapped[dict] = mapped_column(JSON, default=dict)
    required_capabilities_json: Mapped[list] = mapped_column(JSON, default=list)
    expected_output: Mapped[str] = mapped_column(Text, default="")
    acceptance_criteria_json: Mapped[list] = mapped_column(JSON, default=list)
    dependencies_json: Mapped[list] = mapped_column(JSON, default=list)
    parallel_group: Mapped[int] = mapped_column(Integer, default=0)
    relevant_files_json: Mapped[list] = mapped_column(JSON, default=list)
    estimated_input_tokens: Mapped[int] = mapped_column(Integer, default=5000)
    estimated_output_tokens: Mapped[int] = mapped_column(Integer, default=1800)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    estimated_duration_sec: Mapped[float] = mapped_column(Float, default=20.0)
    verification_strategy: Mapped[str] = mapped_column(String(255), default="automated_pytest_and_independent_review")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class OptimizationScenarioRecord(Base):
    __tablename__ = "optimization_scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    scenario_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    feasible: Mapped[bool] = mapped_column(Boolean, default=True)
    cold_start_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    total_budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    verification_reserve_usd: Mapped[float] = mapped_column(Float, default=0.0)
    projected_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    remaining_budget_usd: Mapped[float] = mapped_column(Float, default=0.0)
    expected_completion_prob: Mapped[float] = mapped_column(Float, default=0.0)
    expected_duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    risk_level: Mapped[str] = mapped_column(String(32), default="medium")
    confidence_level: Mapped[str] = mapped_column(String(32), default="medium")
    assumptions_json: Mapped[list] = mapped_column(JSON, default=list)
    tradeoff_suggestions_json: Mapped[list] = mapped_column(JSON, default=list)
    assignments_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ExecutionPlanRecord(Base):
    __tablename__ = "execution_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    scenario_id: Mapped[str] = mapped_column(ForeignKey("optimization_scenarios.id"), index=True)
    scenario_type: Mapped[str] = mapped_column(String(32), nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(48), default="draft", index=True)
    budget_cap_usd: Mapped[float] = mapped_column(Float, nullable=False)
    verification_reserve_usd: Mapped[float] = mapped_column(Float, default=0.0)
    spent_usd: Mapped[float] = mapped_column(Float, default=0.0)
    execution_waves_json: Mapped[list] = mapped_column(JSON, default=list)
    assignments_json: Mapped[list] = mapped_column(JSON, default=list)
    pending_replan_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ProjectExecutionEventRecord(Base):
    __tablename__ = "project_execution_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("execution_plans.id"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("engineering_tasks.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), default="")
    verifier_model_id: Mapped[str] = mapped_column(String(128), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    verification_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    patch_diff: Mapped[str] = mapped_column(Text, default="")
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ProjectOutcomeReportRecord(Base):
    __tablename__ = "project_outcome_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("execution_plans.id"), index=True)
    outcome_status: Mapped[str] = mapped_column(String(48), nullable=False)
    requirements_completed: Mapped[int] = mapped_column(Integer, default=0)
    requirements_total: Mapped[int] = mapped_column(Integer, default=0)
    criteria_passed: Mapped[int] = mapped_column(Integer, default=0)
    criteria_total: Mapped[int] = mapped_column(Integer, default=0)
    tests_passed_count: Mapped[int] = mapped_column(Integer, default=0)
    regression_status: Mapped[str] = mapped_column(String(32), default="not_run")
    security_status: Mapped[str] = mapped_column(String(32), default="not_run")
    build_status: Mapped[str] = mapped_column(String(32), default="not_run")
    remaining_tasks_json: Mapped[list] = mapped_column(JSON, default=list)
    projected_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    budget_variance_usd: Mapped[float] = mapped_column(Float, default=0.0)
    actual_duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    quality_summary: Mapped[str] = mapped_column(Text, default="")
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# =====================================================================
# PROMPT 5 — UNIFIED WORKFLOW ORCHESTRATION, BUDGET RESERVATIONS & PATCH APPROVALS
# (Additive tables preserving all 27 existing tables and real user data)
# =====================================================================


class UnifiedWorkflowRunRecord(Base):
    __tablename__ = "unified_workflow_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), nullable=True, index=True)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id"), nullable=True, index=True)
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("execution_plans.id"), nullable=True, index=True)
    outcome_report_id: Mapped[str | None] = mapped_column(
        ForeignKey("project_outcome_reports.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(48), default="created", index=True
    )  # created|running|awaiting_approval|paused|completed|failed|cancelled
    current_stage: Mapped[str] = mapped_column(String(64), default="project_created", index=True)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    stage_checkpoints_json: Mapped[dict] = mapped_column(JSON, default=dict)
    retry_counts_json: Mapped[dict] = mapped_column(JSON, default=dict)
    audit_log_json: Mapped[list] = mapped_column(JSON, default=list)
    last_error_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class BudgetReservationRecord(Base):
    __tablename__ = "budget_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("execution_plans.id"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("engineering_tasks.id"), nullable=True, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    model_id: Mapped[str] = mapped_column(String(128), default="")
    estimated_max_cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    actual_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default="reserved", index=True
    )  # reserved|settled|released|rejected
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PatchApprovalRecord(Base):
    __tablename__ = "patch_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("execution_plans.id"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("engineering_tasks.id"), nullable=True, index=True)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("project_execution_events.id"), nullable=True, index=True)
    implementer_model_id: Mapped[str] = mapped_column(String(128), default="")
    verifier_model_id: Mapped[str] = mapped_column(String(128), default="")
    verification_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    target_files_json: Mapped[list] = mapped_column(JSON, default=list)
    patch_diff: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(
        String(32), default="pending_approval", index=True
    )  # pending_approval|approved|rejected|applied|rolled_back
    applied_workspace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    backup_snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict)
    review_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
