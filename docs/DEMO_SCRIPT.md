# ORBIT Forge — Reproducible Live End-to-End Demo Script (5 Minutes)

## Setup Before Presenting
1. Start Docker Desktop (`--network=none` sandbox isolation & `harbor run`).
2. Start backend: `.\.venv\Scripts\uvicorn.exe orbit.api.main:app --host 127.0.0.1 --port 8000`
3. Start frontend: `cd frontend && npm run start` (open `http://localhost:3000`).

---

## Minute 1 — Verified Baseline & Repository Intelligence (Tabs A & B)
1. Open **A. Project Dashboard**: show live `API LIVE`, `Harbor v0.25.0`, Docker status, and configured providers (`Gemini`, `Groq`).
2. Open **B. Repo Intelligence**: inspect `pallets/click` pinned at `08b803cf32ceb2ae6a772c62d5da42757a897d44` (Tree-sitter + AST extraction, `2,628 passed` verified Docker baseline).

## Minute 2 — Autonomous Task Factory & Harbor v0.25.0 (Tabs C & D)
1. Open **C. Task Factory**: show the **4 VERIFIED** Click tasks across 4 categories (`feature_extension`, `edge_case_handling`, `api_compatibility`, `bug_fix`).
2. Open **D. Verification & Harbor**: show all 7 self-auditing gates (including AST mutation testing `80%–100%`), `harbor lint --json` = `[]`, and real `harbor run` evidence (`oracle = 1.0`, `nop = 0.0`, `reproducibility_verified = true`).

## Minute 3 — Empirical Model Intelligence (Tab E)
1. Open **E. Model Intelligence**: show the **20 real live Docker benchmark trials** across `gemini/gemini-2.5-flash` (`62.5%`, `\$0.002465`/success, Pareto-optimal), `groq/openai/gpt-oss-120b` (`60.0%`), and `groq/openai/gpt-oss-20b` (`50.0%`), with `0` synthetic rows and 5 Groq 429 infrastructure failures transparently excluded from model error rates.

## Minute 4 — Outcome Intelligence & 3-Scenario Budget Optimization (Tab F)
1. Open **F. Project & Budget Optimizer**: inspect the persisted **₹5,000 / 7-day** project or Click upgrade workflow.
2. Walk through **Intelligence Report** (including prompt-injection scanning), **Editable Task DAG & SVG Parallel Waves** (cycle detection + file-conflict isolation), and **3-Scenario Comparison** (`Budget Optimized`, `Balanced`, `Quality Optimized`) grounded strictly in real benchmark runs.

## Minute 5 — Unified 16-Stage Live Monitor, Approval Center & Outcome Report (Tabs G & H)
1. Open **G. Live Monitor & Approvals**: show the **16-stage crash-resumable stepper**, live **SSE LIVE** stream badge, **ACTUAL vs PROJECTED** spend + transactional budget reservation ledger.
2. Switch to **Approval Center**: approve an execution plan, inspect a live AI-generated patch (with independent verifier verdict `verifier != implementer`), approve & apply cleanly to isolated staging (original repo untouched), and demonstrate one-click **Rollback**.
3. Open **H. Final Outcome Report**: show independent classification, requirements/criteria passed, actual vs projected cost variance, and zero-orphan Data Consistency & Security Audit.
