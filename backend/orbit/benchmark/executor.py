"""Module H: Multi-Model Benchmark Execution & Transparent Evaluation Engine (Phases 3 & 4).

Executes configured AI coding models against VERIFIED coding tasks under identical
conditions inside disposable isolated Docker containers:
- Strict anti-leakage guard: hidden tests & reference patches are NEVER included in prompts
- Deterministic SEARCH/REPLACE-to-unified-diff conversion (with raw diff fallback)
- Isolated container execution (`--network=none`, CPU/RAM/PID/timeout limits, non-root)
- Transparent 5-way evaluation taxonomy:
    correct | partially_correct | failed | infrastructure_failure | inconclusive
- Infrastructure failures (rate limits, timeouts, Docker down) are recorded separately
  and NEVER counted as model coding failures.
- Supports repeated trials (`repeats >= 1`) to measure cross-run consistency.
"""

from __future__ import annotations

import ast
import difflib
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Literal

from sqlalchemy.orm import Session

from orbit.benchmark.intelligence import ModelPerformanceIntelligence
from orbit.db.models import (
    ModelBenchmarkResultRecord,
    ModelRegistryRecord,
    RepositoryRecord,
    TaskContractRecord,
    TestSuiteRecord,
    ValidationReportRecord,
)
from orbit.providers.llm import (
    ProviderAdapter,
    ProviderInfrastructureError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
)
from orbit.repo_intel.analyzer import RepositoryIntelligenceEngine
from orbit.schemas.domain import TaskContractSpec
from orbit.security import redact_secrets
from orbit.verification.sandbox import DockerSandboxRunner

logger = logging.getLogger(__name__)

OutcomeClass = Literal[
    "correct",
    "partially_correct",
    "failed",
    "infrastructure_failure",
    "inconclusive",
]

_SEARCH_REPLACE_RE = re.compile(
    r"<<<\s*FILE:\s*(?P<file>[^\n>]+?)\s*>>>\s*\n+"
    r"(?:```[a-zA-Z]*\s*\n)?"
    r"<{3,}\s*SEARCH\s*>?\s*\n(?P<search>.*?)\n={3,}\s*\n(?P<replace>.*?)\n>{3,}\s*REPLACE\s*>?",
    re.DOTALL,
)

_PYTEST_SUMMARY_RE = re.compile(
    r"(?:(?P<failed>\d+)\s+failed)?[,\s]*(?:(?P<passed>\d+)\s+passed)?[,\s]*(?:(?P<errors>\d+)\s+error)?"
)


def parse_pytest_counts(stdout: str) -> tuple[int, int, int]:
    """Extract (passed, failed, errors) counts from pytest -q output."""
    passed = 0
    failed = 0
    errors = 0
    for line in reversed(stdout.splitlines()):
        low = line.lower()
        if "passed" in low or "failed" in low or "error" in low:
            m_p = re.search(r"(\d+)\s+passed", low)
            m_f = re.search(r"(\d+)\s+failed", low)
            m_e = re.search(r"(\d+)\s+error", low)
            if m_p or m_f or m_e:
                passed = int(m_p.group(1)) if m_p else 0
                failed = int(m_f.group(1)) if m_f else 0
                errors = int(m_e.group(1)) if m_e else 0
                break
    return passed, failed, errors


