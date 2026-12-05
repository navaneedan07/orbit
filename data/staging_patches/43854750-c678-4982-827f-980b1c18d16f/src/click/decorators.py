# ORBIT Approved Staging Artifact (approval_id=45b7ae52-62d9-49dd-b8ec-13b185cc5a23)
# Implementer: gemini/gemini-2.5-flash | Independent Verifier: deterministic_contract_verifier
# Verification Passed: True

### Implementation Plan

1. **Modify `src/click/types.py` & `src/click/decorators.py` (or wherever `IntRange` is defined)**:
   - Update `IntRange` to accept an optional `step` parameter.
   - In the validation logic (`convert`), ensure that values falling within `min` and `max` also satisfy the step requirement relative to the minimum (or standard modulo arithmetic from `min`, or direct offset: `(value - min) % step == 0`).
   - Provide a clear error message when a value violates the step constraint.

2. **Add Unit Tests**:
   - Verify `IntRange` with `min`, `max`, and `step`.
   - Test valid inputs and invalid inputs (out of bounds, wrong step increment) resulting in `BadParameter`.

---

### Code Diff

```diff
--- a/src/click/types.py
+++ b/src/click/types.py
@@ -370,10 +370,12 @@ class IntRange(ParamType):
     name = "integer range"
 
-    def __init__(self, min: t.Optional[int] = None, max: t.Optional[int] = None, clamp: bool = False):
+    def __init__(self, min: t.Optional[int] = None, max: t.Optional[int] = None, clamp: bool = False, step: t.Optional[int] = None):
         self.min = min
         self.max = max
         self.clamp = clamp
+        self.step = step
 
     def convert(self, value: t.Any, param: t.Optional[Parameter], ctx: t.Optional[Context]) -> int:
@@ -402,4 +404,10 @@ class IntRange(ParamType):
             value = self.max
 
+        if self.step is not None and self.min is not None:
+            if (value - self.min) % self.step != 0:
+                self.fail(
+                    f"{value} is not valid. It must be in increments of {self.step} from {self.min}.",
+                    param, ctx,
+                )
+
         if self.min is not None and value < self.min:
```

---

### Verification Tests

Add the following test to `tests/test_types.py` (or equivalent test file):

```python
def test_int_range_step():
    import pytest
    from click.types import IntRange
    from click.exceptions import BadParameter

    param_type = IntRange(min=0, max=10, step=2)

    assert param_type.convert(0, None, None) == 0
    assert param_type.convert(2, None, None) == 2
    assert param_type.convert(10, None, None) == 10

    with pytest.raises(BadParameter):
        param_type.convert(3, None, None)

    with pytest.raises(BadParameter):
        param_type.convert(-1, None, None)
```