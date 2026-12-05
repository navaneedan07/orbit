# Support optional sorting and empty-list safety in HelpFormatter.write_dl

## Context
- **Repository**: `https://github.com/pallets/click`
- **Baseline Commit**: `08b803cf32ceb2ae6a772c62d5da42757a897d44`
- **Task Category**: `api_compatibility`
- **Difficulty**: `hard`
- **Workspace**: `/workspace` (checked out cleanly at baseline commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)

## Objective
Enhance `HelpFormatter.write_dl` in `src/click/formatting.py` to safely handle empty row iterables, validate malformed rows consistently, and support optional case-insensitive deterministic term sorting via `sort_rows: bool = False`.

## Target Files
- `src/click/formatting.py`

## Requirements
1. Update `HelpFormatter.write_dl` signature to `(self, rows, col_max=30, col_spacing=2, sort_rows=False)`.
2. Materialize `rows = list(rows)`. If `not rows`, return immediately without modifying `self.buffer` and without raising `TypeError`.
3. If `rows` is non-empty, validate that every row has length 2 (`any(len(r) != 2 for r in rows)` or `len(widths) != 2`), raising `TypeError('Expected two columns for definition list')` for malformed rows.
4. When `sort_rows=True`, sort `rows` stably using key `lambda r: r[0].lstrip('-/ ').casefold()` before measuring widths and rendering.
5. Preserve exact whitespace, indentation, ANSI terminal-width measurement (`term_len`), and wrapping behavior for all existing `write_dl` calls.

## Constraints
- Do not alter `measure_table` return shape for existing callers.
- Preserve 100% compatibility with existing `tests/test_formatting.py`.

## Acceptance Criteria
- **AC-1**: Calling `write_dl([])` or passing an empty generator produces no output and does not raise.
- **AC-2**: Calling `write_dl` with `sort_rows=True` orders rows case-insensitively by term ignoring leading `-`, `/`, or spaces while keeping ties stable.
- **AC-3**: Passing rows with fewer or more than 2 columns raises `TypeError('Expected two columns for definition list')`.
- **AC-4**: Default `sort_rows=False` preserves exact insertion order and existing multi-line wrapping layout.

## Verification Notes
Your implementation will be evaluated automatically against functional, edge-case, negative, and existing repository regression tests using `pytest` in an isolated container. Do not modify unrelated public APIs.