def build_canonical_benchmark_prompt(
    contract: TaskContractSpec,
    source_context: str,
    retry_feedback: str = "",
) -> tuple[str, str]:
    """Construct identical, leak-free system + user prompts for every benchmarked model."""
    system_prompt = (
        "You are an expert Python software engineer solving a benchmark coding task. "
        "Modify ONLY the target file(s) listed in the specification. Preserve all existing public APIs "
        "and avoid regressions.\n\n"
        "Respond using exact SEARCH/REPLACE edit blocks in this format (you may output multiple blocks):\n"
        "<<<FILE: relative/path/to/file.py>>>\n"
        "<<<SEARCH\n"
        "<exact contiguous lines copied verbatim from the provided source code>\n"
        "===\n"
        "<replacement lines>\n"
        ">>>REPLACE\n\n"
        "Rules:\n"
        "- The SEARCH block MUST match exact existing lines from the provided source code verbatim (including indentation).\n"
        "- Include 3-5 unchanged context lines around your edit so the match is unique.\n"
        "- Output ONLY the SEARCH/REPLACE block(s) with no markdown commentary outside them."
    )

    reqs = "\n".join(f"{i}. {r}" for i, r in enumerate(contract.requirements, start=1))
    constraints = "\n".join(f"- {c}" for c in contract.constraints)
    criteria = "\n".join(f"- {ac.id}: {ac.description}" for ac in contract.acceptance_criteria)
    files = ", ".join(contract.affected_files)

    user_prompt = (
        f"# Task: {contract.title}\n"
        f"Category: {contract.task_type} | Difficulty: {contract.difficulty}\n"
        f"Target File(s): {files}\n\n"
        f"## Problem Statement\n{contract.objective}\n\n"
        f"## Requirements\n{reqs}\n\n"
        f"## Constraints\n{constraints}\n\n"
        f"## Acceptance Criteria\n{criteria}\n\n"
        f"## Relevant Baseline Source Code\n{source_context}\n"
    )
    if retry_feedback:
        user_prompt += (
            f"\n## Previous Attempt Failure Feedback (fix your implementation)\n{retry_feedback}\n"
        )

    # Anti-leakage guardrail: guarantee hidden tests & reference patches never enter model prompts
    combined = system_prompt + "\n" + user_prompt
    for forbidden in ("test_orbit_", "/solution/reference.patch", "fail_to_pass.json"):
        if forbidden in combined:
            raise ValueError(f"Anti-leakage violation: forbidden token '{forbidden}' found in benchmark prompt.")

    return system_prompt, user_prompt


def extract_patch_from_model_output(
    raw_output: str,
    repo_local_path: Path,
    allowed_files: list[str],
) -> tuple[str | None, bool, str]:
    """Convert model SEARCH/REPLACE output (or raw unified diff) into a clean unified diff + syntax check.

    Returns: (unified_diff_or_none, compile_passed, error_message)
    """
    text = raw_output.strip()
    # Strip optional outer markdown fences
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    matches = list(_SEARCH_REPLACE_RE.finditer(text))
    if matches:
        file_contents: dict[str, str] = {}
        orig_contents: dict[str, str] = {}
        allowed_set = {f.replace("\\", "/") for f in allowed_files}

        for m in matches:
            rel_file = m.group("file").strip().replace("\\", "/").lstrip("./")
            if allowed_set and rel_file not in allowed_set:
                return None, False, f"Model attempted to edit non-target file '{rel_file}'."
            full_path = (repo_local_path / rel_file).resolve()
            if not full_path.is_relative_to(repo_local_path.resolve()) or not full_path.exists():
                return None, False, f"Target file '{rel_file}' not found inside repository."

            if rel_file not in file_contents:
                orig = full_path.read_text(encoding="utf-8").replace("\r\n", "\n")
                orig_contents[rel_file] = orig
                file_contents[rel_file] = orig

            search_block = m.group("search").replace("\r\n", "\n")
            replace_block = m.group("replace").replace("\r\n", "\n")
            cur = file_contents[rel_file]

            if search_block not in cur:
                # Try whitespace-trimmed trailing-space tolerant line matching
                norm_cur_lines = [ln.rstrip() for ln in cur.splitlines()]
                norm_search_lines = [ln.rstrip() for ln in search_block.splitlines()]
                found_idx = -1
                if norm_search_lines:
                    for i in range(len(norm_cur_lines) - len(norm_search_lines) + 1):
                        if norm_cur_lines[i : i + len(norm_search_lines)] == norm_search_lines:
                            found_idx = i
                            break
                if found_idx == -1:
                    return None, False, f"SEARCH block did not match baseline content in {rel_file}."
                cur_lines = cur.splitlines()
                new_lines = (
                    cur_lines[:found_idx]
                    + replace_block.splitlines()
                    + cur_lines[found_idx + len(norm_search_lines) :]
                )
                file_contents[rel_file] = "\n".join(new_lines) + ("\n" if cur.endswith("\n") else "")
            else:
                file_contents[rel_file] = cur.replace(search_block, replace_block, 1)

        diffs: list[str] = []
        for rel_file, updated in file_contents.items():
            # Syntax / compilation check for Python files
            if rel_file.endswith(".py"):
                try:
                    ast.parse(updated)
                except SyntaxError as exc:
                    return None, False, f"Python SyntaxError in generated {rel_file}: {exc}"
            diff_lines = list(
                difflib.unified_diff(
                    orig_contents[rel_file].splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    fromfile=f"a/{rel_file}",
                    tofile=f"b/{rel_file}",
                    lineterm="\n",
                )
            )
            if diff_lines:
                diffs.append("".join(diff_lines))

        if not diffs:
            return None, False, "Model produced no effective code changes."
        return "".join(diffs), True, ""

    # Fallback: accept raw unified diff if model emitted standard `--- a/...` / `+++ b/...`
    if "--- a/" in text and "+++ b/" in text:
        start = text.find("--- a/")
        diff_body = text[start:].replace("\r\n", "\n")
        if not diff_body.endswith("\n"):
            diff_body += "\n"
        return diff_body, True, ""

    return None, False, "Model output did not contain valid SEARCH/REPLACE blocks or a unified diff."


