# ORBIT Forge — Security Review Report

| # | Area | Finding / Threat | Severity | Status & Mitigation |
| :-: | :--- | :--- | :---: | :--- |
| 1 | API Rate Limiting | Unbounded POST/PUT calls could trigger excessive LLM spend or DoS | Medium | **FIXED** — Added sliding-window rate limiter (`120 req/min` on mutating `/api/*` endpoints) in `orbit/api/main.py`. |
| 2 | Error Information Leakage | Unhandled exceptions could expose stack traces or paths | Medium | **FIXED** — Global middleware catches unexpected errors, logs redacted diagnostics server-side, returns generic 500 JSON, and sets `X-Content-Type-Options: nosniff` + `X-Frame-Options: DENY`. |
| 3 | API Authentication | Open local dev endpoints need auth boundary in shared deployments | High | **MITIGATED** — Optional `ORBIT_API_AUTH_TOKEN` middleware enforces `X-Orbit-API-Key` / `Bearer` token on all `/api/*` except `/api/health` (verified by automated test). |
| 4 | Container Isolation | Untrusted repo/test execution on host | Critical | **FIXED** — Docker sandbox enforces `--network=none`, `--read-only`, `--user 65534:65534`, `--memory=2g`, `--cpus=2`, `180s` timeout, zero host credential mounts, and container cleanup. |
| 5 | Path Traversal & Host FS Exposure | Malicious relative paths in uploads or staged patches | High | **FIXED** — `safe_resolve_within()` confines all uploads to `data/imports/` and patches to `data/staging_patches/`; traversal attempts raise `ValueError` (tested). |
| 6 | Unsafe AI Code Application | AI overwriting user repository directly | High | **FIXED** — `SafePatchApprovalManager` stages every change as `pending_approval`, never mutates original repo, writes only to isolated staging after approval with pre-apply rollback snapshot. |
| 7 | Concurrent Budget Bypass | Parallel requests overspending budget cap | High | **FIXED** — `TransactionalBudgetGuard` serializes per-plan reservations under mutex + DB check (`8`-thread concurrency test verified: max `2/8` succeed against `\$1.00` cap). |
| 8 | Prompt Injection & Secret Leaks | Adversarial text in PRDs/repos or API key leakage | High | **FIXED** — `scan_prompt_injection()` + `sanitize_untrusted_text()`, Fernet key encryption, regex `redact_secrets()`, hidden test isolation. |
| 9 | Unresolved Operational Risks | Local SQLite single-writer contention; `next@15.1.6` minor patch level; multi-user RBAC SSO | Low–Medium | **DOCUMENTED** — Use PostgreSQL 16 (`docker-compose.yml`), set `ORBIT_API_AUTH_TOKEN` + `ORBIT_ENCRYPTION_KEY`, and upgrade Next.js 15.x before public production hosting. |
