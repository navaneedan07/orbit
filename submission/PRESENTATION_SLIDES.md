# ORBIT Forge — Hackathon Presentation (12 Slides)

> **Event**: Innodata AI Hackathon — Challenge 01 (Coding Task Factory)  
> **Integrity Note**: Every benchmark figure, verification result, and screenshot in this deck comes from real persisted execution on `pallets/click` (`08b803cf32ceb2ae6a772c62d5da42757a897d44`). Future capabilities are explicitly marked **Roadmap**.

---

## Slide 1 — Title: ORBIT Forge
**Autonomous Coding Benchmark Factory & Outcome-Driven AI Engineering Intelligence**
- Built for Innodata AI Hackathon — Challenge 01 (Coding Task Factory)
- Core Proposition: *"ORBIT Forge doesn't simply choose which AI model answers a prompt. It helps determine which AI capabilities can deliver verified engineering outcomes within a defined budget."*
- Visual: `screenshots/01_project_dashboard.png`

---

## Slide 2 — The Problem
**AI Coding Capability Is Hard to Measure and Harder to Budget**
- Static public benchmarks drift from real production repositories, custom APIs, and regression surfaces.
- Choosing models by per-token list price fails when cheaper models require retries or introduce subtle regressions.
- Engineering teams need **reproducible repository-grounded challenges** and **budget-constrained verified outcomes**.

---

## Slide 3 — Why Existing Approaches Are Insufficient
- **Static Benchmarks**: Fixed problem sets do not continuously reflect a team's own codebase, language version, or test harness.
- **Generic Token Routers**: Optimize single-call price or heuristic rules without measuring container-verified pass rates, regression rates, or retry expectations.
- **Unverified Coding Agents**: Often self-certify their own patches without independent verification, hard budget enforcement, or pre-apply rollback safety.

---

## Slide 4 — Our Solution: Closed-Loop Benchmark-to-Outcome Platform
**Three Integrated Systems in One 16-Stage Crash-Resumable Application**
1. **System A — Coding Task Factory & Harbor v0.25.0**: Turn any pinned repo commit into 7-gate-verified, containerized Harbor benchmark tasks.
2. **System B — Empirical Model Intelligence**: Benchmark real LLM providers in `--network=none` Docker containers and isolate infrastructure errors from coding reliability.
3. **System C — Outcome Intelligence & Budget Optimizer**: Decompose project PRDs into conflict-free DAGs, solve 3 deterministic budget scenarios, enforce transactional spending caps, verify independently, and adapt via approval-gated replanning.

---

## Slide 5 — Coding Task Factory (System A)
**Repository-Grounded Generation Without Dumping the Repo to an LLM**
- Real Verified Baseline: `https://github.com/pallets/click` @ `08b803cf32ceb2ae6a772c62d5da42757a897d44` (`2,628 passed, 24 skipped, 1 xfailed` in `21.01s` inside Docker).
- Tree-sitter + Python AST static extraction → 4 orthogonal tasks across 4 categories (`feature_extension`, `edge_case_handling`, `api_compatibility`, `bug_fix`).
- Reference patches validated via `git apply --check`; pytest suites explicitly mapped to acceptance criteria (`AC-1..AC-N`).
- **7-Gate Self-Auditing Engine**: Baseline, Discrimination, Reference Pass, Regression, **AST Mutation Testing (`80%–100%` kill rate)**, Alignment, Cleanliness.
- Visual: `screenshots/02_repo_intelligence.png` & `screenshots/03_coding_task_factory.png`

---

## Slide 6 — Harbor v0.25.0 Standardized Execution
**Reproducible, Containerized, Zero-Leakage Task Packages**
- Emits Harbor `v0.25.0` packages (`schema_version = "1.4"`, `verifier.environment_mode = "separate"`, pinned Docker base image & dependencies).
- Real `harbor lint --json` output: **`[]` (0 findings)** across all 4 Click packages.
- Real `harbor run` CLI evidence: **`oracle = 1.0` (PASS)** and **`nop = 0.0` (EXPECTED FAIL)** across all 4 tasks (`6` oracle-verified runs persisted, `reproducibility_verified = true`).
- Visual: `screenshots/04_verification_harbor.png`

---