def classify_evaluation_outcome(
    *,
    compile_passed: bool,
    f2p_status: str,
    tests_passed: int,
    tests_total: int,
    regression_failures: int,
    infra_error: str | None = None,
) -> tuple[OutcomeClass, float | None, float]:
    """Transparent 5-way evaluation classifier returning (outcome_class, final_score, test_pass_rate)."""
    if infra_error:
        return "infrastructure_failure", None, 0.0

    if not compile_passed or f2p_status == "setup_error":
        return "failed", 0.0, 0.0

    if f2p_status == "timeout":
        return "infrastructure_failure", None, 0.0

    if f2p_status == "passed" and tests_total == 0:
        # pytest passed with exit 0 even if count regex didn't match
        pass_rate = 1.0
    elif tests_total > 0:
        pass_rate = round(tests_passed / tests_total, 4)
    else:
        return "inconclusive", None, 0.0

    if f2p_status == "passed" and regression_failures == 0:
        return "correct", 1.0, 1.0

    if pass_rate > 0.0:
        reg_factor = 0.7 if regression_failures > 0 else 1.0
        score = round(0.5 * pass_rate * reg_factor, 4)
        return "partially_correct", score, pass_rate

    return "failed", 0.0, 0.0


class BenchmarkExecutionEngine:
    """Evaluates configured AI coding models against VERIFIED ORBIT tasks in isolated Docker."""

    def __init__(
        self,
        provider_adapter: ProviderAdapter | None = None,
        sandbox: DockerSandboxRunner | None = None,
    ) -> None:
        self.provider_adapter = provider_adapter or ProviderAdapter()
        self.sandbox = sandbox or DockerSandboxRunner()
        self.repo_intel = RepositoryIntelligenceEngine()
        self.intel = ModelPerformanceIntelligence()

    def _retrieve_task_source_context(
        self,
        repo_local_path: Path,
        contract: TaskContractSpec,
    ) -> str:
        """Retrieve targeted symbol/file source slices matching the task's affected files."""
        # Map known Click task slugs to exact target symbols for rich, focused context
        symbol_hints: dict[str, list[str]] = {
            "click-int-range-step-validation": ["NumberRangeInfoDict", "_NumberRangeBase", "IntParamType", "IntRange"],
            "click-choice-prefix-matching": ["ChoiceInfoDict", "Choice"],
            "click-help-formatter-dl-sorting-and-empty-safety": ["measure_table", "iter_rows", "HelpFormatter"],
            "click-short-help-custom-ellipsis": ["_make_default_short_help"],
        }
        hints = symbol_hints.get(contract.slug)
        return self.repo_intel.retrieve_selective_context(
            repo_local_path,
            contract.affected_files,
            target_symbols=hints,
            max_chars=18000,
        )

    def run_model_on_task(
        self,
        db: Session,
        *,
        model_record: ModelRegistryRecord,
        contract_record: TaskContractRecord,
        test_suite_record: TestSuiteRecord,
        repo_local_path: Path | str,
        max_retries: int = 1,
        repeat_index: int = 1,
        batch_id: str | None = None,
        use_streaming: bool = True,
        tenant_id: str = "default",
    ) -> dict[str, Any]:
        """Run one isolated benchmark trial of a model on a verified task and persist full telemetry."""
        # Enforce verified-task precondition
        latest_val = (
            db.query(ValidationReportRecord)
            .filter(ValidationReportRecord.task_contract_id == contract_record.id)
            .order_by(ValidationReportRecord.created_at.desc())
            .first()
        )
        if contract_record.status != "VERIFIED" and not (latest_val and latest_val.overall_passed):
            return {
                "status": "task_unverified",
                "model_id": model_record.model_id,
                "task_id": contract_record.id,
                "task_slug": contract_record.slug,
                "error": "Only VERIFIED tasks may be benchmarked.",
            }

        if not self.provider_adapter.is_configured(model_record.provider, model_record.encrypted_api_key):
            return {
                "status": "provider_unconfigured",
                "model_id": model_record.model_id,
                "provider": model_record.provider,
                "task_id": contract_record.id,
                "task_slug": contract_record.slug,
                "error": (
                    f"Provider '{model_record.provider}' has no configured credentials. "
                    "Configure its environment variable in .env to run live benchmarks."
                ),
            }

        docker_ok, docker_info = self.sandbox.is_docker_available()
        if not docker_ok:
            return {
                "status": "infrastructure_failure",
                "model_id": model_record.model_id,
                "task_id": contract_record.id,
                "task_slug": contract_record.slug,
                "error": f"Docker sandbox unavailable: {docker_info}",
            }

        root = Path(repo_local_path).resolve()
        contract = TaskContractSpec.model_validate(contract_record.contract_json)
        pricing_map = self.intel.get_latest_pricing(db)
        in_rate, out_rate = pricing_map.get(model_record.model_id, (None, None))
        source_context = self._retrieve_task_source_context(root, contract)

        total_in = 0
        total_out = 0
        total_cost = 0.0
        cost_source = "pricing_table_estimate"
        ttft_samples: list[float] = []
        retries_used = 0
        t0 = time.perf_counter()

        last_feedback = ""
        outcome_class: OutcomeClass = "failed"
        final_score: float | None = 0.0
        test_pass_rate = 0.0
        regression_failures = 0
        compile_passed = False
        tests_passed = 0
        tests_total = len(test_suite_record.fail_to_pass_tests or [])
        infra_error: str | None = None
        last_error_details = ""
        f2p_stdout_tail = ""
        p2p_stdout_tail = ""

        for attempt in range(max_retries + 1):
            retries_used = attempt
            sys_prompt, usr_prompt = build_canonical_benchmark_prompt(
                contract, source_context, retry_feedback=last_feedback
            )
            try:
                resp = self.provider_adapter.complete(
                    model_id=model_record.model_id,
                    provider=model_record.provider,
                    system_prompt=sys_prompt,
                    user_prompt=usr_prompt,
                    temperature=0.1,
                    max_tokens=8192,
                    timeout_sec=90.0,
                    max_retries=2,
                    stream=use_streaming,
                    encrypted_api_key=model_record.encrypted_api_key,
                    input_rate_per_1m=in_rate,
                    output_rate_per_1m=out_rate,
                )
            except ProviderNotConfiguredError as exc:
                return {"status": "provider_unconfigured", "model_id": model_record.model_id, "error": str(exc)}
            except (ProviderRateLimitError, ProviderInfrastructureError) as exc:
                infra_error = redact_secrets(str(exc))
                last_error_details = infra_error
                outcome_class, final_score, test_pass_rate = classify_evaluation_outcome(
                    compile_passed=False,
                    f2p_status="failed",
                    tests_passed=0,
                    tests_total=tests_total,
                    regression_failures=0,
                    infra_error=infra_error,
                )
                break
            except Exception as exc:
                last_error_details = redact_secrets(str(exc))
                infra_error = last_error_details
                outcome_class = "infrastructure_failure"
                final_score = None
                break

            total_in += resp.input_tokens
            total_out += resp.output_tokens
            total_cost += resp.cost_usd
            cost_source = resp.cost_source
            if resp.ttft_sec is not None:
                ttft_samples.append(resp.ttft_sec)

            diff_text, compile_passed, patch_err = extract_patch_from_model_output(
                resp.content, root, contract.affected_files
            )
            if not diff_text or not compile_passed:
                last_error_details = patch_err
                last_feedback = f"Patch extraction/syntax error: {patch_err}"
                outcome_class, final_score, test_pass_rate = classify_evaluation_outcome(
                    compile_passed=False,
                    f2p_status="setup_error",
                    tests_passed=0,
                    tests_total=tests_total,
                    regression_failures=0,
                )
                continue

            extra_files = {test_suite_record.test_file_path: test_suite_record.test_code}
            f2p_res = self.sandbox.run_pytest_in_sandbox(
                root,
                pytest_targets=[test_suite_record.test_file_path],
                patch_diff=diff_text,
                extra_files=extra_files,
            )
            if f2p_res.status == "docker_unavailable":
                infra_error = f2p_res.stderr
                outcome_class = "infrastructure_failure"
                final_score = None
                last_error_details = infra_error
                break

            f2p_stdout_tail = f2p_res.stdout[-2000:]
            p_cnt, f_cnt, e_cnt = parse_pytest_counts(f2p_res.stdout)
            observed_total = p_cnt + f_cnt + e_cnt
            tests_passed = p_cnt
            if observed_total > 0:
                tests_total = observed_total

            # Run regression suite in isolated container when patch applied & compiled
            p2p_targets = test_suite_record.pass_to_pass_tests or []
            regression_failures = 0
            if p2p_targets and f2p_res.status != "setup_error":
                p2p_res = self.sandbox.run_pytest_in_sandbox(
                    root,
                    pytest_targets=p2p_targets,
                    patch_diff=diff_text,
                )
                p2p_stdout_tail = p2p_res.stdout[-1500:]
                if p2p_res.status != "passed":
                    _rp, rf, re_cnt = parse_pytest_counts(p2p_res.stdout)
                    regression_failures = max(1, rf + re_cnt)

            outcome_class, final_score, test_pass_rate = classify_evaluation_outcome(
                compile_passed=compile_passed and f2p_res.status != "setup_error",
                f2p_status=f2p_res.status,
                tests_passed=tests_passed,
                tests_total=tests_total,
                regression_failures=regression_failures,
            )
            if outcome_class == "correct":
                last_error_details = ""
                break

            # Provide sanitized functional failure feedback for bounded retry (never leaking test source)
            last_error_details = (
                f"Outcome={outcome_class}; passed={tests_passed}/{tests_total}; "
                f"regressions={regression_failures}; exit={f2p_res.exit_code}"
            )
            last_feedback = (
                f"Your previous patch did not satisfy all acceptance criteria "
                f"(passed {tests_passed}/{tests_total} functional checks, {regression_failures} regression failure(s)). "
                f"Re-read every requirement and edge case carefully and provide corrected SEARCH/REPLACE blocks."
            )

        duration = round(time.perf_counter() - t0, 3)
        avg_ttft = round(sum(ttft_samples) / len(ttft_samples), 3) if ttft_samples else None
        task_success = outcome_class == "correct"

        eval_payload: dict[str, Any] = {
            "batch_id": batch_id or str(uuid.uuid4()),
            "repeat_index": repeat_index,
            "task_slug": contract.slug,
            "model_version": model_record.model_id,
            "outcome_classification": outcome_class,
            "final_score": final_score,
            "cost_source": cost_source,
            "ttft_sec": avg_ttft,
            "compile_passed": compile_passed,
            "tests_passed": tests_passed,
            "tests_total": tests_total,
            "regression_failures": regression_failures,
            "error_details": last_error_details,
            "f2p_stdout_tail": f2p_stdout_tail,
            "p2p_stdout_tail": p2p_stdout_tail,
        }

        record = ModelBenchmarkResultRecord(
            tenant_id=tenant_id,
            model_id=model_record.model_id,
            provider=model_record.provider,
            task_contract_id=contract_record.id,
            task_category=contract.task_type,
            task_difficulty=contract.difficulty,
            is_synthetic=False,
            input_tokens=total_in,
            output_tokens=total_out,
            inference_cost_usd=round(total_cost, 6),
            execution_duration_sec=duration,
            test_pass_rate=test_pass_rate,
            regression_failures=regression_failures,
            retries=retries_used,
            task_success=task_success,
            evaluation_json=eval_payload,
        )
        db.add(record)
        db.commit()

        logger.info(
            "Benchmark recorded: id=%s model=%s task=%s repeat=%d outcome=%s pass_rate=%.2f cost=$%.6f dur=%.2fs",
            record.id,
            model_record.model_id,
            contract.slug,
            repeat_index,
            outcome_class,
            test_pass_rate,
            record.inference_cost_usd,
            duration,
        )

        return {
            "status": "completed" if outcome_class != "infrastructure_failure" else "infrastructure_failure",
            "benchmark_result_id": record.id,
            "batch_id": eval_payload["batch_id"],
            "repeat_index": repeat_index,
            "model_id": model_record.model_id,
            "provider": model_record.provider,
            "task_id": contract_record.id,
            "task_slug": contract.slug,
            "task_category": contract.task_type,
            "task_difficulty": contract.difficulty,
            "outcome_classification": outcome_class,
            "task_success": task_success,
            "test_pass_rate": test_pass_rate,
            "tests_passed": tests_passed,
            "tests_total": tests_total,
            "regression_failures": regression_failures,
            "compile_passed": compile_passed,
            "final_score": final_score,
            "input_tokens": total_in,
            "output_tokens": total_out,
            "inference_cost_usd": record.inference_cost_usd,
            "cost_source": cost_source,
            "execution_duration_sec": duration,
            "ttft_sec": avg_ttft,
            "retries": retries_used,
            "error_details": last_error_details,
        }

    def run_benchmark_batch(
        self,
        db: Session,
        *,
        task_ids: list[str],
        model_ids: list[str],
        repeats: int = 1,
        max_retries: int = 1,
        use_streaming: bool = True,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
        tenant_id: str = "default",
    ) -> dict[str, Any]:
        """Run models × verified tasks × repeats under identical conditions."""
        batch_id = str(uuid.uuid4())
        total_runs = len(task_ids) * len(model_ids) * repeats
        completed = 0
        results: list[dict[str, Any]] = []

        for tid in task_ids:
            contract = db.query(TaskContractRecord).filter(TaskContractRecord.id == tid).first()
            if not contract:
                results.append({"task_id": tid, "status": "task_not_found"})
                continue
            repo = db.query(RepositoryRecord).filter(RepositoryRecord.id == contract.repository_id).first()
            suite = (
                db.query(TestSuiteRecord)
                .filter(TestSuiteRecord.task_contract_id == contract.id)
                .order_by(TestSuiteRecord.created_at.desc())
                .first()
            )
            if not (repo and suite):
                results.append({"task_id": tid, "task_slug": contract.slug, "status": "missing_artifacts"})
                continue

            checkout = self.repo_intel.clone_and_checkout(repo.repo_url, contract.baseline_commit_sha)
            repo_path = checkout["local_path"]

            for mid in model_ids:
                model_rec = db.query(ModelRegistryRecord).filter(ModelRegistryRecord.model_id == mid).first()
                if not model_rec:
                    results.append({"task_id": tid, "model_id": mid, "status": "model_not_found"})
                    continue

                for rep in range(1, repeats + 1):
                    if progress_cb:
                        progress_cb(
                            {
                                "running": True,
                                "batch_id": batch_id,
                                "completed_runs": completed,
                                "total_runs": total_runs,
                                "current_model": mid,
                                "current_task": contract.slug,
                                "current_repeat": rep,
                                "message": f"Benchmarking {mid} on {contract.slug} (repeat {rep}/{repeats})...",
                            }
                        )
                    res = self.run_model_on_task(
                        db,
                        model_record=model_rec,
                        contract_record=contract,
                        test_suite_record=suite,
                        repo_local_path=repo_path,
                        max_retries=max_retries,
                        repeat_index=rep,
                        batch_id=batch_id,
                        use_streaming=use_streaming,
                        tenant_id=tenant_id,
                    )
                    results.append(res)
                    completed += 1

        if progress_cb:
            progress_cb(
                {
                    "running": False,
                    "batch_id": batch_id,
                    "completed_runs": completed,
                    "total_runs": total_runs,
                    "current_model": None,
                    "current_task": None,
                    "current_repeat": 0,
                    "message": f"Benchmark batch completed ({completed}/{total_runs} runs).",
                }
            )

        return {
            "batch_id": batch_id,
            "total_runs": len(results),
            "correct_count": sum(1 for r in results if r.get("outcome_classification") == "correct"),
            "partially_correct_count": sum(
                1 for r in results if r.get("outcome_classification") == "partially_correct"
            ),
            "failed_count": sum(1 for r in results if r.get("outcome_classification") == "failed"),
            "infrastructure_failure_count": sum(
                1 for r in results if r.get("outcome_classification") == "infrastructure_failure"
            ),
            "results": results,
        }
