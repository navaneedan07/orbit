# ORBIT Forge — Autonomous Coding Benchmark Factory & Outcome-Driven AI Engineering Intelligence

> *"ORBIT Forge doesn't simply choose which AI model answers a prompt. It helps determine which AI capabilities can deliver verified engineering outcomes within a defined budget."*

ORBIT Forge is an evidence-driven AI software engineering evaluation and budget optimization platform built for the **Innodata AI Hackathon — Challenge 01 (Coding Task Factory)**. It connects three integrated systems into one reproducible, crash-resumable 16-stage workflow:

1. **System A — Autonomous Coding Task Factory & Harbor v0.25.0 Integration**: Static repository analysis, orthogonal coding challenge generation, reference patch & pytest suite synthesis, 7-gate self-auditing Docker verification (including AST mutation testing), and Harbor v0.25.0 (`schema_version = "1.4"`) packaging and live `harbor run` execution (`oracle = 1.0`, `nop = 0.0`).
2. **System B — Empirical Model Performance Intelligence**: Provider-independent multi-model benchmarking (Google Gemini, Groq, OpenAI, Anthropic, OpenRouter, Ollama) inside `--network=none` Docker containers with real token usage, cost, TTFT, 5-way outcome classification (excluding infrastructure failures from model error rates), Beta-Binomial posteriors, 95% Wilson intervals, and Pareto frontier analysis.
3. **System C — Outcome Intelligence Engine & Budget Optimizer**: Project ingestion (GitHub URL, controlled backend import, or greenfield PRD), prompt-injection scanning, dependency-aware task DAG decomposition with file-conflict parallel wave isolation, 8-factor evidence-based risk estimation, deterministic 3-scenario budget optimization (`Budget Optimized`, `Balanced`, `Quality Optimized`), transactional concurrency-safe budget reservations, independent verification (`verifier != implementer`), approval-gated adaptive replanning, and safe patch staging with atomic rollback.

---

## Key Innovation

Most AI coding tools optimize single-call token price or rely on static public leaderboards that drift from real repositories. ORBIT Forge closes the loop between **repository-grounded benchmark generation** and **outcome-driven budget allocation**:

$$\mathbb{E}[\text{Task Cost}_{i,m}] = \mathbb{E}[A(p_{i,m}, K_i)] \cdot (c_{i,m} + v_i), \quad \mathbb{E}[A(p, K)] = \sum_{k=0}^{K}(1 - p)^k$$

where $p_{i,m}$ is the empirically measured posterior completion probability from real Harbor/Docker benchmark runs (or a clearly labeled conservative cold-start prior when unmeasured), $c_{i,m}$ is single-attempt inference cost, $v_i$ is independent verification overhead, and $K_i$ is the bounded retry allowance.

---

## Core Features

- **Repository Intelligence**: Tree-sitter + Python AST parsing, language/framework/dependency detection, cyclomatic complexity, module graph, and code-to-test mapping.
- **Coding Task Factory**: Generates structured Pydantic task contracts, verified reference patches (`git apply --check`), and criterion-mapped pytest suites across bug fixes, feature extensions, edge-case handling, and API compatibility.
- **7-Gate Self-Auditing Verification**: Baseline pass, test discrimination (fail-to-pass), reference pass, regression safety, AST mutation testing (`80%–100%` kill rate on verified tasks), requirement-test alignment, and workspace cleanliness inside `--network=none` non-root Docker containers.
- **Harbor v0.25.0 Native**: Emits `schema_version = "1.4"` packages (`verifier.environment_mode = "separate"`), validates with real `harbor lint --json` (`0` findings), and executes real `harbor run` (`oracle` + `nop`).
- **Empirical Model Intelligence**: Real measured trials (`20` live Gemini + Groq runs persisted, `0` synthetic rows) with transparent exclusion of rate-limit infrastructure errors.
- **3-Scenario Deterministic Budget Optimizer**: Supports `INR (₹)`, `USD ($)`, `EUR (€)`, and `GBP (£)`, hard budget ceilings (never silently overspends), and explicit cold-start mode.
- **Unified 16-Stage Orchestrator & Live Monitor**: Crash-resumable checkpoints, Server-Sent Events (SSE) live stream + polling fallback, transactional multi-thread budget reservations, Approval Center (plans, adaptive replans, staged patches with atomic rollback), and interactive System Architecture explorer.

---

## Architecture Overview

