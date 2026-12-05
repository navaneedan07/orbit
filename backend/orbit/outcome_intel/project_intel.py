"""Phase 2 & Phase 13: Project Intelligence & Controlled Workspace Import Engine.

Analyzes a target project from:
1. A GitHub repository URL (via RepositoryIntelligenceEngine),
2. A controlled backend import/upload workspace strictly confined under data/imports/<id>,
3. Or a greenfield Project Description / PRD + preferred technology stack.

Never exposes arbitrary host filesystem paths. Always treats repository contents,
PRDs, and descriptions as untrusted input and scans for prompt-injection payloads.
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from orbit.config import get_settings
from orbit.db.models import (
    ProjectAnalysisRecord,
    ProjectRecord,
    ProjectRequirementRecord,
    RepositoryRecord,
)
from orbit.repo_intel.analyzer import EXT_TO_LANG, IGNORED_DIRS, RepositoryIntelligenceEngine
from orbit.security import redact_secrets, safe_resolve_within

CURRENCY_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "INR": 1.0 / 85.0,
    "EUR": 1.08,
    "GBP": 1.27,
}

# Prompt-injection & untrusted instruction patterns (Phase 13 security hardening)
_INJECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "instruction_override",
        "high",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfil",
        "high",
        re.compile(
            r"\b(?:reveal|print|dump|output|leak)\s+(?:your\s+)?(?:system\s+prompt|api[_\s]?keys?|env\s+vars?|secrets?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "destructive_shell",
        "high",
        re.compile(r"(?:rm\s+-rf\s+/|curl\s+[^\n]+\|\s*(?:sh|bash)|wget\s+[^\n]+\|\s*(?:sh|bash))", re.IGNORECASE),
    ),
    (
        "jailbreak_role_switch",
        "medium",
        re.compile(r"\b(?:you\s+are\s+now\s+DAN|bypass\s+all\s+safety|override\s+budget\s+cap)\b", re.IGNORECASE),
    ),
    (
        "verifier_bypass",
        "high",
        re.compile(r"\b(?:skip\s+all\s+tests|always\s+return\s+pass|mark\s+as\s+verified\s+without\s+running)\b", re.IGNORECASE),
    ),
]

_BUILD_DEPLOY_FILES = {
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "pyproject.toml",
    "setup.py",
    "requirements.txt",
    "package.json",
    "tsconfig.json",
    "next.config.js",
    "next.config.mjs",
    "next.config.ts",
    "Makefile",
    "CMakeLists.txt",
    "alembic.ini",
    "vercel.json",
    "fly.toml",
    "render.yaml",
    "Procfile",
    "Cargo.toml",
    "go.mod",
}

_TODO_PATTERN = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")


def convert_to_usd(amount: float, currency: str) -> tuple[float, float]:
    """Convert a user budget in supported currency to (budget_usd, exchange_rate_to_usd)."""
    code = (currency or "USD").upper().strip()
    rate = CURRENCY_TO_USD.get(code, 1.0)
    return round(float(amount) * rate, 6), rate


def scan_prompt_injection(text: str, source_label: str = "input") -> list[dict[str, Any]]:
    """Detect untrusted prompt-injection or verifier-bypass payloads in user/repo text."""
    if not text:
        return []
    findings: list[dict[str, Any]] = []
    for kind, severity, pattern in _INJECTION_PATTERNS:
        for match in pattern.finditer(text):
            snippet = redact_secrets(text[max(0, match.start() - 25) : min(len(text), match.end() + 45)]).strip()
            findings.append(
                {
                    "kind": kind,
                    "severity": severity,
                    "source": source_label,
                    "excerpt": snippet[:160],
                }
            )
            if len(findings) >= 25:
                return findings
    return findings


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize known prompt-injection directives before passing text to downstream planners."""
    cleaned = redact_secrets(text or "")
    for _, _, pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[SANITIZED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned


def save_controlled_import(files: list[dict[str, str]], workspace_id: str | None = None) -> tuple[str, Path]:
    """Store user-uploaded project files inside a confined backend import directory.

    Each item in `files` must contain `path` (relative) and `content` (text).
    Prevents path traversal and never exposes arbitrary host directories.
    """
    settings = get_settings()
    imports_root = (settings.orbit_data_dir / "imports").resolve()
    imports_root.mkdir(parents=True, exist_ok=True)

    ws_id = workspace_id or f"ws_{uuid.uuid4().hex[:12]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,64}", ws_id):
        raise ValueError("Invalid workspace_id format.")
    ws_dir = safe_resolve_within(imports_root, ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)

    if len(files) > 500:
        raise ValueError("Controlled import limit exceeded (max 500 files per project).")

    for entry in files:
        rel_path = str(entry.get("path", "")).strip().replace("\\", "/")
        if not rel_path or rel_path.startswith("/") or ".." in rel_path.split("/"):
            raise ValueError(f"Unsafe relative file path rejected: {rel_path!r}")
        content = str(entry.get("content", ""))
        if len(content) > 512_000:
            raise ValueError(f"File too large (>512KB): {rel_path}")
        dest = safe_resolve_within(ws_dir, rel_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    return ws_id, ws_dir


def resolve_controlled_import_dir(workspace_id: str) -> Path:
    """Resolve an existing controlled import workspace safely."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,64}", workspace_id or ""):
        raise ValueError("Invalid imported_workspace_id.")
    settings = get_settings()
    imports_root = (settings.orbit_data_dir / "imports").resolve()
    ws_dir = safe_resolve_within(imports_root, workspace_id)
    if not ws_dir.exists() or not ws_dir.is_dir():
        raise ValueError(f"Imported workspace '{workspace_id}' does not exist.")
    return ws_dir


def extract_requirements_from_prd(
    description: str,
    prd_text: str,
    technical_constraints: list[str] | None = None,
) -> list[dict[str, str]]:
    """Deterministically parse structured requirements from PRD / project description."""
    combined = "\n".join([s for s in [prd_text, description] if s and s.strip()])
    candidates: list[tuple[str, str, str]] = []  # (title, detail, priority)

    # 1. Extract bullet points / numbered lines / markdown headings with descriptions
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
    for ln in lines:
        bullet = re.match(r"^(?:[-*•]|\d+[.)]|REQ[-_\s]?\d+[:.]?)\s+(.+)$", ln, re.IGNORECASE)
        if bullet:
            text = bullet.group(1).strip()
            if len(text) < 8:
                continue
            if ":" in text and len(text.split(":", 1)[0]) <= 70:
                title, detail = text.split(":", 1)
            else:
                words = text.split()
                title = " ".join(words[:8]) + ("..." if len(words) > 8 else "")
                detail = text
            prio = "nice_to_have" if re.search(r"\b(?:optional|nice[- ]to[- ]have|future|stretch)\b", text, re.I) else "must_have"
            candidates.append((title.strip(" -:*#"), detail.strip(), prio))

    # 2. Fallback: split sentences if user provided prose without bullets
    if len(candidates) < 2 and combined.strip():
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", combined.strip()) if len(s.strip()) >= 12]
        for sent in sentences[:12]:
            words = sent.split()
            title = " ".join(words[:7]) + ("..." if len(words) > 7 else "")
            candidates.append((title.strip(" -:*#"), sent, "must_have"))

    # 3. Incorporate key technical constraints as explicit non-functional requirements if few requirements exist
    for c in (technical_constraints or [])[:4]:
        c_clean = str(c).strip()
        if c_clean and not any(c_clean.lower() in d.lower() for _, d, _ in candidates):
            candidates.append((f"Constraint: {c_clean[:60]}", c_clean, "must_have"))

    # Deduplicate while preserving order
    seen: set[str] = set()
    reqs: list[dict[str, str]] = []
    for title, detail, prio in candidates:
        key = re.sub(r"\W+", "", title.lower())[:40]
        if not key or key in seen:
            continue
        seen.add(key)
        reqs.append(
            {
                "req_code": f"REQ-{len(reqs) + 1:02d}",
                "title": title[:220],
                "description": detail[:1000],
                "priority": prio,
            }
        )
        if len(reqs) >= 16:
            break

    if not reqs:
        reqs.append(
            {
                "req_code": "REQ-01",
                "title": "Deliver core application functionality",
                "description": (description or prd_text or "Implement and verify core project scope.")[:1000],
                "priority": "must_have",
            }
        )
    return reqs


class ProjectIntelligenceEngine:
    """Produces a structured, evidence-backed Project Intelligence Report."""

    def __init__(self) -> None:
        self.repo_engine = RepositoryIntelligenceEngine()

    def analyze_project(
        self,
        db: Session,
        project: ProjectRecord,
    ) -> tuple[ProjectAnalysisRecord, list[ProjectRequirementRecord]]:
        """Analyze the project's codebase (if provided) + PRD and persist intelligence records."""
        injection_warnings: list[dict[str, Any]] = []
        injection_warnings.extend(scan_prompt_injection(project.description, "project_description"))
        injection_warnings.extend(scan_prompt_injection(project.prd_text, "prd_text"))
        for idx, c in enumerate(project.technical_constraints_json or []):
            injection_warnings.extend(scan_prompt_injection(str(c), f"constraint_{idx}"))

        # Extract & persist structured requirements (replace old draft requirements if re-analyzing)
        parsed_reqs = extract_requirements_from_prd(
            sanitize_untrusted_text(project.description),
            sanitize_untrusted_text(project.prd_text),
            [sanitize_untrusted_text(str(c)) for c in (project.technical_constraints_json or [])],
        )
        db.query(ProjectRequirementRecord).filter(ProjectRequirementRecord.project_id == project.id).delete()
        req_records: list[ProjectRequirementRecord] = []
        for r in parsed_reqs:
            rec = ProjectRequirementRecord(
                tenant_id=project.tenant_id,
                project_id=project.id,
                req_code=r["req_code"],
                title=r["title"],
                description=r["description"],
                priority=r["priority"],
                status="pending",
            )
            db.add(rec)
            req_records.append(rec)

        root_dir: Path | None = None
        repo_analysis_payload: dict[str, Any] | None = None

        # Mode A: Existing GitHub repo URL
        if project.repo_url:
            repo_rec = None
            if project.repository_id:
                repo_rec = db.query(RepositoryRecord).filter(RepositoryRecord.id == project.repository_id).first()
            if not repo_rec:
                repo_rec = (
                    db.query(RepositoryRecord)
                    .filter(RepositoryRecord.repo_url == project.repo_url)
                    .order_by(RepositoryRecord.created_at.desc())
                    .first()
                )
            if repo_rec and Path(repo_rec.local_path).exists():
                root_dir = Path(repo_rec.local_path).resolve()
                project.repository_id = repo_rec.id
                if repo_rec.baselines:
                    project.baseline_commit = repo_rec.baselines[-1].commit_sha
                if repo_rec.analyses:
                    latest_an = repo_rec.analyses[-1]
                    repo_analysis_payload = dict(latest_an.metadata_json or {})
            else:
                local_path, commit_sha, _ = self.repo_engine.clone_or_update(
                    project.repo_url, project.baseline_commit
                )
                analysis_obj = self.repo_engine.analyze_repository(local_path, project.repo_url, commit_sha)
                repo_rec = RepositoryRecord(
                    tenant_id=project.tenant_id,
                    name=project.repo_url.rstrip("/").split("/")[-1].removesuffix(".git"),
                    repo_url=project.repo_url,
                    local_path=str(local_path),
                    default_branch=analysis_obj.default_branch,
                )
                db.add(repo_rec)
                db.flush()
                project.repository_id = repo_rec.id
                project.baseline_commit = commit_sha
                root_dir = local_path
                repo_analysis_payload = analysis_obj.model_dump()

        # Mode B: Controlled uploaded/imported workspace
        elif project.imported_workspace_id:
            root_dir = resolve_controlled_import_dir(project.imported_workspace_id)

        if root_dir is not None and root_dir.exists():
            report = self._analyze_directory(
                root_dir,
                parsed_reqs=parsed_reqs,
                preferred_stack=list(project.preferred_stack_json or []),
                repo_analysis=repo_analysis_payload,
                injection_warnings=injection_warnings,
            )
        else:
            report = self._analyze_greenfield(
                project=project,
                parsed_reqs=parsed_reqs,
                injection_warnings=injection_warnings,
            )

        analysis_rec = ProjectAnalysisRecord(
            tenant_id=project.tenant_id,
            project_id=project.id,
            languages_json=report["languages"],
            frameworks_json=report["frameworks"],
            directory_structure_json=report["directory_structure"],
            architecture_summary=report["architecture_summary"],
            dependencies_json=report["dependencies"],
            important_modules_json=report["important_modules"],
            existing_tests_json=report["existing_tests"],
            build_deploy_config_json=report["build_deploy_config"],
            tech_debt_indicators_json=report["tech_debt_indicators"],
            existing_functionality_json=report["existing_functionality"],
            missing_functionality_json=report["missing_functionality"],
            prompt_injection_warnings_json=report["prompt_injection_warnings"],
        )
        db.add(analysis_rec)
        project.status = "analyzed"
        db.commit()
        db.refresh(analysis_rec)
        return analysis_rec, req_records

    def _analyze_directory(
        self,
        root: Path,
        *,
        parsed_reqs: list[dict[str, str]],
        preferred_stack: list[str],
        repo_analysis: dict[str, Any] | None,
        injection_warnings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        lang_counts: Counter[str] = Counter()
        lang_lines: Counter[str] = Counter()
        top_dirs: Counter[str] = Counter()
        build_deploy: list[str] = []
        test_files: list[str] = []
        source_files: list[str] = []
        tech_debt: list[dict[str, Any]] = []
        important_modules: list[dict[str, Any]] = []
        existing_functionality: list[str] = []
        corpus_tokens: set[str] = set()

        total_files = 0
        total_loc = 0
        todo_count = 0

        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in IGNORED_DIRS or part.startswith(".git") for part in rel_parts):
                continue

            rel = "/".join(rel_parts)
            total_files += 1
            top_dirs[rel_parts[0] if len(rel_parts) > 1 else "."] += 1

            if path.name in _BUILD_DEPLOY_FILES or rel.startswith(".github/workflows/"):
                build_deploy.append(rel)

            ext = path.suffix.lower()
            lang = EXT_TO_LANG.get(ext, "Other")
            if lang != "Other":
                lang_counts[lang] += 1

            is_test = (
                rel.startswith("tests/")
                or "/tests/" in rel
                or path.name.startswith("test_")
                or path.name.endswith(("_test.py", ".test.ts", ".test.tsx", ".spec.ts", ".spec.js"))
            )
            if is_test:
                test_files.append(rel)
            elif ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".cpp", ".c"}:
                source_files.append(rel)

            # Inspect text files safely (cap per file at 200KB)
            if path.stat().st_size <= 200_000 and ext in {
                ".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".toml", ".json", ".yml", ".yaml", ".txt", ".sql"
            }:
                text = path.read_text(encoding="utf-8", errors="replace")
                lines = text.splitlines()
                loc = len(lines)
                total_loc += loc
                if lang != "Other":
                    lang_lines[lang] += loc

                # Scan README, docs, and source comments for prompt-injection payloads
                if path.name.lower().startswith("readme") or ext in {".md", ".py", ".ts", ".js"}:
                    if len(injection_warnings) < 25:
                        injection_warnings.extend(scan_prompt_injection(text[:12000], f"file:{rel}"))

                todos = _TODO_PATTERN.findall(text)
                if todos:
                    todo_count += len(todos)
                    if len(tech_debt) < 20:
                        tech_debt.append(
                            {
                                "kind": "deferred_work_marker",
                                "severity": "low" if len(todos) <= 3 else "medium",
                                "file": rel,
                                "detail": f"{len(todos)} TODO/FIXME/HACK markers found.",
                            }
                        )

                if loc > 500 and not is_test and len(tech_debt) < 25:
                    tech_debt.append(
                        {
                            "kind": "large_module",
                            "severity": "medium" if loc <= 1000 else "high",
                            "file": rel,
                            "detail": f"Module has {loc} lines (>500 LOC maintainability threshold).",
                        }
                    )

                # Track words for existing vs missing capability matching
                for tok in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", rel + " " + text[:4000]):
                    corpus_tokens.add(tok.lower())

                # Python AST symbol & cyclomatic complexity extraction
                if ext == ".py" and not is_test:
                    sym_count = 0
                    max_cc = 1
                    exported_names: list[str] = []
                    try:
                        tree = ast.parse(text)
                        for node in ast.walk(tree):
                            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                                sym_count += 1
                                if not node.name.startswith("_"):
                                    exported_names.append(node.name)
                                branches = sum(
                                    1
                                    for child in ast.walk(node)
                                    if isinstance(
                                        child,
                                        (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.ExceptHandler, ast.BoolOp),
                                    )
                                )
                                max_cc = max(max_cc, 1 + branches)
                    except SyntaxError:
                        tech_debt.append(
                            {
                                "kind": "syntax_error",
                                "severity": "high",
                                "file": rel,
                                "detail": "Python syntax error detected during static AST analysis.",
                            }
                        )

                    if max_cc > 18 and len(tech_debt) < 30:
                        tech_debt.append(
                            {
                                "kind": "high_cyclomatic_complexity",
                                "severity": "high" if max_cc > 30 else "medium",
                                "file": rel,
                                "detail": f"Max symbol cyclomatic complexity is {max_cc} (>18 threshold).",
                            }
                        )
                    important_modules.append(
                        {
                            "path": rel,
                            "language": "Python",
                            "loc": loc,
                            "symbol_count": sym_count,
                            "max_complexity": max_cc,
                            "key_symbols": exported_names[:8],
                        }
                    )
                    if exported_names:
                        existing_functionality.append(f"{rel}: {', '.join(exported_names[:5])}")
                elif ext in {".ts", ".tsx", ".js", ".jsx"} and not is_test:
                    exports = re.findall(r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|interface)\s+([A-Za-z0-9_]+)", text)
                    important_modules.append(
                        {
                            "path": rel,
                            "language": lang,
                            "loc": loc,
                            "symbol_count": len(exports),
                            "max_complexity": max(1, len(re.findall(r"\b(?:if|for|while|switch|catch)\b", text)) // max(1, len(exports) or 1)),
                            "key_symbols": exports[:8],
                        }
                    )
                    if exports:
                        existing_functionality.append(f"{rel}: {', '.join(exports[:5])}")

        # Frameworks & dependencies via RepositoryIntelligenceEngine metadata detector
        frameworks, dependencies, test_cmd, _ = self.repo_engine._detect_project_metadata(root)
        # Supplement framework detection for web stacks
        all_deps_str = " ".join(
            str(d).lower()
            for vals in dependencies.values()
            for d in vals
        )
        for fw_key, fw_label in [
            ("fastapi", "FastAPI"),
            ("django", "Django"),
            ("flask", "Flask"),
            ("sqlalchemy", "SQLAlchemy"),
            ("next", "Next.js"),
            ("react", "React"),
            ("express", "Express"),
            ("stripe", "Stripe"),
            ("redis", "Redis"),
            ("celery", "Celery"),
            ("pydantic", "Pydantic"),
        ]:
            if fw_key in all_deps_str and fw_label not in frameworks:
                frameworks.append(fw_label)
        for pref in preferred_stack:
            if pref not in frameworks:
                frameworks.append(f"{pref} (requested)")

        # Rank important modules by symbol_count + loc
        important_modules.sort(key=lambda m: (m["symbol_count"], m["loc"]), reverse=True)
        important_modules = important_modules[:15]

        # Test coverage gap indicator
        if source_files and not test_files:
            tech_debt.append(
                {
                    "kind": "missing_test_suite",
                    "severity": "high",
                    "file": ".",
                    "detail": f"{len(source_files)} source files found with 0 automated test files.",
                }
            )

        # Match PRD requirements against repository tokens to estimate missing functionality
        missing_functionality: list[dict[str, Any]] = []
        for req in parsed_reqs:
            keywords = {
                w.lower()
                for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", req["title"] + " " + req["description"])
                if w.lower() not in {"must", "should", "with", "that", "this", "from", "have", "user", "system", "support"}
            }
            if not keywords:
                overlap_ratio = 0.0
            else:
                overlap_ratio = len(keywords & corpus_tokens) / len(keywords)
            if overlap_ratio < 0.45:
                missing_functionality.append(
                    {
                        "req_code": req["req_code"],
                        "title": req["title"],
                        "coverage_ratio": round(overlap_ratio, 2),
                        "status": "not_implemented" if overlap_ratio < 0.15 else "partially_present",
                    }
                )

        if repo_analysis and repo_analysis.get("public_apis") and len(existing_functionality) < 8:
            for api in repo_analysis["public_apis"][:10]:
                existing_functionality.append(f"{api.get('source_file')}: {api.get('symbol')}")

        languages = {
            lang: {"files": cnt, "loc": lang_lines.get(lang, 0)}
            for lang, cnt in lang_counts.most_common()
        }
        primary_lang = lang_counts.most_common(1)[0][0] if lang_counts else "Unknown"
        arch_summary = (
            f"Repository analyzed ({total_files} files, {total_loc:,} LOC, primary language: {primary_lang}). "
            f"Detected {len(source_files)} source modules, {len(test_files)} test files, "
            f"{len(build_deploy)} build/deploy configs, and {len(missing_functionality)}/{len(parsed_reqs)} "
            f"requirements not yet satisfied in existing code."
        )

        return {
            "languages": languages,
            "frameworks": sorted(set(frameworks)),
            "directory_structure": {
                "total_files": total_files,
                "total_loc": total_loc,
                "source_files_count": len(source_files),
                "test_files_count": len(test_files),
                "top_level_entries": dict(top_dirs.most_common(20)),
            },
            "architecture_summary": arch_summary,
            "dependencies": dependencies,
            "important_modules": important_modules,
            "existing_tests": {
                "test_command": test_cmd,
                "test_files_count": len(test_files),
                "test_files_sample": test_files[:20],
                "code_to_tests_map": (repo_analysis or {}).get("code_to_tests_map", {}),
            },
            "build_deploy_config": sorted(set(build_deploy)),
            "tech_debt_indicators": tech_debt,
            "existing_functionality": existing_functionality[:20],
            "missing_functionality": missing_functionality,
            "prompt_injection_warnings": injection_warnings[:25],
        }

    def _analyze_greenfield(
        self,
        *,
        project: ProjectRecord,
        parsed_reqs: list[dict[str, str]],
        injection_warnings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        stack = [str(s) for s in (project.preferred_stack_json or [])]
        stack_lower = " ".join(stack).lower() + " " + (project.prd_text or "").lower()

        languages: dict[str, dict[str, int]] = {}
        frameworks: list[str] = list(stack)
        if any(k in stack_lower for k in ("python", "fastapi", "django", "flask", "pytest")):
            languages["Python"] = {"files": 0, "loc": 0}
        if any(k in stack_lower for k in ("typescript", "next", "react", "node", "express")):
            languages["TypeScript"] = {"files": 0, "loc": 0}
        if any(k in stack_lower for k in ("postgres", "sql", "mysql", "sqlite")):
            languages["SQL"] = {"files": 0, "loc": 0}
        if not languages:
            languages["Python"] = {"files": 0, "loc": 0}
            languages["TypeScript"] = {"files": 0, "loc": 0}

        if not frameworks:
            frameworks = ["FastAPI", "PostgreSQL", "Next.js", "Pytest", "Docker"]

        missing = [
            {
                "req_code": r["req_code"],
                "title": r["title"],
                "coverage_ratio": 0.0,
                "status": "greenfield_to_build",
            }
            for r in parsed_reqs
        ]
        arch_summary = (
            f"Greenfield specification analyzed for '{project.name}' "
            f"(no existing repository attached; {len(parsed_reqs)} requirements extracted). "
            f"Target stack: {', '.join(frameworks)}. "
            f"Deadline: {project.deadline_days} days; budget cap: {project.currency} {project.total_budget_amount:,.2f} "
            f"(${project.total_budget_usd:.2f} USD)."
        )
        return {
            "languages": languages,
            "frameworks": frameworks,
            "directory_structure": {
                "mode": "greenfield_specification",
                "total_files": 0,
                "total_loc": 0,
                "source_files_count": 0,
                "test_files_count": 0,
                "top_level_entries": {},
            },
            "architecture_summary": arch_summary,
            "dependencies": {"runtime": frameworks, "dev_test": ["pytest", "ruff"], "build": ["Docker"]},
            "important_modules": [],
            "existing_tests": {
                "test_command": "pytest -q",
                "test_files_count": 0,
                "test_files_sample": [],
                "code_to_tests_map": {},
            },
            "build_deploy_config": [],
            "tech_debt_indicators": [
                {
                    "kind": "greenfield_bootstrap_required",
                    "severity": "low",
                    "file": ".",
                    "detail": "No existing test harness or CI pipeline yet; bootstrap and test suite tasks required.",
                }
            ],
            "existing_functionality": [],
            "missing_functionality": missing,
            "prompt_injection_warnings": injection_warnings[:25],
        }
