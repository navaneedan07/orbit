"""Harbor v0.25.0 standardized task package builder.

Generates packages strictly conforming to Harbor v0.25.0 TaskConfig (schema_version="1.4")
and `harbor lint` rules:
- Pinned base Docker image & pinned Python dependencies
- No test leakage into agent image (tests stay under tests/ and are injected only at verification)
- Zero runtime network downloads or pip installs inside tests/test.sh
- Non-root agent user compatible with Harbor security linting
- Deterministic LF line endings for all shell scripts and patch files
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

import tomli_w

from orbit.config import get_settings
from orbit.repo_intel import RepositoryIntelligenceEngine
from orbit.schemas.domain import ReferencePatchSpec, TaskContractSpec, TestSuiteSpec


def _write_lf(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    path.write_bytes(normalized.encode("utf-8"))
    if executable:
        try:
            os.chmod(path, 0o755)
        except OSError:
            pass


def _render_instruction_md(contract: TaskContractSpec, repo_url: str, baseline_commit: str) -> str:
    reqs = "\n".join(f"{i}. {r}" for i, r in enumerate(contract.requirements, start=1))
    constraints = "\n".join(f"- {c}" for c in contract.constraints)
    criteria = "\n".join(f"- **{ac.id}**: {ac.description}" for ac in contract.acceptance_criteria)
    files = "\n".join(f"- `{f}`" for f in contract.affected_files)

    return f"""# {contract.title}

## Context
- **Repository**: `{repo_url}`
- **Baseline Commit**: `{baseline_commit}`
- **Task Category**: `{contract.task_type}`
- **Difficulty**: `{contract.difficulty}`
- **Workspace**: `/workspace` (checked out cleanly at baseline commit `{baseline_commit}`)

## Objective
{contract.objective}

## Target Files
{files}

## Requirements
{reqs}

## Constraints
{constraints}

## Acceptance Criteria
{criteria}

## Verification Notes
Your implementation will be evaluated automatically against functional, edge-case, negative, and existing repository regression tests using `pytest` in an isolated container. Do not modify unrelated public APIs.
"""


def _render_dockerfile(repo_url: str, baseline_commit: str) -> str:
    return f"""FROM python:3.12.8-slim

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1 \\
    PIP_NO_CACHE_DIR=1

RUN apt-get update && \\
    apt-get install -y --no-install-recommends git ca-certificates && \\
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pytest==8.3.4 flit_core==3.11.0

RUN useradd -m -s /bin/bash orbit && \\
    mkdir -p /workspace /logs/verifier && \\
    chown -R orbit:orbit /workspace /logs

WORKDIR /workspace

ADD --chown=orbit:orbit baseline.tar.gz /workspace/
ENV PYTHONPATH=/workspace/src

USER orbit
"""


def _render_solve_sh() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

cd /workspace
git apply --whitespace=nowarn /solution/reference.patch
"""


def _render_test_sh(test_suite: TestSuiteSpec) -> str:
    test_filename = Path(test_suite.test_file_path).name
    p2p_args = " ".join(test_suite.pass_to_pass_tests)
    return f"""#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
cd /workspace

# Copy verifier-only functional test file into workspace at verification time
cp /tests/{test_filename} /workspace/{test_suite.test_file_path}

set +e
PYTHONPATH=/workspace/src pytest -v --tb=short -o cache_dir=/tmp/pytest_cache \\
  /workspace/{test_suite.test_file_path} {p2p_args}
PYTEST_EXIT=$?
set -e

if [ "$PYTEST_EXIT" -eq 0 ]; then
  echo "1.0" > /logs/verifier/reward.txt
else
  echo "0.0" > /logs/verifier/reward.txt
fi

exit "$PYTEST_EXIT"
"""


