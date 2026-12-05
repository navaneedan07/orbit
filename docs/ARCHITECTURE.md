# ORBIT Forge — System Architecture

This document reflects the **actual implemented architecture** of ORBIT Forge across 30 SQLAlchemy database tables, 60+ FastAPI REST/SSE endpoints, Docker sandbox isolation, Harbor v0.25.0 CLI integration, and the Next.js 15 dashboard.

---

## 1. End-to-End System Architecture

```mermaid
flowchart LR
    subgraph SYS_A["System A: Coding Task Factory & Harbor"]
        A1["Repository Input / Import"] --> A2["Repo Intelligence\n(Tree-sitter + AST)"]
        A2 --> A3["Task Discovery &\nContract Generator"]
        A3 --> A4["Reference Patch &\nPytest Synthesis"]
        A4 --> A5["7-Gate Verification\n(Docker --network=none)"]
        A5 --> A6["Harbor v0.25.0\nLint & Run (oracle/nop)"]
    end

    subgraph SYS_B["System B: Model Intelligence"]
        A6 --> B1["Multi-Model\nBenchmark Executor"]
        B1 --> B2["5-Way Outcome\nClassifier"]
        B2 --> B3["Model Performance\nIntelligence & Pareto"]
    end

    subgraph SYS_C["System C: Outcome Intelligence & Orchestration"]
        C1["Project Ingestion &\nPrompt-Injection Scan"] --> C2["Task DAG Decomposer\n& 8-Factor Risk"]
        B3 --> C3["Deterministic 3-Scenario\nBudget Optimizer"]
        C2 --> C3
        C3 --> C4["Human Plan\nApproval Gate"]
        C4 --> C5["16-Stage Orchestrator &\nTransactional Budget Guard"]
        C5 --> C6["Independent Verifier\n(verifier != implementer)"]
        C6 --> C7["Staged Patch Approval\n& Atomic Rollback"]
        C6 --> C8["Approval-Gated\nAdaptive Replanning"]
        C8 --> C5
        C6 --> C9["Final Verified\nOutcome Report"]
    end
```

---

## 2. Service Boundaries & Module Responsibilities

| Subsystem | Package / Module | Responsibility |
| :--- | :--- | :--- |
| Repository Intelligence | `orbit/repo_intel/analyzer.py` | Clones repo at pinned SHA, Tree-sitter + Python AST symbol/complexity analysis, module graph, code-to-test map |
| Coding Task Factory | `orbit/task_factory/{discovery,contract,reference,tests_gen}.py` | Orthogonal task discovery with deduplication, Pydantic contracts, verified diffs, criterion-mapped pytest suites |
| Verification Engine | `orbit/verification/{engine,mutator,sandbox}.py` | 7-gate self-auditing verification (Baseline, Discrimination, Reference, Regression, AST Mutation, Alignment, Cleanliness) in `--network=none` Docker |
| Harbor Integration | `orbit/harbor_pkg/{builder,runner}.py` | Emits Harbor v0.25.0 (`schema_version = "1.4"`) task directories, runs `harbor lint --json` and `harbor run` (`oracle`/`nop`) |
| Provider Adapters | `orbit/providers/llm.py` | Unified LiteLLM adapter (Gemini, Groq, OpenAI, Anthropic, OpenRouter, Ollama), live discovery, streaming TTFT, retries, cost accounting, secret redaction |
| Benchmark Engine | `orbit/benchmark/{executor,intelligence,recommender}.py` | Containerized model benchmarking, 5-way outcome classification (infra exclusion), Beta/Wilson posteriors, Pareto frontier, cold-start recommender |
| Project Intelligence | `orbit/outcome_intel/project_intel.py` | GitHub/controlled-import/PRD analysis, tech debt detection, missing functionality mapping, prompt-injection scanning |
| Task Decomposition | `orbit/outcome_intel/decomposer.py` | 8-type DAG decomposition, Kahn/DFS cycle detection (`cycle_path`), file-conflict parallel wave isolation, 8-factor evidence-based risk estimator |
| Budget Optimizer | `orbit/outcome_intel/scenario_optimizer.py` | Deterministic 3-scenario solver (`budget_optimized`, `balanced`, `quality_optimized`) with bounded geometric retries, reserve ratio, and hard budget caps |
| Execution & Outcome | `orbit/outcome_intel/project_runner.py` | Approved plan execution, independent verification (`verifier != implementer`), approval-gated replanning, independent outcome evaluation |
| Orchestration & Guards | `orbit/orchestration/{workflow_orchestrator,budget_guard,patch_manager,recovery}.py` | 16-stage crash-resumable state machine, per-plan mutex transactional budget reservations, isolated staging patch approval & rollback, 11-class bounded failure recovery |
| REST & SSE Layer | `orbit/api/{main,projects_router,orchestration_router}.py` | FastAPI application, optional `ORBIT_API_AUTH_TOKEN` middleware, SSE live monitor stream, Approval Center, Integrity Audit |
| Unified Frontend | `frontend/src/components/{OrbitShell,FactoryViews,ModelIntelligenceDashboard,OutcomeIntelligenceHub,UnifiedWorkflowCenter,ArchitectureView}.tsx` | Next.js 15 dark-neutral developer infrastructure UI spanning Tabs A through I |

