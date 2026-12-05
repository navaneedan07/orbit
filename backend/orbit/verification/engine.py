"""Module F: Adversarial 7-Gate Self-Auditing Verification Engine.

Implements Gates 1 through 7:
  Gate 1: Baseline Validation
  Gate 2: Test Discrimination (Fail-to-Pass fails on untouched baseline)
  Gate 3: Reference Solution + Regression Validation
  Gate 4: AST Mutation Testing
  Gate 5: Requirement-Test Alignment & Ambiguity Audit
  Gate 6: Reproducibility Check (clean rebuild + identical verdict)
  Gate 7: Independent Reviewer (separate evaluator model or strict static rubric;
          cannot override failed executable Gates 1-6)
"""

from __future__ import annotations

import ast
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from orbit.providers.llm import ProviderAdapter, ProviderNotConfiguredError
from orbit.repo_intel.snapshot import copy_baseline
from orbit.schemas.domain import (
    GateResult,
    ReferencePatchSpec,
    TaskContractSpec,
    TestSuiteSpec,
    ValidationReportSpec,
)
from orbit.verification.mutator import CodeMutator
from orbit.verification.sandbox import DockerSandboxRunner, SandboxResult

logger = logging.getLogger(__name__)

_AMBIGUOUS_PHRASES = [
    r"\bmaybe\b",
    r"\betc\.?\b",
    r"\btbd\b",
    r"\bappropriate behavior\b",
    r"\bhandle nicely\b",
    r"\bsomething like\b",
    r"\bdo the right thing\b",
]


