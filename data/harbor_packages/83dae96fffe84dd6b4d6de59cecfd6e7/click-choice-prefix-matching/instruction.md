# Implement unambiguous prefix matching option in click.Choice

## Context
- **Repository**: `https://github.com/pallets/click`
- **Baseline Commit**: `08b803cf32ceb2ae6a772c62d5da42757a897d44`
- **Task Category**: `edge_case_handling`
- **Difficulty**: `medium`
- **Workspace**: `/workspace` (checked out cleanly at baseline commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)

## Objective
Extend `click.Choice` in `src/click/types.py` with an opt-in `allow_prefix: bool = False` parameter that resolves unique unambiguous prefixes while preserving exact-match priority and clear ambiguity errors.

## Target Files
- `src/click/types.py`

## Requirements
1. Add `allow_prefix: bool = False` parameter to `Choice.__init__` and store it as `self.allow_prefix`.
2. Keep exact matching as highest priority in `Choice.convert`: if `normed_value` equals a normalized choice, always return that exact choice even if it is also a prefix of another choice.
3. When no exact match exists and `self.allow_prefix` is `True` and `normed_value != ''`: find all `(original, normalized)` pairs in `normalized_mapping` where `normalized.startswith(normed_value)`.
4. If exactly one prefix matches, return its `original` choice value (preserving Enum/original type).
5. If multiple choices match the prefix, call `self.fail(...)` with a message containing `'Ambiguous choice'` and the matching normalized choice names.
6. If zero choices match (or `normed_value == ''` with no exact empty choice), fall back to `self.fail(self.get_invalid_choice_message(value=value, ctx=ctx), param=param, ctx=ctx)`.
7. In `Choice.to_info_dict()`, include `'allow_prefix': True` ONLY when `self.allow_prefix` is `True` so existing `to_info_dict()` tests remain backward-compatible.

## Constraints
- Respect `self.case_sensitive` and `ctx.token_normalize_func` via existing `normalize_choice`.
- Preserve 100% existing behavior when `allow_prefix=False`.
- Do not modify public signatures of unrelated `ParamType` subclasses.

## Acceptance Criteria
- **AC-1**: Unique prefix resolves to the original choice object when `allow_prefix=True`, including case-insensitive and Enum choices.
- **AC-2**: Exact match takes precedence over longer choices sharing the same prefix (e.g., `'run'` matches `'run'` over `'runner'`).
- **AC-3**: Ambiguous prefixes raise `BadParameter` containing `'Ambiguous choice'` and listing matching candidates.
- **AC-4**: Empty string `''` does not match non-empty choices via prefix matching, and `allow_prefix=False` rejects prefixes.
- **AC-5**: `to_info_dict()` omits `allow_prefix` when `False` and includes `'allow_prefix': True` when enabled.

## Verification Notes
Your implementation will be evaluated automatically against functional, edge-case, negative, and existing repository regression tests using `pytest` in an isolated container. Do not modify unrelated public APIs.
