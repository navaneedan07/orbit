"""Module D: Reference Implementation Generator.

Generates real unified diffs grounded in the exact checked-out baseline repository,
verifies clean `git apply --check` in a disposable workspace, and supports an LLM
repair loop when live LLM providers are configured.
"""

from __future__ import annotations

import difflib
from orbit.repo_intel.snapshot import copy_baseline
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from orbit.providers.llm import ProviderAdapter, ProviderNotConfiguredError
from orbit.repo_intel.analyzer import RepositoryIntelligenceEngine
from orbit.schemas.domain import ReferencePatchSpec, TaskContractSpec


def _make_unified_diff(rel_path: str, old_text: str, new_text: str) -> str:
    old_lines = old_text.replace("\r\n", "\n").splitlines(keepends=True)
    new_lines = new_text.replace("\r\n", "\n").splitlines(keepends=True)
    diff = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            lineterm="\n",
        )
    )
    if not diff:
        raise ValueError(f"Generated patch for {rel_path} produced an empty diff.")
    return "".join(diff)


def _patch_click_int_range_step(source: str) -> str:
    target = """    name = "integer range"

    def _clamp(self, bound: int, dir: t.Literal[1, -1], open: bool) -> int:
        if not open:
            return bound

        return bound + dir"""

    replacement = """    name = "integer range"
    step: int | None

    def __init__(
        self,
        min: int | None = None,
        max: int | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: int | None = None,
    ) -> None:
        if step is not None and (
            isinstance(step, bool) or not isinstance(step, int) or step <= 0
        ):
            raise ValueError("step must be a positive integer.")
        super().__init__(
            min=min,
            max=max,
            min_open=min_open,
            max_open=max_open,
            clamp=clamp,
        )
        self.step = step

    def to_info_dict(self) -> NumberRangeInfoDict[int]:
        info = super().to_info_dict()
        if self.step is not None:
            return t.cast("NumberRangeInfoDict[int]", {**info, "step": self.step})
        return info

    def convert(
        self, value: int, param: Parameter | None, ctx: Context | None
    ) -> int:
        rv = super().convert(value, param, ctx)
        if self.step is None:
            return rv

        base = self.min if self.min is not None else 0
        if (rv - base) % self.step == 0:
            return rv

        if self.clamp:
            eff_min = (
                (self.min + 1 if self.min_open else self.min)
                if self.min is not None
                else None
            )
            eff_max = (
                (self.max - 1 if self.max_open else self.max)
                if self.max is not None
                else None
            )
            lower = base + ((rv - base) // self.step) * self.step
            upper = lower + self.step
            candidates = []
            for cand in (lower, upper):
                if eff_min is not None and cand < eff_min:
                    continue
                if eff_max is not None and cand > eff_max:
                    continue
                candidates.append(cand)
            if candidates:
                candidates.sort(key=lambda c: (abs(c - rv), abs(c - base)))
                return candidates[0]

        self.fail(
            _(
                "{value} is not a valid multiple of step {step} from {base}."
            ).format(value=rv, step=self.step, base=base),
            param,
            ctx,
        )

    def _clamp(self, bound: int, dir: t.Literal[1, -1], open: bool) -> int:
        if not open:
            return bound

        return bound + dir

    def __repr__(self) -> str:
        clamp = " clamped" if self.clamp else ""
        step = f" step={self.step}" if self.step is not None else ""
        return f"<{type(self).__name__} {self._describe_range()}{clamp}{step}>\""""

    norm_src = source.replace("\r\n", "\n")
    if target not in norm_src:
        raise ValueError("Expected IntRange block not found in src/click/types.py")
    return norm_src.replace(target, replacement, 1)


