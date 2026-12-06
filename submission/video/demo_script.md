# ORBIT Forge — Official Product Demonstration Video Script

- **Target Duration**: ~5 minutes 45 seconds – 6 minutes 10 seconds
- **Resolution & Format**: 1920×1080, 30 FPS, H.264 / AAC MP4 (`submission/video/demo_video.mp4`)
- **Voice**: `en-US-AndrewNeural` (natural developer-infrastructure narration)
- **Visual Sources**: Genuine 1920×1080 screen recordings of live ORBIT Forge (`http://localhost:3000`) + real terminal Harbor/pytest evidence + clean neutral graphics cards. Zero fake dashboards or fabricated benchmark results.

---

## Scene 1 — Opening (~0:00–0:25)
- **Visuals**: Opening title card transitioning smoothly into the live ORBIT Forge Project Dashboard (`clip_01_dashboard.webm`).
- **Narration**:
  > AI coding models are becoming increasingly capable. But choosing the right model for real engineering work remains difficult. How do we know which model actually solves the task, how much it costs, and whether the result works? This is ORBIT Forge — an autonomous coding benchmark factory and outcome-driven AI engineering intelligence platform.

## Scene 2 — The Problem (~0:25–0:55)
- **Visuals**: Clean neutral developer-infrastructure problem graphic (`card_problem.png`) transitioning into ORBIT's Interactive System Architecture overview.
- **Narration**:
  > Static public benchmarks do not continuously represent the architecture, dependencies, or regression surfaces of every repository. Meanwhile, choosing models purely by per-token list price or generic rankings often backfires when cheaper models require repeated retries or break existing tests. Engineering teams need verified software outcomes inside a hard, predictable budget.

## Scene 3 — Coding Task Factory (~0:55–2:00)
- **Visuals**: Live screen recording of Tab B (Repository Intelligence on `pallets/click`) and Tab C (Coding Task Factory showing all 4 verified Click tasks, task contract, requirements, acceptance criteria, unified diff, and pytest suite — `clip_02_task_factory.webm`).
- **Narration**:
  > ORBIT Forge starts with a real repository pinned to an exact Git commit. Here, we imported pallets slash click at commit 08b803cf and verified its unmodified baseline inside Docker: two thousand six hundred twenty-eight passing tests in twenty-one seconds. Instead of dumping the entire repository into an LLM, Tree-sitter and Python AST extract symbols, cyclomatic complexity, dependencies, and code-to-test mappings. Using that structural map, the Coding Task Factory generates four orthogonal challenges across bug fixes, feature extensions, edge-case handling, and API compatibility. Every task includes explicit requirements, acceptance criteria, a verified unified diff validated by git apply check, and an executable pytest suite mapped directly to each criterion.

## Scene 4 — Harbor Integration & Verification (~2:00–2:40)
- **Visuals**: Live screen recording of Tab D (7-Gate Verification Center & Harbor v0.25.0 packages — `clip_03_harbor.webm`) paired with real terminal evidence card (`card_harbor_terminal.png`) showing actual `harbor lint --json` (`[]`), `harbor run` (`oracle = 1.0`, `nop = 0.0`), and AST mutation kill rates (`80%–100%`).
- **Narration**:
  > A reference patch is never allowed to certify itself. Every generated task must clear seven automated verification gates inside a network-isolated, read-only, non-root Docker container — including live AST mutation testing that achieved eighty to one hundred percent kill rates across all four tasks. Verified tasks export directly into Harbor version 0.25.0 packages using schema version 1.4 with a separate verifier environment. Every package passed harbor lint with zero findings, and real harbor run trials confirmed oracle reward 1.0 and nop reward 0.0 with full reproducibility.

## Scene 5 — Model Intelligence (~2:40–3:35)
- **Visuals**: Live screen recording of Tab E (Model Intelligence Dashboard — `clip_04_model_intelligence.webm`) showing live configured providers (Gemini and Groq), unconfigured provider status honesty, the 20 real Docker benchmark trials, leaderboard metrics, and cost-quality Pareto comparison.
- **Narration**:
  > Next, ORBIT benchmarks configured AI models against those verified Harbor tasks in isolated containers. Here we see twenty real live trials across Gemini 2.5 Flash, GPT-OSS 120B, and GPT-OSS 20B, with zero synthetic rows and unconfigured providers transparently reported rather than fabricated. Five Groq rate-limit errors are isolated as infrastructure failures so they never distort coding reliability. Even in this preliminary dataset, a critical insight emerges: Gemini 2.5 Flash achieved sixty-two point five percent task completion at zero point zero zero two four six five dollars per successful task — nearly two point five times cheaper per verified success than the lower-priced-per-token 20B model.

## Scene 6 — Outcome Intelligence & Budget Optimization (~3:35–4:50)
- **Visuals**: Live screen recording of Tab F (Project Intelligence Report, Requirements & Editable Tasks, Interactive SVG Parallel-Wave Dependency DAG with 8-factor risk evidence inspector, and 3-Scenario Budget Optimization — `clip_05_outcome_budget.webm`).
- **Narration**:
  > Those real empirical measurements directly power ORBIT's Outcome Intelligence Engine. Given a repository, a product requirements document, a deadline, and a fixed budget — here two thousand five hundred rupees for our pallets slash click upgrade — ORBIT scans untrusted text for prompt-injection payloads and decomposes the specification into a validated dependency DAG. Tasks editing overlapping files are automatically serialized into separate parallel waves, and each node carries an eight-factor complexity and risk profile grounded in static analysis and real benchmark variance. The deterministic optimizer then computes three constrained scenarios — Budget Optimized, Balanced, and Quality Optimized — using bounded geometric retries, verification reserves, and hard budget caps that never silently overspend. When real benchmark history is missing, ORBIT explicitly activates cold-start mode with documented uncertainty rather than inventing scores.

## Scene 7 — Adaptive Execution, Budget Guard & Outcome Report (~4:50–5:40)
- **Visuals**: Live screen recording of Tab G (16-Stage Live Workflow Monitor with SSE live telemetry, transactional budget reservation ledger, Approval Center showing staged patch and atomic rollback), Tab H (Final Outcome Report), and Tab I (Interactive System Architecture — `clip_06_execution_and_arch.webm`).
- **Narration**:
  > Once an engineer approves a scenario, ORBIT's sixteen-stage crash-resumable orchestrator executes tasks through a concurrency-safe transactional budget guard that reserves maximum estimated cost before every call and settles actual spend into usage records. Every implementation is evaluated by a strictly independent verifier — never the same model — and generated patches are staged in the Approval Center with pre-apply rollback snapshots, leaving the user's original repository untouched. If actual spend exceeds estimates by more than twenty-five percent or verification fails, execution pauses for approval-gated adaptive replanning. Finally, the outcome report records verified requirements, actual versus projected cost, and a zero-orphan integrity audit across all thirty database tables.

## Scene 8 — Closing (~5:40–6:00)
- **Visuals**: Clean closing brand card (`card_closing.png`) with verified milestone summary (`28/28 tests passing · 4/4 Harbor oracle=1.0 · 20 real trials · 0 orphans`).
- **Narration**:
  > ORBIT Forge doesn't simply choose which AI model answers a prompt. It helps determine which AI capabilities can deliver verified engineering outcomes within a budget. Built for the Innodata AI Hackathon.
