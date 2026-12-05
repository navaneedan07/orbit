# ORBIT Forge — Automated Test Results Report

| Suite | Passed | Failed | Skipped / Deselected | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `backend/tests/test_full_system_integration.py` | **5** | 0 | 0 | Concurrent 8-thread budget reservations, patch apply + rollback, 11-class failure recovery, 16-stage orchestrator + crash resume + SSE + auth middleware, zero-budget & all-failing-models optimizer boundary |
| `backend/tests/test_outcome_intelligence.py` | **10** | 0 | 0 | Fits budget, exceeds budget, DAG dependencies + file-conflict waves, circular deps, cold-start mode, failing-model approval-gated replan, cost-overrun replan, verification failure classification, controlled import + prompt injection, full `/api/v1/projects/*` API |
| `backend/tests/test_model_intelligence.py` | **6** | 0 | 0 | Cost calculation, rate-limit/infra error handling, anti-leakage + SEARCH/REPLACE extraction, 5-way classification, infra exclusion + recommender, `/api/v1/benchmarks` & `/api/v1/analytics` |
| `backend/tests/test_orbit_suite.py` | **8** | 0 | 1 deselected | Secret cipher/redaction, Click baseline checkout & AST analysis, duplicate rejection, unavailable sandbox handling, all 4 Click contracts/patches/tests, AST mutator + 7-gate engine, real Harbor v0.25.0 `harbor lint`, Beta/Wilson optimizer. (1 long live-Docker E2E test deselected during fast unit runs; exercised live via `scripts/run_official_demo.py`.) |
| **Total Backend Automated Suite** | **29** | **0** | **1** | **100% pass rate on all executed tests** |
| **Frontend Production Build (`npm run build`)** | **PASS** | 0 | 0 | Clean TypeScript & Next.js 15.1.6 production bundle |
| **Alembic Migration Check (`alembic heads`)** | **PASS** | 0 | 0 | Linear head `0003_unified_orchestration` |
| **Official Live E2E Demo (`run_official_demo.py`)** | **PASS** | 0 | 0 | 16/16 stages live on `pallets/click`, `0` DB orphans |
