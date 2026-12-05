# ORBIT REST API Reference

Base URL (local): `http://localhost:8000`  
Interactive OpenAPI docs: `http://localhost:8000/docs`

| Group | Method & Path | Description |
| :--- | :--- | :--- |
| **Task Factory v1** | `POST /api/v1/task-factory/generate` | End-to-end pipeline: analyze baseline + run full baseline tests in Docker, generate tasks/patches/tests, run all 7 gates (A–G), export verified tasks to Harbor v0.25.0 (optionally run `harbor run`). |
| **Task Factory v1** | `GET /api/v1/task-factory/status` | Live pipeline stage progress (`analyzing_repository`, `generating_tasks`, `verifying_task`, `exporting_harbor`, `running_harbor`, `completed`). |
| **Task Factory v1** | `GET /api/v1/task-factory/tasks` | List generated tasks with verification and Harbor package status. |
| **Task Factory v1** | `GET /api/v1/task-factory/tasks/{task_id}` | Full task contract (problem statement, requirements, constraints, acceptance criteria, expected outcomes), unified diff, pytest suite, verification report, and sanitized Harbor package info. |
| **Task Factory v1** | `GET /api/v1/task-factory/tasks/{task_id}/verification` | Structured 7-gate (A–G) verification report (`VERIFIED` / `FAILED` / `INCONCLUSIVE`). |
| **Task Factory v1** | `GET /api/v1/task-factory/packages` (alias `/harbor-packages`) | List exported Harbor v0.25.0 packages with schema validity and `oracle`/`nop` rewards. |
| **Task Factory v1** | `POST /api/v1/task-factory/tasks/{task_id}/run-harbor` | Execute real `harbor run` CLI (`oracle` + `nop`) on an exported package. |
| Health | `GET /api/health` | Backend version, Harbor v0.25.0 version, Docker status, and configured LLM provider booleans (never reveals secrets). |
| Repo Intel | `GET /api/repositories` | List tracked repositories and latest baseline/analysis summaries. |
| Repo Intel | `POST /api/repositories/analyze` | Clone repo, checkout exact baseline commit SHA, run Tree-sitter/AST analysis. |
| Repo Intel | `GET /api/repositories/{repo_id}/analysis` | Return languages, frameworks, dependencies, module graph, file inventory, and indexed symbols. |
| Task Factory | `POST /api/repositories/{repo_id}/generate-tasks` | Discover distinct tasks (with duplicate detection), generate Pydantic contracts, verified reference patches, and pytest suites. |
| Task Factory | `GET /api/tasks` | List all generated coding tasks with patch, verification, and Harbor statuses. |
| Task Factory | `GET /api/tasks/{task_id}` | Full contract, unified diff, test code, criterion mapping, validation report, and Harbor package metadata. |
| Verification | `POST /api/tasks/{task_id}/verify` | Run all 7 self-auditing verification gates and persist `ValidationReportRecord`. |
| Harbor | `POST /api/tasks/{task_id}/build-harbor` | Emit Harbor v0.25.0 package (`schema_version = "1.4"`) and run `harbor lint --json`. |
| Harbor | `POST /api/tasks/{task_id}/run-harbor` | Invoke actual `harbor run` CLI (`oracle`, `nop`), capture stdout/stderr/rewards, and check reproducibility. |
| Verification | `GET /api/verifications` | Summary of all 7-gate reports and Harbor execution statuses. |
| **Models v1** | `GET /api/v1/models` | Registered models, published estimated pricing, capabilities, and live credential configuration status (never exposes secrets). |
| **Models v1** | `GET /api/v1/models/discover/{provider}` | Live model discovery for configured providers (`gemini`, `groq`, `openai`, `openrouter`, `ollama`). |
| **Models v1** | `GET /api/v1/models/leaderboard` | Multi-metric empirical leaderboard (completion rate, test pass rate, regression rate, consistency, cost/success, latency, TTFT, infra failures excluded) — real runs only by default. |
| **Models v1** | `GET` / `POST /api/v1/models/recommend` | Empirical model selection with confidence level, supporting evidence, alternatives, and explicit cold-start handling. |
| **Models v1** | `GET /api/v1/models/{model_id}/performance` | Single-model empirical breakdown by task category and difficulty. |
| **Benchmarks v1** | `POST /api/v1/benchmarks/run` | Execute selected configured models against VERIFIED tasks (with optional repeats & streaming TTFT) inside isolated `--network=none` Docker containers. |
| **Benchmarks v1** | `GET /api/v1/benchmarks/status` | Live benchmark batch progress and execution log tail. |
| **Benchmarks v1** | `GET /api/v1/benchmarks` | Paginated (`limit`/`offset`) and filterable (`model_id`, `task_id`, `category`, `difficulty`, `outcome`) list of benchmark runs. |
| **Benchmarks v1** | `GET /api/v1/benchmarks/{id}` | Full benchmark run detail including compile/test stdout, TTFT, cost basis (`provider_reported` vs `pricing_table_estimate`), and error details. |
| **Analytics v1** | `GET /api/v1/analytics/model-performance` | Answers best-by-category, lowest cost/success, highest reliability, fastest model, difficulty scaling, and Pareto cost-quality trade-off (returns `"Insufficient benchmark data"` when sparse). |
| Models | `GET /api/models` | Alias for `/api/v1/models`. |
| Models | `POST /api/models` | Register/update a model and store optional API key encrypted with Fernet. |
| Benchmarks | `POST /api/benchmarks/run` | Execute live multi-model benchmark on a verified task (reports `provider_unconfigured` or `docker_unavailable` honestly if blocked). |
| Benchmarks | `POST /api/benchmarks/seed-demo` | Seed explicitly labeled `SYNTHETIC DEMO` benchmark records (`is_synthetic=true`) for offline optimizer demoing. |
| Benchmarks | `GET /api/benchmarks/profiles` | Confidence-aware Beta posterior & 95% Wilson CI profiles grouped by model and task category. |
| Planner | `POST /api/workflows/plan` | Decompose project requirements into a DAG and solve deterministic constrained budget optimization. |
| Workflows | `GET /api/workflows` | List planned and executed workflows with spend & remaining budget. |
| Workflows | `GET /api/workflows/{workflow_id}` | Full workflow state: tasks, routing decisions, budget allocation revisions, events, evaluations, handoff contexts. |
| Execution | `POST /api/workflows/{workflow_id}/execute-step` | Execute next dependency-ready task via live configured LLM provider. |
| Execution | `POST /api/workflows/{workflow_id}/simulate-step` | Explicitly labeled `SYNTHETIC DEMO` step (pass or injected failure) demonstrating real-time Bayesian feedback & adaptive replanning. |
| **Outcome Intel v1** | `POST /api/v1/projects` | Create project from GitHub URL, controlled backend file import (`uploaded_files`), or greenfield PRD with budget (`INR`/`USD`/`EUR`/`GBP`) and deadline. |
| **Outcome Intel v1** | `GET /api/v1/projects` | Paginated (`limit`/`offset`) list of projects with budget and lifecycle status. |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/analyze` | Generate structured Project Intelligence Report (languages, frameworks, architecture, dependencies, modules, tests, build configs, tech debt, missing functionality, prompt-injection warnings). |
| **Outcome Intel v1** | `GET /api/v1/projects/{project_id}/intelligence` | Retrieve latest Project Intelligence Report and extracted PRD requirements. |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/decompose` | Decompose project requirements into a validated, dependency-aware engineering task DAG across 8 task types with conflict-free parallel waves and 8-factor risk estimation. |
| **Outcome Intel v1** | `GET /api/v1/projects/{project_id}/tasks` | Retrieve engineering task DAG, parallel waves, and risk/complexity evidence. |
| **Outcome Intel v1** | `PUT /api/v1/projects/{project_id}/tasks` | Edit task graph before optimization/execution (enforces cycle detection with `cycle_path` and file-conflict wave isolation). |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/optimize` | Deterministic 3-scenario budget optimizer (`budget_optimized`, `balanced`, `quality_optimized`) consuming real measured benchmark runs (`include_synthetic=false`), with explicit cold-start mode and hard budget cap enforcement. |
| **Outcome Intel v1** | `GET /api/v1/projects/{project_id}/scenarios` | Compare all 3 optimization scenarios alongside real model leaderboard evidence and live provider status. |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/plans/{plan_id}/approve` | Explicitly approve an execution plan before task execution begins. |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/execute` | Execute next dependency-ready task (`live` LLM or clearly-labeled `demo` mode) with independent verifier (`verifier != implementer`) and hard budget ceiling enforcement. |
| **Outcome Intel v1** | `GET /api/v1/projects/{project_id}/execution` | Retrieve active plan state, spend vs budget cap, execution waves, pending approval-gated replan proposal, and audit event log. |
| **Outcome Intel v1** | `POST /api/v1/projects/{project_id}/replan` | Explicitly approve or reject an adaptive replanning proposal (with optional user-approved budget update). |
| **Outcome Intel v1** | `GET /api/v1/projects/{project_id}/outcome` | Independent Project Outcome Evaluator classifying project as `fully_completed`, `partially_completed`, `failed`, `blocked`, or `awaiting_human_approval`. |
| **Orchestrator v1** | `POST /api/v1/orchestrator/workflows` | Launch a unified 16-stage end-to-end workflow with durable checkpoints (optionally advancing automatically to the Plan Approval gate). |
| **Orchestrator v1** | `GET /api/v1/orchestrator/workflows` | Paginated list of unified end-to-end workflow runs and progress. |
| **Orchestrator v1** | `GET /api/v1/orchestrator/workflows/{workflow_id}` | Full DB-backed live snapshot: 16-stage checkpoints, task queue, scenarios, transactional budget ledger, actual vs projected spend, patch approvals, events, and outcome. |
| **Orchestrator v1** | `POST /api/v1/orchestrator/workflows/{workflow_id}/advance` | Advance workflow stages idempotently until next human approval gate or completion. |
| **Orchestrator v1** | `POST /api/v1/orchestrator/workflows/{workflow_id}/resume` | Safely resume an interrupted, paused, or retryable failed workflow from its last persisted checkpoint. |
| **Orchestrator v1** | `POST /api/v1/orchestrator/workflows/{workflow_id}/cancel` | Cancel workflow and atomically release all active transactional budget reservations. |
| **Orchestrator v1** | `GET /api/v1/orchestrator/workflows/{workflow_id}/stream` | Server-Sent Events (`text/event-stream`) live monitoring stream emitting real DB snapshots. |
| **Approval Center** | `GET /api/v1/orchestrator/approvals` | Unified Approval Center aggregating pending execution plans, pending adaptive replans, and staged code patches. |
| **Approval Center** | `POST /api/v1/orchestrator/patches/{approval_id}/decide` | Explicitly approve (and apply cleanly to isolated `data/staging_patches/` with rollback snapshot) or reject a generated patch — never touches original repo. |
| **Approval Center** | `POST /api/v1/orchestrator/patches/{approval_id}/rollback` | Atomically restore staged files from pre-apply backup snapshot and mark patch `rolled_back`. |
| **Security Audit** | `GET /api/v1/orchestrator/audit` | Real-time referential integrity check (0 orphans) and operational security posture report. |
