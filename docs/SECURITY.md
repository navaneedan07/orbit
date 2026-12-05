# ORBIT Forge — Security Architecture & Operational Threat Model

ORBIT Forge executes untrusted repository code, processes untrusted PRDs/comments, manages third-party LLM credentials, and enforces hard financial spending caps. All security controls below are implemented and verified in automated tests.

---

## 1. Threat Model & Mitigations

| Threat Surface | Risk | Implemented Mitigation | Source |
| :--- | :--- | :--- | :--- |
| Untrusted code execution | Arbitrary host execution, network exfiltration, fork bombs | Docker sandbox with `--network=none`, `--read-only`, non-root `--user 65534:65534`, `--memory=2g`, `--cpus=2`, `--pids-limit=256`, hard `180s` timeout | `orbit/verification/sandbox.py`, `orbit/config.py` |
| Arbitrary host filesystem access | Path traversal (`../../etc/passwd`) or reading host secrets | `safe_resolve_within()` confines all uploads to `data/imports/<workspace_id>` and staged patches to `data/staging_patches/<project_id>`; raw host paths are never exposed in `/api/v1/projects` or `/api/v1/orchestrator` responses | `orbit/security.py`, `orbit/outcome_intel/project_intel.py`, `orbit/orchestration/patch_manager.py` |
| API key exposure | Credential leaks in DB, API responses, logs, or UI | Fernet symmetric encryption (`SecretCipher`), regex secret redaction (`redact_secrets`) on all logs/errors/diffs, `/api/health` and `/api/v1/models` return booleans only (`configured: true/false`) | `orbit/security.py`, `orbit/providers/llm.py` |
| Prompt injection in repo / PRD | Malicious instructions inside READMEs, comments, or PRDs attempting verifier bypass or secret exfiltration | `scan_prompt_injection()` flags 5 adversarial pattern classes (`instruction_override`, `system_prompt_exfil`, `destructive_shell`, `jailbreak_role_switch`, `verifier_bypass`) in `ProjectAnalysisRecord`; `sanitize_untrusted_text()` neutralizes directives before LLM prompts | `orbit/outcome_intel/project_intel.py` |
| Unsafe AI patch application | AI overwriting user source code directly | Generated patches are ALWAYS staged as `PatchApprovalRecord(status="pending_approval")`. Original repository is **never** mutated; approved patches write strictly to isolated `data/staging_patches/` after capturing `backup_snapshot_json` for atomic rollback | `orbit/orchestration/patch_manager.py` |
| Budget bypass & concurrency races | Concurrent invocations overspending user's budget cap | `TransactionalBudgetGuard` serializes per-plan reservations with mutex + DB check (`spent + active_reserved + req <= cap`), idempotency keys, atomic settlement into `UsageRecord`, and release on failure/cancel | `orbit/orchestration/budget_guard.py` |
| Self-certification bias | Same LLM grading its own patch | Hard invariant `verifier_model_id != implementer_model_id` enforced in optimizer, runner, and outcome evaluator | `orbit/outcome_intel/project_runner.py` |
| Unauthorized API access | Unauthenticated access in shared deployments | Optional `ORBIT_API_AUTH_TOKEN` middleware enforces `X-Orbit-API-Key` or `Authorization: Bearer <token>` on all `/api/*` endpoints (excluding `/api/health`) when configured | `orbit/api/main.py` |

---

## 2. Audit Logging & Live Integrity Endpoint

- Every plan approval, budget reservation/settlement/block, task execution, verification verdict, replan proposal/decision, patch approval/rejection/rollback, and workflow cancellation is durably persisted in `project_execution_events`, `budget_reservations`, `patch_approvals`, and `unified_workflow_runs.audit_log_json`.
- `GET /api/v1/orchestrator/audit` verifies live referential integrity (checking for 0 orphaned tasks, Harbor packages, benchmarks, and plans) and reports active security controls in real time.

---

## 3. Operational Recommendations Before Public Exposure

1. Set a strong random `ORBIT_ENCRYPTION_KEY` (32-byte Fernet key) and `ORBIT_API_AUTH_TOKEN` in production `.env`.
2. Switch `DATABASE_URL` from local SQLite to PostgreSQL 16 (wired in `docker-compose.yml`) for multi-worker concurrency.
3. Upgrade `next@15.1.6` to the latest patched Next.js 15.x release and restrict `CORS_ORIGINS` to your production domain.