def _patch_click_choice_prefix(source: str) -> str:
    norm_src = source.replace("\r\n", "\n")

    init_target = """    choices: tuple[_ValueT_co, ...]
    case_sensitive: bool

    def __init__(
        self, choices: cabc.Iterable[_ValueT_co], case_sensitive: bool = True
    ) -> None:
        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive

    def to_info_dict(self) -> ChoiceInfoDict[_ValueT_co]:
        return {
            "choices": self.choices,
            "case_sensitive": self.case_sensitive,
            **super().to_info_dict(),
        }"""

    init_replacement = """    choices: tuple[_ValueT_co, ...]
    case_sensitive: bool
    allow_prefix: bool

    def __init__(
        self,
        choices: cabc.Iterable[_ValueT_co],
        case_sensitive: bool = True,
        allow_prefix: bool = False,
    ) -> None:
        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive
        self.allow_prefix = allow_prefix

    def to_info_dict(self) -> ChoiceInfoDict[_ValueT_co]:
        info: dict[str, t.Any] = {
            "choices": self.choices,
            "case_sensitive": self.case_sensitive,
            **super().to_info_dict(),
        }
        if self.allow_prefix:
            info["allow_prefix"] = True
        return t.cast("ChoiceInfoDict[_ValueT_co]", info)"""

    convert_target = """        try:
            return next(
                original
                for original, normalized in normalized_mapping.items()
                if normalized == normed_value
            )
        except StopIteration:
            self.fail(
                self.get_invalid_choice_message(value=value, ctx=ctx),
                param=param,
                ctx=ctx,
            )"""

    convert_replacement = """        try:
            return next(
                original
                for original, normalized in normalized_mapping.items()
                if normalized == normed_value
            )
        except StopIteration:
            if self.allow_prefix and normed_value != "":
                prefix_matches = [
                    (original, normalized)
                    for original, normalized in normalized_mapping.items()
                    if normalized.startswith(normed_value)
                ]
                if len(prefix_matches) == 1:
                    return prefix_matches[0][0]
                if len(prefix_matches) > 1:
                    matched_str = ", ".join(
                        repr(norm) for _, norm in prefix_matches
                    )
                    self.fail(
                        _("Ambiguous choice {value!r}; matches: {matches}.").format(
                            value=value, matches=matched_str
                        ),
                        param=param,
                        ctx=ctx,
                    )

            self.fail(
                self.get_invalid_choice_message(value=value, ctx=ctx),
                param=param,
                ctx=ctx,
            )"""

    if init_target not in norm_src or convert_target not in norm_src:
        raise ValueError("Expected Choice blocks not found in src/click/types.py")
    updated = norm_src.replace(init_target, init_replacement, 1)
    updated = updated.replace(convert_target, convert_replacement, 1)
    return updated


def _patch_click_help_formatter_dl(source: str) -> str:
    norm_src = source.replace("\r\n", "\n")
    target = """    def write_dl(
        self,
        rows: cabc.Iterable[tuple[str, str]],
        col_max: int = 30,
        col_spacing: int = 2,
    ) -> None:
        \"\"\"Writes a definition list into the buffer.  This is how options
        and commands are usually formatted.

        :param rows: a list of two item tuples for the terms and values.
        :param col_max: the maximum width of the first column.
        :param col_spacing: the number of spaces between the first and
                            second column.
        \"\"\"
        rows = list(rows)
        widths = measure_table(rows)
        if len(widths) != 2:
            raise TypeError("Expected two columns for definition list")"""

    replacement = """    def write_dl(
        self,
        rows: cabc.Iterable[tuple[str, str]],
        col_max: int = 30,
        col_spacing: int = 2,
        sort_rows: bool = False,
    ) -> None:
        \"\"\"Writes a definition list into the buffer.  This is how options
        and commands are usually formatted.

        :param rows: a list of two item tuples for the terms and values.
        :param col_max: the maximum width of the first column.
        :param col_spacing: the number of spaces between the first and
                            second column.
        :param sort_rows: if True, stably sort rows case-insensitively by term
                          ignoring leading '-', '/', and spaces.
        \"\"\"
        rows = list(rows)
        if not rows:
            return

        if any(len(row) != 2 for row in rows):
            raise TypeError("Expected two columns for definition list")

        if sort_rows:
            rows = sorted(rows, key=lambda r: r[0].lstrip("-/ ").casefold())

        widths = measure_table(rows)
        if len(widths) != 2:
            raise TypeError("Expected two columns for definition list")"""

    if target not in norm_src:
        raise ValueError("Expected HelpFormatter.write_dl block not found in src/click/formatting.py")
    return norm_src.replace(target, replacement, 1)