class HarborPackageBuilder:
    """Builds and validates Harbor v0.25.0 compliant task packages."""

    HARBOR_VERSION = "0.25.0"

    def __init__(self, packages_dir: Path | None = None) -> None:
        settings = get_settings()
        self.packages_dir = (packages_dir or settings.orbit_packages_dir).resolve()
        self.packages_dir.mkdir(parents=True, exist_ok=True)

    def build_package(
        self,
        *,
        contract: TaskContractSpec,
        patch: ReferencePatchSpec,
        test_suite: TestSuiteSpec,
        repo_url: str,
        baseline_commit: str,
    ) -> dict[str, Any]:
        """Emit complete Harbor v0.25.0 task directory and validate against Harbor's TaskConfig."""
        task_dir = self.packages_dir / uuid4().hex / contract.slug
        task_dir.mkdir(parents=True, exist_ok=True)

        # 1. task.toml conforming strictly to Harbor v0.25.0 TaskConfig (schema_version="1.4")
        task_toml_dict: dict[str, Any] = {
            "schema_version": "1.4",
            "artifacts": [f"/workspace/{path}" for path in contract.affected_files],
            "task": {
                "name": f"orbit/{contract.slug}",
                "version": "1.0.0",
                "description": contract.title,
                "authors": [{"name": "ORBIT Task Factory", "email": "orbit@innodata-hackathon.local"}],
                "keywords": ["orbit", "click", contract.task_type, contract.difficulty],
            },
            "metadata": {
                "author_name": "ORBIT Task Factory",
                "difficulty": contract.difficulty,
                "category": contract.task_type,
                "repository": repo_url,
                "baseline_commit": baseline_commit,
                "tags": ["coding-task-factory", "pallets-click", contract.task_type],
            },
            "verifier": {
                "timeout_sec": 300.0,
                "environment_mode": "separate",
            },
            "agent": {
                "timeout_sec": 600.0,
                "user": "orbit",
            },
            "environment": {
                "build_timeout_sec": 600.0,
                "os": "linux",
                "cpus": 2,
                "memory_mb": 2048,
                "storage_mb": 4096,
                "workdir": "/workspace",
            },
        }
        _write_lf(task_dir / "task.toml", tomli_w.dumps(task_toml_dict))

        # 2. instruction.md
        _write_lf(
            task_dir / "instruction.md",
            _render_instruction_md(contract, repo_url, baseline_commit),
        )

        checkout = RepositoryIntelligenceEngine().clone_and_checkout(repo_url, baseline_commit)
        env_dir = task_dir / "environment"
        env_dir.mkdir(exist_ok=True)
        subprocess.run(["git", "-c", "core.autocrlf=false", "-C", checkout["local_path"], "archive", "--format=tar.gz",
                        "-o", str(env_dir / "baseline.tar.gz"), checkout["commit_sha"]], check=True)

        _write_lf(
            task_dir / "environment" / "Dockerfile",
            _render_dockerfile(repo_url, baseline_commit),
        )
        _write_lf(task_dir / "environment" / "docker-compose.yaml",
                  "services:\n  main:\n    network_mode: none\n    pids_limit: 256\n"
                  "    cpus: 2\n    mem_limit: 2g\n    security_opt: [no-new-privileges:true]\n")

        # 4. solution/solve.sh + solution/reference.patch
        _write_lf(task_dir / "solution" / "solve.sh", _render_solve_sh(), executable=True)
        _write_lf(task_dir / "solution" / "reference.patch", patch.unified_diff)

        # 5. tests/test.sh + test module + fail_to_pass.json + pass_to_pass.json
        test_filename = Path(test_suite.test_file_path).name
        _write_lf(task_dir / "tests" / "test.sh", _render_test_sh(test_suite), executable=True)
        _write_lf(task_dir / "tests" / test_filename, test_suite.test_code)
        _write_lf(
            task_dir / "tests" / "fail_to_pass.json",
            json.dumps(test_suite.fail_to_pass_tests, indent=2),
        )
        _write_lf(
            task_dir / "tests" / "pass_to_pass.json",
            json.dumps(test_suite.pass_to_pass_tests, indent=2),
        )
        _write_lf(
            task_dir / "tests" / "criterion_mapping.json",
            json.dumps(test_suite.criterion_mapping, indent=2),
        )

        schema_valid, schema_errors = self.validate_package_schema(task_dir)
        return {
            "task_slug": contract.slug,
            "harbor_version": self.HARBOR_VERSION,
            "package_dir": str(task_dir),
            "schema_valid": schema_valid,
            "schema_errors": schema_errors,
            "files": sorted(
                p.relative_to(task_dir).as_posix() for p in task_dir.rglob("*") if p.is_file()
            ),
        }

    def validate_package_schema(self, task_dir: Path | str) -> tuple[bool, list[str]]:
        """Validate generated task package directly using installed harbor==0.25.0 TaskConfig & TaskPaths."""
        root = Path(task_dir).resolve()
        errors: list[str] = []

        try:
            import tomllib
            from harbor.models.task.config import TaskConfig
            from harbor.models.task.paths import TaskPaths

            paths = TaskPaths(root)
            required_files = [
                paths.config_path,
                paths.instruction_path,
                paths.environment_dir / "Dockerfile",
                paths.solve_path,
                paths.test_path,
            ]
            for req in required_files:
                if not req.exists():
                    errors.append(f"Missing required Harbor file: {req.relative_to(root)}")

            if paths.config_path.exists():
                raw_toml = tomllib.loads(paths.config_path.read_text(encoding="utf-8"))
                TaskConfig.model_validate(raw_toml)
        except Exception as exc:
            errors.append(f"Harbor v0.25.0 TaskConfig validation error: {exc}")

        return len(errors) == 0, errors
