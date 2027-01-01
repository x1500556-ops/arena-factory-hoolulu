"""DAG reasoning — dependency-graph execution for factory pipelines.

The factory pipeline (Discover -> ... -> Retain) is already a straight line.
Real work is a graph: qualify -> {score, recommend} -> pitch -> close ->
verify -> deliver -> retain. This module is the small, dependency-free DAG
runner used to express that graph, detect cycles, run nodes in topological
order, and feed results into RAG answers and git intelligence reports.

A DAG spec is plain JSON so it can live in the repo, be diffed, and be
reviewed:

    {
      "nodes": [
        {"id": "scan",  "action": "gitintel.scan", "args": {"target": "."}},
        {"id": "mri",   "action": "gitmri.verdict", "args": {"target": "."}, "deps": ["scan"]},
        {"id": "brief", "action": "rag.query", "args": {"query": "monitoring brief"}, "deps": ["mri"]}
      ]
    }
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence


class DagError(Exception):
    """Base class for DAG failures."""


class DagCycleError(DagError):
    def __init__(self, cycle: Sequence[str]):
        self.cycle = list(cycle)
        super().__init__(f"dependency cycle detected: {' -> '.join(self.cycle)}")


class UnknownNodeError(DagError):
    pass


class UnknownActionError(DagError):
    pass


@dataclass(frozen=True)
class DagNode:
    id: str
    action: str
    deps: tuple[str, ...] = ()
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class NodeResult:
    node_id: str
    status: str  # ok | failed | skipped
    output: Any = None
    error: str = ""
    duration_ms: int = 0

    def as_dict(self) -> dict:
        return {
            "node_id": self.node_id,
            "status": self.status,
            "output": self.output,
            "error": self.error,
            "duration_ms": self.duration_ms,
        }


@dataclass
class DagReport:
    ok: bool
    order: list[str]
    results: list[NodeResult]

    def as_dict(self) -> dict:
        return {"ok": self.ok, "order": self.order, "results": [r.as_dict() for r in self.results]}

    def outputs(self) -> dict[str, Any]:
        return {r.node_id: r.output for r in self.results}


ActionFn = Callable[[dict[str, Any], dict[str, Any]], Any]  # (args, context) -> output

_ACTIONS: dict[str, ActionFn] = {}
_BUILTINS_LOADED = False


def register_action(name: str) -> Callable[[ActionFn], ActionFn]:
    def decorator(fn: ActionFn) -> ActionFn:
        _ACTIONS[name] = fn
        return fn

    return decorator


def registered_actions() -> list[str]:
    _ensure_builtin_actions()
    return sorted(_ACTIONS)


def nodes_from_spec(spec: dict) -> list[DagNode]:
    raw_nodes = spec.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise DagError("spec must contain a non-empty 'nodes' list")
    nodes: list[DagNode] = []
    seen: set[str] = set()
    for raw in raw_nodes:
        try:
            node_id = str(raw["id"]).strip()
            action = str(raw["action"]).strip()
        except KeyError as exc:
            raise DagError(f"every node needs 'id' and 'action' ({exc})") from exc
        if not node_id or not action:
            raise DagError("node 'id' and 'action' must be non-empty")
        if node_id in seen:
            raise DagError(f"duplicate node id: {node_id}")
        seen.add(node_id)
        deps = tuple(str(d) for d in raw.get("deps", []))
        args = raw.get("args", {}) or {}
        if not isinstance(args, dict):
            raise DagError(f"node {node_id}: 'args' must be an object")
        nodes.append(DagNode(id=node_id, action=action, deps=deps, args=args))
    for node in nodes:
        for dep in node.deps:
            if dep not in seen:
                raise UnknownNodeError(f"node {node.id} depends on unknown node {dep!r}")
    return nodes


def load_spec(path: str) -> list[DagNode]:
    with open(path, "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    return nodes_from_spec(spec)


def topo_sort(nodes: Sequence[DagNode]) -> list[str]:
    """Kahn's algorithm. Raises DagCycleError with the offending cycle."""
    ids = [n.id for n in nodes]
    deps: dict[str, set[str]] = {n.id: set(n.deps) for n in nodes}
    dependents: dict[str, set[str]] = {n.id: set() for n in nodes}
    for n in nodes:
        for dep in n.deps:
            dependents[dep].add(n.id)

    ready = sorted([n.id for n in nodes if not deps[n.id]])
    order: list[str] = []
    while ready:
        current = ready.pop(0)
        order.append(current)
        for dependent in sorted(dependents[current]):
            deps[dependent].discard(current)
            if not deps[dependent]:
                ready.append(dependent)
        ready.sort()

    if len(order) != len(ids):
        remaining = [n for n in ids if n not in order]
        raise DagCycleError(_find_cycle(nodes, remaining))
    return order


