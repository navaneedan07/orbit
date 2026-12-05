"""Real Harbor v0.25.0 CLI wrapper (`harbor lint`, `harbor run --dry-run`, `harbor run -a oracle|nop`).

Never fakes Harbor execution: executes the actual installed `harbor` CLI binary,
captures stdout/stderr/exit codes/rewards, and honestly reports environment blockers
(such as stopped Docker daemon) when container execution cannot proceed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from orbit.config import get_settings
from orbit.schemas.domain import HarborExecutionSummary
from orbit.security import redact_secrets


def _resolve_harbor_executable() -> str:
    settings = get_settings()
    # Prefer harbor inside the active Python venv first
    venv_scripts = Path(sys.executable).parent
    for name in ("harbor.exe", "harbor"):
        candidate = venv_scripts / name
        if candidate.exists():
            return str(candidate)
    found = shutil.which(settings.orbit_harbor_bin)
    if found:
        return found
    return settings.orbit_harbor_bin


class HarborCLIRunner:
    """Invokes the real installed Harbor v0.25.0 CLI for linting, preflight, and execution."""

    def __init__(self) -> None:
        self.harbor_bin = _resolve_harbor_executable()
        self.settings = get_settings()

    def get_version(self) -> tuple[bool, str]:
        try:
            proc = subprocess.run(
                [self.harbor_bin, "--version"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            out = (proc.stdout or proc.stderr).strip()
            return proc.returncode == 0, out
        except Exception as exc:
            return False, str(exc)

    def lint_task(self, task_dir: Path | str) -> dict[str, Any]:
        """Run `harbor lint <task_dir> --json` from installed Harbor v0.25.0."""
        root = Path(task_dir).resolve()
        try:
            proc = subprocess.run(
                [self.harbor_bin, "lint", str(root), "--json"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            findings: list[dict[str, Any]] = []
            raw_out = proc.stdout.strip()
            if raw_out:
                try:
                    parsed = json.loads(raw_out)
                    if isinstance(parsed, list):
                        findings = parsed
                except json.JSONDecodeError:
                    pass
            return {
                "exit_code": proc.returncode,
                "passed": proc.returncode == 0 and len(findings) == 0,
                "findings": findings,
                "stdout": redact_secrets(proc.stdout[-4000:]),
                "stderr": redact_secrets(proc.stderr[-4000:]),
            }
        except Exception as exc:
            return {
                "exit_code": -1,
                "passed": False,
                "findings": [],
                "stdout": "",
                "stderr": str(exc),
            }

    def dry_run_task(self, task_dir: Path | str, agent: str = "oracle") -> dict[str, Any]:
        """Run `harbor run -p <task_dir> -a <agent> --dry-run` to validate Harbor job preflight."""
        root = Path(task_dir).resolve()
        jobs_dir = self.settings.orbit_data_dir / "harbor_jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [
                self.harbor_bin,
                "run",
                "-p",
                str(root),
                "-a",
                agent,
                "-o",
                str(jobs_dir),
                "--dry-run",
                "--yes",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return {
            "passed": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": redact_secrets(proc.stdout[-4000:]),
            "stderr": redact_secrets(proc.stderr[-4000:]),
        }

    def run_task(
        self,
        task_dir: Path | str,
        agent: str = "oracle",
        model: str | None = None,
        timeout_sec: int = 360,
    ) -> HarborExecutionSummary:
        """Execute a Harbor task using the actual `harbor run` CLI and parse resulting reward."""
        root = Path(task_dir).resolve()
        ok_ver, ver_str = self.get_version()
        harbor_version = ver_str if ok_ver else "unknown"

        jobs_dir = (self.settings.orbit_data_dir / "harbor_jobs").resolve()
        jobs_dir.mkdir(parents=True, exist_ok=True)
        job_name = f"orbit_{root.name}_{agent}_{int(time.time())}"

        cmd = [
            self.harbor_bin,
            "run",
            "-p",
            str(root),
            "-a",
            agent,
            "-o",
            str(jobs_dir),
            "--job-name",
            job_name,
            "--yes",
        ]
        if model:
            cmd.extend(["-m", model])

        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            duration = round(time.perf_counter() - t0, 3)
            combined = f"{proc.stdout}\n{proc.stderr}"
            reward = self._extract_reward(jobs_dir / job_name)

            if "docker" in combined.lower() and (
                "pipe" in combined.lower()
                or "daemon" in combined.lower()
                or "cannot connect" in combined.lower()
                or "not running" in combined.lower()
            ):
                status = "docker_unavailable"
            elif proc.returncode == 0 and reward is not None:
                status = "passed" if reward >= 1.0 else "completed_zero_reward"
            elif proc.returncode == 0:
                status = "completed"
            else:
                status = "failed"

            return HarborExecutionSummary(
                task_slug=root.name,
                harbor_version=harbor_version,
                agent=agent,
                status=status,
                exit_code=proc.returncode,
                reward=reward,
                stdout=redact_secrets(proc.stdout[-6000:]),
                stderr=redact_secrets(proc.stderr[-4000:]),
                duration_sec=duration,
            )
        except subprocess.TimeoutExpired as exc:
            return HarborExecutionSummary(
                task_slug=root.name,
                harbor_version=harbor_version,
                agent=agent,
                status="timeout",
                exit_code=124,
                reward=None,
                stdout=redact_secrets(str(exc.stdout or "")[-4000:]),
                stderr=f"Harbor execution timed out after {timeout_sec}s.",
                duration_sec=round(time.perf_counter() - t0, 3),
            )

    def _extract_reward(self, job_dir: Path) -> float | None:
        """Read verifier reward from Harbor job directory (result.json or reward.txt)."""
        if not job_dir.exists():
            return None
        for reward_txt in job_dir.rglob("reward.txt"):
            try:
                return float(reward_txt.read_text(encoding="utf-8").strip())
            except Exception:
                continue
        for res_json in job_dir.rglob("result.json"):
            try:
                data = json.loads(res_json.read_text(encoding="utf-8"))
                rewards = data.get("verifier_result", {}).get("rewards")
                if isinstance(rewards, dict) and rewards:
                    first_val = next(iter(rewards.values()))
                    return float(first_val)
                if "reward" in data and data["reward"] is not None:
                    return float(data["reward"])
            except Exception:
                continue
        return None
