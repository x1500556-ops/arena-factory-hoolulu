import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def mcp_session(messages: list[dict]) -> list[dict]:
    payload = "".join(json.dumps(m) + "\n" for m in messages)
    proc = subprocess.run(
        [sys.executable, "-m", "factory", "mcp"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=120,
    )
    replies = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            replies.append(json.loads(line))
    return replies


def test_mcp_handshake_and_tools_list():
    replies = mcp_session([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ])
    assert replies[0]["result"]["serverInfo"]["name"] == "arena-factory-hoolulu"
    assert replies[0]["result"]["protocolVersion"]
    tool_names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert "comms_send" not in tool_names  # no send tools, by design
    assert {"dag_run", "rag_query", "gitintel_scan", "gitmri_verdict", "gitdiagram_generate"} <= tool_names


def test_mcp_tools_call_rag():
    replies = mcp_session([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "rag_query", "arguments": {"query": "ping policy", "k": 2}}},
    ])
    call = replies[1]["result"]
    assert call["isError"] is False
    payload = json.loads(call["content"][0]["text"])
    assert payload["hits"], "rag_query over MCP should return cited hits"


def test_mcp_unknown_tool_is_error_not_crash():
    replies = mcp_session([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "comms_send", "arguments": {}}},
    ])
    call = replies[1]["result"]
    assert call["isError"] is True
    assert "unknown tool" in call["content"][0]["text"]
