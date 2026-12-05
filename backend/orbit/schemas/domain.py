"""Strict Pydantic v2 schemas for all ORBIT modules and API endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, computed_field

TaskCategory = Literal[
    "feature_extension",
    "bug_fix",
    "edge_case_handling",
    "api_compatibility",
    "performance_optimization",
    "refactoring_with_constraints",
]

DifficultyLevel = Literal["easy", "medium", "hard"]


class RepoAnalyzeRequest(BaseModel):
    repo_url: str = Field(..., description="GitHub repository URL (e.g. https://github.com/pallets/click)")
    baseline_commit: str = Field(..., min_length=7, max_length=64, description="Exact verified baseline commit SHA")
    name: str | None = Field(default=None, description="Optional human-readable project name")
    run_baseline_tests: bool = Field(default=False, description="Run baseline test suite inside isolated Docker container")


class SymbolInfo(BaseModel):
    name: str
    kind: Literal["function", "class", "method"]
    file_path: str
    line_start: int
    line_end: int
    signature: str = ""
    docstring: str = ""
    complexity_estimate: int = 1


class RepoAnalysisSummary(BaseModel):
    repository_id: str
    analysis_id: str
    name: str
    repo_url: str
    baseline_commit: str
    commit_message: str
    commit_date: str
    languages: dict[str, int]
    frameworks: list[str]
    source_dirs: list[str]
    test_dirs: list[str]
    dependencies: dict[str, list[str]]
    total_files: int
    total_symbols: int
    test_command: str
    module_graph_edges: int
    baseline_test_status: str = "not_run"


class TaskCandidateSpec(BaseModel):
    slug: str
    title: str
    task_type: TaskCategory
    difficulty: DifficultyLevel
    target_files: list[str]
    target_symbols: list[str]
    rationale: str
    similarity_score: float = 0.0
    status: Literal["discovered", "accepted", "rejected", "duplicate"] = "discovered"
    rejection_reason: str = ""


class AcceptanceCriterion(BaseModel):
    id: str = Field(..., description="Unique criterion ID, e.g. AC-1")
    description: str
    verification_method: str = "automated_pytest"


class TaskContractSpec(BaseModel):
    """Structured coding task contract (Requirements 3 & Section 5)."""

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    task_type: TaskCategory
    difficulty: DifficultyLevel
    objective: str
    requirements: list[str] = Field(min_length=1)
    constraints: list[str] = Field(default_factory=list)
    acceptance_criteria: list[AcceptanceCriterion] = Field(min_length=1)
    affected_files: list[str] = Field(min_length=1)
    expected_behaviors: list[str] = Field(min_length=1)
    anti_leakage_notes: list[str] = Field(default_factory=list)
    generation_source: str = "deterministic_ast"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def description(self) -> str:
        return self.objective

    @computed_field  # type: ignore[prop-decorator]
    @property
    def problem_statement(self) -> str:
        return self.objective

    @computed_field  # type: ignore[prop-decorator]
    @property
    def relevant_files(self) -> list[str]:
        return list(self.affected_files)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def testable_expected_outcomes(self) -> list[str]:
        return list(self.expected_behaviors)


class ReferencePatchSpec(BaseModel):
    task_slug: str
    unified_diff: str
    files_modified: list[str]
    repair_attempts: int = 0
    applies_cleanly: bool = False
    verified: bool = False
    logs: str = ""


class TestSuiteSpec(BaseModel):
    task_slug: str
    test_file_path: str
    test_code: str
    fail_to_pass_tests: list[str]
    pass_to_pass_tests: list[str]
    criterion_mapping: dict[str, list[str]]


class GateResult(BaseModel):
    gate_number: int
    name: str
    status: Literal["passed", "failed", "blocked", "needs_review", "skipped"]
    details: str
    metrics: dict = Field(default_factory=dict)
    logs: str = ""


class ValidationReportSpec(BaseModel):
    task_slug: str
    task_contract_id: str
    overall_passed: bool
    verification_status: Literal["VERIFIED", "FAILED", "INCONCLUSIVE"] = "FAILED"
    execution_mode: str
    gates: list[GateResult]
    mutation_score: float = 0.0
    alignment_score: float = 0.0
    needs_human_review: bool = False
    rejection_reasons: list[str] = Field(default_factory=list)


class HarborPackageSummary(BaseModel):
    id: str
    task_contract_id: str
    task_slug: str
    harbor_version: str
    package_dir: str
    schema_valid: bool
    schema_errors: list[str]
    oracle_status: str
    oracle_reward: float | None = None
    nop_status: str
    nop_reward: float | None = None
    reproducibility_verified: bool


class HarborExecutionSummary(BaseModel):
    task_slug: str
    harbor_version: str
    agent: str
    status: str
    exit_code: int
    reward: float | None = None
    stdout: str = ""
    stderr: str = ""
    duration_sec: float = 0.0


class ModelRegistrationRequest(BaseModel):
    model_id: str
    display_name: str
    provider: str
    capabilities: list[str] = Field(default_factory=lambda: ["coding", "testing", "debugging"])
    context_window: int = 128000
    avg_latency_ms: float = 2000.0
    input_cost_per_1m_usd: float
    output_cost_per_1m_usd: float
    privacy_tier: Literal["cloud", "local", "vpc"] = "cloud"
    api_key: str | None = Field(default=None, description="Optional key; encrypted at rest with Fernet")


class ModelCapabilityProfile(BaseModel):
    model_id: str
    display_name: str
    provider: str
    task_category: str
    sample_count: int
    observed_success_rate: float
    posterior_mean_success: float
    ci_lower_95: float
    ci_upper_95: float
    avg_cost_per_attempt_usd: float
    expected_cost_per_success_usd: float
    avg_duration_sec: float
    avg_retries: float
    contains_synthetic_data: bool = False


class WorkflowTaskSpec(BaseModel):
    task_key: str
    title: str
    description: str
    task_category: str
    complexity: Literal["low", "medium", "high"]
    required_capabilities: list[str]
    dependencies: list[str] = Field(default_factory=list)
    estimated_input_tokens: int = 4000
    estimated_output_tokens: int = 1500


class ProjectPlanRequest(BaseModel):
    name: str
    project_requirements: str
    repository_id: str | None = None
    total_budget: float = Field(..., gt=0)
    currency: Literal["USD", "INR", "EUR"] = "USD"
    quality_threshold: float = Field(default=0.70, ge=0.1, le=0.99)
    max_latency_ms: float | None = None
    allowed_providers: list[str] | None = None
    privacy_tier: Literal["any", "cloud", "local", "vpc"] = "any"
    verification_reserve_ratio: float = Field(default=0.15, ge=0.0, le=0.5)
    use_llm_decomposition: bool = False


class TaskRoutingAssignment(BaseModel):
    task_key: str
    title: str
    task_category: str
    complexity: str
    selected_model_id: str
    predicted_success_prob: float
    expected_retries: float
    single_attempt_cost_usd: float
    expected_total_cost_usd: float
    rationale: str
    alternatives: list[dict] = Field(default_factory=list)


class BudgetAllocationPlan(BaseModel):
    workflow_id: str
    name: str
    total_budget_usd: float
    currency_display: str
    exchange_rate_to_usd: float
    verification_reserve_usd: float
    allocated_usd: float
    remaining_usd: float
    expected_project_success: float
    feasible: bool
    warnings: list[str] = Field(default_factory=list)
    assignments: list[TaskRoutingAssignment]
