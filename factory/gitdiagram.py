"""X-PERT / GitDiagram — a Mermaid map of how a repo actually connects.

GitDiagram's pitch: a picture of the codebase's real structure. This
extracts the import graph (.py via `ast`, .js/.ts via regex) between files,
resolves it to tracked files, and emits a Mermaid `graph LR` you can paste
into any Markdown viewer — plus the raw nodes/edges for tooling.

    python -m factory gitdiagram <path-or-url> [--max-edges N]
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

from factory.gitintel import resolve_target

_JS_IMPORT = re.compile(
    r"""(?:import\s+(?:[^'"]*?\s+from\s+)?|export\s+[^'"]*?\s+from\s+|require\()\s*['"]([^'"]+)['"]"""
)
_JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
_PY_SUFFIXES = {".py"}
_SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "dist", "build", ".next"}


def _tracked(repo: Path) -> list[str]:
    proc = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True, timeout=60)
    return [l for l in proc.stdout.splitlines() if l.strip()]


def _file_index(files: list[str]) -> dict[str, str]:
    index: dict[str, str] = {}
    for f in files:
        index[f] = f
        index.setdefault(f.rsplit(".", 1)[0], f)  # strip suffix
        index.setdefault(f[: -len(Path(f).suffix)], f)
    return index


def _resolve_js(spec: str, from_file: str, index: dict[str, str], all_files: list[str]) -> str | None:
    if not spec.startswith("."):
        return None  # external package — not a repo edge
    base = (Path(from_file).parent / spec).as_posix()
    norm = Path(base).as_posix()
    parts = []
    for part in norm.split("/"):
        if part == ".":
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    candidate = "/".join(parts)
    direct = index.get(candidate)
    if direct:
        return direct
    for suffix in sorted(_JS_SUFFIXES | {".json"}):
        hit = index.get(candidate + suffix)
        if hit:
            return hit
    for suffix in sorted(_JS_SUFFIXES):
        hit = index.get(f"{candidate}/index{suffix}")
        if hit:
            return hit
    return None


def _resolve_py(module: str, from_file: str, index: dict[str, str], all_files: list[str]) -> str | None:
    candidate = module.replace(".", "/")
    if candidate in index:
        return index[candidate]
    init_hit = index.get(f"{candidate}/__init__")
    if init_hit:
        return init_hit
    # package-relative: from . import x  ->  heuristic on sibling files
    return None


def build_graph(target: str, max_edges: int = 120) -> dict:
    repo = resolve_target(target)
    files = [f for f in _tracked(repo) if not any(p in _SKIP_DIRS for p in Path(f).parts)]
    index = _file_index(files)
    nodes: set[str] = set()
    edges: list[tuple[str, str]] = []

    for rel in files:
        suffix = Path(rel).suffix.lower()
        path = repo / rel
        try:
            if path.stat().st_size > 512_000:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        deps: set[str] = set()
        if suffix in _PY_SUFFIXES:
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    deps.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    deps.add(node.module)
            for dep in deps:
                resolved = _resolve_py(dep, rel, index, files)
                if resolved and resolved != rel:
                    edges.append((rel, resolved))
                    nodes.update((rel, resolved))
        elif suffix in _JS_SUFFIXES:
            for match in _JS_IMPORT.finditer(text):
                resolved = _resolve_js(match.group(1), rel, index, files)
                if resolved and resolved != rel:
                    edges.append((rel, resolved))
                    nodes.update((rel, resolved))

    # dedupe + cap
    seen: set[tuple[str, str]] = set()
    unique_edges = []
    for edge in edges:
        if edge not in seen:
            seen.add(edge)
            unique_edges.append(edge)
        if len(unique_edges) >= max_edges:
            break

    return {
        "target": target,
        "nodes": sorted(nodes),
        "edges": [{"from": a, "to": b} for a, b in unique_edges],
        "truncated": len(seen) > max_edges,
        "mermaid": _mermaid(sorted(nodes), unique_edges),
    }


def _node_id(path: str) -> str:
    return "n" + re.sub(r"[^A-Za-z0-9]", "_", path)


def _mermaid(nodes: list[str], edges: list[tuple[str, str]]) -> str:
    lines = ["graph LR"]
    for path in nodes:
        label = path if len(path) <= 42 else "…" + path[-41:]
        lines.append(f'  {_node_id(path)}["{label}"]')
    for a, b in edges:
        lines.append(f"  {_node_id(a)} --> {_node_id(b)}")
    if len(lines) == 1:
        lines.append("  empty[\"no internal imports resolved\"]")
    return "\n".join(lines)