---

## 3. Database Relationship Diagram (30 Tables)

```mermaid
erDiagram
    repositories ||--o{ baseline_commits : tracks
    repositories ||--o{ repository_analyses : analyzed_by
    repositories ||--o{ task_candidates : yields
    task_candidates ||--|| task_contracts : materializes
    task_contracts ||--o{ reference_patches : has
    task_contracts ||--o{ test_suites : verified_by
    task_contracts ||--o{ validation_reports : audited_by
    task_contracts ||--o{ harbor_packages : packaged_as
    task_contracts ||--o{ model_benchmark_results : benchmarked_in
    model_registry ||--o{ model_pricing : priced_by
    model_registry ||--o{ model_benchmark_results : evaluated_in

    projects ||--o{ project_analyses : analyzed_by
    projects ||--o{ project_requirements : extracts
    projects ||--o{ engineering_tasks : decomposes_into
    projects ||--o{ optimization_scenarios : optimizes_to
    optimization_scenarios ||--o{ execution_plans : instantiates
    execution_plans ||--o{ budget_reservations : enforces_budget
    execution_plans ||--o{ project_execution_events : records
    execution_plans ||--o{ patch_approvals : stages_changes
    execution_plans ||--o{ project_outcome_reports : evaluated_by
    projects ||--o{ unified_workflow_runs : orchestrated_by
```

Migrations are strictly additive via Alembic (`0001_initial_orbit` → `0002_outcome_projects` → `0003_unified_orchestration`) and never delete existing user data.

---

## 4. 16-Stage Execution Lifecycle & Failure Recovery

```mermaid
flowchart TD
    S1["1. project_created -> 2. repo_imported -> 3. repo_analyzed"]
    S2["4. tasks_generated -> 5. tasks_verified -> 6. harbor_exported"]
    S3["7. benchmarks_executed -> 8. model_intel_updated"]
    S4["9. requirements_decomposed -> 10. scenarios_generated"]
    G1{"11. Human Plan Approval Gate"}
    S5["12. tasks_executed (Transactional Budget Reserve -> LLM -> Settle)"]
    S6["13. outputs_verified (verifier != implementer + Stage Patch)"]
    S7["14. spend_reconciled (Ledger + UsageRecord)"]
    G2{"15. Replan Needed? (>25% overrun or failure)"}
    G3{"Human Replan Approval Gate"}
    S8["16. outcome_reported (ProjectOutcomeReportRecord)"]

    S1 --> S2 --> S3 --> S4 --> G1
    G1 -- Approved --> S5 --> S6 --> S7 --> G2
    G2 -- No --> S8
    G2 -- Yes --> G3
    G3 -- Approved/Rejected --> S5
```

- **Crash Recovery**: Every stage writes an idempotent completion record in `unified_workflow_runs.stage_checkpoints_json`. Calling `POST /api/v1/orchestrator/workflows/{id}/resume` skips completed stages and resumes cleanly from the interrupted stage.
- **Bounded Failure Recovery**: `FailureRecoveryPolicy` classifies all 11 operational failures (`provider_timeout`, `rate_limit`, `invalid_model_response`, `container_failure`, `harbor_failure`, `test_failure`, `database_interruption`, `budget_exhaustion`, `conflicting_patch`, `dependency_failure`, `interrupted_workflow`) with strict per-class retry caps (`max_retries <= 3`; `0` for `budget_exhaustion` and `conflicting_patch`).
- **Safe Cancellation**: `POST /api/v1/orchestrator/workflows/{id}/cancel` transitions the workflow to `cancelled` and releases all active `reserved` rows in `budget_reservations`.
