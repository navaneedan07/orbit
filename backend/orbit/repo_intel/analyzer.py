"""Module A: Repository Intelligence Engine.

Clones a target GitHub repository, checks out the exact verified baseline commit SHA,
parses source code with Tree-sitter (and Python AST fallback), builds a module
dependency graph, detects frameworks/test runners, and supports selective context retrieval.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from git import Repo
from git.exc import GitCommandError

from orbit.config import get_settings
from orbit.schemas.domain import SymbolInfo

EXT_TO_LANG: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".h": "C/C++",
    ".c": "C",
    ".rs": "Rust",
    ".go": "Go",
    ".toml": "TOML",
    ".json": "JSON",
    ".md": "Markdown",
    ".yml": "YAML",
    ".yaml": "YAML",
}

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "dist",
    "build",
    ".tox",
    "docs/_build",
}


def _repo_dir_name(repo_url: str) -> str:
    cleaned = repo_url.rstrip("/").removesuffix(".git")
    parts = [p for p in re.split(r"[/:]", cleaned) if p]
    if len(parts) >= 2:
        return re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{parts[-2]}_{parts[-1]}")
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", cleaned)


def _try_treesitter_python_symbols(source_bytes: bytes, rel_path: str) -> list[SymbolInfo] | None:
    """Extract classes, functions, and methods using tree-sitter-python when available."""
    try:
        import tree_sitter_python as tspython
        from tree_sitter import Language, Parser

        language = Language(tspython.language())
        parser = Parser(language)
        tree = parser.parse(source_bytes)
    except Exception:
        return None

    symbols: list[SymbolInfo] = []
    source_text = source_bytes.decode("utf-8", errors="replace")
    lines = source_text.splitlines()

    def _complexity(node: Any) -> int:
        branch_types = {
            "if_statement",
            "elif_clause",
            "for_statement",
            "while_statement",
            "try_statement",
            "except_clause",
            "conditional_expression",
            "boolean_operator",
            "match_statement",
            "case_clause",
        }
        score = 1
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.type in branch_types:
                score += 1
            stack.extend(cur.children)
        return score

    def _walk(node: Any, parent_class: str | None = None) -> None:
        if node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                cls_name = source_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8")
                start_line = node.start_point[0] + 1
                end_line = node.end_point[0] + 1
                sig = lines[start_line - 1].strip() if start_line - 1 < len(lines) else f"class {cls_name}:"
                symbols.append(
                    SymbolInfo(
                        name=cls_name,
                        kind="class",
                        file_path=rel_path,
                        line_start=start_line,
                        line_end=end_line,
                        signature=sig,
                        complexity_estimate=_complexity(node),
                    )
                )
                body = node.child_by_field_name("body")
                if body is not None:
                    for child in body.children:
                        _walk(child, parent_class=cls_name)
                return

        elif node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                fn_name = source_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8")
                start_line = node.start_point[0] + 1
                end_line = node.end_point[0] + 1
                sig = lines[start_line - 1].strip() if start_line - 1 < len(lines) else f"def {fn_name}:"
                qualified = f"{parent_class}.{fn_name}" if parent_class else fn_name
                symbols.append(
                    SymbolInfo(
                        name=qualified,
                        kind="method" if parent_class else "function",
                        file_path=rel_path,
                        line_start=start_line,
                        line_end=end_line,
                        signature=sig,
                        complexity_estimate=_complexity(node),
                    )
                )
                return

        for child in node.children:
            _walk(child, parent_class=parent_class)

    _walk(tree.root_node)
    return symbols


def _extract_python_ast_details(source_text: str, rel_path: str) -> tuple[list[SymbolInfo], list[str]]:
    """Extract symbols with docstrings plus relative/internal imports using Python AST."""
    symbols: list[SymbolInfo] = []
    imports: list[str] = []
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return symbols, imports

    lines = source_text.splitlines()

    def _ast_complexity(node: ast.AST) -> int:
        branch_nodes = (
            ast.If,
            ast.For,
            ast.AsyncFor,
            ast.While,
            ast.Try,
            ast.ExceptHandler,
            ast.IfExp,
            ast.BoolOp,
            ast.With,
            ast.comprehension,
        )
        return 1 + sum(1 for n in ast.walk(node) if isinstance(n, branch_nodes))

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            mod = node.module or ""
            imports.append(f"{prefix}{mod}")
        elif isinstance(node, ast.ClassDef):
            doc = (ast.get_docstring(node) or "").strip().splitlines()[0] if ast.get_docstring(node) else ""
            sig = lines[node.lineno - 1].strip() if node.lineno - 1 < len(lines) else f"class {node.name}:"
            symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind="class",
                    file_path=rel_path,
                    line_start=node.lineno,
                    line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    signature=sig,
                    docstring=doc[:200],
                    complexity_estimate=_ast_complexity(node),
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    mdoc = (ast.get_docstring(item) or "").strip().splitlines()[0] if ast.get_docstring(item) else ""
                    msig = lines[item.lineno - 1].strip() if item.lineno - 1 < len(lines) else f"def {item.name}:"
                    symbols.append(
                        SymbolInfo(
                            name=f"{node.name}.{item.name}",
                            kind="method",
                            file_path=rel_path,
                            line_start=item.lineno,
                            line_end=getattr(item, "end_lineno", item.lineno) or item.lineno,
                            signature=msig,
                            docstring=mdoc[:200],
                            complexity_estimate=_ast_complexity(item),
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = (ast.get_docstring(node) or "").strip().splitlines()[0] if ast.get_docstring(node) else ""
            sig = lines[node.lineno - 1].strip() if node.lineno - 1 < len(lines) else f"def {node.name}:"
            symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind="function",
                    file_path=rel_path,
                    line_start=node.lineno,
                    line_end=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    signature=sig,
                    docstring=doc[:200],
                    complexity_estimate=_ast_complexity(node),
                )
            )
    return symbols, imports


class RepositoryIntelligenceEngine:
    """Clones, verifies baseline commits, indexes symbols/dependencies, and retrieves context."""

    def __init__(self, repos_dir: Path | None = None) -> None:
        settings = get_settings()
        self.repos_dir = (repos_dir or settings.orbit_repos_dir).resolve()
        self.repos_dir.mkdir(parents=True, exist_ok=True)

    def clone_and_checkout(self, repo_url: str, baseline_commit: str) -> dict[str, Any]:
        """Clone repository (or update existing mirror) and checkout the exact baseline SHA."""
        if not re.fullmatch(r"https://github\.com/[\w-]+/[\w.-]+/?", repo_url) or _repo_dir_name(repo_url).endswith(("_..", "_.")):
            raise ValueError("Expected a public HTTPS GitHub repository URL.")
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", baseline_commit):
            raise ValueError("Expected a hexadecimal Git commit SHA.")
        baseline_commit = baseline_commit.lower()
        target_dir = self.repos_dir / _repo_dir_name(repo_url)
        if (target_dir / ".git").exists() and not Repo(target_dir).head.commit.hexsha.startswith(baseline_commit):
            target_dir = self.repos_dir / f"{target_dir.name}-{baseline_commit}"
        if not target_dir.exists() or not (target_dir / ".git").exists():
            try:
                repo = Repo.clone_from(repo_url, str(target_dir))
            except GitCommandError as exc:
                raise RuntimeError(f"Failed to clone repository {repo_url}: {exc}") from exc
        else:
            repo = Repo(str(target_dir))
        if repo.remotes.origin.url.rstrip("/").removesuffix(".git") != repo_url.rstrip("/").removesuffix(".git"):
            raise ValueError("Cached repository origin does not match the request.")
        if repo.is_dirty(untracked_files=True):
            raise ValueError("Cached repository has local changes. A clean checkout is required.")
        try:
            if not repo.head.commit.hexsha.startswith(baseline_commit):
                repo.git.checkout("--detach", baseline_commit)
        except GitCommandError as exc:
            raise ValueError(
                f"Baseline commit '{baseline_commit}' not found in repository {repo_url}. "
                "Verify the exact commit SHA."
            ) from exc

        head_commit = repo.head.commit
        if not head_commit.hexsha.startswith(baseline_commit):
            raise ValueError(
                f"Checkout verification failed: expected {baseline_commit}, got {head_commit.hexsha}"
            )

        default_branch = "main"
        try:
            default_branch = repo.remotes.origin.refs[0].remote_head
        except Exception:
            pass

        return {
            "repo_url": repo_url,
            "local_path": str(target_dir),
            "commit_sha": head_commit.hexsha,
            "commit_message": head_commit.message.strip().splitlines()[0],
            "commit_date": head_commit.committed_datetime.isoformat(),
            "default_branch": default_branch,
            "verified": True,
        }

    def analyze_local_repo(
        self,
        local_path: Path | str,
        repo_url: str = "",
        baseline_commit: str = "",
    ) -> dict[str, Any]:
        """Perform full static, structural, dependency, and AST/Tree-sitter analysis."""
        root = Path(local_path).resolve()
        if not root.exists():
            raise FileNotFoundError(f"Repository path does not exist: {root}")

        languages: Counter[str] = Counter()
        file_inventory: list[dict[str, Any]] = []
        source_dirs_set: set[str] = set()
        test_dirs_set: set[str] = set()
        symbol_index: dict[str, list[dict[str, Any]]] = {}
        module_graph: dict[str, list[str]] = defaultdict(list)
        treesitter_used = False

        test_api_references = {}
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in IGNORED_DIRS for part in rel_parts):
                continue

            rel_str = path.relative_to(root).as_posix()
            ext = path.suffix.lower()
            lang = EXT_TO_LANG.get(ext, "Other")
            size = path.stat().st_size

            line_count = 0
            if size < 1_000_000 and ext in EXT_TO_LANG:
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    line_count = text.count("\n") + (1 if text else 0)
                except OSError:
                    text = ""
            else:
                text = ""

            if lang != "Other":
                languages[lang] += line_count or 1

            is_test = (
                "tests" in rel_parts
                or "test" in rel_parts
                or path.name.startswith("test_")
                or path.name.endswith("_test.py")
                or path.name.endswith(".test.ts")
            )
            if is_test and len(rel_parts) > 1:
                test_dirs_set.add(rel_parts[0])
                if ext == ".py":
                    try:
                        tree = ast.parse(text)
                    except SyntaxError:
                        continue
                    refs = {
                        ast.unparse(node.func) for node in ast.walk(tree)
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and ast.unparse(node.func).startswith("click.")
                    }
                    for node in ast.walk(tree):
                        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("click"):
                            for alias in node.names:
                                refs.add(f"{node.module}.{alias.name}")
                    test_api_references[rel_str] = sorted(refs)
            elif rel_parts[0] in {"src", "lib", "packages", "include"}:
                source_dirs_set.add(rel_parts[0])

            file_inventory.append(
                {
                    "path": rel_str,
                    "language": lang,
                    "size_bytes": size,
                    "lines": line_count,
                    "is_test": is_test,
                }
            )

            # Parse Python source files with Tree-sitter + AST enrichment
            if ext == ".py" and not is_test and text:
                ts_syms = _try_treesitter_python_symbols(text.encode("utf-8"), rel_str)
                ast_syms, imports = _extract_python_ast_details(text, rel_str)
                if ts_syms is not None:
                    treesitter_used = True
                    doc_lookup = {s.name: s.docstring for s in ast_syms}
                    merged = []
                    for s in ts_syms:
                        s.docstring = doc_lookup.get(s.name, "")
                        merged.append(s.model_dump())
                    symbol_index[rel_str] = merged
                else:
                    symbol_index[rel_str] = [s.model_dump() for s in ast_syms]

                mod_key = rel_str.removesuffix(".py")
                internal_imports = [
                    imp for imp in imports if imp.startswith(".") or imp.startswith("click")
                ]
                module_graph[mod_key] = sorted(set(internal_imports))

        frameworks, dependencies, test_command, python_requires = self._detect_project_metadata(root)
        public_apis = self._extract_public_apis(root)
        code_to_tests_map = self._build_code_to_tests_map(test_api_references, public_apis)
        total_symbols = sum(len(v) for v in symbol_index.values())
        module_graph_dict = dict(module_graph)
        edge_count = sum(len(v) for v in module_graph_dict.values())

        # Compute fan-in centrality for each internal module
        fan_in: Counter[str] = Counter()
        for _src, targets in module_graph_dict.items():
            for tgt in targets:
                fan_in[tgt.lstrip(".")] += 1

        return {
            "repo_url": repo_url,
            "local_path": str(root),
            "baseline_commit": baseline_commit,
            "languages": dict(languages.most_common()),
            "frameworks": frameworks,
            "source_dirs": sorted(source_dirs_set) or ["."],
            "test_dirs": sorted(test_dirs_set),
            "dependencies": dependencies,
            "file_inventory": file_inventory,
            "symbol_index": symbol_index,
            "module_graph": module_graph_dict,
            "test_command": test_command,
            "metadata_json": {
                "python_requires": python_requires,
                "public_apis": public_apis,
                "public_api_count": len(public_apis),
                "test_api_references": test_api_references,
                "code_to_tests_map": code_to_tests_map,
                "total_files": len(file_inventory),
                "total_symbols": total_symbols,
                "module_graph_edges": edge_count,
                "treesitter_enabled": treesitter_used,
                "top_fan_in_modules": fan_in.most_common(10),
                "test_files_count": sum(1 for f in file_inventory if f["is_test"]),
                "source_files_count": sum(
                    1 for f in file_inventory if not f["is_test"] and f["language"] in {"Python", "TypeScript", "C++"}
                ),
            },
        }

    def _extract_public_apis(self, root: Path) -> list[dict[str, str]]:
        """Extract exported public APIs from package __init__.py files."""
        apis: list[dict[str, str]] = []
        seen: set[str] = set()
        for init_path in sorted(root.glob("src/*/__init__.py")):
            pkg_name = init_path.parent.name
            try:
                tree = ast.parse(init_path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, SyntaxError):
                continue
            for node in tree.body:
                if isinstance(node, ast.ImportFrom) and node.level >= 1 and node.module:
                    src_file = f"src/{pkg_name}/{node.module.replace('.', '/')}.py"
                    for alias in node.names:
                        exported = alias.asname or alias.name
                        if exported.startswith("_"):
                            continue
                        qualified = f"{pkg_name}.{exported}"
                        if qualified not in seen:
                            seen.add(qualified)
                            apis.append(
                                {
                                    "symbol": qualified,
                                    "name": exported,
                                    "source_file": src_file,
                                }
                            )
        return apis

    def _build_code_to_tests_map(
        self,
        test_api_references: dict[str, list[str]],
        public_apis: list[dict[str, str]],
    ) -> dict[str, list[str]]:
        """Map source modules to the existing test files that exercise their APIs."""
        sym_to_file = {api["symbol"]: api["source_file"] for api in public_apis}
        mod_to_tests: dict[str, set[str]] = defaultdict(set)
        for test_file, refs in test_api_references.items():
            for ref in refs:
                if ref in sym_to_file:
                    mod_to_tests[sym_to_file[ref]].add(test_file)
                elif ref.startswith("click."):
                    parts = ref.split(".")
                    if len(parts) >= 2:
                        candidate_mod = f"src/click/{parts[1]}.py"
                        if any(api["source_file"] == candidate_mod for api in public_apis) or parts[1] in {
                            "core", "types", "formatting", "utils", "parser", "termui", "testing",
                            "decorators", "exceptions", "shell_completion", "globals", "_compat",
                        }:
                            mod_to_tests[candidate_mod].add(test_file)
        return {mod: sorted(tests) for mod, tests in sorted(mod_to_tests.items())}

    def _detect_project_metadata(self, root: Path) -> tuple[list[str], dict[str, list[str]], str, str]:
        frameworks: list[str] = []
        dependencies: dict[str, list[str]] = {"runtime": [], "dev_test": [], "build": []}
        test_command = "pytest"
        python_requires = ""

        pyproject = root / "pyproject.toml"
        if pyproject.exists():
            try:
                data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
                project = data.get("project", {})
                python_requires = str(project.get("requires-python", ""))
                dependencies["runtime"] = list(project.get("dependencies", []))
                dependencies["build"] = list(data.get("build-system", {}).get("requires", []))
                dep_groups = data.get("dependency-groups", {})
                for grp_name, grp_deps in dep_groups.items():
                    if isinstance(grp_deps, list):
                        dependencies["dev_test"].extend(str(d) for d in grp_deps if isinstance(d, str))
                if "pytest" in str(data):
                    frameworks.append("pytest")
                if "flit_core" in str(dependencies["build"]):
                    frameworks.append("flit_core")
                if "mypy" in str(data):
                    frameworks.append("mypy")
                if "ruff" in str(data):
                    frameworks.append("ruff")
                frameworks.append("python-pyproject")
                test_command = "pytest -q"
            except Exception:
                pass

        package_json = root / "package.json"
        if package_json.exists():
            try:
                pkg = json.loads(package_json.read_text(encoding="utf-8"))
                dependencies["runtime"].extend(pkg.get("dependencies", {}).keys())
                dependencies["dev_test"].extend(pkg.get("devDependencies", {}).keys())
                frameworks.append("node-npm")
                if "vitest" in dependencies["dev_test"]:
                    frameworks.append("vitest")
                    test_command = "npx vitest run"
                elif "jest" in dependencies["dev_test"]:
                    frameworks.append("jest")
                    test_command = "npx jest"
            except Exception:
                pass

        cmake = root / "CMakeLists.txt"
        if cmake.exists():
            frameworks.extend(["cmake", "ctest"])
            test_command = "ctest --output-on-failure"

        return sorted(set(frameworks)), dependencies, test_command, python_requires

    def retrieve_selective_context(
        self,
        local_path: Path | str,
        target_files: list[str],
        target_symbols: list[str] | None = None,
        max_chars: int = 16000,
    ) -> str:
        """Selectively extract relevant file slices and symbol bodies without dumping the whole repo."""
        root = Path(local_path).resolve()
        chunks: list[str] = []
        used = 0

        for rel in target_files:
            file_path = (root / rel).resolve()
            if not file_path.is_relative_to(root):
                raise ValueError("Source context must be inside the repository.")
            if not file_path.exists() or not file_path.is_file():
                continue
            content = file_path.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()
            if target_symbols and rel.endswith(".py"):
                try:
                    tree = ast.parse(content)
                    snippets: list[str] = []
                    wanted = {s.split(".")[-1] for s in target_symbols} | set(target_symbols)
                    for node in ast.walk(tree):
                        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                            if node.name in wanted:
                                start = max(0, node.lineno - 1)
                                end = min(len(lines), getattr(node, "end_lineno", node.lineno + 30))
                                snippets.append(
                                    f"# {rel}:{start + 1}-{end}\n" + "\n".join(lines[start:end])
                                )
                    if snippets:
                        block = "\n\n".join(snippets)
                    else:
                        block = f"# {rel} (head)\n" + "\n".join(lines[:140])
                except SyntaxError:
                    block = f"# {rel} (head)\n" + "\n".join(lines[:140])
            else:
                block = f"# {rel}\n" + "\n".join(lines[:180])

            if used + len(block) > max_chars:
                block = block[: max(0, max_chars - used)]
            chunks.append(block)
            used += len(block)
            if used >= max_chars:
                break

        return "\n\n---\n\n".join(chunks)