def _patch_click_short_help_ellipsis(source: str) -> str:
    norm_src = source.replace("\r\n", "\n")
    target = """def _make_default_short_help(help: str, max_length: int = 45) -> str:
    \"\"\"Returns a condensed version of help string.

    :meta private:
    \"\"\"
    # Consider only the first paragraph and collapse newlines, tabs and spaces.
    words = help.partition("\\n\\n")[0].split()

    # The first paragraph started with a "no rewrap" marker, ignore it.
    if words and words[0] == "\\b":
        words = words[1:]

    if not words:
        return ""

    last_index = len(words) - 1

    # A period ends a sentence when it closes the text, or when the next word
    # does not start in lowercase. A lowercase word continues the sentence, so
    # the period belongs to an abbreviation such as "vs.".
    for i, word in enumerate(words):
        if word.endswith(".") and (i == last_index or not words[i + 1][0].islower()):
            words = words[: i + 1]
            break

    text = " ".join(words)

    if len(text) <= max_length:
        return text

    # The suffix alone does not fit, and shorten() rejects such a width.
    if max_length < len("..."):
        return "..."

    # Imported late to keep the import footprint small.
    import textwrap

    # Do not split hyphenated words.
    return textwrap.shorten(text, max_length, placeholder="...", break_on_hyphens=False)"""

    replacement = """def _make_default_short_help(
    help: str, max_length: int = 45, ellipsis: str = "..."
) -> str:
    \"\"\"Returns a condensed version of help string.

    :meta private:
    \"\"\"
    if not isinstance(ellipsis, str) or ellipsis == "":
        raise ValueError("ellipsis must be a non-empty string.")

    if max_length <= 0:
        return ""

    # Consider only the first paragraph and collapse newlines, tabs and spaces.
    words = help.partition("\\n\\n")[0].split()

    # The first paragraph started with a "no rewrap" marker, ignore it.
    if words and words[0] == "\\b":
        words = words[1:]

    if not words:
        return ""

    last_index = len(words) - 1

    # A period ends a sentence when it closes the text, or when the next word
    # does not start in lowercase. A lowercase word continues the sentence, so
    # the period belongs to an abbreviation such as "vs.".
    for i, word in enumerate(words):
        if word.endswith(".") and (i == last_index or not words[i + 1][0].islower()):
            words = words[: i + 1]
            break

    text = " ".join(words)

    if len(text) <= max_length:
        return text

    # The suffix alone does not fit, and shorten() rejects such a width.
    if max_length < len(ellipsis):
        return ellipsis[:max_length]

    # Imported late to keep the import footprint small.
    import textwrap

    # Do not split hyphenated words.
    return textwrap.shorten(
        text, max_length, placeholder=ellipsis, break_on_hyphens=False
    )"""

    if target not in norm_src:
        raise ValueError("Expected _make_default_short_help block not found in src/click/utils.py")
    return norm_src.replace(target, replacement, 1)


BLUEPRINT_PATCHERS: dict[str, tuple[str, Callable[[str], str]]] = {
    "click-int-range-step-validation": ("src/click/types.py", _patch_click_int_range_step),
    "click-choice-prefix-matching": ("src/click/types.py", _patch_click_choice_prefix),
    "click-help-formatter-dl-sorting-and-empty-safety": (
        "src/click/formatting.py",
        _patch_click_help_formatter_dl,
    ),
    "click-short-help-custom-ellipsis": ("src/click/utils.py", _patch_click_short_help_ellipsis),
}


