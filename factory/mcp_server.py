"""MCP stdio server — the handshake between SPINE808 and external clients.

Implements the Model Context Protocol handshake over stdio, newline-
delimited JSON-RPC 2.0: initialize -> tools/list -> tools/call. This is the
shim docs/ARCHITECTURE.md promised: the tested CLI contracts become MCP
tools without inventing a second code path.

    python -m factory mcp          # blocks; speaks MCP on stdin/stdout

Register in an MCP client (e.g. x-it) as:
    {"command": "<factory-venv>/bin/python", "args": ["-m", "factory", "mcp"]}

Every tool here is local, offline, and read/compute-only except dag.run
(which executes whatever its JSON spec says — same power as the CLI).
Comms/send tools do not exist in this server, on purpose.
"""

from __future__ import annotations

import json
import sys
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "arena-factory-hoolulu", "version": "1.0.0"}


def _schema(required: list[str], props: dict[str, Any]) -> dict:
    return {"type": "object", "required": required, "properties": props}


_STR = {"type": "string"}
_INT = {"type": "integer"}
_BOOL = {"type": "boolean"}

TOOLS = [
    {"name": "gitintel_scan", "description": "Meta git intelligence scan of a repo. Returns health score, hygiene, findings.",
     "inputSchema": _schema(["target"], {"target": _STR})},
    {"name": "gitmri_verdict", "description": "GIT-MRI final-say verdict: MRI-PASS/REVIEW/FAIL.",
     "inputSchema": _schema(["target"], {"target": _STR, "run_tests": _BOOL})},
    {"name": "vault_scan", "description": "VAULT-INTEL scan of an Obsidian vault: notes, links, hubs, orphans, health.",
     "inputSchema": _schema(["path"], {"path": _STR})},
    {"name": "rag_query", "description": "Offline cited retrieval over the factory corpus (or a vault via root).",
     "inputSchema": _schema(["query"], {"query": _STR, "k": _INT, "root": _STR})},
    {"name": "gitmcp_list_docs", "description": "X-IST/GitMCP: list documentation files in a repo.",
     "inputSchema": _schema(["target"], {"target": _STR})},
    {"name": "gitmcp_get_doc", "description": "X-IST/GitMCP: read one documentation file from a repo (path-jailed).",
     "inputSchema": _schema(["target", "path"], {"target": _STR, "path": _STR})},
    {"name": "gitreverse_explain", "description": "X-ACTLY/GitReverse: explain a repo backwards from its commits.",
     "inputSchema": _schema(["target"], {"target": _STR})},
    {"name": "gitingest_digest", "description": "X-EDUS/GitIngest: prompt-ready tree + file digest of a repo.",
     "inputSchema": _schema(["target"], {"target": _STR, "max_bytes": _INT})},
    {"name": "gitdiagram_generate", "description": "X-PERT/GitDiagram: Mermaid import graph of a repo.",
     "inputSchema": _schema(["target"], {"target": _STR, "max_edges": _INT})},
    {"name": "dag_run", "description": "PINCHY: execute a DAG spec (JSON file path) with topological ordering.",
     "inputSchema": _schema(["spec"], {"spec": _STR})},
]


def _call(name: str, args: dict[str, Any]) -> Any:
    from pathlib import Path

    if name == "gitintel_scan":
        from factory.gitintel import scan_repo

        return scan_repo(str(args["target"])).as_dict()
    if name == "gitmri_verdict":
        from factory.gitmri import diagnose

        return diagnose(str(args["target"]), run_tests=bool(args.get("run_tests", False))).as_dict()
    if name == "vault_scan":
        from factory.vault import scan_vault

        return scan_vault(str(args["path"])).as_dict()
    if name == "rag_query":
        from factory.rag import answer

        root = Path(args["root"]) if args.get("root") else None
        return answer(str(args["query"]), k=int(args.get("k", 4)), root=root)
    if name == "gitmcp_list_docs":
        from factory.gitmcp import list_docs

        return list_docs(str(args["target"]))
    if name == "gitmcp_get_doc":
        from factory.gitmcp import get_doc

        return get_doc(str(args["target"]), str(args["path"]))
    if name == "gitreverse_explain":
        from factory.gitreverse import reverse_explain

        return reverse_explain(str(args["target"]))
    if name == "gitingest_digest":
        from factory.gitingest import digest

        result = digest(str(args["target"]), max_bytes=int(args.get("max_bytes", 150_000)))
        result["digest"] = result["digest"][:150_000]
        return result
    if name == "gitdiagram_generate":
        from factory.gitdiagram import build_graph

        return build_graph(str(args["target"]), max_edges=int(args.get("max_edges", 120)))
    if name == "dag_run":
        from factory.dag import DagRunner, load_spec

        return DagRunner().run(load_spec(str(args["spec"]))).as_dict()
    raise ValueError(f"unknown tool: {name}")


def _result(id_: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method", "")
    id_ = request.get("id")
    params = request.get("params") or {}

    if method.startswith("notifications/"):
        return None  # client acknowledgments carry no id and expect no reply
    if method == "initialize":
        return _result(id_, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method == "ping":
        return _result(id_, {})
    if method == "tools/list":
        return _result(id_, {"tools": TOOLS})
    if method == "tools/call":
        name = str(params.get("name", ""))
        arguments = params.get("arguments") or {}
        try:
            payload = _call(name, arguments)
        except Exception as exc:
            return _result(id_, {
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                "isError": True,
            })
        return _result(id_, {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, default=str)}],
            "isError": False,
        })
    return _error(id_, -32601, f"method not found: {method}")


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps(_error(None, -32700, "parse error")), flush=True)
            continue
        response = handle(request)
        if response is not None:
            print(json.dumps(response, default=str), flush=True)


if __name__ == "__main__":
    main()
