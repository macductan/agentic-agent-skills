"""Portable 4-Tier Blind Diff Audit workflow script for ``run_workflow``.

Self-contained single-file Python 3.8+ script (stdlib only + ``run_workflow``
primitives: ``phase``, ``log``, ``agent``, ``parallel``, ``args``, ``WORKSPACES``).
Zero project-specific hardcoding — safe to copy/pull into any Git repository.

Uses Dynamic Role-Based Review (hard cap <= 3 concurrent read-only reviewers,
NO shard multiplication) with an on-demand Consolidator and delta-only re-audit
support via ``base_ref``.

Usage via ``run_workflow``:
    run_workflow(
        ScriptPath="/abs/path/to/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py",
        Description="Blind dynamic 3-role diff audit (0 BLOCK gate)",
        Args={
            "mode": "cumulative",          # "cumulative" | "wave"
            "tier": "auto",                # "auto" | "S" | "M" | "L"
            "base_ref": "",                # optional; set to pre-fix commit for Cycle 1+ delta-only re-audit
            "include_uncommitted": True,   # include staged/unstaged/untracked
            "spec_path": "",               # optional path to spec markdown
            "plan_path": "",               # optional path to plan markdown
            "write_boundary": [],          # optional allowed path/dir prefixes
            "parity_mode": False,          # force rewrite/migration parity checks
            "roles": [],                   # optional 1..3 custom roles: [{"name","focus","checklist"}]
            "max_reviewers": 3,            # hard-capped at <= 3
            "max_inline_diff_chars": 90000,# inline diff budget; larger files use read_file
            "reviewer_model": "inherit",   # keep "inherit" for deep multi-hop reasoning
            "consolidator_model": "inherit",
            "output_path": "",             # optional markdown report path
        },
    )
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Constants & JSON Schemas
# ---------------------------------------------------------------------------

GENERATED_FILENAMES = frozenset(
    {
        "package-lock.json",
        "bun.lock",
        "bun.lockb",
        "pnpm-lock.yaml",
        "yarn.lock",
        "poetry.lock",
        "uv.lock",
        "Cargo.lock",
        "go.sum",
        "composer.lock",
        "Gemfile.lock",
        "openapi.json",
        "schema.d.ts",
    }
)

GENERATED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".map",
    ".lock",
    ".snap",
)

GENERATED_DIR_PARTS = frozenset(
    {
        "dist",
        "build",
        "coverage",
        "node_modules",
        "__pycache__",
        ".next",
        ".nuxt",
        "generated",
    }
)

UI_EXTENSIONS = frozenset(
    {".tsx", ".jsx", ".vue", ".svelte", ".html", ".htm", ".css", ".scss", ".sass", ".less"}
)

UI_PATH_PARTS = (
    "webapp/",
    "frontend/",
    "web/",
    "client/",
    "src/components/",
    "src/features/",
    "src/pages/",
    "src/views/",
    "src/app/",
)

DOC_EXTENSIONS = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc"})

DB_RE = re.compile(
    r"(^|[/_.-])(db|database|schema|migration|migrations|sql|sqlite|postgres|alembic|prisma|models)([/_.-]|$)",
    re.IGNORECASE,
)
API_RE = re.compile(
    r"(^|[/_.-])(api|route|routes|router|endpoint|endpoints|controller|controllers|openapi|schema|cli|mcp|contract|contracts|dto|serializer|serializers|types\.ts)([/_.-]|$)",
    re.IGNORECASE,
)
AUTH_RE = re.compile(
    r"(^|[/_.-])(auth|jwt|oauth|token|tokens|security|permission|permissions|rbac|acl|guard|guards|sanitize|sanitizer|middleware|csrf|cors)([/_.-]|$)",
    re.IGNORECASE,
)
INFRA_RE = re.compile(
    r"(Dockerfile|docker-compose|compose\.ya?ml|(^|[/_.-])(deploy|nginx|systemd|makefile|k8s|helm|terraform)([/_.-]|$)|\.github/workflows/)",
    re.IGNORECASE,
)
CONFLICT_MARKER_RE = re.compile(r"^(<<<<<<< |=======$|>>>>>>> )")
PRIVATE_KEY_RE = re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")
AWS_KEY_RE = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
RENAME_BRACE_RE = re.compile(r"^(.*)\{([^}]+) => ([^}]+)\}(.*)$")

REVIEWER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["reviewed_files", "findings", "notes"],
    "properties": {
        "reviewed_files": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "file",
                    "line",
                    "severity",
                    "confidence",
                    "category",
                    "title",
                    "evidence_quote",
                    "caller_trace",
                    "production_harm",
                    "fix_hint",
                ],
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "severity": {"type": "string", "enum": ["BLOCK", "MAJOR", "MINOR"]},
                    "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
                    "category": {"type": "string"},
                    "title": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                    "caller_trace": {"type": "string"},
                    "production_harm": {"type": "string"},
                    "fix_hint": {"type": "string"},
                },
            },
        },
        "notes": {"type": "string"},
    },
}

CONSOLIDATOR_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": [
        "verdict",
        "reviewed_files",
        "block_findings",
        "major_findings",
        "minor_findings",
        "dropped_false_positives_count",
        "remediation_plan",
        "summary",
    ],
    "properties": {
        "verdict": {"type": "string", "enum": ["PASS", "BLOCK"]},
        "reviewed_files": {"type": "array", "items": {"type": "string"}},
        "block_findings": {
            "type": "array",
            "items": REVIEWER_SCHEMA["properties"]["findings"]["items"],
        },
        "major_findings": {
            "type": "array",
            "items": REVIEWER_SCHEMA["properties"]["findings"]["items"],
        },
        "minor_findings": {
            "type": "array",
            "items": REVIEWER_SCHEMA["properties"]["findings"]["items"],
        },
        "dropped_false_positives_count": {"type": "integer"},
        "remediation_plan": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
}

# ---------------------------------------------------------------------------
# Pure Python Helpers (unit-testable without run_workflow runtime)
# ---------------------------------------------------------------------------


def _normalize_path(raw: str) -> str:
    return raw.strip().replace("\\", "/").lstrip("./")


def is_generated_or_lock_file(path: str) -> bool:
    """Return True for lockfiles, minified bundles, dist artifacts, and generated schemas."""
    norm = _normalize_path(path)
    p = Path(norm)
    if p.name in GENERATED_FILENAMES:
        return True
    lower = norm.lower()
    if any(lower.endswith(suf) for suf in GENERATED_SUFFIXES):
        return True
    if any(part in GENERATED_DIR_PARTS for part in p.parts[:-1]):
        return True
    return False


def _resolve_rename_path(raw_path: str) -> str:
    """Normalize git numstat rename paths such as ``a/{old => new}/file.py`` or ``old => new``."""
    raw = raw_path.strip()
    m = RENAME_BRACE_RE.match(raw)
    if m:
        prefix, _old, new, suffix = m.groups()
        resolved = f"{prefix}{new}{suffix}".replace("//", "/")
        return _normalize_path(resolved)
    if " => " in raw:
        return _normalize_path(raw.split(" => ", 1)[1])
    return _normalize_path(raw)


def parse_numstat(numstat_output: str) -> List[Dict[str, Any]]:
    """Parse ``git diff --numstat`` output into structured file dicts."""
    entries: List[Dict[str, Any]] = []
    seen: Dict[str, Dict[str, Any]] = {}
    for line in numstat_output.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        added_raw, deleted_raw, path_raw = parts
        is_binary = added_raw == "-" or deleted_raw == "-"
        added = 0 if is_binary else int(added_raw)
        deleted = 0 if is_binary else int(deleted_raw)
        path = _resolve_rename_path(path_raw)
        if path in seen:
            existing = seen[path]
            existing["added"] += added
            existing["deleted"] += deleted
            existing["is_binary"] = existing["is_binary"] or is_binary
            continue
        entry: Dict[str, Any] = {
            "path": path,
            "added": added,
            "deleted": deleted,
            "is_binary": is_binary,
            "is_generated": is_generated_or_lock_file(path),
        }
        seen[path] = entry
        entries.append(entry)
    return entries


def detect_risk_flags(files: Sequence[Dict[str, Any]], parity_mode: bool = False) -> Dict[str, bool]:
    """Classify risk surfaces touched by the diff."""
    code_added = 0
    code_deleted = 0
    flags = {
        "touches_db_or_migration": False,
        "touches_api_or_contract": False,
        "touches_ui_or_frontend": False,
        "touches_auth_or_security": False,
        "touches_infra_or_deploy": False,
        "is_rewrite_or_parity": bool(parity_mode),
    }
    for f in files:
        path = _normalize_path(f["path"])
        suffix = Path(path).suffix.lower()
        if DB_RE.search(path):
            flags["touches_db_or_migration"] = True
        if API_RE.search(path):
            flags["touches_api_or_contract"] = True
        if suffix in UI_EXTENSIONS or any(part in path for part in UI_PATH_PARTS):
            flags["touches_ui_or_frontend"] = True
        if AUTH_RE.search(path):
            flags["touches_auth_or_security"] = True
        if INFRA_RE.search(path):
            flags["touches_infra_or_deploy"] = True
        if not f.get("is_generated") and not f.get("is_binary"):
            code_added += int(f.get("added", 0))
            code_deleted += int(f.get("deleted", 0))
    if code_added >= 200 and code_deleted >= 200:
        flags["is_rewrite_or_parity"] = True
    return flags


def classify_tier(
    files: Sequence[Dict[str, Any]],
    risk_flags: Dict[str, bool],
    mode: str = "cumulative",
    override_tier: Optional[str] = None,
) -> str:
    """Return audit tier ``'S'``, ``'M'``, or ``'L'`` based on diff size and risk flags."""
    if override_tier and override_tier.upper() in {"S", "M", "L"}:
        return override_tier.upper()

    code_files = [f for f in files if not f.get("is_generated") and not f.get("is_binary")]
    n_files = len(code_files)
    code_loc = sum(int(f.get("added", 0)) + int(f.get("deleted", 0)) for f in code_files)

    high_risk_surfaces = any(
        risk_flags.get(k, False)
        for k in ("touches_db_or_migration", "touches_auth_or_security", "touches_infra_or_deploy")
    )

    if (
        n_files > 12
        or code_loc > 500
        or risk_flags.get("is_rewrite_or_parity", False)
        or (mode == "cumulative" and high_risk_surfaces)
    ):
        return "L"

    if (
        (4 <= n_files <= 12)
        or (150 <= code_loc <= 500)
        or risk_flags.get("touches_api_or_contract", False)
        or risk_flags.get("touches_ui_or_frontend", False)
        or high_risk_surfaces
    ):
        return "M"

    return "S"


def _module_prefix(path: str) -> str:
    parts = Path(_normalize_path(path)).parts
    if len(parts) <= 1:
        return "."
    if len(parts) == 2:
        return parts[0]
    return "/".join(parts[:2])


def shard_files(
    files: Sequence[Dict[str, Any]],
    max_files: int = 10,
    max_loc: int = 800,
) -> List[Dict[str, Any]]:
    """Group non-generated, non-binary code files into bounded review shards by module."""
    max_files = max(1, int(max_files))
    max_loc = max(50, int(max_loc))
    code_files = [f for f in files if not f.get("is_generated") and not f.get("is_binary")]
    if not code_files:
        return []

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for f in sorted(code_files, key=lambda item: item["path"]):
        grouped[_module_prefix(f["path"])].append(f)

    shards: List[Dict[str, Any]] = []
    shard_idx = 1

    for prefix in sorted(grouped.keys()):
        group_items = grouped[prefix]
        cur_files: List[str] = []
        cur_loc = 0

        for item in group_items:
            item_loc = int(item.get("added", 0)) + int(item.get("deleted", 0))
            # A single giant file gets its own dedicated shard.
            if item_loc > max_loc:
                if cur_files:
                    shards.append(
                        {
                            "shard_id": f"S{shard_idx}",
                            "label": prefix,
                            "files": cur_files,
                            "loc": cur_loc,
                        }
                    )
                    shard_idx += 1
                    cur_files = []
                    cur_loc = 0
                shards.append(
                    {
                        "shard_id": f"S{shard_idx}",
                        "label": f"{prefix} (large)",
                        "files": [item["path"]],
                        "loc": item_loc,
                    }
                )
                shard_idx += 1
                continue

            if cur_files and (len(cur_files) >= max_files or (cur_loc + item_loc) > max_loc):
                shards.append(
                    {
                        "shard_id": f"S{shard_idx}",
                        "label": prefix,
                        "files": cur_files,
                        "loc": cur_loc,
                    }
                )
                shard_idx += 1
                cur_files = []
                cur_loc = 0

            cur_files.append(item["path"])
            cur_loc += item_loc

        if cur_files:
            shards.append(
                {
                    "shard_id": f"S{shard_idx}",
                    "label": prefix,
                    "files": cur_files,
                    "loc": cur_loc,
                }
            )
            shard_idx += 1

    return shards


def _matches_boundary(path: str, boundary: Sequence[str]) -> bool:
    norm = _normalize_path(path)
    for raw in boundary:
        allowed = _normalize_path(raw)
        if not allowed:
            continue
        if allowed.endswith("/"):
            if norm.startswith(allowed):
                return True
        elif norm == allowed or norm.startswith(allowed + "/"):
            return True
    return False


def _split_diff_by_file(raw_diff: str) -> Dict[str, str]:
    """Split a unified git diff string into per-file chunks keyed by normalized target path."""
    chunks: Dict[str, List[str]] = {}
    current_path: Optional[str] = None
    for line in raw_diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            parts = line.strip().split(" ")
            if len(parts) >= 4:
                b_path = parts[3]
                if b_path.startswith("b/"):
                    b_path = b_path[2:]
                current_path = _normalize_path(b_path)
            else:
                current_path = None
            if current_path:
                chunks.setdefault(current_path, []).append(line)
        elif current_path:
            chunks[current_path].append(line)
    return {k: "".join(v) for k, v in chunks.items()}


def _discover_schema_artifacts(repo_root: Path) -> List[str]:
    """Discover OpenAPI / generated schema artifacts if present in the repo."""
    candidates = [
        "openapi.json",
        "webapp/openapi.json",
        "frontend/openapi.json",
        "web/openapi.json",
        "webapp/src/api/schema.d.ts",
        "frontend/src/api/schema.d.ts",
        "src/api/schema.d.ts",
    ]
    return [c for c in candidates if (repo_root / c).exists()]


def run_static_diff_hygiene(
    changed_files: Sequence[Dict[str, Any]],
    raw_diff: str,
    write_boundary: Optional[Sequence[str]],
    repo_root: Path,
) -> List[Dict[str, Any]]:
    """Run 0-token deterministic hygiene checks and return structured findings."""
    findings: List[Dict[str, Any]] = []
    changed_paths = {_normalize_path(f["path"]) for f in changed_files}

    # 1. Write boundary enforcement
    if write_boundary:
        for f in changed_files:
            path = _normalize_path(f["path"])
            if not _matches_boundary(path, write_boundary):
                findings.append(
                    {
                        "file": path,
                        "line": 1,
                        "severity": "BLOCK",
                        "confidence": 100,
                        "category": "write_boundary",
                        "title": "File modified outside declared Write Boundary",
                        "evidence_quote": f"path={path}; allowed={list(write_boundary)}",
                        "caller_trace": "Static write-boundary guard",
                        "production_harm": "Scope creep or unexpected cross-module side effects outside task ownership.",
                        "fix_hint": "Revert changes outside Write Boundary or explicitly update Write Boundary and re-plan.",
                    }
                )

    # 2. Diff-line scans: merge conflict markers & secret leaks
    diff_by_file = _split_diff_by_file(raw_diff)
    for path, chunk in diff_by_file.items():
        suffix = Path(path).suffix.lower()
        cur_line = 0
        for raw_line in chunk.splitlines():
            if raw_line.startswith("@@"):
                m = re.search(r"\+(\d+)", raw_line)
                cur_line = int(m.group(1)) - 1 if m else 0
                continue
            if raw_line.startswith("+++") or raw_line.startswith("---"):
                continue
            if raw_line.startswith("+"):
                cur_line += 1
                added_text = raw_line[1:]
                if suffix not in DOC_EXTENSIONS and CONFLICT_MARKER_RE.match(added_text):
                    findings.append(
                        {
                            "file": path,
                            "line": max(1, cur_line),
                            "severity": "BLOCK",
                            "confidence": 100,
                            "category": "conflict_marker",
                            "title": "Unresolved merge conflict marker in diff",
                            "evidence_quote": added_text[:120],
                            "caller_trace": "Static diff hygiene scan",
                            "production_harm": "Syntax error or broken runtime behavior from unresolved git merge.",
                            "fix_hint": "Resolve the git conflict cleanly and re-run tests.",
                        }
                    )
                if PRIVATE_KEY_RE.search(added_text) or AWS_KEY_RE.search(added_text):
                    findings.append(
                        {
                            "file": path,
                            "line": max(1, cur_line),
                            "severity": "BLOCK",
                            "confidence": 95,
                            "category": "secret_leak",
                            "title": "Potential private key or cloud credential committed in diff",
                            "evidence_quote": "[REDACTED_SECRET_PATTERN_MATCH]",
                            "caller_trace": "Static secret scan",
                            "production_harm": "Credential exposure in version control.",
                            "fix_hint": "Remove the secret immediately, rotate the credential, and load from env/secret store.",
                        }
                    )
            elif not raw_line.startswith("-"):
                cur_line += 1

    # 3. Stale OpenAPI / generated schema drift hint
    schema_artifacts = _discover_schema_artifacts(repo_root)
    if schema_artifacts:
        backend_api_changed = [
            p
            for p in changed_paths
            if API_RE.search(p)
            and p.endswith((".py", ".go", ".rs", ".java", ".ts"))
            and not is_generated_or_lock_file(p)
            and not any(part in p for part in UI_PATH_PARTS)
        ]
        schema_updated = any(a in changed_paths for a in schema_artifacts)
        if backend_api_changed and not schema_updated:
            findings.append(
                {
                    "file": backend_api_changed[0],
                    "line": 1,
                    "severity": "MAJOR",
                    "confidence": 80,
                    "category": "schema_drift",
                    "title": "Backend API/schema files changed without updating OpenAPI/schema artifacts",
                    "evidence_quote": f"changed_api={backend_api_changed[:5]}; untouched_schemas={schema_artifacts}",
                    "caller_trace": "Static schema artifact parity check",
                    "production_harm": "Frontend/client types and runtime API responses can drift silently.",
                    "fix_hint": "Verify whether route request/response schemas changed; if so, regenerate OpenAPI/schema.d.ts.",
                }
            )

    return findings


def discover_project_context(repo_root: Path) -> List[str]:
    """Auto-discover optional repository guidance docs without failing if missing."""
    candidates = [
        "AGENTS.md",
        "CLAUDE.md",
        "README.md",
        "memory-bank/engineering_lessons.md",
        "docs/ai/system_overview.md",
    ]
    return [c for c in candidates if (repo_root / c).exists()]


def _run_git(repo_root: Path, git_args: Sequence[str], check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *git_args],
        cwd=str(repo_root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
    )


def _detect_base_ref(repo_root: Path, explicit_base: Optional[str]) -> str:
    if explicit_base:
        return explicit_base
    for candidate in ("origin/main", "main", "origin/master", "master"):
        res = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", candidate])
        if res.returncode == 0:
            return candidate
    res = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", "HEAD~1"])
    if res.returncode == 0:
        return "HEAD~1"
    return "HEAD"


def _untracked_file_diff(repo_root: Path, rel_path: str) -> Tuple[Optional[Dict[str, Any]], str]:
    full = repo_root / rel_path
    if not full.is_file():
        return None, ""
    try:
        content = full.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return (
            {
                "path": _normalize_path(rel_path),
                "added": 0,
                "deleted": 0,
                "is_binary": True,
                "is_generated": is_generated_or_lock_file(rel_path),
            },
            "",
        )
    lines = content.splitlines()
    added = len(lines)
    norm = _normalize_path(rel_path)
    header = (
        f"diff --git a/{norm} b/{norm}\n"
        f"new file mode 100644\n"
        f"--- /dev/null\n"
        f"+++ b/{norm}\n"
        f"@@ -0,0 +1,{max(1, added)} @@\n"
    )
    body = "".join(f"+{ln}\n" for ln in lines)
    return (
        {
            "path": norm,
            "added": added,
            "deleted": 0,
            "is_binary": False,
            "is_generated": is_generated_or_lock_file(norm),
        },
        header + body,
    )


def collect_git_diff(
    repo_root: Path,
    base_ref: Optional[str] = None,
    mode: str = "cumulative",
    include_uncommitted: bool = True,
) -> Dict[str, Any]:
    """Collect file stats and unified diff from git for either cumulative or wave mode."""
    resolved_base = _detect_base_ref(repo_root, base_ref)
    head_sha = _run_git(repo_root, ["rev-parse", "--short", "HEAD"]).stdout.strip() or "UNKNOWN"
    branch = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "HEAD"

    numstat_parts: List[str] = []
    diff_parts: List[str] = []

    if mode == "wave" and not base_ref:
        # Wave mode defaults to uncommitted (staged + unstaged) edits if present;
        # otherwise falls back to comparing HEAD~1..HEAD.
        wt_num = _run_git(repo_root, ["diff", "--numstat", "HEAD"]).stdout
        wt_diff = _run_git(repo_root, ["diff", "-U3", "HEAD"]).stdout
        if wt_num.strip():
            numstat_parts.append(wt_num)
            diff_parts.append(wt_diff)
        else:
            parent_ok = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", "HEAD~1"]).returncode == 0
            if parent_ok:
                numstat_parts.append(_run_git(repo_root, ["diff", "--numstat", "HEAD~1..HEAD"]).stdout)
                diff_parts.append(_run_git(repo_root, ["diff", "-U3", "HEAD~1..HEAD"]).stdout)
                resolved_base = "HEAD~1"
    else:
        if resolved_base != "HEAD":
            range_expr = f"{resolved_base}...HEAD"
            numstat_parts.append(_run_git(repo_root, ["diff", "--numstat", range_expr]).stdout)
            diff_parts.append(_run_git(repo_root, ["diff", "-U3", range_expr]).stdout)
        if include_uncommitted:
            wt_num = _run_git(repo_root, ["diff", "--numstat", "HEAD"]).stdout
            wt_diff = _run_git(repo_root, ["diff", "-U3", "HEAD"]).stdout
            if wt_num.strip():
                numstat_parts.append(wt_num)
                diff_parts.append(wt_diff)

    files = parse_numstat("\n".join(numstat_parts))
    seen_paths = {f["path"] for f in files}

    if include_uncommitted:
        untracked = _run_git(repo_root, ["ls-files", "--others", "--exclude-standard"]).stdout.splitlines()
        for rel in untracked:
            rel_norm = _normalize_path(rel)
            if not rel_norm or rel_norm in seen_paths:
                continue
            entry, chunk = _untracked_file_diff(repo_root, rel_norm)
            if entry:
                files.append(entry)
                seen_paths.add(rel_norm)
                if chunk:
                    diff_parts.append(chunk)

    raw_diff = "\n".join(p for p in diff_parts if p)
    return {
        "base_ref": resolved_base,
        "head_sha": head_sha,
        "branch": branch,
        "files": files,
        "raw_diff": raw_diff,
        "diff_by_file": _split_diff_by_file(raw_diff),
    }


def _build_shard_diff_text(shard_files_list: Sequence[str], diff_by_file: Dict[str, str], max_chars_per_file: int = 35000) -> str:
    sections: List[str] = []
    for path in shard_files_list:
        chunk = diff_by_file.get(path, "")
        if not chunk:
            sections.append(f"### {path}\n[Diff chunk unavailable — read file directly]\n")
            continue
        if len(chunk) > max_chars_per_file:
            chunk = chunk[:max_chars_per_file] + f"\n... [TRUNCATED at {max_chars_per_file} chars; use read_file on {path} for full context]\n"
        sections.append(f"### {path}\n```diff\n{chunk}\n```\n")
    return "\n".join(sections)


PERSPECTIVE_CHECKLISTS: Dict[str, str] = {
    "correctness": (
        "Focus on technical correctness & runtime bugs:\n"
        "- Logic bugs, off-by-one, None/null/undefined dereference, wrong return types.\n"
        "- Swallowed exceptions, missing error propagation, race conditions, resource/memory leaks.\n"
        "- UI/framework runtime traps (if frontend touched): rendering raw objects directly as JSX/template text "
        "(e.g. React error #31), unstable default object/array refs inside hooks/effects causing infinite render loops "
        "(e.g. React error #185), missing busy/disabled locks on async mutations, stale local/URL state loss, "
        "z-index stacking bugs (backdrop above sidebar/modal), mobile responsive breakage.\n"
        "- Cite exact file:line + code quote for every finding."
    ),
    "impact": (
        "Focus on behavioral impact, callers & cross-boundary contracts (main source of BLOCK regressions):\n"
        "- YOU MUST search and read callers/dependents OUTSIDE the diff (use rg / read_file) for changed public "
        "functions, classes, API routes, CLI flags, DB columns, types, and UI props.\n"
        "- Verify backend <-> frontend JSON key & status-code parity and OpenAPI/generated schema sync.\n"
        "- Verify newly added guards/adapters/middlewares are ACTUALLY wired into the default composition root "
        "(e.g. create_app(), main router, DI container, registry) — not only tested in isolation.\n"
        "- Verify multi-tenant / per-channel / per-user isolation (no cross-scope data bleed).\n"
        "- Check for rebase/merge drift (accidentally dropped props, args, or fields)."
    ),
    "spec_security_parity": (
        "Focus on spec compliance, feature parity, security & scope discipline:\n"
        "- If spec_path or plan_path is provided, read it and check for missing requirements or unintended behavior changes.\n"
        "- If rewrite/migration/large UI change: verify NO existing controls, fields, confirmation dialogs, unlock/status "
        "gates, or error messages were silently dropped.\n"
        "- Security check: auth/permission fail-closed, XSS/unsafe HTML/URL sanitization, SQL/command injection, "
        "path traversal, SSRF, secret exposure.\n"
        "- Repo invariants: read any discovered AGENTS.md / CLAUDE.md / engineering_lessons.md.\n"
        "- Scope creep: flag unrelated refactors or over-engineered abstractions outside the task goal."
    ),
    "tests": (
        "Focus on test sufficiency & mock-drift detection:\n"
        "- Check if new/modified tests are 'fake green' (mocking invented API payloads/props that don't match real "
        "backend/caller contracts).\n"
        "- Verify critical failure paths, edge cases, confirmation/guard invariants, and caller regression tests exist.\n"
        "- Flag missing regression tests for high-risk logic or bug fixes as MAJOR (or BLOCK if critical contract is untested)."
    ),
    "combined_small": (
        "Compact combined review for a small low-risk diff (Correctness + Caller Impact + Security):\n"
        "- Check logic bugs, null/error handling, and runtime traps.\n"
        "- Check callers outside the diff if any shared symbol signature/return value changed.\n"
        "- Check basic security/auth/sanitization and confirm no unintended scope creep."
    ),
}


def build_reviewer_prompt(perspective: str, shard: Dict[str, Any], context: Dict[str, Any]) -> str:
    """Build a strict Blind Review prompt for one (shard, perspective) agent."""
    checklist = PERSPECTIVE_CHECKLISTS.get(perspective, PERSPECTIVE_CHECKLISTS["correctness"])
    files_list = "\n".join(f"- `{p}`" for p in shard["files"])
    context_docs = ", ".join(context.get("context_docs", [])) or "none discovered"
    spec_note = context.get("spec_path") or "none"
    plan_note = context.get("plan_path") or "none"
    boundary_note = ", ".join(context.get("write_boundary") or []) or "none specified"
    risk_summary = ", ".join(k for k, v in context.get("risk_flags", {}).items() if v) or "none"
    diff_text = _build_shard_diff_text(shard["files"], context.get("diff_by_file", {}))

    return (
        f"You are an independent BLIND code reviewer ({perspective}) auditing shard {shard['shard_id']} "
        f"({shard['label']}). You have NO prior context from the implementer — judge strictly from code evidence.\n\n"
        f"### Audit Context\n"
        f"- Repo root: `{context['repo_root']}`\n"
        f"- Branch: `{context['branch']}` | Base: `{context['base_ref']}` | HEAD: `{context['head_sha']}`\n"
        f"- Mode: `{context['mode']}` | Tier: `{context['tier']}` | Risk flags: {risk_summary}\n"
        f"- Project guides to consult if relevant: {context_docs}\n"
        f"- Spec file: `{spec_note}` | Plan file: `{plan_note}`\n"
        f"- Declared Write Boundary: {boundary_note}\n\n"
        f"### Assigned Files (COMPLETENESS GUARANTEE: you MUST review ALL of these and list EVERY path in `reviewed_files`)\n"
        f"{files_list}\n\n"
        f"### Perspective Checklist\n"
        f"{checklist}\n\n"
        f"### Strict Rules\n"
        f"1. **Evidence-first**: Every finding MUST include exact `file`, `line`, and verbatim `evidence_quote`. No guessing from names.\n"
        f"2. **Production harm test**: Every BLOCK/MAJOR finding MUST state concretely what breaks in production.\n"
        f"3. **Confidence scale**: 0 (false positive), 25 (speculative), 50 (minor/likely), 75 (real & important), "
        f"80 (verified threshold), 100 (proven with concrete evidence). Do NOT inflate weak guesses to 80+.\n"
        f"4. **Severity**: Use `BLOCK` for real bugs, broken caller/API contracts, dropped guards/parity, security flaws, "
        f"or unwired critical components. Use `MAJOR` for important risks/gaps. Use `MINOR` for low-impact issues.\n"
        f"5. **Diff-scoped (except tracing callers)**: Do not flag unrelated pre-existing bugs outside this diff.\n"
        f"6. **READ-ONLY STATIC AUDIT**: Do NOT run `pytest`, `unittest`, `vitest`, `jest`, `npm`/`bun` test, "
        f"`vite build`, `go test`, or `cargo test` — Tier 2 already executed them. Use read-only inspection "
        f"(`read_file`, `grep`, `git diff`) only.\n\n"
        f"### Shard Diff\n"
        f"{diff_text}\n"
        f"Return your result strictly matching the required JSON schema."
    )


MAX_REVIEWERS_HARD_CAP = 3

READ_ONLY_AUDIT_RULE = (
    "READ-ONLY STATIC AUDIT: Do NOT run `pytest`, `unittest`, `vitest`, `jest`, `npm`/`bun` test, "
    "`vite build`, `go test`, or `cargo test` — Tier 2 already executed them. Use read-only inspection "
    "(`read_file`, `grep`, `git diff`) only."
)

ROLE_CATALOG: Dict[str, Dict[str, str]] = {
    "combined_small": {
        "id": "combined_small",
        "name": "Compact Combined Reviewer",
        "focus": "Correctness, caller impact, security hygiene & scope minimalism for small diffs",
        "checklist": (
            "- Check logic bugs, off-by-one, None/null/undefined handling, and error propagation.\n"
            "- Trace external callers outside the diff if any shared signature, route, or return value changed.\n"
            "- Check basic security/auth/sanitization and verify zero scope creep."
        ),
    },
    "correctness_tests": {
        "id": "correctness_tests",
        "name": "Correctness & Tests Reviewer",
        "focus": "Runtime bugs, edge cases, state lifecycle, test sufficiency & mock-drift",
        "checklist": (
            "- Logic bugs, off-by-one, None/null/undefined dereference, wrong return types, swallowed exceptions.\n"
            "- Race conditions, resource/memory leaks, missing error propagation, stale state.\n"
            "- Test sufficiency & mock-drift: flag 'fake green' tests mocking invented payloads/props, and flag "
            "missing regression tests for failure paths, edge cases, or bug fixes."
        ),
    },
    "ui_lifecycle_parity": {
        "id": "ui_lifecycle_parity",
        "name": "UI Lifecycle & Parity Reviewer",
        "focus": "Component runtime traps, UX parity, busy-locks, z-index & responsive layout",
        "checklist": (
            "- Check UI/framework runtime traps: raw objects rendered as text (e.g. React #31), unstable default "
            "object/array refs inside hooks/effects (e.g. React #185), missing busy/disabled locks on async mutations.\n"
            "- Verify stale local/URL state loss, z-index stacking bugs (backdrop above modal/sidebar), mobile overflow.\n"
            "- Verify NO existing controls, fields, confirmation dialogs, or status gates were silently dropped."
        ),
    },
    "contracts_callers": {
        "id": "contracts_callers",
        "name": "Contracts & Callers Reviewer",
        "focus": "External callers, API/JSON/OpenAPI/CLI/MCP parity, composition root wiring & rebase drift",
        "checklist": (
            "- Search and read callers/consumers OUTSIDE the diff for changed public functions, classes, API routes, "
            "CLI flags, DB columns, types, and UI props.\n"
            "- Verify backend <-> frontend JSON key & status-code parity and OpenAPI/generated schema sync.\n"
            "- Verify new guards/adapters/middlewares are wired into the default composition root (not only tested in isolation).\n"
            "- Check for rebase/merge drift (accidentally dropped args, props, or fields)."
        ),
    },
    "security_isolation": {
        "id": "security_isolation",
        "name": "Security & Isolation Reviewer",
        "focus": "Auth fail-closed, injection/XSS/path traversal, secrets & multi-tenant/channel isolation",
        "checklist": (
            "- Auth/permission fail-closed, XSS/unsafe HTML/URL sanitization, SQL/command injection, path traversal, SSRF.\n"
            "- Check secret/token exposure in code, logs, or API responses.\n"
            "- Verify strict multi-tenant / per-channel / per-user isolation (no cross-scope data bleed)."
        ),
    },
    "db_concurrency": {
        "id": "db_concurrency",
        "name": "DB, Migration & Concurrency Reviewer",
        "focus": "Schema compatibility, locking, transaction atomicity, rollback & query correctness",
        "checklist": (
            "- Check schema/migration backward compatibility, default values, indexes, and parameterized SQL.\n"
            "- Verify transaction boundaries, locking/deadlock risks, idempotency, and safe rollback/error handling.\n"
            "- Check data-loss risks and strict separation of snapshot/persisted vs local-only ephemeral tables."
        ),
    },
    "infra_runtime": {
        "id": "infra_runtime",
        "name": "Infra, Runtime & Deploy Reviewer",
        "focus": "Container/service config, deploy mapping, env vars, healthchecks & graceful shutdown",
        "checklist": (
            "- Verify Dockerfile/compose/deploy scripts map every changed runtime module accurately.\n"
            "- Check env var defaults, secret handling, healthchecks, timeouts, and rollback safety.\n"
            "- Verify no host-only paths or dev-only assumptions leak into container/production configs."
        ),
    },
    "spec_architecture": {
        "id": "spec_architecture",
        "name": "Spec, Parity & Scope Reviewer",
        "focus": "Spec/plan compliance, repo invariants, feature parity & anti-scope-creep",
        "checklist": (
            "- Read spec_path/plan_path (if provided) and verify every requirement is satisfied without unintended drift.\n"
            "- Consult discovered AGENTS.md / CLAUDE.md / engineering_lessons.md for invariant violations.\n"
            "- Flag unrelated refactors, over-engineered abstractions, or edits outside declared Write Boundary."
        ),
    },
}


def _normalize_custom_role(raw: Dict[str, Any], index: int) -> Dict[str, str]:
    name = str(raw.get("name") or f"Custom Role {index}").strip()
    role_id = str(raw.get("id") or re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"role_{index}")
    focus = str(raw.get("focus") or "Task-specific blind audit").strip()
    checklist = str(raw.get("checklist") or ROLE_CATALOG["correctness_tests"]["checklist"]).strip()
    return {"id": role_id, "name": name, "focus": focus, "checklist": checklist}


def _merge_role_specs(specs: Sequence[Dict[str, str]]) -> Dict[str, str]:
    if len(specs) == 1:
        return dict(specs[0])
    merged_id = "+".join(s["id"] for s in specs)
    merged_name = " / ".join(s["name"].replace(" Reviewer", "") for s in specs) + " Reviewer"
    merged_focus = "; ".join(s["focus"] for s in specs)
    merged_checklist = "\n".join(f"[{s['name']}]\n{s['checklist']}" for s in specs)
    return {
        "id": merged_id,
        "name": merged_name,
        "focus": merged_focus,
        "checklist": merged_checklist,
    }


def select_review_roles(
    tier: str,
    risk_flags: Dict[str, bool],
    *,
    custom_roles: Optional[Sequence[Dict[str, Any]]] = None,
    max_reviewers: int = MAX_REVIEWERS_HARD_CAP,
    has_spec_or_plan: bool = False,
) -> List[Dict[str, str]]:
    """Select 1..3 dynamic review roles tailored to the diff (never exceeds hard cap of 3)."""
    cap = max(1, min(int(max_reviewers), MAX_REVIEWERS_HARD_CAP))

    if custom_roles:
        normalized = [
            _normalize_custom_role(r, idx)
            for idx, r in enumerate(custom_roles, 1)
            if isinstance(r, dict)
        ]
        if normalized:
            return normalized[:cap]

    tier_norm = str(tier or "M").upper()
    if tier_norm == "S" or cap == 1:
        return [dict(ROLE_CATALOG["combined_small"])]

    # Pick specialist surfaces in priority order based on active risk flags.
    candidates: List[Dict[str, str]] = []
    if risk_flags.get("touches_auth_or_security"):
        candidates.append(ROLE_CATALOG["security_isolation"])
    if risk_flags.get("touches_db_or_migration"):
        candidates.append(ROLE_CATALOG["db_concurrency"])
    if risk_flags.get("touches_api_or_contract"):
        candidates.append(ROLE_CATALOG["contracts_callers"])
    if risk_flags.get("touches_ui_or_frontend"):
        candidates.append(ROLE_CATALOG["ui_lifecycle_parity"])
    if risk_flags.get("touches_infra_or_deploy"):
        candidates.append(ROLE_CATALOG["infra_runtime"])
    if risk_flags.get("is_rewrite_or_parity") or has_spec_or_plan:
        candidates.append(ROLE_CATALOG["spec_architecture"])

    anchor = dict(ROLE_CATALOG["correctness_tests"])
    specialist_slots = cap - 1  # 1 or 2

    if not candidates:
        if specialist_slots == 1 or tier_norm == "M":
            return [anchor, dict(ROLE_CATALOG["contracts_callers"])]
        return [anchor, dict(ROLE_CATALOG["contracts_callers"]), dict(ROLE_CATALOG["spec_architecture"])]

    if len(candidates) <= specialist_slots:
        selected = [anchor, *[dict(c) for c in candidates]]
        # For Tier L with a single specialist surface, include contracts/spec as the 3rd role.
        if tier_norm == "L" and len(selected) < cap:
            existing_ids = {r["id"] for r in selected}
            for fallback_id in ("contracts_callers", "spec_architecture"):
                if fallback_id not in existing_ids and len(selected) < cap:
                    selected.append(dict(ROLE_CATALOG[fallback_id]))
                    existing_ids.add(fallback_id)
        return selected[:cap]

    # More triggered surfaces than specialist slots: distribute overflow into the 2 slots so nothing is dropped.
    buckets: List[List[Dict[str, str]]] = [[] for _ in range(specialist_slots)]
    for idx, spec in enumerate(candidates):
        buckets[idx % specialist_slots].append(spec)
    return [anchor, *[_merge_role_specs(b) for b in buckets if b]][:cap]


def build_manifest_diff_text(
    code_files: Sequence[Dict[str, Any]],
    diff_by_file: Dict[str, str],
    max_inline_diff_chars: int = 90000,
    max_chars_per_file: int = 20000,
) -> str:
    """Build a 100%-coverage File Manifest plus bounded inline unified diffs."""
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for f in sorted(code_files, key=lambda item: item["path"]):
        grouped[_module_prefix(f["path"])].append(f)

    lines: List[str] = ["### Complete File Manifest (100% coverage required)"]
    for prefix in sorted(grouped.keys()):
        lines.append(f"- **{prefix}**")
        for item in grouped[prefix]:
            lines.append(f"  - `{item['path']}` (+{item.get('added', 0)}/-{item.get('deleted', 0)})")
    lines.append("")

    used_chars = 0
    deferred: List[str] = []
    inline_sections: List[str] = ["### Inline Diff (bounded budget)"]
    budget = max(1000, int(max_inline_diff_chars))
    per_file = max(500, int(max_chars_per_file))

    for item in sorted(code_files, key=lambda x: x["path"]):
        path = item["path"]
        chunk = diff_by_file.get(path, "")
        if not chunk:
            inline_sections.append(f"#### {path}\n[Diff chunk unavailable — inspect directly with read_file]\n")
            continue
        truncated = False
        if len(chunk) > per_file:
            chunk = chunk[:per_file] + f"\n... [TRUNCATED at {per_file} chars; use read_file on {path} for full context]\n"
            truncated = True
        block = f"#### {path}\n```diff\n{chunk}\n```\n"
        if used_chars + len(block) > budget:
            deferred.append(path)
            continue
        inline_sections.append(block)
        used_chars += len(block)
        if truncated:
            deferred.append(f"{path} (partial inline)")

    if deferred:
        inline_sections.append("### Deferred / Large Files — Inspect Directly with `read_file`")
        for p in deferred:
            inline_sections.append(f"- `[DEFERRED — inspect directly with read_file]` `{p}`")

    return "\n".join(lines + inline_sections)


def build_role_reviewer_prompt(
    role_spec: Dict[str, str],
    expected_files: Sequence[str],
    diff_manifest_text: str,
    context: Dict[str, Any],
) -> str:
    """Build a strict read-only Blind Review prompt for one dynamic task-specific role."""
    files_list = "\n".join(f"- `{p}`" for p in expected_files)
    context_docs = ", ".join(context.get("context_docs", [])) or "none discovered"
    spec_note = context.get("spec_path") or "none"
    plan_note = context.get("plan_path") or "none"
    boundary_note = ", ".join(context.get("write_boundary") or []) or "none specified"
    risk_summary = ", ".join(k for k, v in context.get("risk_flags", {}).items() if v) or "none"

    return (
        f"You are an independent BLIND code reviewer assigned role **{role_spec['name']}** "
        f"(focus: {role_spec['focus']}). You have NO prior context from the implementer — judge strictly from code evidence.\n\n"
        f"### Audit Context\n"
        f"- Repo root: `{context['repo_root']}`\n"
        f"- Branch: `{context['branch']}` | Base: `{context['base_ref']}` | HEAD: `{context['head_sha']}`\n"
        f"- Mode: `{context['mode']}` | Tier: `{context['tier']}` | Risk flags: {risk_summary}\n"
        f"- Project guides to consult if relevant: {context_docs}\n"
        f"- Spec file: `{spec_note}` | Plan file: `{plan_note}`\n"
        f"- Declared Write Boundary: {boundary_note}\n\n"
        f"### Assigned Files (COMPLETENESS GUARANTEE: cover ALL files relevant to your role and list EVERY path you reviewed in `reviewed_files`)\n"
        f"{files_list}\n\n"
        f"### Role Checklist\n"
        f"{role_spec['checklist']}\n\n"
        f"### Strict Rules\n"
        f"1. **Evidence-first**: Every finding MUST include exact `file`, `line`, and verbatim `evidence_quote`. No guessing from names.\n"
        f"2. **Production harm test**: Every BLOCK/MAJOR finding MUST state concretely what breaks in production.\n"
        f"3. **Confidence scale**: 0 (false positive), 25 (speculative), 50 (minor/likely), 75 (real & important), "
        f"80 (verified threshold), 100 (proven with concrete evidence). Do NOT inflate weak guesses to 80+.\n"
        f"4. **Severity**: Use `BLOCK` for real bugs, broken caller/API contracts, dropped guards/parity, security flaws, "
        f"or unwired critical components. Use `MAJOR` for important risks/gaps. Use `MINOR` for low-impact issues.\n"
        f"5. **Diff-scoped (except tracing callers)**: Do not flag unrelated pre-existing bugs outside this diff.\n"
        f"6. **{READ_ONLY_AUDIT_RULE}**\n\n"
        f"{diff_manifest_text}\n\n"
        f"Return your result strictly matching the required JSON schema."
    )


def should_run_consolidator(
    raw_findings: Sequence[Dict[str, Any]],
    expected_files: Sequence[str],
    reviewed_files: Sequence[str],
    static_findings: Sequence[Dict[str, Any]],
) -> bool:
    """Return True only when adversarial cross-verification or deduplication is actually needed."""
    expected_set = {_normalize_path(p) for p in expected_files}
    reviewed_set = {_normalize_path(p) for p in reviewed_files}
    if expected_set - reviewed_set:
        return True
    if any(sf.get("severity") == "BLOCK" for sf in static_findings):
        return True
    if len(raw_findings) > 15:
        return True
    return any(
        f.get("severity") == "BLOCK" or int(f.get("confidence", 0)) >= 75
        for f in raw_findings
    )


def enforce_verdict(
    consolidated: Dict[str, Any],
    expected_files: Sequence[str],
    static_findings: Sequence[Dict[str, Any]],
    block_threshold: int = 80,
) -> Dict[str, Any]:
    """Deterministically enforce BLOCK when coverage is incomplete or blocking findings remain."""
    expected_set = {_normalize_path(p) for p in expected_files}
    reviewed_set = {_normalize_path(p) for p in consolidated.get("reviewed_files", [])}
    missed_files = sorted(expected_set - reviewed_set)

    block_findings = list(consolidated.get("block_findings", []))
    major_findings = list(consolidated.get("major_findings", []))
    minor_findings = list(consolidated.get("minor_findings", []))

    existing_keys = {
        (f.get("file"), int(f.get("line", 0)), f.get("category"), f.get("title"))
        for f in block_findings + major_findings + minor_findings
    }
    for sf in static_findings:
        key = (sf.get("file"), int(sf.get("line", 0)), sf.get("category"), sf.get("title"))
        if key in existing_keys:
            continue
        existing_keys.add(key)
        sev = sf.get("severity", "MINOR")
        if sev == "BLOCK":
            block_findings.append(sf)
        elif sev == "MAJOR":
            major_findings.append(sf)
        else:
            minor_findings.append(sf)

    all_findings = block_findings + major_findings + minor_findings
    has_blocking_finding = any(
        int(f.get("confidence", 0)) >= block_threshold for f in block_findings
    ) or any(
        int(f.get("confidence", 0)) >= 95 and bool(str(f.get("production_harm", "")).strip())
        for f in all_findings
    )

    verdict = "BLOCK" if (missed_files or has_blocking_finding) else "PASS"

    return {
        "verdict": verdict,
        "expected_files": sorted(expected_set),
        "reviewed_files": sorted(reviewed_set),
        "missed_files": missed_files,
        "block_findings": block_findings,
        "major_findings": major_findings,
        "minor_findings": minor_findings,
        "dropped_false_positives_count": int(consolidated.get("dropped_false_positives_count", 0)),
        "remediation_plan": list(consolidated.get("remediation_plan", [])),
        "summary": str(consolidated.get("summary", "")),
    }


def format_audit_markdown(result: Dict[str, Any], meta: Dict[str, Any]) -> str:
    """Render a concise Markdown audit report for artifacts or logs."""
    verdict = result["verdict"]
    expected_n = len(result["expected_files"])
    reviewed_n = len(set(result["expected_files"]) & set(result["reviewed_files"]))
    lines = [
        f"# Blind Diff Audit Report — `{meta.get('branch', 'HEAD')}`",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| **Verdict** | **{verdict}** |",
        f"| **Mode / Tier** | `{meta.get('mode', 'cumulative')}` / **Tier {meta.get('tier', '?')}** |",
        f"| **Base -> HEAD** | `{meta.get('base_ref', '?')}` -> `{meta.get('head_sha', '?')}` |",
        f"| **Roles Used** | {', '.join(meta.get('roles_used', [])) or 'none'} |",
        f"| **Code Coverage** | `{reviewed_n}/{expected_n}` files reviewed |",
        f"| **Findings** | `{len(result['block_findings'])}` BLOCK / `{len(result['major_findings'])}` MAJOR / `{len(result['minor_findings'])}` MINOR |",
        f"| **False Positives Dropped** | `{result.get('dropped_false_positives_count', 0)}` |",
        f"| **Risk Flags** | {', '.join(k for k, v in meta.get('risk_flags', {}).items() if v) or 'none'} |",
        "",
    ]
    if result.get("summary"):
        lines += ["## Summary", result["summary"], ""]
    if result["missed_files"]:
        lines += ["## Missed Files (Automatic BLOCK)", ""]
        for mf in result["missed_files"]:
            lines.append(f"- `{mf}`")
        lines.append("")
    for heading, items in (
        ("BLOCK Findings", result["block_findings"]),
        ("MAJOR Findings", result["major_findings"]),
        ("MINOR Findings", result["minor_findings"]),
    ):
        if not items:
            continue
        lines += [f"## {heading}", ""]
        for idx, f in enumerate(items, 1):
            lines.extend(
                [
                    f"### {idx}. [{f.get('confidence', 0)}] {f.get('title', 'Untitled')}",
                    f"- **Location:** `{f.get('file', '?')}:{f.get('line', 0)}` (`{f.get('category', 'general')}`)",
                    f"- **Production Harm:** {f.get('production_harm', '')}",
                    f"- **Caller Trace:** {f.get('caller_trace', '')}",
                    f"- **Evidence:** `{str(f.get('evidence_quote', ''))[:240]}`",
                    f"- **Fix Hint:** {f.get('fix_hint', '')}",
                    "",
                ]
            )
    if result.get("remediation_plan"):
        lines += ["## Remediation Plan", ""]
        for step in result["remediation_plan"]:
            lines.append(f"- {step}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# run_workflow Async Orchestration Entrypoint
# ---------------------------------------------------------------------------


async def run_audit(args_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = dict(args_dict or {})
    repo_root = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
    mode = str(cfg.get("mode") or "cumulative")
    include_uncommitted = bool(cfg.get("include_uncommitted", True))
    base_ref = str(cfg.get("base_ref") or "").strip() or None
    override_tier = str(cfg.get("tier") or "").strip().upper() or None
    if override_tier == "AUTO":
        override_tier = None
    parity_mode = bool(cfg.get("parity_mode", False))
    write_boundary = list(cfg.get("write_boundary") or [])
    custom_roles = cfg.get("roles") if isinstance(cfg.get("roles"), list) else None
    max_reviewers = int(cfg.get("max_reviewers", MAX_REVIEWERS_HARD_CAP))
    max_inline_diff_chars = int(cfg.get("max_inline_diff_chars", 90000))
    reviewer_model = str(cfg.get("reviewer_model") or "inherit")
    consolidator_model = str(cfg.get("consolidator_model") or "inherit")
    spec_path = str(cfg.get("spec_path") or "").strip()
    plan_path = str(cfg.get("plan_path") or "").strip()
    output_path = str(cfg.get("output_path") or "").strip()

    phase("Collect & Classify Diff")
    diff_info = collect_git_diff(repo_root, base_ref=base_ref, mode=mode, include_uncommitted=include_uncommitted)
    files = diff_info["files"]
    if not files:
        log("No changed files found in diff — returning PASS.")
        summary = {"verdict": "PASS", "reason": "empty_diff", "files": 0, "block_count": 0}
        print(json.dumps(summary, ensure_ascii=False))
        return summary

    risk_flags = detect_risk_flags(files, parity_mode=parity_mode)
    tier = classify_tier(files, risk_flags, mode=mode, override_tier=override_tier)
    static_findings = run_static_diff_hygiene(files, diff_info["raw_diff"], write_boundary, repo_root)
    code_files = [f for f in files if not f.get("is_generated") and not f.get("is_binary")]
    expected_code_files = [f["path"] for f in sorted(code_files, key=lambda x: x["path"])]
    context_docs = discover_project_context(repo_root)
    selected_roles = select_review_roles(
        tier,
        risk_flags,
        custom_roles=custom_roles,
        max_reviewers=max_reviewers,
        has_spec_or_plan=bool(spec_path or plan_path),
    )
    role_names = [r["name"] for r in selected_roles]

    log(
        f"Branch={diff_info['branch']} Base={diff_info['base_ref']} Mode={mode} "
        f"Tier={tier} Files={len(files)} (code={len(expected_code_files)}) Roles={len(selected_roles)} "
        f"{role_names} StaticFindings={len(static_findings)}"
    )

    if not expected_code_files:
        enforced = enforce_verdict(
            {"verdict": "PASS", "reviewed_files": [], "block_findings": [], "major_findings": [], "minor_findings": [], "dropped_false_positives_count": 0, "remediation_plan": [], "summary": "Only generated/binary files changed."},
            expected_files=[],
            static_findings=static_findings,
        )
        if output_path:
            out_p = Path(output_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(format_audit_markdown(enforced, {"branch": diff_info["branch"], "mode": mode, "tier": tier, "base_ref": diff_info["base_ref"], "head_sha": diff_info["head_sha"], "risk_flags": risk_flags, "roles_used": []}), encoding="utf-8")
        print(json.dumps({"verdict": enforced["verdict"], "tier": tier, "roles_used": [], "block_count": len(enforced["block_findings"]), "output_path": output_path}, ensure_ascii=False))
        return enforced

    ctx = {
        "repo_root": str(repo_root),
        "branch": diff_info["branch"],
        "base_ref": diff_info["base_ref"],
        "head_sha": diff_info["head_sha"],
        "mode": mode,
        "tier": tier,
        "risk_flags": risk_flags,
        "context_docs": context_docs,
        "spec_path": spec_path,
        "plan_path": plan_path,
        "write_boundary": write_boundary,
    }
    diff_manifest_text = build_manifest_diff_text(
        code_files,
        diff_info["diff_by_file"],
        max_inline_diff_chars=max_inline_diff_chars,
    )

    phase("Blind Parallel Role Audit")
    log(f"Dispatching {len(selected_roles)} dynamic blind reviewer agent(s) (hard cap <= {MAX_REVIEWERS_HARD_CAP})...")
    reviewer_results = await parallel(
        selected_roles,
        lambda role_spec: agent(
            build_role_reviewer_prompt(role_spec, expected_code_files, diff_manifest_text, ctx),
            schema=REVIEWER_SCHEMA,
            role=f"Audit: {role_spec['name']}",
            model=reviewer_model,
        ),
    )

    all_reviewed: List[str] = []
    raw_findings: List[Dict[str, Any]] = []
    for res in reviewer_results:
        all_reviewed.extend(res.get("reviewed_files", []))
        raw_findings.extend(res.get("findings", []))

    needs_consolidator = should_run_consolidator(
        raw_findings,
        expected_code_files,
        all_reviewed,
        static_findings,
    )

    phase("Consolidate & Adversarial Cross-Verify")
    if needs_consolidator:
        consolidator_prompt = (
            "You are the independent CONSOLIDATOR & ADVERSARIAL VERIFIER for a blind multi-role diff audit.\n\n"
            f"- Repo root: `{repo_root}`\n"
            f"- Roles run ({len(role_names)}): {json.dumps(role_names)}\n"
            f"- Expected code files ({len(expected_code_files)}): {json.dumps(expected_code_files)}\n"
            f"- Reviewed files union ({len(set(all_reviewed))}): {json.dumps(sorted(set(all_reviewed)))}\n"
            f"- Static deterministic findings: {json.dumps(static_findings, ensure_ascii=False)}\n"
            f"- Raw reviewer findings ({len(raw_findings)}): {json.dumps(raw_findings, ensure_ascii=False)}\n\n"
            "Your job:\n"
            "1. Independently READ the actual source files (using read_file / grep) to verify every candidate BLOCK finding "
            "and every finding with confidence >= 75. Drop clear false positives (do NOT drop real bugs).\n"
            "2. Deduplicate findings referring to the same root cause; boost confidence by +5 when 2+ reviewers agree (cap 100).\n"
            "3. Ensure `reviewed_files` contains only files genuinely covered by the reviewers.\n"
            "4. Sort into `block_findings`, `major_findings`, `minor_findings`.\n"
            "5. If any BLOCK finding remains or any expected file was missed, set `verdict` to `BLOCK` and write a "
            "concrete `remediation_plan` (including which regression test to add for each BLOCK).\n"
            f"6. {READ_ONLY_AUDIT_RULE}\n"
            "Return strictly matching the JSON schema."
        )
        consolidated = await agent(
            consolidator_prompt,
            schema=CONSOLIDATOR_SCHEMA,
            role="Audit Consolidator",
            model=consolidator_model,
        )
    else:
        log("Consolidator skipped (0 BLOCK, 0 confidence>=75, 100% coverage, <=15 findings).")
        consolidated = {
            "verdict": "PASS",
            "reviewed_files": sorted(set(all_reviewed)),
            "block_findings": [f for f in raw_findings if f.get("severity") == "BLOCK"],
            "major_findings": [f for f in raw_findings if f.get("severity") == "MAJOR"],
            "minor_findings": [f for f in raw_findings if f.get("severity") == "MINOR"],
            "dropped_false_positives_count": 0,
            "remediation_plan": [],
            "summary": "On-demand consolidator skipped (clean pass across dynamic role reviewers).",
        }

    phase("Enforce Verdict & Emit Report")
    enforced = enforce_verdict(consolidated, expected_code_files, static_findings)
    meta = {
        "branch": diff_info["branch"],
        "mode": mode,
        "tier": tier,
        "base_ref": diff_info["base_ref"],
        "head_sha": diff_info["head_sha"],
        "risk_flags": risk_flags,
        "roles_used": role_names,
    }
    if output_path:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(format_audit_markdown(enforced, meta), encoding="utf-8")

    compact_summary = {
        "verdict": enforced["verdict"],
        "tier": tier,
        "mode": mode,
        "roles_used": role_names,
        "consolidator_ran": needs_consolidator,
        "base_ref": diff_info["base_ref"],
        "head_sha": diff_info["head_sha"],
        "coverage": f"{len(set(enforced['expected_files']) & set(enforced['reviewed_files']))}/{len(enforced['expected_files'])}",
        "missed_files": enforced["missed_files"],
        "block_count": len(enforced["block_findings"]),
        "major_count": len(enforced["major_findings"]),
        "minor_count": len(enforced["minor_findings"]),
        "block_findings": [
            {
                "file": f.get("file"),
                "line": f.get("line"),
                "confidence": f.get("confidence"),
                "category": f.get("category"),
                "title": f.get("title"),
                "fix_hint": f.get("fix_hint"),
            }
            for f in enforced["block_findings"]
        ],
        "output_path": output_path,
    }
    log(f"FINAL VERDICT: {enforced['verdict']} (BLOCK={compact_summary['block_count']}, MAJOR={compact_summary['major_count']}, missed={len(enforced['missed_files'])})")
    print(json.dumps(compact_summary, ensure_ascii=False))
    return compact_summary


await run_audit(args)
