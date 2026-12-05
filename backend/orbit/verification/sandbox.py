"""Disposable isolated Docker sandbox runner.

Enforces Section 18 security controls:
- Never executes untrusted repository code directly on the host.
- Network disabled (--network=none) during code/test execution.
- Hard CPU, memory, PID, capability, and timeout limits.
- Read-only mounts where possible + automatic cleanup of temporary workspaces.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from orbit.config import get_settings
from orbit.repo_intel.snapshot import copy_baseline
from orbit.security import redact_secrets


@dataclass
class SandboxResult:
    status: str  # passed | failed | timeout | docker_unavailable | setup_error
    exit_code: int
    stdout: str
    stderr: str
    duration_sec: float


class DockerSandboxRunner:
    """Runs repository test suites strictly inside disposable isolated Docker containers."""

    BASE_IMAGE_TAG = "orbit-click-sandbox:py312-pager"

    def __init__(self) -> None:
        self.settings = get_settings()

    def is_docker_available(self) -> tuple[bool, str]:
        """Check whether the Docker daemon is reachable."""
        try:
            proc = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return True, f"Docker daemon v{proc.stdout.strip()}"
            return False, (proc.stderr or proc.stdout or "Docker daemon unreachable").strip()
        except FileNotFoundError:
            return False, "Docker CLI not installed."
        except Exception as exc:
            return False, str(exc)

    def ensure_python_test_image(self) -> tuple[bool, str]:
        """Build or reuse a minimal pinned Python 3.12 + pytest + git sandbox image."""
        ok, info = self.is_docker_available()
        if not ok:
            return False, info

        inspect_proc = subprocess.run(
            ["docker", "image", "inspect", self.BASE_IMAGE_TAG],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if inspect_proc.returncode == 0:
            return True, f"Using cached sandbox image {self.BASE_IMAGE_TAG}"

        dockerfile = (
            "FROM python:3.12.8-slim\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends git=1:2.* less && "
            "rm -rf /var/lib/apt/lists/*\n"
            "RUN pip install --no-cache-dir pytest==8.3.4 flit_core==3.11.0\n"
            "WORKDIR /workspace\n"
        )
        with tempfile.TemporaryDirectory(prefix="orbit_sandbox_img_") as tmpdir:
            df_path = Path(tmpdir) / "Dockerfile"
            df_path.write_text(dockerfile, encoding="utf-8", newline="\n")
            build_proc = subprocess.run(
                ["docker", "build", "-t", self.BASE_IMAGE_TAG, tmpdir],
                capture_output=True,
                text=True,
                timeout=300,
            )
            if build_proc.returncode != 0:
                return False, redact_secrets((build_proc.stdout + "\n" + build_proc.stderr)[-2000:])
            return True, f"Built sandbox image {self.BASE_IMAGE_TAG}"

    def run_pytest_in_sandbox(
        self,
        repo_local_path: Path | str,
        pytest_targets: list[str],
        patch_diff: str | None = None,
        extra_files: dict[str, str] | None = None,
        override_files: dict[str, str] | None = None,
        timeout_sec: int | None = None,
    ) -> SandboxResult:
        """Copy repo into a disposable temp dir, apply optional patch/tests, and execute pytest inside Docker."""
        t0 = time.perf_counter()
        ok, msg = self.ensure_python_test_image()
        if not ok:
            return SandboxResult(
                status="docker_unavailable",
                exit_code=-1,
                stdout="",
                stderr=(
                    f"Docker daemon is required for isolated execution of untrusted repo code "
                    f"(host execution is disabled by ORBIT security policy). Details: {msg}"
                ),
                duration_sec=round(time.perf_counter() - t0, 3),
            )

        timeout = timeout_sec or self.settings.orbit_exec_timeout_sec
        root = Path(repo_local_path).resolve()

        with tempfile.TemporaryDirectory(prefix="orbit_run_") as tmpdir:
            work_dir = Path(tmpdir) / "repo"
            copy_baseline(root, work_dir)

            # Apply patch if supplied (using git apply inside temp copy or container)
            if patch_diff:
                patch_file = Path(tmpdir) / "candidate.patch"
                patch_file.write_text(patch_diff.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
                apply_proc = subprocess.run(
                    ["git", "apply", str(patch_file)],
                    cwd=str(work_dir),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if apply_proc.returncode != 0:
                    return SandboxResult(
                        status="setup_error",
                        exit_code=apply_proc.returncode,
                        stdout=apply_proc.stdout,
                        stderr=f"Patch failed to apply: {apply_proc.stderr}",
                        duration_sec=round(time.perf_counter() - t0, 3),
                    )

            for rel_path, content in (extra_files or {}).items():
                dest = (work_dir / rel_path).resolve()
                if work_dir.resolve() not in dest.parents:
                    raise ValueError(f"Unsafe extra file path: {rel_path}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content.replace("\r\n", "\n"), encoding="utf-8", newline="\n")

            for rel_path, content in (override_files or {}).items():
                dest = (work_dir / rel_path).resolve()
                if work_dir.resolve() not in dest.parents:
                    raise ValueError(f"Unsafe override file path: {rel_path}")
                dest.write_text(content.replace("\r\n", "\n"), encoding="utf-8", newline="\n")

            docker_cmd = [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--user=65534:65534",
                "--env=HOME=/tmp",
                f"--memory={self.settings.orbit_docker_memory_limit}",
                f"--cpus={self.settings.orbit_docker_cpu_limit}",
                "--pids-limit=256",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "-v",
                f"{work_dir}:/workspace:ro",
                "--tmpfs",
                "/tmp:rw,exec,nosuid,nodev,size=256m",
                "-w",
                "/workspace",
                self.BASE_IMAGE_TAG,
                "sh",
                "-c",
                'set -eu; cp -R /workspace /tmp/project; cd /tmp/project; '
                'python --version; python -m pip freeze; '
                'python -m pip install --no-index --no-deps --no-build-isolation --target /tmp/deps .; '
                'export PYTHONPATH=/tmp/project/src:/tmp/deps; '
                'exec python -m pytest -q --tb=short "$@"',
                "orbit-pytest", *(pytest_targets or ["tests"]),
            ]

            try:
                proc = subprocess.run(
                    docker_cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                elapsed = round(time.perf_counter() - t0, 3)
                return SandboxResult(
                    status="passed" if proc.returncode == 0 else "failed",
                    exit_code=proc.returncode,
                    stdout=redact_secrets(proc.stdout[-8000:]),
                    stderr=redact_secrets(proc.stderr[-4000:]),
                    duration_sec=elapsed,
                )
            except subprocess.TimeoutExpired as exc:
                return SandboxResult(
                    status="timeout",
                    exit_code=124,
                    stdout=redact_secrets(str(exc.stdout or "")[-4000:]),
                    stderr=f"Sandbox execution timed out after {timeout}s.",
                    duration_sec=round(time.perf_counter() - t0, 3),
                )