def verify_patch_applies_cleanly(repo_local_path: Path | str, unified_diff: str) -> tuple[bool, str]:
    """Verify via `git apply --check` in an isolated temporary copy (never mutates baseline)."""
    root = Path(repo_local_path).resolve()
    with tempfile.TemporaryDirectory(prefix="orbit_patch_check_") as tmpdir:
        work_copy = Path(tmpdir) / "repo"
        copy_baseline(root, work_copy)
        patch_file = Path(tmpdir) / "reference.patch"
        patch_file.write_text(unified_diff.replace("\r\n", "\n"), encoding="utf-8", newline="\n")

        proc = subprocess.run(
            ["git", "apply", "--check", str(patch_file)],
            cwd=str(work_copy),
            capture_output=True,
            text=True,
            timeout=30,
        )
        ok = proc.returncode == 0
        logs = (proc.stdout + "\n" + proc.stderr).strip() or ("git apply --check succeeded" if ok else "git apply failed")
        return ok, logs


class ReferenceImplementationGenerator:
    """Produces verified unified diff patches for TaskContractSpec objects."""

    def __init__(self, provider_adapter: ProviderAdapter | None = None) -> None:
        self.provider_adapter = provider_adapter or ProviderAdapter()
        self.repo_intel = RepositoryIntelligenceEngine()

    def generate_reference_patch(
        self,
        contract: TaskContractSpec,
        repo_local_path: Path | str,
        model_id: str | None = None,
        provider: str | None = None,
        max_repairs: int = 2,
    ) -> ReferencePatchSpec:
        """Generate a unified diff patch and validate clean application against baseline checkout."""
        root = Path(repo_local_path).resolve()

        # Live LLM path with repair loop when provider credentials are configured
        if model_id and provider and self.provider_adapter.is_configured(provider):
            context = self.repo_intel.retrieve_selective_context(root, contract.affected_files)
            error_feedback = ""
            for attempt in range(max_repairs + 1):
                try:
                    resp = self.provider_adapter.complete(
                        model_id=model_id,
                        provider=provider,
                        system_prompt=(
                            "You are a senior software engineer. Output ONLY a valid unified diff "
                            "(git diff format starting with `--- a/...` and `+++ b/...`) implementing "
                            "the task contract with zero regressions."
                        ),
                        user_prompt=(
                            f"Contract:\n{contract.model_dump_json(indent=2)}\n\n"
                            f"Relevant source files:\n{context}\n\n"
                            + (f"Previous patch failed to apply:\n{error_feedback}\nFix it." if error_feedback else "")
                        ),
                        temperature=0.0,
                    )
                    diff_text = resp.content.strip()
                    if diff_text.startswith("```"):
                        diff_text = "\n".join(
                            ln for ln in diff_text.splitlines() if not ln.strip().startswith("```")
                        )
                    ok, logs = verify_patch_applies_cleanly(root, diff_text)
                    if ok:
                        return ReferencePatchSpec(
                            task_slug=contract.slug,
                            unified_diff=diff_text.replace("\r\n", "\n") + "\n",
                            files_modified=contract.affected_files,
                            repair_attempts=attempt,
                            applies_cleanly=True,
                            verified=False,  # Must pass 7-gate execution verification before True
                            logs=logs,
                        )
                    error_feedback = logs
                except ProviderNotConfiguredError:
                    break
                except Exception as exc:
                    error_feedback = str(exc)

        # Grounded deterministic diff computed directly from the baseline repository file on disk
        if contract.slug in BLUEPRINT_PATCHERS:
            rel_file, patch_fn = BLUEPRINT_PATCHERS[contract.slug]
            target_path = root / rel_file
            original_text = target_path.read_text(encoding="utf-8")
            updated_text = patch_fn(original_text)
            diff_text = _make_unified_diff(rel_file, original_text, updated_text)
            ok, logs = verify_patch_applies_cleanly(root, diff_text)
            return ReferencePatchSpec(
                task_slug=contract.slug,
                unified_diff=diff_text,
                files_modified=[rel_file],
                repair_attempts=0,
                applies_cleanly=ok,
                verified=False,
                logs=logs,
            )

        raise NotImplementedError(
            f"No deterministic reference blueprint for '{contract.slug}' and no live LLM provider configured."
        )
