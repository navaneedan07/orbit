"""Module C: Task Contract Generator.

Generates strict Pydantic-validated TaskContractSpec objects grounded in actual
repository code. Supports both live LLM generation (when configured) and verified
AST-grounded blueprints for reproducible, zero-ambiguity benchmark creation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from orbit.providers.llm import ProviderAdapter, ProviderNotConfiguredError
from orbit.repo_intel.analyzer import RepositoryIntelligenceEngine
from orbit.schemas.domain import AcceptanceCriterion, TaskCandidateSpec, TaskContractSpec

CLICK_CONTRACT_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "click-int-range-step-validation": {
        "objective": (
            "Extend `click.IntRange` in `src/click/types.py` to support an optional discrete `step` "
            "validation increment while preserving full backward compatibility when `step` is `None`."
        ),
        "requirements": [
            "Add an optional keyword/positional parameter `step: int | None = None` to `IntRange.__init__` and store it as `self.step`.",
            "Validate `step` during `IntRange.__init__`: if `step is not None` and (`isinstance(step, bool)` or not `isinstance(step, int)` or `step <= 0`), raise `ValueError('step must be a positive integer.')`.",
            "During `IntRange.convert`, after range checking/clamping produces integer `rv`, if `self.step is not None`: compute anchor `base = self.min if self.min is not None else 0`. A value is step-aligned iff `(rv - base) % self.step == 0`.",
            "When `self.clamp` is `True` and `self.step is not None`, if the clamped value is not aligned with `step` from `base`, snap it to the nearest step-aligned integer within `[effective_min, effective_max]` (breaking ties toward `base`); if no aligned integer exists in the valid bounds, fail via `self.fail(...)`.",
            "When `self.clamp` is `False` and `self.step is not None`, if `(rv - base) % self.step != 0`, call `self.fail(f'{rv} is not a valid multiple of step {self.step} from {base}.', param, ctx)`.",
            "In `IntRange.to_info_dict()`, include `'step': self.step` ONLY when `self.step is not None` so existing `to_info_dict()` snapshots without `step` remain unchanged.",
            "In `IntRange.__repr__()`, append ` f' step={self.step}'` before the closing `>` ONLY when `self.step is not None`.",
        ],
        "constraints": [
            "Do not break any existing `IntRange`, `FloatRange`, or `test_info_dict.py` tests.",
            "Do not add external runtime dependencies.",
            "Follow Click's typing and `BadParameter` error conventions via `self.fail(...)`.",
        ],
        "acceptance_criteria": [
            AcceptanceCriterion(
                id="AC-1",
                description="Constructing `IntRange` with `step=0`, negative `step`, or boolean `step` raises `ValueError`.",
            ),
            AcceptanceCriterion(
                id="AC-2",
                description="Valid integers aligned to `(value - anchor) % step == 0` (with anchor=`min` or `0`) convert cleanly.",
            ),
            AcceptanceCriterion(
                id="AC-3",
                description="Unaligned integers fail with `click.BadParameter` mentioning the step when `clamp=False`.",
            ),
            AcceptanceCriterion(
                id="AC-4",
                description="When `clamp=True`, out-of-range or unaligned values snap to the nearest valid step-aligned integer inside bounds.",
            ),
            AcceptanceCriterion(
                id="AC-5",
                description="`to_info_dict()` and `__repr__()` omit `step` when `step is None` and include it when `step` is provided.",
            ),
        ],
        "affected_files": ["src/click/types.py"],
        "expected_behaviors": [
            "IntRange(0, 10, step=2).convert('4', None, None) == 4",
            "IntRange(1, 10, step=3).convert('4', None, None) == 4",
            "IntRange(0, 10, step=2).convert('3', None, None) raises BadParameter",
            "IntRange(0, 10, step=3, clamp=True).convert('8', None, None) == 9",
            "IntRange(0, 10, step=0) raises ValueError",
        ],
        "anti_leakage_notes": [
            "Prompt specifies observable API behavior without exposing test file names or reference diff lines."
        ],
    },
    "click-choice-prefix-matching": {
        "objective": (
            "Extend `click.Choice` in `src/click/types.py` with an opt-in `allow_prefix: bool = False` "
            "parameter that resolves unique unambiguous prefixes while preserving exact-match priority "
            "and clear ambiguity errors."
        ),
        "requirements": [
            "Add `allow_prefix: bool = False` parameter to `Choice.__init__` and store it as `self.allow_prefix`.",
            "Keep exact matching as highest priority in `Choice.convert`: if `normed_value` equals a normalized choice, always return that exact choice even if it is also a prefix of another choice.",
            "When no exact match exists and `self.allow_prefix` is `True` and `normed_value != ''`: find all `(original, normalized)` pairs in `normalized_mapping` where `normalized.startswith(normed_value)`.",
            "If exactly one prefix matches, return its `original` choice value (preserving Enum/original type).",
            "If multiple choices match the prefix, call `self.fail(...)` with a message containing `'Ambiguous choice'` and the matching normalized choice names.",
            "If zero choices match (or `normed_value == ''` with no exact empty choice), fall back to `self.fail(self.get_invalid_choice_message(value=value, ctx=ctx), param=param, ctx=ctx)`.",
            "In `Choice.to_info_dict()`, include `'allow_prefix': True` ONLY when `self.allow_prefix` is `True` so existing `to_info_dict()` tests remain backward-compatible.",
        ],
        "constraints": [
            "Respect `self.case_sensitive` and `ctx.token_normalize_func` via existing `normalize_choice`.",
            "Preserve 100% existing behavior when `allow_prefix=False`.",
            "Do not modify public signatures of unrelated `ParamType` subclasses.",
        ],
        "acceptance_criteria": [
            AcceptanceCriterion(
                id="AC-1",
                description="Unique prefix resolves to the original choice object when `allow_prefix=True`, including case-insensitive and Enum choices.",
            ),
            AcceptanceCriterion(
                id="AC-2",
                description="Exact match takes precedence over longer choices sharing the same prefix (e.g., `'run'` matches `'run'` over `'runner'`).",
            ),
            AcceptanceCriterion(
                id="AC-3",
                description="Ambiguous prefixes raise `BadParameter` containing `'Ambiguous choice'` and listing matching candidates.",
            ),
            AcceptanceCriterion(
                id="AC-4",
                description="Empty string `''` does not match non-empty choices via prefix matching, and `allow_prefix=False` rejects prefixes.",
            ),
            AcceptanceCriterion(
                id="AC-5",
                description="`to_info_dict()` omits `allow_prefix` when `False` and includes `'allow_prefix': True` when enabled.",
            ),
        ],
        "affected_files": ["src/click/types.py"],
        "expected_behaviors": [
            "Choice(['deploy', 'delete', 'status'], allow_prefix=True).convert('st', None, None) == 'status'",
            "Choice(['run', 'runner'], allow_prefix=True).convert('run', None, None) == 'run'",
            "Choice(['deploy', 'delete'], allow_prefix=True).convert('de', None, None) raises BadParameter('Ambiguous choice ...')",
            "Choice(['alpha'], allow_prefix=True).convert('', None, None) raises BadParameter",
        ],
        "anti_leakage_notes": [
            "Behavioral specification only; no implementation hints or test assertions leaked."
        ],
    },
    "click-help-formatter-dl-sorting-and-empty-safety": {
        "objective": (
            "Enhance `HelpFormatter.write_dl` in `src/click/formatting.py` to safely handle empty row "
            "iterables, validate malformed rows consistently, and support optional case-insensitive "
            "deterministic term sorting via `sort_rows: bool = False`."
        ),
        "requirements": [
            "Update `HelpFormatter.write_dl` signature to `(self, rows, col_max=30, col_spacing=2, sort_rows=False)`.",
            "Materialize `rows = list(rows)`. If `not rows`, return immediately without modifying `self.buffer` and without raising `TypeError`.",
            "If `rows` is non-empty, validate that every row has length 2 (`any(len(r) != 2 for r in rows)` or `len(widths) != 2`), raising `TypeError('Expected two columns for definition list')` for malformed rows.",
            "When `sort_rows=True`, sort `rows` stably using key `lambda r: r[0].lstrip('-/ ').casefold()` before measuring widths and rendering.",
            "Preserve exact whitespace, indentation, ANSI terminal-width measurement (`term_len`), and wrapping behavior for all existing `write_dl` calls.",
        ],
        "constraints": [
            "Do not alter `measure_table` return shape for existing callers.",
            "Preserve 100% compatibility with existing `tests/test_formatting.py`.",
        ],
        "acceptance_criteria": [
            AcceptanceCriterion(
                id="AC-1",
                description="Calling `write_dl([])` or passing an empty generator produces no output and does not raise.",
            ),
            AcceptanceCriterion(
                id="AC-2",
                description="Calling `write_dl` with `sort_rows=True` orders rows case-insensitively by term ignoring leading `-`, `/`, or spaces while keeping ties stable.",
            ),
            AcceptanceCriterion(
                id="AC-3",
                description="Passing rows with fewer or more than 2 columns raises `TypeError('Expected two columns for definition list')`.",
            ),
            AcceptanceCriterion(
                id="AC-4",
                description="Default `sort_rows=False` preserves exact insertion order and existing multi-line wrapping layout.",
            ),
        ],
        "affected_files": ["src/click/formatting.py"],
        "expected_behaviors": [
            "formatter.write_dl([]) leaves formatter.getvalue() == ''",
            "formatter.write_dl([('--zeta', 'z'), ('-a', 'a')], sort_rows=True) renders '-a' before '--zeta'",
            "formatter.write_dl([('only_one',)]) raises TypeError",
        ],
        "anti_leakage_notes": [
            "Specifies contract behavior and invariants without leaking test suite code."
        ],
    },
    "click-short-help-custom-ellipsis": {
        "objective": (
            "Extend `_make_default_short_help` in `src/click/utils.py` to accept a configurable "
            "`ellipsis: str = '...'` parameter with validation and accurate truncation when `max_length` "
            "is smaller than the ellipsis length."
        ),
        "requirements": [
            "Add `ellipsis: str = '...'` parameter to `_make_default_short_help(help: str, max_length: int = 45, ellipsis: str = '...') -> str`.",
            "Validate `ellipsis`: if `not isinstance(ellipsis, str)` or `ellipsis == ''`, raise `ValueError('ellipsis must be a non-empty string.')`.",
            "When `text` already satisfies `len(text) <= max_length` (and `max_length >= 0`), return `text` unchanged.",
            "When `max_length <= 0`, return `''`.",
            "When `0 < max_length < len(ellipsis)`, return `ellipsis[:max_length]` instead of overflowing `max_length`.",
            "Otherwise, pass `placeholder=ellipsis` to `textwrap.shorten(text, max_length, placeholder=ellipsis, break_on_hyphens=False)` so custom ellipses (e.g. `'…'` or `' [more]'`) work seamlessly.",
        ],
        "constraints": [
            "Preserve existing sentence-splitting, `\\b` marker handling, and default `ellipsis='...'` behavior when `max_length >= 3`.",
            "Ensure returned string length never exceeds `max(0, max_length)`.",
        ],
        "acceptance_criteria": [
            AcceptanceCriterion(
                id="AC-1",
                description="Passing empty or non-string `ellipsis` raises `ValueError`.",
            ),
            AcceptanceCriterion(
                id="AC-2",
                description="Custom `ellipsis` (e.g., Unicode `'…'` or `'(...)'`) is used as truncation placeholder without exceeding `max_length`.",
            ),
            AcceptanceCriterion(
                id="AC-3",
                description="When `0 < max_length < len(ellipsis)` (or `max_length <= 0`), returned string length never exceeds `max(0, max_length)`.",
            ),
            AcceptanceCriterion(
                id="AC-4",
                description="Default behavior for normal sentences, abbreviations (`vs.`), and `\\b` raw blocks remains intact.",
            ),
        ],
        "affected_files": ["src/click/utils.py"],
        "expected_behaviors": [
            "_make_default_short_help('Long description of command', max_length=15, ellipsis='…') ends with '…' and len <= 15",
            "_make_default_short_help('Hello world', max_length=2, ellipsis='...') == '..'",
            "_make_default_short_help('Hello world', max_length=0) == ''",
            "_make_default_short_help('Hello', ellipsis='') raises ValueError",
        ],
        "anti_leakage_notes": [
            "Pure API contract description with explicit boundary invariants."
        ],
    },
}


class TaskContractGenerator:
    """Builds strict TaskContractSpec instances from discovered candidates."""

    def __init__(self, provider_adapter: ProviderAdapter | None = None) -> None:
        self.provider_adapter = provider_adapter or ProviderAdapter()
        self.repo_intel = RepositoryIntelligenceEngine()

    def generate_contract(
        self,
        candidate: TaskCandidateSpec,
        repo_local_path: Path | str,
        model_id: str | None = None,
        provider: str | None = None,
    ) -> TaskContractSpec:
        """Generate a validated TaskContractSpec using LLM if configured, else grounded AST blueprint."""
        if model_id and provider and self.provider_adapter.is_configured(provider):
            context = self.repo_intel.retrieve_selective_context(
                repo_local_path, candidate.target_files, candidate.target_symbols
            )
            system_prompt = (
                "You are a principal benchmark engineer creating unambiguous coding evaluation contracts. "
                "Return ONLY valid JSON matching TaskContractSpec."
            )
            user_prompt = (
                f"Create a detailed, objectively testable coding task contract for candidate:\n"
                f"Slug: {candidate.slug}\nTitle: {candidate.title}\nCategory: {candidate.task_type}\n"
                f"Difficulty: {candidate.difficulty}\nTarget files: {candidate.target_files}\n"
                f"Rationale: {candidate.rationale}\n\nRelevant source code:\n{context}\n\n"
                "Return JSON keys: slug, title, task_type, difficulty, objective, requirements (list[str]), "
                "constraints (list[str]), acceptance_criteria (list[{id, description, verification_method}]), "
                "affected_files (list[str]), expected_behaviors (list[str]), anti_leakage_notes (list[str])."
            )
            try:
                data, _resp = self.provider_adapter.complete_json(
                    model_id=model_id,
                    provider=provider,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                )
                data["generation_source"] = f"llm:{model_id}"
                return TaskContractSpec.model_validate(data)
            except (ProviderNotConfiguredError, Exception):
                # Fall through cleanly to grounded deterministic blueprint if available
                pass

        blueprint = CLICK_CONTRACT_BLUEPRINTS.get(candidate.slug)
        if blueprint:
            return TaskContractSpec(
                slug=candidate.slug,
                title=candidate.title,
                task_type=candidate.task_type,
                difficulty=candidate.difficulty,
                objective=blueprint["objective"],
                requirements=blueprint["requirements"],
                constraints=blueprint["constraints"],
                acceptance_criteria=blueprint["acceptance_criteria"],
                affected_files=blueprint["affected_files"],
                expected_behaviors=blueprint["expected_behaviors"],
                anti_leakage_notes=blueprint["anti_leakage_notes"],
                generation_source="deterministic_ast_blueprint",
            )

        # Generic contract synthesis for arbitrary repositories
        return TaskContractSpec(
            slug=candidate.slug,
            title=candidate.title,
            task_type=candidate.task_type,
            difficulty=candidate.difficulty,
            objective=candidate.rationale,
            requirements=[
                f"Update {', '.join(candidate.target_symbols)} in {', '.join(candidate.target_files)} to handle invalid inputs deterministically.",
                "Maintain full backward compatibility with existing callers and tests.",
            ],
            constraints=["No external runtime dependencies.", "Preserve existing public API signatures."],
            acceptance_criteria=[
                AcceptanceCriterion(
                    id="AC-1",
                    description="Primary behavior satisfies updated contract on valid inputs.",
                ),
                AcceptanceCriterion(
                    id="AC-2",
                    description="Invalid edge-case inputs raise clear, documented exceptions.",
                ),
            ],
            affected_files=candidate.target_files,
            expected_behaviors=["Valid inputs succeed; invalid boundary inputs fail predictably."],
            generation_source="generic_ast_template",
        )
