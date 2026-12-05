# ORBIT Forge — Release & Submission Checklist

- [x] **Security Hardening**: Docker `--network=none`, `--read-only`, UID `65534`, Fernet encryption, log redaction, prompt-injection scan, path-traversal guards, sliding-window rate limiter, optional `ORBIT_API_AUTH_TOKEN`, original-repo isolation.
- [x] **Coding Task Factory**: `4/4` verified `pallets/click` tasks (`08b803cf`) with `80%–100%` AST mutation kill rates.
- [x] **Harbor v0.25.0**: `harbor lint --json` = `[]`, live `harbor run` `oracle = 1.0`, `nop = 0.0` (`docs/HARBOR_VALIDATION.md`).
- [x] **Empirical Model Intelligence**: `20` real Docker trials (`0` synthetic), transparent infra exclusion, cold-start honesty.
- [x] **Optimizer & Budget Enforcement**: Deterministic 3-scenario solver, zero-budget & all-failing boundary tests, 8-thread concurrency-safe budget guard (`29/29` backend tests passing).
- [x] **Workflow Recovery**: 16-stage crash-resumable checkpoints, bounded 11-class failure recovery, safe cancellation.
- [x] **Redesigned Light-Theme Enterprise UI**: Stripe × Primer × Geist × Linear design system verified at `1440×900`, `1280×800`, `768×1024`, and `390×844`.
- [x] **CI/CD & Release Docs**: `.github/workflows/ci.yml`, `CHANGELOG.md`, `RELEASE_NOTES.md`, `docs/FINAL_AUDIT.md`, `docs/SECURITY_REVIEW.md`, `docs/TEST_RESULTS.md`, `docs/DEPLOYMENT.md`.
- [x] **Demo Video & Launch Film**: `demo_video.mp4` (`5m 02s` walkthrough) + `orbit_forge_launch_film.mp4` (`90–120s` pure motion graphics).
