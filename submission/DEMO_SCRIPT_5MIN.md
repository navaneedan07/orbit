# ORBIT Forge — Live 5–7 Minute Hackathon Demo Script

Total target runtime: **6 minutes 00 seconds** (live app at `http://localhost:3000`, backend at `http://127.0.0.1:8000`).  
Fallback recording available at: `submission/video/demo_video.mp4` (**explicitly labeled as pre-recorded video if live infrastructure fails**).

---

## Pre-Demo Check (30 seconds before going on stage)
```powershell
# Confirm backend, frontend, and persisted live pallets/click workflow are ready:
curl.exe -s http://127.0.0.1:8000/api/health
# Optional clean reset + fresh live run:
.\.venv\Scripts\python.exe scripts\run_official_demo.py --reset --mode live
```

---

## Segment 1 — The Problem (0:00 – 0:30)
- **Screen**: Stay on `http://localhost:3000/#dashboard` (**A. Project Dashboard**).
- **Talking Points**:
  - "AI coding models improve every month, yet engineering teams still struggle with one basic question: which model will actually solve *our* repository's engineering tasks, without regressions, within our budget?"
  - "Public leaderboards test static problems, and cheap token prices hide expensive retries."

## Segment 2 — Product Overview (0:30 – 1:15)
- **Screen**: Highlight `API LIVE`, `Harbor v0.25.0`, Docker status, and click **I. System Architecture** (`/#architecture`).
- **Talking Points**:
  - "ORBIT Forge solves this by connecting three real systems in one 16-stage crash-resumable platform: an Autonomous Coding Task Factory with Harbor v0.25.0, an Empirical Model Intelligence engine, and an Outcome Intelligence Budget Optimizer."
  - Click **STAGE 05** and **STAGE 11** to show exact implemented modules and security boundaries (`--network=none`, transactional budget guard, original repo protection).

## Segment 3 — Coding Task Factory (1:15 – 2:45)
- **Screen**: Click **B. Repo Intelligence** (`/#repo-intel`) → **C. Task Factory** (`/#task-factory`).
- **Talking Points**:
  - "We pinned real repository `pallets/click` at commit `08b803cf` and verified its baseline inside Docker: `2,628` passing tests in `21` seconds."
  - "Instead of dumping the whole repo to an LLM, Tree-sitter and Python AST extract symbols, complexity, and test mappings."
  - "In **Task Factory**, ORBIT generated 4 orthogonal tasks across bug fix, feature extension, edge-case handling, and API compatibility."
  - Click `click-int-range-step-validation` to display the Pydantic requirements, acceptance criteria, unified diff (`git apply --check`), and pytest suite.

## Segment 4 — Harbor Execution & Verification (2:45 – 3:45)
- **Screen**: Click **D. Verification & Harbor** (`/#verification`).
- **Talking Points**:
  - "We never trust a reference patch by itself. Every task must clear all 7 self-auditing gates inside a `--network=none`, non-root Docker container — including AST mutation testing with `80%–100%` kill rates."
  - "Verified tasks export directly to Harbor v0.25.0 (`schema_version 1.4`), passing `harbor lint` with zero findings and live `harbor run` with `oracle = 1.0` and `nop = 0.0`."

## Segment 5 — Model Intelligence (3:45 – 4:45)
- **Screen**: Click **E. Model Intelligence** (`/#models`).
- **Talking Points**:
  - "Next, we benchmark real configured models against those verified tasks in isolated containers. Here are 20 real measured trials across Gemini 2.5 Flash, GPT-OSS-120B, and GPT-OSS-20B — zero synthetic data."
  - "Notice two critical engineering choices: first, 5 Groq HTTP 429 rate-limit errors are classified as infrastructure failures and excluded from model coding error rates. Second, Gemini 2.5 Flash achieved `62.5%` completion at `\$0.002465` per successful task — 2.48x cheaper per success than the cheaper-per-token 20B model."

## Segment 6 — Budget Optimization & Execution (4:45 – 6:15)
- **Screen**: Click **F. Project & Budget Optimizer** (`/#budget`) → **4. Dependency DAG** → **5. Budget & 3 Scenarios** → **G. Live Monitor & Approvals** (`/#execution`).
- **Talking Points**:
  - "Now we feed those real measurements into Outcome Intelligence for a `₹2,500` Click upgrade project."
  - "The interactive DAG enforces cycle detection and file-conflict wave isolation; clicking any node shows its 8-factor evidence-backed risk profile."
  - "The deterministic optimizer solves Budget Optimized, Balanced, and Quality Optimized scenarios using bounded geometric retries and hard budget caps — never silently overspending."
  - "In **Live Monitor & Approvals**, we see real-time SSE telemetry across all 16 checkpoints, our concurrency-safe transactional budget reservation ledger (`actual_spent = \$0.001853`, `active_reserved = \$0`), independent verification (`verifier != implementer`), and the **Approval Center** where generated patches apply strictly to isolated staging with one-click rollback — leaving the user's original repo untouched."

## Segment 7 — Results & Conclusion (6:15 – 6:45)
- **Screen**: Click **H. Final Outcome Report** (`/#report`).
- **Talking Points**:
  - "Finally, the independent outcome evaluator tracks verified requirements, acceptance criteria, and actual vs projected cost variance, backed by 28/28 passing automated tests and 0 referential orphans across 30 database tables."
  - "ORBIT Forge doesn't simply choose which AI model answers a prompt — it determines which AI capabilities deliver verified engineering outcomes within budget."
