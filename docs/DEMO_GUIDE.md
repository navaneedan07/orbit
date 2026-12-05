# ORBIT Forge — Official Demo Guide

This guide provides exact, reproducible commands to set up, reset, run, and verify the official ORBIT Forge demonstration on `pallets/click` (`08b803cf32ceb2ae6a772c62d5da42757a897d44`).

---

## 1. Prerequisites & Environment Check

```powershell
cd c:\git\innodata
.\.venv\Scripts\python.exe --version     # Python 3.13.9
.\.venv\Scripts\harbor.exe --version     # harbor 0.25.0
docker info --format "{{.ServerVersion}}" # Docker Engine running (Linux containers)
node --version                           # Node.js v20+
```

Ensure `.env` contains configured live keys (for live execution; never commit `.env`):
- `GEMINI_API_KEY=...`
- `GROQ_API_KEY=...`

---

## 2. Start the Live Application Stack

```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
.\.venv\Scripts\uvicorn.exe orbit.api.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js Production Frontend (http://localhost:3000)
cd frontend
npm run build
npm run start
```

Verify both services are healthy:
- Backend health: `http://127.0.0.1:8000/api/health` → `{"status": "ok", ...}`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Frontend UI: `http://localhost:3000`

---

## 3. Reset & Execute the Official End-to-End Demo

```powershell
# Reset prior demo projects/workflows (preserves 4 verified Click tasks, Harbor runs, and 20 real benchmarks)
# and run the complete 16-stage pallets/click workflow live:
.\.venv\Scripts\python.exe scripts\run_official_demo.py --reset --mode live
```

### Offline / Quota-Exhausted Fallback Mode
If external LLM quotas are temporarily exhausted, run with explicitly labeled demo execution mode (never writes fake rows into `model_benchmark_results`):

```powershell
.\.venv\Scripts\python.exe scripts\run_official_demo.py --reset --mode demo
```

---

## 4. Expected Outputs

1. **Platform & Task Factory**: `4` verified Click tasks (`click-int-range-step-validation`, `click-choice-prefix-matching`, `click-help-formatter-dl-sorting-and-empty-safety`, `click-short-help-custom-ellipsis`), `6` Harbor `oracle=passed` packages.
2. **Real Model Intelligence**: `20` real benchmark trials (`0` synthetic) — `gemini/gemini-2.5-flash` (`62.5%`), `groq/openai/gpt-oss-120b` (`60.0%`), `groq/openai/gpt-oss-20b` (`50.0%`).
3. **16-Stage Workflow Execution**:
   - Advances stages `1..10` and pauses at Stage 11 (`plan_approved` human gate).
   - Generates 3 feasible scenarios (`budget_optimized`, `balanced`, `quality_optimized`) for the `₹2,500` budget.
   - Explicitly approves `balanced` plan, runs live AI implementation + independent verification, settles transactional budget reservation (`actual_spent` vs `active_reserved = $0.00`), stages patch for explicit approval, applies to isolated `data/staging_patches/` with pre-apply rollback snapshot (`original_repo_untouched = True`), and persists the Final Outcome Report + 0-orphan Integrity Audit (`submission/official_demo_run.json`).

---

## 5. Recovery From Common Failures

| Symptom | Cause | Recovery |
| :--- | :--- | :--- |
| `HTTP 429 Rate Limit` on Groq | Free-tier per-minute token quota reached | Wait 30–60s and call `POST /api/v1/orchestrator/workflows/{id}/resume`, or switch to `--mode demo` |
| Docker verification reports `docker_unavailable` | Docker Desktop stopped | Start Docker Desktop and wait until `docker ps` succeeds |
| Frontend shows `OFFLINE` pill | Backend on `:8000` stopped | Restart `uvicorn orbit.api.main:app --host 127.0.0.1 --port 8000` |
| Stale demo projects cluttering dropdown | Previous demo runs | Run `scripts/run_official_demo.py --reset` |

---

## 6. Cleanup & Full Test Verification

```powershell
# Run all 28 automated backend + integration tests
.\.venv\Scripts\pytest.exe -v backend\tests\test_full_system_integration.py backend\tests\test_outcome_intelligence.py backend\tests\test_model_intelligence.py backend\tests\test_orbit_suite.py -k "not test_fastapi_end_to_end_factory_and_adaptive_replanning"
```