def _find_cycle(nodes: Sequence[DagNode], candidates: Iterable[str]) -> list[str]:
    graph = {n.id: list(n.deps) for n in nodes}
    remaining = set(candidates)
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in graph}
    stack: list[str] = []

    def visit(node_id: str):
        color[node_id] = GRAY
        stack.append(node_id)
        for dep in graph.get(node_id, []):
            if dep not in graph:
                continue
            if color[dep] == WHITE:
                result = visit(dep)
                if result:
                    return result
            elif color[dep] == GRAY:
                start = stack.index(dep)
                return stack[start:] + [dep]
        stack.pop()
        color[node_id] = BLACK
        return None

    for candidate in sorted(remaining):
        if color[candidate] == WHITE:
            found = visit(candidate)
            if found:
                return found
    return sorted(remaining) + [sorted(remaining)[0]] if remaining else []


class DagRunner:
    def __init__(self, actions: Mapping[str, ActionFn] | None = None):
        _ensure_builtin_actions()
        self.actions = dict(_ACTIONS if actions is None else actions)

    def run(self, nodes: Sequence[DagNode], context: dict[str, Any] | None = None) -> DagReport:
        order = topo_sort(nodes)
        by_id = {n.id: n for n in nodes}
        ctx: dict[str, Any] = dict(context or {})
        results: list[NodeResult] = []
        ok = True
        for node_id in order:
            node = by_id[node_id]
            failed_deps = [d for d in node.deps if _result_status(results, d) != "ok"]
            if failed_deps:
                results.append(NodeResult(node_id, "skipped", error=f"upstream failed: {', '.join(failed_deps)}"))
                ok = False
                continue
            action = self.actions.get(node.action)
            if action is None:
                results.append(NodeResult(node_id, "failed", error=f"unknown action: {node.action}"))
                ok = False
                continue
            # Upstream outputs are visible to downstream nodes under ctx["deps"].
            ctx["deps"] = {r.node_id: r.output for r in results if r.status == "ok"}
            started = time.monotonic()
            try:
                output = action(node.args, ctx)
                duration = int((time.monotonic() - started) * 1000)
                results.append(NodeResult(node_id, "ok", output=output, duration_ms=duration))
                ctx.setdefault("outputs", {})[node_id] = output
            except Exception as exc:  # node failure must not kill the whole run silently
                duration = int((time.monotonic() - started) * 1000)
                results.append(NodeResult(node_id, "failed", error=f"{type(exc).__name__}: {exc}", duration_ms=duration))
                ok = False
        return DagReport(ok=ok, order=order, results=results)


def _result_status(results: Sequence[NodeResult], node_id: str) -> str:
    for result in results:
        if result.node_id == node_id:
            return result.status
    return "failed"


def _ensure_builtin_actions() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    _BUILTINS_LOADED = True

    @register_action("rag.query")
    def _rag_query(args: dict[str, Any], _ctx: dict[str, Any]) -> Any:
        from factory.rag import answer

        return answer(str(args.get("query", "")), k=int(args.get("k", 4)))

    @register_action("gitintel.scan")
    def _gitintel_scan(args: dict[str, Any], _ctx: dict[str, Any]) -> Any:
        from factory.gitintel import scan_repo

        return scan_repo(str(args.get("target", "."))).as_dict()

    @register_action("gitmri.verdict")
    def _gitmri_verdict(args: dict[str, Any], _ctx: dict[str, Any]) -> Any:
        from factory.gitmri import diagnose

        return diagnose(str(args.get("target", "."))).as_dict()

    @register_action("ocr.scan")
    def _ocr_scan(args: dict[str, Any], _ctx: dict[str, Any]) -> Any:
        from pathlib import Path

        from factory.ocr import scan_image

        return scan_image(Path(str(args.get("path", "")))).as_dict()
