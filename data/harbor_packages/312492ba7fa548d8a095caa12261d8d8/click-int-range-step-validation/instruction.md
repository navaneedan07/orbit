# Add step-increment validation and clamping to click.IntRange

## Context
- **Repository**: `https://github.com/pallets/click`
- **Baseline Commit**: `08b803cf32ceb2ae6a772c62d5da42757a897d44`
- **Task Category**: `feature_extension`
- **Difficulty**: `medium`
- **Workspace**: `/workspace` (checked out cleanly at baseline commit `08b803cf32ceb2ae6a772c62d5da42757a897d44`)

## Objective
Extend `click.IntRange` in `src/click/types.py` to support an optional discrete `step` validation increment while preserving full backward compatibility when `step` is `None`.

## Target Files
- `src/click/types.py`

## Requirements
1. Add an optional keyword/positional parameter `step: int | None = None` to `IntRange.__init__` and store it as `self.step`.
2. Validate `step` during `IntRange.__init__`: if `step is not None` and (`isinstance(step, bool)` or not `isinstance(step, int)` or `step <= 0`), raise `ValueError('step must be a positive integer.')`.
3. During `IntRange.convert`, after range checking/clamping produces integer `rv`, if `self.step is not None`: compute anchor `base = self.min if self.min is not None else 0`. A value is step-aligned iff `(rv - base) % self.step == 0`.
4. When `self.clamp` is `True` and `self.step is not None`, if the clamped value is not aligned with `step` from `base`, snap it to the nearest step-aligned integer within `[effective_min, effective_max]` (breaking ties toward `base`); if no aligned integer exists in the valid bounds, fail via `self.fail(...)`.
5. When `self.clamp` is `False` and `self.step is not None`, if `(rv - base) % self.step != 0`, call `self.fail(f'{rv} is not a valid multiple of step {self.step} from {base}.', param, ctx)`.
6. In `IntRange.to_info_dict()`, include `'step': self.step` ONLY when `self.step is not None` so existing `to_info_dict()` snapshots without `step` remain unchanged.
7. In `IntRange.__repr__()`, append ` f' step={self.step}'` before the closing `>` ONLY when `self.step is not None`.

## Constraints
- Do not break any existing `IntRange`, `FloatRange`, or `test_info_dict.py` tests.
- Do not add external runtime dependencies.
- Follow Click's typing and `BadParameter` error conventions via `self.fail(...)`.

## Acceptance Criteria
- **AC-1**: Constructing `IntRange` with `step=0`, negative `step`, or boolean `step` raises `ValueError`.
- **AC-2**: Valid integers aligned to `(value - anchor) % step == 0` (with anchor=`min` or `0`) convert cleanly.
- **AC-3**: Unaligned integers fail with `click.BadParameter` mentioning the step when `clamp=False`.
- **AC-4**: When `clamp=True`, out-of-range or unaligned values snap to the nearest valid step-aligned integer inside bounds.
- **AC-5**: `to_info_dict()` and `__repr__()` omit `step` when `step is None` and include it when `step` is provided.

## Verification Notes
Your implementation will be evaluated automatically against functional, edge-case, negative, and existing repository regression tests using `pytest` in an isolated container. Do not modify unrelated public APIs.