```text
Repository Input / Controlled Import / PRD
  -> Repository Intelligence (Tree-sitter + Python AST)
  -> Autonomous Coding Task Factory (Contracts + Reference Patches + Pytest)
  -> 7-Gate Self-Auditing Verification Engine (Docker --network=none)
  -> Harbor v0.25.0 Packaging & Execution (harbor lint + harbor run)
  -> Multi-Model Benchmarking (LiteLLM Adapters + Docker Sandbox)
  -> Model Performance Intelligence (Empirical Leaderboard + Pareto Frontier)
  -> Project Intelligence & Task DAG Decomposition (Prompt-Injection + Cycle/File-Conflict Isolation)
  -> Deterministic 3-Scenario Budget Optimizer (Budget / Balanced / Quality)
  -> Plan Approval Gate -> Orchestrated Execution + Transactional Budget Guard
  -> Independent Verification (verifier != implementer) + Staged Patch Approval & Rollback
  -> Approval-Gated Adaptive Replanning -> Final Verified Outcome Report
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed component, ER, and workflow diagrams.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Backend API | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Persistence | SQLite (`data/orbit.db` local dev) / PostgreSQL 16 + Redis 7 (`docker-compose.yml`) |
| Execution Isolation | Docker Engine (`--network=none`, `--read-only`, UID `65534`, CPU/RAM/timeout caps) |
| Benchmark Standard | Harbor CLI `v0.25.0` (`schema_version = "1.4"`) |
| LLM Adapters | LiteLLM + direct discovery across Gemini, Groq, OpenAI, Anthropic, OpenRouter, Ollama |
| Frontend Dashboard | Next.js 15.1.6, React 19, TypeScript, Tailwind CSS, Lucide Icons, SSE (`EventSource`) |

---

## Prerequisites

- **Python** `3.11+` (tested on `3.13.9`)
- **Node.js** `20+` and `npm` (tested on `v25.2.1`)
- **Docker Desktop** (Linux containers) for sandboxed verification & `harbor run`
- **Git** CLI
- Optional live LLM provider API keys in `.env` (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, or local `OLLAMA_BASE_URL`)

---

## Installation & Environment Configuration

```powershell
# 1. Clone and enter repository
cd c:\git\innodata

# 2. Create Python virtual environment and install backend + Harbor CLI
python -m venv .venv
.\.venv\Scripts\pip.exe install -e backend
.\.venv\Scripts\pip.exe install harbor==0.25.0

# 3. Install frontend dependencies and build
cd frontend
npm install
npm run build
cd ..

# 4. Configure environment variables (never commit .env!)
copy .env.example .env
# Edit .env and add GEMINI_API_KEY / GROQ_API_KEY (and optional ORBIT_API_AUTH_TOKEN)
```

---

## Database & Harbor Setup

```powershell
# Initialize SQLite tables or apply Alembic migrations (0001 -> 0002 -> 0003)
.\.venv\Scripts\python.exe -c "from orbit.db import init_db; init_db()"
# Or via Alembic:
cd backend
..\.venv\Scripts\alembic.exe upgrade head
cd ..

# Verify Harbor CLI v0.25.0
.\.venv\Scripts\harbor.exe --version
```

---

## Local Development & Docker Setup

```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000, OpenAPI at /docs)
.\.venv\Scripts\uvicorn.exe orbit.api.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js Production Frontend (http://localhost:3000)
cd frontend
npm run start
```

For full containerized stack with PostgreSQL 16 and Redis 7:

```powershell
docker compose up --build
```

---

## Running Tests & Official Demo

```powershell
# Run complete automated test suite (28 tests across all 4 modules)
.\.venv\Scripts\pytest.exe -v backend\tests\test_full_system_integration.py backend\tests\test_outcome_intelligence.py backend\tests\test_model_intelligence.py backend\tests\test_orbit_suite.py -k "not test_fastapi_end_to_end_factory_and_adaptive_replanning"

# Run the reproducible pallets/click end-to-end demo (with optional --reset)
.\.venv\Scripts\python.exe scripts\run_official_demo.py --reset --mode live
```

---

## Documentation Index

- **API Reference**: [docs/API.md](docs/API.md) (and interactive Swagger UI at `http://127.0.0.1:8000/docs`)
- **System Architecture**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Evaluation Methodology**: [docs/EVALUATION.md](docs/EVALUATION.md)
- **Security Architecture**: [docs/SECURITY.md](docs/SECURITY.md)
- **Official Demo Guide**: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md)
- **Known Limitations**: [docs/LIMITATIONS.md](docs/LIMITATIONS.md)
- **Hackathon Submission Pack**: [submission/BENCHMARK_EVIDENCE_REPORT.md](submission/BENCHMARK_EVIDENCE_REPORT.md), [submission/TECHNICAL_INNOVATION.md](submission/TECHNICAL_INNOVATION.md), [submission/PRESENTATION_SLIDES.md](submission/PRESENTATION_SLIDES.md), [submission/SUBMISSION_CHECKLIST.md](submission/SUBMISSION_CHECKLIST.md)
- **Rendered Demo Video**: [submission/video/demo_video.mp4](submission/video/demo_video.mp4)

---

## Security & Known Limitations Summary

- Untrusted code executes strictly inside `--network=none`, `--read-only`, non-root Docker containers (`UID 65534`, 2 GB RAM, 2 CPU, 180s timeout).
- API keys are never logged or returned in plaintext (Fernet symmetric encryption + regex redaction).
- Generated code patches are **never** applied directly to the user's original repository; every change requires explicit approval in the Approval Center and writes to isolated `data/staging_patches/` with an atomic rollback snapshot.
- See [docs/SECURITY.md](docs/SECURITY.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md) for full details.
