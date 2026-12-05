# ORBIT Forge — Technical Innovation Explanation

## 1. Core Thesis

AI software engineering teams face a measurement gap: public coding leaderboards test generic, static problems, while model routers typically optimize token price per API call rather than the **total cost of achieving a verified engineering outcome** on a specific codebase.

ORBIT Forge unifies an **Autonomous Coding Task Factory** with an **Empirical Outcome Intelligence Engine** so that repository-specific benchmark measurements directly drive project decomposition, budget-constrained model assignment, independent verification, and adaptive replanning.

---

## 2. How Each Core Mechanism Works

### A. Repository-Grounded Task Generation
Instead of prompting an LLM with an entire codebase, `RepositoryIntelligenceEngine` uses Tree-sitter and Python AST to extract symbol definitions, cyclomatic complexity, dependencies, and existing code-to-test mappings. `TaskDiscoveryEngine` selects orthogonal targets across distinct modules and categories (`bug_fix`, `feature_extension`, `edge_case_handling`, `api_compatibility`), deduplicates near-duplicates, and generates structured Pydantic task contracts with anti-leakage hygiene.

### B. Reference Solution & Executable Test Synthesis
For each contract, `ReferenceImplementationGenerator` synthesizes a minimal unified diff verified with `git apply --check`, while `TestGenerationEngine` creates executable pytest suites explicitly mapped to acceptance criteria (`AC-1`..`AC-N`) covering both fail-to-pass functional requirements and pass-to-pass regression invariants.

### C. Independent 7-Gate Verification & Harbor v0.25.0 Execution
The reference patch is never trusted on its own. `SelfAuditingVerificationEngine` executes 7 automated gates inside a `--network=none`, `--read-only`, non-root Docker container: baseline pass, test discrimination (new tests fail on baseline), reference pass, regression safety, **AST mutation testing** (mutating patch logic to confirm tests actually catch bugs), criterion alignment, and workspace cleanliness. Only tasks passing all 7 gates are packaged into Harbor v0.25.0 (`schema_version = "1.4"`, separate verifier environment), validated via `harbor lint --json`, and executed via real `harbor run` (`oracle = 1.0`, `nop = 0.0`).

### D. Empirical Model Measurement & Infrastructure Isolation
`BenchmarkExecutionEngine` runs multiple configured LLM providers against the exact same verified Harbor tasks inside isolated Docker containers. Crucially, outcomes use a **5-way classification** (`correct`, `partially_correct`, `failed`, `infrastructure_failure`, `inconclusive`) so provider rate limits (e.g., HTTP 429) or container issues are tracked transparently without distorting a model's coding reliability rate. `ModelPerformanceIntelligence` computes raw metrics alongside Beta-Binomial posterior means $\bar{p} = (1.5 + s)/(3.0 + n)$ and 95% Wilson confidence intervals.

### E. Deterministic Budget Optimization & Mathematical Model
Given a project PRD/repo, `ProjectDecomposerEngine` builds a cycle-checked DAG with **file-conflict wave isolation** (no two tasks editing the same file run in the same parallel wave), and `TaskIntelligenceEstimator` scores 8 complexity/risk factors from AST metrics and real benchmark variance.

`ScenarioOptimizerEngine` then solves three deterministic constrained plans (`Budget Optimized`, `Balanced`, `Quality Optimized`) strictly from real measured benchmarks (`include_synthetic = False`):

- **Baseline expected cost per success**: $c_{i,m} / p_{i,m}$
- **Bounded geometric retry attempts** (up to $K_i$ retries): $\mathbb{E}[A(p_{i,m}, K_i)] = \sum_{k=0}^{K_i} (1 - p_{i,m})^k$
- **Expected task cost including independent verification overhead $v_i$**: $\mathbb{E}[\text{Cost}_{i,m}] = \mathbb{E}[A(p_{i,m}, K_i)] \cdot (c_{i,m} + v_i)$
- **Effective task completion probability**: $P_{\text{done}}(i, m) = 1 - (1 - p_{i,m})^{K_i + 1}$
- **Joint project completion probability**: $P_{\text{project}} = \prod_i P_{\text{done}}(i, m_i)$
- **Critical-path duration across parallel waves**: $\sum_w \max_{i \in w} (\mathbb{E}[A_i] \cdot d_{i,m_i})$

Hard budget ceilings are never silently exceeded; if even the minimum-cost assignment + verification reserve exceeds the user's budget, the scenario sets `feasible = False`, reports the exact shortfall, and suggests concrete scope/budget/local-model trade-offs.

### F. Transactional Budget Guard, Independent Verification & Approval-Gated Replanning
At runtime, `TransactionalBudgetGuard` serializes per-plan reservations under a lock (`spent + active_reserved + req <= budget_cap`), preventing concurrent requests from overspending, and settles actual usage into `usage_records`. Every task output is evaluated by a strictly distinct verifier (`verifier_model_id != implementer_model_id`), and generated code is staged in `patch_approvals` without ever modifying the original repository until approved (with pre-apply rollback snapshots). If actual cost exceeds estimate by `>25%` or verification fails, `ProjectExecutionRunner` pauses at `awaiting_replan_approval` and proposes a recomputed plan for remaining tasks within the remaining budget — requiring explicit human sign-off before mutating plan assignments or budget caps.

---

## 3. Mathematical Assumptions & Limitations

1. **Independence across retry attempts**: The geometric retry expectation assumes attempts are conditionally independent given $p_{i,m}$; in practice, correlated errors on identical prompts can lower marginal retry gains, which is why ORBIT caps $K_i \in \{1, 2, 3\}$ and switches models during adaptive replanning after observed failures.
2. **Task-level independence in joint probability**: $\prod_i P_{\text{done}}(i, m_i)$ treats task outcomes as independent given DAG order; upstream errors can cascade, mitigated by verifying every wave before unlocking downstream dependencies.
3. **Small-sample uncertainty**: With small benchmark sample sizes ($n < 10$ per category), Beta(1.5, 1.5) shrinkage and cold-start priors (`low=50%, med=38%, high=26%`) intentionally act conservatively to avoid overclaiming.

---

## 4. How ORBIT Differs From Basic LLM Routers, Coding Agents & Static Benchmarks

- **Versus basic LLM routers**: Basic routers dispatch individual prompts using heuristic rules or per-token price; ORBIT optimizes multi-task project DAGs using container-verified pass rates, retry expectations, verification reserves, and transactional budget reservations.
- **Versus generic coding agents**: Coding agents focus on generating edits; ORBIT builds the self-auditing benchmark tasks, measures which models actually succeed on the codebase, enforces independent verification (`verifier != implementer`), and governs cost and patch approvals across the project lifecycle.
- **Versus static public benchmarks**: Static leaderboards can saturate or diverge from private/specific repos; ORBIT continuously generates and verifies repository-grounded Harbor packages directly from the target commit SHA.