## Slide 7 — Model Performance Intelligence (System B)
**Preliminary Live Empirical Findings (20 Real Docker Trials · 0 Synthetic)**
- `gemini/gemini-2.5-flash`: **`62.5%`** completion (`5/8`), `87.5%` repeat consistency, `0%` regressions, **`$0.002465`** avg cost/success, `16.12s`, `1.56s` TTFT (**Pareto-optimal**).
- `groq/openai/gpt-oss-120b`: **`60.0%`** completion (`3/5`, `1` HTTP 429 infra failure excluded), `78.2%` avg test pass rate, `0%` regressions, `$0.004861`/success.
- `groq/openai/gpt-oss-20b`: **`50.0%`** completion (`1/2`, `4` HTTP 429 infra failures excluded), `0%` regressions, `$0.006124`/success.
- **Key Insight**: Cheaper list tokens (`gpt-oss-20b`) cost **2.48× more per successful outcome** than `gemini-2.5-flash` once completion reliability is measured!
- Visual: `screenshots/05_model_intelligence.png`

---

## Slide 8 — Outcome Intelligence & Deterministic Budget Optimization (System C)
**From PRD & Budget to Verified Engineering Plan**
- Project Intelligence scans untrusted PRDs & repos for prompt-injection payloads (`5` adversarial classes).
- Task Decomposer validates DAG acyclicity (`CircularDependencyError` with `cycle_path`), enforces **file-conflict parallel wave isolation**, and computes 8-factor evidence-based risk profiles.
- Deterministic optimizer solves $\mathbb{E}[\text{Cost}_{i,m}] = \mathbb{E}[A(p_{i,m}, K_i)] \cdot (c_{i,m} + v_i)$ across **Budget Optimized**, **Balanced**, and **Quality Optimized** scenarios with hard budget caps and explicit cold-start mode.
- Visual: `screenshots/08_dependency_dag.png` & `screenshots/09_budget_scenarios.png`

---

## Slide 9 — Adaptive Execution, Transactional Budget Guard & Approval Center
**Safe Runtime Governance Under Concurrency & Failure**
- **Transactional Budget Guard**: Per-plan mutex + DB reservation ledger (`8`-thread concurrency stress test verified: max `2/8` succeed against `$1.00` cap, zero overspend).
- **Independent Verification**: Enforces `verifier_model_id != implementer_model_id`.
- **Approval-Gated Adaptive Replanning**: >25% cost overrun or verification failure pauses execution (`awaiting_replan_approval`) until human sign-off.
- **Safe Patch Staging & Atomic Rollback**: Original repo is **never** modified; approved patches write to isolated `data/staging_patches/` with pre-apply snapshot rollback.
- Visual: `screenshots/10_live_workflow_monitor.png` & `screenshots/11_approval_center.png`

---

## Slide 10 — Implemented Technical Architecture
- **30 SQLAlchemy Tables** (Alembic migrations `0001 -> 0002 -> 0003`, `0` referential orphans verified live).
- **60+ FastAPI REST & SSE Endpoints** with optional `ORBIT_API_AUTH_TOKEN` auth middleware.
- **Container Security**: `--network=none`, `--read-only`, UID `65534`, `2g` RAM, `2` CPU, `180s` timeout; Fernet key encryption + log secret redaction.
- Visual: `screenshots/13_system_architecture.png`

---

## Slide 11 — Official Live Demo & Automated Test Results
- **Automated Test Suite**: **`28 / 28` tests PASS** across `test_full_system_integration.py`, `test_outcome_intelligence.py`, `test_model_intelligence.py`, and `test_orbit_suite.py`, plus clean Next.js production build (`0` errors).
- **Official Live `pallets/click` 16-Stage Run (`₹2,500` cap)**:
  - `11` decomposed tasks, `3` feasible scenarios (`8.3%` / `46.0%` / `71.4%` joint prob).
  - Live execution (`gemini/gemini-2.5-flash` + independent verifier), transactional spend reconciled at `$0.001853` (`active_reserved = $0.000000`), patch approved to isolated staging with rollback snapshot, `0` DB orphans.
- Visual: `screenshots/12_final_outcome_report.png`

---

## Slide 12 — Roadmap & Conclusion
**Clearly Separated Future Roadmap (Not Yet Claimed as Built)**
- **Roadmap**: Autonomous AST patch/test synthesis & Harbor Dockerfiles for TypeScript (`colinhacks/zod`) and C++ (`open-source-parsers/jsoncpp`) repositories.
- **Roadmap**: Async Redis + distributed worker pool for large multi-model benchmark sweeps.
- **Roadmap**: Multi-tenant RBAC SSO and expanded 100+ trial cross-provider benchmark corpus (OpenAI, Anthropic, local Ollama).
- **Conclusion**: ORBIT Forge delivers a working, verifiable, reproducible foundation for outcome-driven AI software engineering.
