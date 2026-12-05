# ORBIT Forge — Harbor v0.25.0 Compatibility & Validation Evidence

## 1. Installed Version
```text
$ .\.venv\Scripts\harbor.exe --version
harbor 0.25.0
```

## 2. Schema & Package Structure Verified
Every exported task under `data/harbor_packages/<slug>/` conforms to Harbor `schema_version = "1.4"`:
- `task.toml` (`task.name = "orbit/<slug>"`, `verifier.environment_mode = "separate"`, pinned timeouts & metadata)
- `instruction.md` (sanitized anti-leakage task specification; zero hidden test or reference patch leakage)
- `environment/Dockerfile` (pinned Python 3.12.8 base image & Click commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)
- `solution/solve.sh` (applies verified reference unified diff cleanly)
- `tests/test.sh` + pytest suite (writes scalar reward `1.0` or `0.0` to `/logs/verifier/reward.txt`)

## 3. Exact Validation & Execution Results (`4/4` Verified Click Tasks)

```text
$ harbor lint --json data/harbor_packages/<slug>
[]   (exit code 0 across all 4 packages)
```

| Package Slug | `harbor lint` | `harbor run --agent oracle` | `harbor run --agent nop` | Reproducible |
| :--- | :---: | :---: | :---: | :---: |
| `click-int-range-step-validation` | `0` findings | `1.0` (`passed`) | `0.0` (`completed_zero_reward`) | Yes |
| `click-choice-prefix-matching` | `0` findings | `1.0` (`passed`) | `0.0` (`completed_zero_reward`) | Yes |
| `click-help-formatter-dl-sorting-and-empty-safety` | `0` findings | `1.0` (`passed`) | `0.0` (`completed_zero_reward`) | Yes |
| `click-short-help-custom-ellipsis` | `0` findings | `1.0` (`passed`) | `0.0` (`completed_zero_reward`) | Yes |

Total persisted Harbor package records passing `oracle = 1.0`: **`6`**. Container lifecycle uses disposable Docker containers cleaned up after every run.