def _apply_patch_in_memory(repo_local_path: Path, rel_file: str, unified_diff: str) -> str | None:
    """Apply unified diff to a temp copy and return the resulting file contents."""
    with tempfile.TemporaryDirectory(prefix="orbit_mut_base_") as tmpdir:
        work_copy = Path(tmpdir) / "repo"
        copy_baseline(repo_local_path, work_copy)
        patch_path = Path(tmpdir) / "ref.patch"
        patch_path.write_text(unified_diff.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        proc = subprocess.run(
            ["git", "apply", str(patch_path)],
            cwd=str(work_copy),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            return None
        target = work_copy / rel_file
        return target.read_text(encoding="utf-8") if target.exists() else None


class SelfAuditingVerificationEngine:
    """Executes all 7 verification gates and produces a machine-readable ValidationReportSpec."""

    def __init__(
        self,
        sandbox: DockerSandboxRunner | None = None,
        mutator: CodeMutator | None = None,
        provider_adapter: ProviderAdapter | None = None,
        min_mutation_score: float = 0.70,
    ) -> None:
        self.sandbox = sandbox or DockerSandboxRunner()
        self.mutator = mutator or CodeMutator()
        self.provider_adapter = provider_adapter or ProviderAdapter()
        self.min_mutation_score = min_mutation_score

    def verify_task(
        self,
        *,
        task_contract_id: str,
        contract: TaskContractSpec,
        patch: ReferencePatchSpec,
        test_suite: TestSuiteSpec,
        repo_local_path: Path | str,
        baseline_result: SandboxResult | None = None,
        reviewer_model_id: str | None = None,
        reviewer_provider: str | None = None,
    ) -> ValidationReportSpec:
        root = Path(repo_local_path).resolve()
        gates: list[GateResult] = []
        rejection_reasons: list[str] = []
        mutation_score = 0.0
        alignment_score = 0.0
        needs_human_review = False

        docker_ok, docker_info = self.sandbox.is_docker_available()
        execution_mode = "docker_sandbox" if docker_ok else "docker_unavailable_static_only"

        # ------------------------------------------------------------------
        # GATE 1: BASELINE VALIDATION
        # ------------------------------------------------------------------
        p2p_targets = test_suite.pass_to_pass_tests or ["tests/test_basic.py"]
        g1_res = baseline_result or self.sandbox.run_pytest_in_sandbox(root, pytest_targets=["tests"])
        if g1_res.status == "docker_unavailable":
            gates.append(
                GateResult(
                    gate_number=1,
                    name="Baseline Validation",
                    status="blocked",
                    details="Docker daemon is not running; isolated baseline container validation blocked.",
                    metrics={"targets": ["tests"]},
                    logs=g1_res.stderr,
                )
            )
            rejection_reasons.append("Gate 1 blocked: Docker daemon unavailable for isolated sandbox execution.")
        elif g1_res.status == "passed":
            gates.append(
                GateResult(
                    gate_number=1,
                    name="Baseline Validation",
                    status="passed",
                    details=f"Repository test suite passed in {g1_res.duration_sec}s.",
                    metrics={"duration_sec": g1_res.duration_sec, "targets": ["tests"]},
                    logs=g1_res.stdout,
                )
            )
        else:
            gates.append(
                GateResult(
                    gate_number=1,
                    name="Baseline Validation",
                    status="failed",
                    details=f"Baseline repo tests failed (exit={g1_res.exit_code}).",
                    metrics={"exit_code": g1_res.exit_code},
                    logs=(g1_res.stdout + "\n" + g1_res.stderr).strip(),
                )
            )
            rejection_reasons.append("Gate 1 failed: Original repository baseline tests did not pass.")

        # ------------------------------------------------------------------
        # GATE 2: TEST DISCRIMINATION (new tests MUST FAIL on baseline)
        # ------------------------------------------------------------------
        extra_tests = {test_suite.test_file_path: test_suite.test_code}
        g2_res = self.sandbox.run_pytest_in_sandbox(
            root,
            pytest_targets=[test_suite.test_file_path],
            extra_files=extra_tests,
        )
        if g2_res.status == "docker_unavailable":
            gates.append(
                GateResult(
                    gate_number=2,
                    name="Test Discrimination",
                    status="blocked",
                    details="Blocked because Docker sandbox daemon is unavailable.",
                    logs=g2_res.stderr,
                )
            )
            rejection_reasons.append("Gate 2 blocked: Docker daemon unavailable.")
        elif g2_res.status == "failed" and g2_res.exit_code == 1 and "FAILED " in g2_res.stdout:
            gates.append(
                GateResult(
                    gate_number=2,
                    name="Test Discrimination",
                    status="passed",
                    details="New functional tests cleanly FAILED on unmodified baseline (exit=1), confirming non-trivial discrimination.",
                    metrics={"baseline_exit_code": g2_res.exit_code, "duration_sec": g2_res.duration_sec},
                    logs=g2_res.stdout,
                )
            )
        else:
            gates.append(
                GateResult(
                    gate_number=2,
                    name="Test Discrimination",
                    status="failed",
                    details=f"Expected exit=1 test failure on baseline, got status={g2_res.status} exit={g2_res.exit_code}.",
                    metrics={"baseline_exit_code": g2_res.exit_code},
                    logs=(g2_res.stdout + "\n" + g2_res.stderr).strip(),
                )
            )
            rejection_reasons.append(
                "Gate 2 failed: Generated tests either passed trivially on baseline or errored during collection."
            )

        # ------------------------------------------------------------------
        # GATE 3 (C): REFERENCE SOLUTION VERIFICATION (new tests pass)
        # ------------------------------------------------------------------
        g3_res = self.sandbox.run_pytest_in_sandbox(
            root,
            pytest_targets=[test_suite.test_file_path],
            patch_diff=patch.unified_diff,
            extra_files=extra_tests,
        )
        if g3_res.status == "docker_unavailable":
            gates.append(
                GateResult(
                    gate_number=3,
                    name="Reference Solution Verification",
                    status="blocked",
                    details="Blocked because Docker sandbox daemon is unavailable.",
                    logs=g3_res.stderr,
                )
            )
            rejection_reasons.append("Gate 3 blocked: Docker daemon unavailable.")
        elif g3_res.status == "passed":
            gates.append(
                GateResult(
                    gate_number=3,
                    name="Reference Solution Verification",
                    status="passed",
                    details=f"Reference patch passed ALL newly generated tests in {g3_res.duration_sec}s.",
                    metrics={"duration_sec": g3_res.duration_sec, "targets": [test_suite.test_file_path]},
                    logs=g3_res.stdout,
                )
            )
        else:
            gates.append(
                GateResult(
                    gate_number=3,
                    name="Reference Solution Verification",
                    status="failed",
                    details=f"Reference solution failed newly generated tests (status={g3_res.status}, exit={g3_res.exit_code}).",
                    metrics={"exit_code": g3_res.exit_code},
                    logs=(g3_res.stdout + "\n" + g3_res.stderr).strip(),
                )
            )
            rejection_reasons.append("Gate 3 failed: Reference implementation failed newly generated tests.")

        # ------------------------------------------------------------------
        # GATE 4 (D): REGRESSION VERIFICATION (existing relevant tests pass)
        # ------------------------------------------------------------------
        g4_reg_res = self.sandbox.run_pytest_in_sandbox(
            root,
            pytest_targets=p2p_targets,
            patch_diff=patch.unified_diff,
        )
        if g4_reg_res.status == "docker_unavailable":
            gates.append(
                GateResult(
                    gate_number=4,
                    name="Regression Verification",
                    status="blocked",
                    details="Blocked because Docker sandbox daemon is unavailable.",
                    logs=g4_reg_res.stderr,
                )
            )
            rejection_reasons.append("Gate 4 blocked: Docker daemon unavailable.")
        elif g4_reg_res.status == "passed":
            gates.append(
                GateResult(
                    gate_number=4,
                    name="Regression Verification",
                    status="passed",
                    details=f"Existing regression suite ({len(p2p_targets)} target(s)) passed with zero regressions in {g4_reg_res.duration_sec}s.",
                    metrics={"duration_sec": g4_reg_res.duration_sec, "targets": p2p_targets},
                    logs=g4_reg_res.stdout,
                )
            )
        else:
            gates.append(
                GateResult(
                    gate_number=4,
                    name="Regression Verification",
                    status="failed",
                    details=f"Reference patch caused existing regression test failures (exit={g4_reg_res.exit_code}).",
                    metrics={"exit_code": g4_reg_res.exit_code, "targets": p2p_targets},
                    logs=(g4_reg_res.stdout + "\n" + g4_reg_res.stderr).strip(),
                )
            )
            rejection_reasons.append("Gate 4 failed: Reference implementation broke existing regression tests.")

        # ------------------------------------------------------------------
        # GATE 5 (E): REPRODUCIBILITY VERIFICATION
        # ------------------------------------------------------------------
        if not docker_ok:
            gates.append(
                GateResult(
                    gate_number=5,
                    name="Reproducibility Verification",
                    status="blocked",
                    details="Blocked because Docker sandbox daemon is unavailable.",
                )
            )
            rejection_reasons.append("Gate 5 blocked: Docker daemon unavailable.")
        else:
            g5_repro_res = self.sandbox.run_pytest_in_sandbox(
                root,
                pytest_targets=[test_suite.test_file_path],
                patch_diff=patch.unified_diff,
                extra_files=extra_tests,
            )
            reproducible = (g5_repro_res.status == "passed") and (g3_res.status == "passed")
            gates.append(
                GateResult(
                    gate_number=5,
                    name="Reproducibility Verification",
                    status="passed" if reproducible else "failed",
                    details=(
                        f"Clean container rebuild reproduced identical PASS verdict in {g5_repro_res.duration_sec}s."
                        if reproducible
                        else f"Reproducibility mismatch (run1={g3_res.status}, run2={g5_repro_res.status})."
                    ),
                    metrics={"run1_status": g3_res.status, "run2_status": g5_repro_res.status},
                    logs=g5_repro_res.stdout,
                )
            )
            if not reproducible:
                rejection_reasons.append("Gate 5 failed: Non-deterministic test outcome across clean rebuilds.")

        # ------------------------------------------------------------------
        # GATE 6 (F): ADVERSARIAL MUTATION TESTING
        # ------------------------------------------------------------------
        target_file = patch.files_modified[0] if patch.files_modified else contract.affected_files[0]
        patched_source = _apply_patch_in_memory(root, target_file, patch.unified_diff)
        mutants = (
            self.mutator.generate_mutants(target_file, patched_source, patch.unified_diff, max_mutants=6)
            if patched_source
            else []
        )

        if not docker_ok:
            gates.append(
                GateResult(
                    gate_number=6,
                    name="Mutation Testing",
                    status="blocked",
                    details=(
                        f"Generated {len(mutants)} AST mutants for {target_file}, "
                        "but container execution is blocked until Docker daemon is started."
                    ),
                    metrics={
                        "mutants_generated": len(mutants),
                        "mutant_types": [m.mutation_type for m in mutants],
                    },
                )
            )
            rejection_reasons.append("Gate 6 blocked: Docker daemon unavailable for mutant execution.")
        elif not mutants:
            gates.append(
                GateResult(
                    gate_number=6,
                    name="Mutation Testing",
                    status="needs_review",
                    details="No AST mutants could be synthesized for the patched region.",
                    metrics={"mutants_generated": 0},
                )
            )
            needs_human_review = True
        else:
            killed = 0
            survived_ids: list[str] = []
            mutant_details: list[dict[str, Any]] = []
            for m in mutants:
                m_res = self.sandbox.run_pytest_in_sandbox(
                    root,
                    pytest_targets=[test_suite.test_file_path],
                    patch_diff=patch.unified_diff,
                    extra_files=extra_tests,
                    override_files={m.file_path: m.mutated_source},
                )
                is_killed = m_res.status == "failed" and m_res.exit_code == 1 and "FAILED " in m_res.stdout
                if is_killed:
                    killed += 1
                else:
                    survived_ids.append(m.id)
                mutant_details.append(
                    {
                        "id": m.id,
                        "type": m.mutation_type,
                        "line": m.line_number,
                        "description": m.description,
                        "killed": is_killed,
                    }
                )
            mutation_score = round(killed / len(mutants), 4)
            g6_passed = mutation_score >= self.min_mutation_score
            gates.append(
                GateResult(
                    gate_number=6,
                    name="Mutation Testing",
                    status="passed" if g6_passed else "failed",
                    details=(
                        f"Killed {killed}/{len(mutants)} mutants (score={mutation_score:.2%}, "
                        f"threshold={self.min_mutation_score:.0%})."
                    ),
                    metrics={
                        "killed": killed,
                        "total": len(mutants),
                        "mutation_score": mutation_score,
                        "survived": survived_ids,
                        "mutants": mutant_details,
                    },
                )
            )
            if not g6_passed:
                rejection_reasons.append(
                    f"Gate 6 failed: Mutation score {mutation_score:.2%} below threshold {self.min_mutation_score:.0%}."
                )

        # ------------------------------------------------------------------
        # GATE 7 (G): REQUIREMENT-TEST ALIGNMENT & AMBIGUITY AUDIT
        # ------------------------------------------------------------------
        g7_align, alignment_score = self._run_gate5_alignment(contract, test_suite)
        g7_align.gate_number = 7
        gates.append(g7_align)
        if g7_align.status != "passed":
            rejection_reasons.append(f"Gate 7 failed: {g7_align.details}")

        # Non-overriding independent anti-leakage rubric check
        review_res, review_flag = self._run_gate7_independent_review(
            contract, patch, test_suite, reviewer_model_id, reviewer_provider
        )
        if review_flag:
            needs_human_review = True
        if review_res.status == "failed":
            rejection_reasons.append(f"Independent review flagged failure: {review_res.details}")

        mandatory_statuses = [g.status for g in gates]
        overall_passed = all(st == "passed" for st in mandatory_statuses) and review_res.status != "failed"
        if overall_passed:
            verification_status = "VERIFIED"
        elif any(st == "failed" for st in mandatory_statuses) or review_res.status == "failed":
            verification_status = "FAILED"
        else:
            verification_status = "INCONCLUSIVE"

        logger.info(
            "Verification complete for %s: status=%s passed=%s alignment=%.2f mutation=%.2f",
            contract.slug,
            verification_status,
            overall_passed,
            alignment_score,
            mutation_score,
        )

        return ValidationReportSpec(
            task_slug=contract.slug,
            task_contract_id=task_contract_id,
            overall_passed=overall_passed,
            verification_status=verification_status,
            execution_mode=execution_mode,
            gates=gates,
            mutation_score=mutation_score,
            alignment_score=alignment_score,
            needs_human_review=needs_human_review,
            rejection_reasons=rejection_reasons,
        )

    def _run_gate5_alignment(
        self, contract: TaskContractSpec, test_suite: TestSuiteSpec
    ) -> tuple[GateResult, float]:
        issues: list[str] = []

        # 1. Check contract text for ambiguous phrases
        combined_text = " ".join(
            [contract.objective, *contract.requirements, *(ac.description for ac in contract.acceptance_criteria)]
        )
        for pat in _AMBIGUOUS_PHRASES:
            if re.search(pat, combined_text, re.IGNORECASE):
                issues.append(f"Ambiguous language detected matching pattern `{pat}`.")

        # 2. Parse test AST and verify real assertions per test function
        try:
            tree = ast.parse(test_suite.test_code)
        except SyntaxError as exc:
            return (
                GateResult(
                    gate_number=5,
                    name="Requirement-Test Alignment",
                    status="failed",
                    details=f"Generated test suite has syntax error: {exc}",
                ),
                0.0,
            )

        test_funcs: dict[str, bool] = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                has_assert = any(
                    isinstance(sub, ast.Assert)
                    or (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "raises"
                    )
                    for sub in ast.walk(node)
                )
                test_funcs[node.name] = has_assert

        # 3. Criterion coverage
        criteria_ids = [ac.id for ac in contract.acceptance_criteria]
        covered = 0
        mapped_tests: set[str] = set()
        for cid in criteria_ids:
            linked = test_suite.criterion_mapping.get(cid, [])
            valid_linked = [fn for fn in linked if test_funcs.get(fn, False)]
            mapped_tests.update(linked)
            if valid_linked:
                covered += 1
            else:
                issues.append(f"Acceptance criterion {cid} has no assertion-backed test.")

        orphan_tests = [fn for fn in test_funcs if fn not in mapped_tests]
        if orphan_tests:
            issues.append(f"Unmapped tests potentially enforcing hidden requirements: {orphan_tests}")

        weak_tests = [fn for fn, has_a in test_funcs.items() if not has_a]
        if weak_tests:
            issues.append(f"Tests without assertions or pytest.raises: {weak_tests}")

        score = round(covered / max(1, len(criteria_ids)), 4)
        passed = score == 1.0 and not issues
        return (
            GateResult(
                gate_number=5,
                name="Requirement-Test Alignment",
                status="passed" if passed else "failed",
                details=(
                    f"100% criterion coverage ({covered}/{len(criteria_ids)}) with zero ambiguity or orphan tests."
                    if passed
                    else "; ".join(issues)
                ),
                metrics={
                    "criteria_covered": covered,
                    "criteria_total": len(criteria_ids),
                    "alignment_score": score,
                    "test_functions": list(test_funcs.keys()),
                    "issues": issues,
                },
            ),
            score,
        )

    def _run_gate7_independent_review(
        self,
        contract: TaskContractSpec,
        patch: ReferencePatchSpec,
        test_suite: TestSuiteSpec,
        reviewer_model_id: str | None,
        reviewer_provider: str | None,
    ) -> tuple[GateResult, bool]:
        # Optional separate LLM evaluator if configured
        if reviewer_model_id and reviewer_provider and self.provider_adapter.is_configured(reviewer_provider):
            try:
                review_json, resp = self.provider_adapter.complete_json(
                    model_id=reviewer_model_id,
                    provider=reviewer_provider,
                    system_prompt=(
                        "You are an independent benchmark quality auditor. Evaluate the coding task contract, "
                        "reference patch, and test suite for ambiguity, data leakage, or weak assertions. "
                        "Return JSON: {verdict: 'passed'|'needs_review'|'failed', summary: str, flags: list[str]}."
                    ),
                    user_prompt=(
                        f"Contract:\n{contract.model_dump_json(indent=2)}\n\n"
                        f"Patch:\n{patch.unified_diff[:4000]}\n\n"
                        f"Tests:\n{test_suite.test_code[:4000]}"
                    ),
                )
                verdict = review_json.get("verdict", "needs_review")
                if verdict not in {"passed", "needs_review", "failed"}:
                    verdict = "needs_review"
                return (
                    GateResult(
                        gate_number=7,
                        name="Independent Review",
                        status=verdict,
                        details=review_json.get("summary", "Independent LLM review completed."),
                        metrics={
                            "reviewer_model": reviewer_model_id,
                            "flags": review_json.get("flags", []),
                            "cost_usd": resp.cost_usd,
                        },
                    ),
                    verdict == "needs_review",
                )
            except (ProviderNotConfiguredError, Exception):
                pass

        # Deterministic rubric audit when no separate evaluator LLM key is configured
        flags: list[str] = []
        if not patch.applies_cleanly:
            flags.append("Reference patch does not apply cleanly to baseline.")
        if len(patch.unified_diff.splitlines()) < 6:
            flags.append("Suspiciously trivial reference diff (< 6 lines).")
        if "test_orbit_" in contract.objective or any("test_orbit_" in r for r in contract.requirements):
            flags.append("Potential anti-leakage violation: test filename leaked into prompt.")
        if len(test_suite.fail_to_pass_tests) < 3:
            flags.append("Low test diversity: fewer than 3 fail-to-pass tests.")

        if flags:
            return (
                GateResult(
                    gate_number=7,
                    name="Independent Review",
                    status="needs_review",
                    details="Static rubric flagged items for human review: " + "; ".join(flags),
                    metrics={"reviewer_mode": "deterministic_rubric", "flags": flags},
                ),
                True,
            )

        return (
            GateResult(
                gate_number=7,
                name="Independent Review",
                status="passed",
                details=(
                    "Deterministic independent rubric passed (no prompt leakage, non-trivial diff, "
                    "multi-test coverage). Configure a separate reviewer LLM key to enable LLM auditing."
                ),
                metrics={"reviewer_mode": "deterministic_rubric", "flags": []},
            ),
            False,
        )
