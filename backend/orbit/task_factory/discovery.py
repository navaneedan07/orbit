"""Module B: Task Discovery Engine + Semantic/Structural Duplicate Detection."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from orbit.schemas.domain import TaskCandidateSpec

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "when", "must",
    "should", "add", "implement", "support", "task", "code", "file", "method", "function",
}


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if len(t) > 2 and t not in _STOPWORDS]


class DuplicateDetector:
    """Detects near-duplicate coding task candidates via TF-IDF cosine + structural overlap."""

    def __init__(self, similarity_threshold: float = 0.68) -> None:
        self.similarity_threshold = similarity_threshold

    def compute_similarity(self, a: TaskCandidateSpec, b: TaskCandidateSpec) -> float:
        text_a = f"{a.title} {a.task_type} {a.rationale} {' '.join(a.target_symbols)}"
        text_b = f"{b.title} {b.task_type} {b.rationale} {' '.join(b.target_symbols)}"

        counts_a = Counter(_tokenize(text_a))
        counts_b = Counter(_tokenize(text_b))
        vocab = set(counts_a) | set(counts_b)
        if not vocab:
            text_sim = 0.0
        else:
            dot = sum(counts_a[w] * counts_b[w] for w in vocab)
            norm_a = math.sqrt(sum(v * v for v in counts_a.values()))
            norm_b = math.sqrt(sum(v * v for v in counts_b.values()))
            text_sim = dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

        sym_a = set(a.target_symbols)
        sym_b = set(b.target_symbols)
        sym_sim = len(sym_a & sym_b) / len(sym_a | sym_b) if (sym_a or sym_b) else 0.0

        cat_bonus = 0.15 if (a.task_type == b.task_type and set(a.target_files) == set(b.target_files)) else 0.0
        return round(min(1.0, 0.55 * text_sim + 0.30 * sym_sim + cat_bonus), 4)

    def filter_candidates(
        self,
        candidates: list[TaskCandidateSpec],
        existing: list[TaskCandidateSpec] | None = None,
    ) -> list[TaskCandidateSpec]:
        """Mark duplicates while keeping distinct orthogonal tasks accepted."""
        accepted: list[TaskCandidateSpec] = list(existing or [])
        result: list[TaskCandidateSpec] = []

        for cand in candidates:
            max_sim = 0.0
            matched_slug = ""
            for prev in accepted:
                sim = self.compute_similarity(cand, prev)
                if sim > max_sim:
                    max_sim = sim
                    matched_slug = prev.slug

            cand.similarity_score = max_sim
            if max_sim >= self.similarity_threshold:
                cand.status = "duplicate"
                cand.rejection_reason = (
                    f"Semantic/structural overlap ({max_sim:.2f} >= {self.similarity_threshold:.2f}) "
                    f"with existing task '{matched_slug}'."
                )
            else:
                cand.status = "accepted"
                accepted.append(cand)
            result.append(cand)

        return result


class TaskDiscoveryEngine:
    """Discovers diverse, repository-grounded software engineering task opportunities."""

    def __init__(self, similarity_threshold: float = 0.68) -> None:
        self.deduplicator = DuplicateDetector(similarity_threshold=similarity_threshold)

    def discover_candidates(
        self,
        analysis: dict[str, Any],
        max_tasks: int = 4,
        existing_candidates: list[TaskCandidateSpec] | None = None,
    ) -> list[TaskCandidateSpec]:
        """Inspect indexed symbols and module graph to identify orthogonal engineering tasks."""
        symbol_index: dict[str, list[dict[str, Any]]] = analysis.get("symbol_index", {})
        all_files = set(symbol_index.keys())
        raw_candidates: list[TaskCandidateSpec] = []

        # Grounded opportunities for pallets/click verified against exact symbol index
        if "src/click/types.py" in all_files:
            type_syms = {s["name"] for s in symbol_index.get("src/click/types.py", [])}
            if "IntRange" in type_syms:
                raw_candidates.append(
                    TaskCandidateSpec(
                        slug="click-int-range-step-validation",
                        title="Add step-increment validation and clamping to click.IntRange",
                        task_type="feature_extension",
                        difficulty="medium",
                        target_files=["src/click/types.py"],
                        target_symbols=["IntRange", "_NumberRangeBase.convert"],
                        rationale=(
                            "IntRange currently enforces min/max bounds and clamping but lacks discrete step "
                            "validation (e.g., port multiples or batch-size increments). Adding an optional "
                            "positive `step` parameter exercises parameter validation, clamping edge cases, "
                            "and backward-compatible metadata serialization."
                        ),
                    )
                )
            if "Choice" in type_syms:
                raw_candidates.append(
                    TaskCandidateSpec(
                        slug="click-choice-prefix-matching",
                        title="Implement unambiguous prefix matching option in click.Choice",
                        task_type="edge_case_handling",
                        difficulty="medium",
                        target_files=["src/click/types.py"],
                        target_symbols=["Choice", "Choice.convert", "Choice.normalize_choice"],
                        rationale=(
                            "Choice currently only performs exact normalized string matching. Adding an "
                            "opt-in `allow_prefix: bool = False` flag requires resolving exact-match "
                            "precedence, case-insensitive normalization, empty-string guardrails, and "
                            "clear ambiguity diagnostics when multiple choices share a prefix."
                        ),
                    )
                )

        if "src/click/formatting.py" in all_files:
            fmt_syms = {s["name"] for s in symbol_index.get("src/click/formatting.py", [])}
            if "HelpFormatter.write_dl" in fmt_syms:
                raw_candidates.append(
                    TaskCandidateSpec(
                        slug="click-help-formatter-dl-sorting-and-empty-safety",
                        title="Support optional sorting and empty-list safety in HelpFormatter.write_dl",
                        task_type="api_compatibility",
                        difficulty="hard",
                        target_files=["src/click/formatting.py"],
                        target_symbols=["HelpFormatter.write_dl", "measure_table"],
                        rationale=(
                            "HelpFormatter.write_dl raises TypeError on empty row iterables because "
                            "measure_table returns an empty tuple, and callers cannot request "
                            "deterministic alphabetical ordering of definition terms. Extending write_dl "
                            "with empty-input safety, strict malformed-row validation, and `sort_rows` "
                            "exercises API compatibility and terminal-width layout invariants."
                        ),
                    )
                )

        if "src/click/utils.py" in all_files:
            util_syms = {s["name"] for s in symbol_index.get("src/click/utils.py", [])}
            if "_make_default_short_help" in util_syms:
                raw_candidates.append(
                    TaskCandidateSpec(
                        slug="click-short-help-custom-ellipsis",
                        title="Add configurable ellipsis and boundary handling to _make_default_short_help",
                        task_type="bug_fix",
                        difficulty="easy",
                        target_files=["src/click/utils.py"],
                        target_symbols=["_make_default_short_help"],
                        rationale=(
                            "_make_default_short_help hardcodes '...' and returns a 3-character string "
                            "even when max_length < 3. Adding an optional `ellipsis: str = '...'` parameter "
                            "with strict non-empty validation and tight max_length truncation tests boundary "
                            "correctness while preserving existing default behavior."
                        ),
                    )
                )

        # Generic AST-driven fallback discovery for any other Python repository
        if not raw_candidates:
            scored_symbols: list[tuple[int, str, dict[str, Any]]] = []
            for file_path, syms in symbol_index.items():
                for sym in syms:
                    if sym["kind"] in {"function", "method"} and not sym["name"].split(".")[-1].startswith("__"):
                        scored_symbols.append((sym.get("complexity_estimate", 1), file_path, sym))
            scored_symbols.sort(key=lambda x: x[0], reverse=True)
            categories = ["feature_extension", "edge_case_handling", "api_compatibility", "bug_fix"]
            difficulties = ["medium", "medium", "hard", "easy"]
            for idx, (comp, file_path, sym) in enumerate(scored_symbols[:max_tasks]):
                safe_slug = re.sub(r"[^a-z0-9]+", "-", f"{Path(file_path).stem}-{sym['name']}".lower()).strip("-")
                raw_candidates.append(
                    TaskCandidateSpec(
                        slug=safe_slug[:64],
                        title=f"Harden validation and edge-case handling in {sym['name']}",
                        task_type=categories[idx % len(categories)],  # type: ignore[arg-type]
                        difficulty=difficulties[idx % len(difficulties)],  # type: ignore[arg-type]
                        target_files=[file_path],
                        target_symbols=[sym["name"]],
                        rationale=f"High-complexity symbol (cyclomatic estimate={comp}) in {file_path}.",
                    )
                )

        filtered = self.deduplicator.filter_candidates(raw_candidates[:max_tasks], existing=existing_candidates)
        return filtered
