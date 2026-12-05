# ORBIT Forge — Evaluation & Benchmark Methodology

This document details how ORBIT Forge generates coding challenges, verifies task validity, evaluates AI models, calculates real costs, and translates empirical benchmark evidence into budget-aware model assignments.

---

## 1. Repository-Grounded Task Generation Methodology

1. **Pinned Baseline Checkout**: Every target repository is cloned and pinned to an exact 40-character Git commit SHA (verified baseline: `https://github.com/pallets/click` @ `08b803cf32ceb2ae6a772c62d5da42757a897d44`).
2. **Baseline Verification Gate**: The unmodified repository's existing test suite runs inside an isolated `--network=none` Docker container (`orbit-click-sandbox:py312-pager`, Python 3.12.8, pytest 8.3.4). Observed baseline: `2,628 passed, 24 skipped, 1 xfailed` in `21.01s`.
3. **Static Structure Analysis**: Tree-sitter + Python AST extracts symbols, cyclomatic complexity, dependencies, public APIs, and code-to-test mappings without sending the entire repository to an LLM.
4. **Orthogonal Task Discovery**: Generates distinct challenges across 4 categories (`feature_extension`, `edge_case_handling`, `api_compatibility`, `bug_fix`) with fingerprint/similarity deduplication and anti-leakage contract sanitization.
5. **Reference Implementation & Test Synthesis**: Produces a clean unified diff (validated by `git apply --check`) and executable pytest suite explicitly mapped to acceptance criteria (`AC-1`..`AC-N`) with both fail-to-pass and pass-to-pass checks.

---

## 2. Seven-Gate Self-Auditing Verification Engine

A generated coding task is marked `VERIFIED` **only** if all 7 independent gates pass inside Docker:

| Gate | Purpose | Pass Criterion |
| :--- | :--- | :--- |
| **A. Baseline** | Ensure unmodified repository is healthy | Existing pytest suite passes |
| **B. Discrimination** | Prevent vacuous tests | Newly generated tests FAIL on unmodified baseline |
| **C. Reference Solution** | Confirm solvability | Reference patch applies cleanly and makes all new tests PASS |
| **D. Regression** | Preserve existing API behavior | Existing test suite still passes with reference patch applied (0 regressions) |
| **E. AST Mutation Testing** | Audit test suite strength | Mutating reference patch lines via Python AST (`orbit/verification/mutator.py`) causes generated tests to fail (observed kill rates: `80%–100%`) |
| **F. Requirement Alignment** | Traceability check | Every acceptance criterion maps to executable test assertions |
| **G. Cleanliness & Reproducibility** | Artifact hygiene | No stray files, no test leakage into prompt, clean container teardown |

---

## 3. Harbor v0.25.0 Standardized Packaging & Execution

Verified tasks are emitted as Harbor v0.25.0 packages (`schema_version = "1.4"`, `verifier.environment_mode = "separate"`, pinned Docker base image & dependencies):
- Schema validation runs real `harbor lint --json` (requiring `[]`, exit code `0`).
- Containerized execution runs real `harbor run` with both `oracle` (reference solution must score `1.0`) and `nop` (empty solution must score `0.0`), recording stdout/stderr and reproducibility status.

---

## 4. Model Evaluation Metrics & 5-Way Classification

Every model trial runs in a fresh isolated Docker container on the exact same task contract and test suite. Outcomes are classified into 5 mutually exclusive categories:

- `correct`: Patch applies cleanly, 100% of new task tests pass, 0 regression failures.
- `partially_correct`: Patch applies and passes >0% (but <100%) of new tests, or has partial regressions.
- `failed`: Patch fails to apply, fails to compile, or passes 0% of new tests.
- `infrastructure_failure`: HTTP 429 rate-limit exhaustion, timeout, or transient provider/container infrastructure error — **excluded from model failure rates** and reported transparently.
- `inconclusive`: Ambiguous runner termination — also excluded from model error rates.

### Metrics Computed Strictly From Valid Real Runs (`is_synthetic = False`)
- **Task Completion Rate**: $\hat{p} = s / n$
- **Beta-Binomial Posterior Mean**: $\bar{p} = \frac{1.5 + s}{3.0 + n}$ (prevents overclaiming from small $n$)
- **95% Wilson Score Confidence Interval**: Standard binomial confidence interval for $s / n$
- **Average Test Pass Rate**, **Regression Rate**, **Cross-Repeat Consistency Rate** (majority agreement across repeated attempts on the same task)
- **Average Cost per Successful Task**: $\frac{\sum \text{valid spend}}{s}$
- **Average Duration & Streaming Time-To-First-Token (TTFT)**
- **Composite Score** (always displayed alongside raw metrics):
  $$0.55 \cdot \text{completion} + 0.25 \cdot \text{test\_pass} + 0.10 \cdot (1 - \text{regression}) + 0.10 \cdot \text{consistency}$$

---

## 5. Cost Calculation Methodology

- When a provider returns exact billing cost (`_hidden_params["response_cost"]`), ORBIT records `cost_source = "provider_reported"`.
- Otherwise, ORBIT calculates exact token cost from captured prompt/completion token counts and the versioned `model_pricing` table (`cost_source = "pricing_table_estimate"`), or `"local_free"` (`$0.00`) for local Ollama models.
- During budget optimization, expected task cost under bounded geometric retries ($K_i$) is:
  $$\mathbb{E}[\text{Cost}_{i,m}] = \left(\sum_{k=0}^{K_i} (1 - p_{i,m})^k\right) \cdot (c_{i,m} + v_i)$$
  where $c_{i,m}$ blends task-scaled token cost with empirical model attempt cost, and $v_i$ accounts for independent verifier overhead.

---

## 6. Experimental Limitations & Reproducibility

- **Preliminary Sample Size**: The live benchmark dataset currently contains **20 real trials** across 3 models (`gemini/gemini-2.5-flash`, `groq/openai/gpt-oss-120b`, `groq/openai/gpt-oss-20b`) on 4 verified `pallets/click` tasks (`15` valid + `5` Groq 429 infra failures). Findings are **preliminary** and will tighten as additional repositories and repeats are executed.
- **Cold-Start Handling**: Models without real measured runs are never given fabricated scores; ORBIT explicitly enables `cold_start_mode` with conservative priors (`low=50%, medium=38%, high=26%`) and flags low confidence.
- **Reproducibility**: Run `pytest` on all 4 backend test suites (28 tests) and `scripts/run_official_demo.py --reset --mode live` to reproduce the full end-to-end pipeline.
