import json

import pytest

from factory.dag import (
    DagCycleError,
    DagError,
    DagRunner,
    nodes_from_spec,
    topo_sort,
)


def spec():
    return {
        "nodes": [
            {"id": "a", "action": "echo", "args": {"v": 1}},
            {"id": "b", "action": "echo", "args": {"v": 2}, "deps": ["a"]},
            {"id": "c", "action": "echo", "args": {"v": 3}, "deps": ["a"]},
            {"id": "d", "action": "echo", "args": {"v": 4}, "deps": ["b", "c"]},
        ]
    }


def test_topo_sort_respects_dependencies():
    order = topo_sort(nodes_from_spec(spec()))
    assert order.index("a") < order.index("b") < order.index("d")
    assert order.index("a") < order.index("c") < order.index("d")


def test_cycle_detection_reports_cycle():
    nodes = nodes_from_spec(
        {
            "nodes": [
                {"id": "x", "action": "echo", "deps": ["z"]},
                {"id": "y", "action": "echo", "deps": ["x"]},
                {"id": "z", "action": "echo", "deps": ["y"]},
            ]
        }
    )
    with pytest.raises(DagCycleError):
        topo_sort(nodes)


def test_unknown_dependency_rejected():
    with pytest.raises(DagError):
        nodes_from_spec({"nodes": [{"id": "x", "action": "echo", "deps": ["nope"]}]})


def test_runner_executes_and_propagates_context():
    from factory.dag import register_action

    @register_action("test.echo")
    def _echo(args, ctx):
        return {"v": args.get("v"), "upstream": dict(ctx.get("deps", {}))}

    nodes = nodes_from_spec(
        {
            "nodes": [
                {"id": "a", "action": "test.echo", "args": {"v": 1}},
                {"id": "b", "action": "test.echo", "args": {"v": 2}, "deps": ["a"]},
            ]
        }
    )
    report = DagRunner().run(nodes)
    assert report.ok
    outputs = report.outputs()
    assert outputs["a"]["v"] == 1
    assert outputs["b"]["upstream"]["a"]["v"] == 1


def test_runner_skips_downstream_on_failure():
    from factory.dag import register_action

    @register_action("test.boom")
    def _boom(args, ctx):
        raise RuntimeError("kapow")

    @register_action("test.after")
    def _after(args, ctx):
        return "should not run"

    nodes = nodes_from_spec(
        {
            "nodes": [
                {"id": "a", "action": "test.boom"},
                {"id": "b", "action": "test.after", "deps": ["a"]},
            ]
        }
    )
    report = DagRunner().run(nodes)
    assert not report.ok
    statuses = {r.node_id: r.status for r in report.results}
    assert statuses == {"a": "failed", "b": "skipped"}


def test_builtin_actions_registered():
    from factory.dag import registered_actions

    for name in ("rag.query", "gitintel.scan", "gitmri.verdict", "ocr.scan"):
        assert name in registered_actions()


def test_builtin_dag_spec_end_to_end(tmp_path):
    spec_path = tmp_path / "dag.json"
    spec_path.write_text(json.dumps({"nodes": [{"id": "q", "action": "rag.query", "args": {"query": "ping policy", "k": 2}}]}))
    from factory.dag import DagRunner, load_spec

    report = DagRunner().run(load_spec(str(spec_path)))
    assert report.ok
    assert report.outputs()["q"]["hits"], "rag.query should return corpus hits"
