"""AST-based code mutator for Gate 4 (Adversarial Mutation Testing).

Targets only the lines modified by the reference patch so generated mutants test
meaningful behavioral regressions (removed validations, inverted conditions,
altered edge-case checks) rather than unrelated repository code.
"""

from __future__ import annotations

import ast
import copy
import re
from dataclasses import dataclass


@dataclass
class Mutant:
    id: str
    file_path: str
    line_number: int
    mutation_type: str
    description: str
    mutated_source: str


_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def extract_changed_line_ranges(unified_diff: str) -> set[int]:
    """Parse added/modified line numbers on the `+` side of a unified diff."""
    changed: set[int] = set()
    cur_line = 0
    for line in unified_diff.splitlines():
        m = _HUNK_RE.match(line)
        if m:
            cur_line = int(m.group(1))
            continue
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            changed.add(cur_line)
            cur_line += 1
        elif line.startswith("-"):
            continue
        else:
            if cur_line > 0:
                cur_line += 1
    return changed


class CodeMutator:
    """Synthesizes targeted AST mutants within patched regions of Python source files."""

    def generate_mutants(
        self,
        file_path: str,
        patched_source: str,
        unified_diff: str,
        max_mutants: int = 8,
    ) -> list[Mutant]:
        changed_lines = extract_changed_line_ranges(unified_diff)
        try:
            tree = ast.parse(patched_source)
        except SyntaxError:
            return []

        mutants: list[Mutant] = []

        def _record(mut_tree: ast.AST, lineno: int, mut_type: str, desc: str) -> None:
            if len(mutants) >= max_mutants:
                return
            try:
                ast.fix_missing_locations(mut_tree)
                code = ast.unparse(mut_tree)
                # Ensure valid syntax and non-identical code
                ast.parse(code)
                if code != patched_source:
                    mutants.append(
                        Mutant(
                            id=f"M{len(mutants) + 1}",
                            file_path=file_path,
                            line_number=lineno,
                            mutation_type=mut_type,
                            description=desc,
                            mutated_source=code,
                        )
                    )
            except Exception:
                return

        # Collect candidate AST node paths in changed lines
        target_nodes: list[tuple[int, str, int]] = []
        for idx, node in enumerate(ast.walk(tree)):
            lineno = getattr(node, "lineno", None)
            if lineno is None or (changed_lines and lineno not in changed_lines):
                continue
            if isinstance(node, ast.Raise):
                target_nodes.append((idx, "remove_validation_raise", lineno))
            elif isinstance(node, ast.If):
                target_nodes.append((idx, "invert_condition", lineno))
            elif isinstance(node, ast.Compare) and len(node.ops) == 1:
                if isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                    target_nodes.append((idx, "flip_comparison", lineno))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "fail":
                target_nodes.append((idx, "suppress_self_fail", lineno))

        for target_idx, mut_type, lineno in target_nodes:
            if len(mutants) >= max_mutants:
                break
            cloned = copy.deepcopy(tree)
            nodes = list(ast.walk(cloned))
            if target_idx >= len(nodes):
                continue
            node = nodes[target_idx]

            if mut_type == "invert_condition" and isinstance(node, ast.If):
                node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
                _record(cloned, lineno, mut_type, f"Inverted `if` branch condition at line {lineno}")

            elif mut_type == "flip_comparison" and isinstance(node, ast.Compare):
                op = node.ops[0]
                flip_map = {
                    ast.Eq: ast.NotEq(),
                    ast.NotEq: ast.Eq(),
                    ast.Lt: ast.GtE(),
                    ast.LtE: ast.Gt(),
                    ast.Gt: ast.LtE(),
                    ast.GtE: ast.Lt(),
                }
                new_op = flip_map.get(type(op))
                if new_op is not None:
                    node.ops[0] = new_op
                    _record(
                        cloned,
                        lineno,
                        mut_type,
                        f"Flipped comparison operator {type(op).__name__} -> {type(new_op).__name__} at line {lineno}",
                    )

            elif mut_type == "remove_validation_raise" and isinstance(node, ast.Raise):
                # Replace raise statement inside its parent body with `pass`
                replaced = self._replace_stmt_in_tree(cloned, node, ast.Pass())
                if replaced:
                    _record(cloned, lineno, mut_type, f"Removed validation `raise` at line {lineno}")

            elif mut_type == "suppress_self_fail" and isinstance(node, ast.Call):
                # Replace `self.fail(...)` expression statement with `return None`
                replaced = self._replace_expr_call_in_tree(cloned, node, ast.Return(value=ast.Constant(value=None)))
                if replaced:
                    _record(cloned, lineno, mut_type, f"Bypassed `self.fail(...)` validation at line {lineno}")

        return mutants

    def _replace_stmt_in_tree(self, tree: ast.AST, target_stmt: ast.stmt, replacement: ast.stmt) -> bool:
        for parent in ast.walk(tree):
            for field_name in ("body", "orelse", "finalbody"):
                stmts = getattr(parent, field_name, None)
                if isinstance(stmts, list):
                    for i, stmt in enumerate(stmts):
                        if stmt is target_stmt:
                            stmts[i] = replacement
                            return True
        return False

    def _replace_expr_call_in_tree(self, tree: ast.AST, target_call: ast.Call, replacement: ast.stmt) -> bool:
        for parent in ast.walk(tree):
            for field_name in ("body", "orelse", "finalbody"):
                stmts = getattr(parent, field_name, None)
                if isinstance(stmts, list):
                    for i, stmt in enumerate(stmts):
                        if isinstance(stmt, ast.Expr) and stmt.value is target_call:
                            stmts[i] = replacement
                            return True
        return False
