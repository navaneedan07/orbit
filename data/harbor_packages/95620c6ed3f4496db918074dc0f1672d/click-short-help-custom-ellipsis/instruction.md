# Add configurable ellipsis and boundary handling to _make_default_short_help

## Context
- **Repository**: `https://github.com/pallets/click`
- **Baseline Commit**: `08b803cf32ceb2ae6a772c62d5da42757a897d44`
- **Task Category**: `bug_fix`
- **Difficulty**: `easy`
- **Workspace**: `/workspace` (checked out cleanly at baseline commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)

## Objective
Extend `_make_default_short_help` in `src/click/utils.py` to accept a configurable `ellipsis: str = '...'` parameter with validation and accurate truncation when `max_length` is smaller than the ellipsis length.

## Target Files
- `src/click/utils.py`

## Requirements
1. Add `ellipsis: str = '...'` parameter to `_make_default_short_help(help: str, max_length: int = 45, ellipsis: str = '...') -> str`.
2. Validate `ellipsis`: if `not isinstance(ellipsis, str)` or `ellipsis == ''`, raise `ValueError('ellipsis must be a non-empty string.')`.
3. When `text` already satisfies `len(text) <= max_length` (and `max_length >= 0`), return `text` unchanged.
4. When `max_length <= 0`, return `''`.
5. When `0 < max_length < len(ellipsis)`, return `ellipsis[:max_length]` instead of overflowing `max_length`.
6. Otherwise, pass `placeholder=ellipsis` to `textwrap.shorten(text, max_length, placeholder=ellipsis, break_on_hyphens=False)` so custom ellipses (e.g. `'…'` or `' [more]'`) work seamlessly.

## Constraints
- Preserve existing sentence-splitting, `\b` marker handling, and default `ellipsis='...'` behavior when `max_length >= 3`.
- Ensure returned string length never exceeds `max(0, max_length)`.

## Acceptance Criteria
- **AC-1**: Passing empty or non-string `ellipsis` raises `ValueError`.
- **AC-2**: Custom `ellipsis` (e.g., Unicode `'…'` or `'(...)'`) is used as truncation placeholder without exceeding `max_length`.
- **AC-3**: When `0 < max_length < len(ellipsis)` (or `max_length <= 0`), returned string length never exceeds `max(0, max_length)`.
- **AC-4**: Default behavior for normal sentences, abbreviations (`vs.`), and `\b` raw blocks remains intact.

## Verification Notes
Your implementation will be evaluated automatically against functional, edge-case, negative, and existing repository regression tests using `pytest` in an isolated container. Do not modify unrelated public APIs.
