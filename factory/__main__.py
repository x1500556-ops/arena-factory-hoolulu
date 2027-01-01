from __future__ import annotations

import argparse
import json
import os


def main() -> None:
    parser = argparse.ArgumentParser(prog="factory", description="Arena Factory Hoolulu")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tick", help="Run one pipeline cycle")
    sub.add_parser("status", help="Print factory snapshot KPIs")

    serve = sub.add_parser("serve", help="Start the command center")
    serve.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))

    intel = sub.add_parser("gitintel", help="Meta git intelligence scan + DFY monitoring brief")
    intel.add_argument("target", help="Local path or git URL")
    intel.add_argument("--out", default=None, help="Output directory for the .md and .json reports")

    mri = sub.add_parser("mri", help="GIT-MRI — the final say: MRI-PASS / MRI-REVIEW / MRI-FAIL")
    mri.add_argument("target", help="Local path or git URL")
    mri.add_argument("--run-tests", action="store_true", help="Also execute the target repo's test suite")
    mri.add_argument("--json", action="store_true", help="Emit JSON instead of text")

    ocr = sub.add_parser("ocr", help="OCR scanning (tesseract if present, sidecar/offline fallback)")
    ocr.add_argument("paths", nargs="*", help="Image files to scan")
    ocr.add_argument("--inbox", default=None, help="Directory of scans to process")
    ocr.add_argument("--outbox", default=None, help="Directory to write <stem>.ocr.json files")

    rag = sub.add_parser("rag", help="Local cited retrieval over the factory corpus (or --root a vault)")
    rag.add_argument("query")
    rag.add_argument("-k", type=int, default=4)
    rag.add_argument("--root", default=None, help="Alternate corpus root, e.g. an Obsidian vault")

    vault = sub.add_parser("vault", help="VAULT-INTEL — meta intelligence for an Obsidian vault")
    vault.add_argument("path", help="Path to the vault (folder of markdown notes)")
    vault.add_argument("--out", default=None, help="Output directory for the .md and .json reports")

    gmcp = sub.add_parser("gitmcp", help="X-IST/GitMCP: list/get repo docs, or an llms.txt digest")
    gmcp.add_argument("target")
    gmcp.add_argument("--get", default=None, help="Doc path to print instead of listing")
    gmcp.add_argument("--llms-txt", action="store_true", help="Print an llms.txt-style index")

    gres = sub.add_parser("gitreverse", help="X-ACTLY/GitReverse: explain a repo backwards from commits")
    gres.add_argument("target")

    ging = sub.add_parser("gitingest", help="X-EDUS/GitIngest: one prompt-ready digest of a repo")
    ging.add_argument("target")
    ging.add_argument("--max-bytes", type=int, default=600_000)

    gdia = sub.add_parser("gitdiagram", help="X-PERT/GitDiagram: Mermaid import graph of a repo")
    gdia.add_argument("target")
    gdia.add_argument("--max-edges", type=int, default=120)
    gdia.add_argument("--mermaid", action="store_true", help="Print only the Mermaid block")

    sub.add_parser("mcp", help="Run the MCP stdio server (SPINE808 tool handshake for external clients)")

    dag = sub.add_parser("dag", help="Run a DAG spec (JSON) in topological order")
    dag.add_argument("spec", help="Path to the DAG spec JSON")
    dag.add_argument("--context", default=None, help="Optional JSON object injected as context")

    args = parser.parse_args()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)
        return

    if args.cmd == "gitintel":
        from factory.gitintel import scan_repo, write_report

        report = scan_repo(args.target)
        md_path, json_path = write_report(report, args.out)
        print(json.dumps({"health_score": report.health_score, "markdown": str(md_path), "json": str(json_path)}, indent=2))
        return

    if args.cmd == "mri":
        from factory.gitmri import diagnose, main_json, render_text

        verdict = diagnose(args.target, run_tests=args.run_tests)
        print(main_json(verdict) if args.json else render_text(verdict))
        raise SystemExit(verdict.exit_code())

    if args.cmd == "ocr":
        from factory.ocr import scan_image, scan_inbox

        if args.inbox:
            results = scan_inbox(args.inbox, args.outbox or os.path.join(args.inbox, "outbox"))
            print(json.dumps([r.as_dict() for r in results], indent=2))
            return
        if not args.paths:
            parser.error("ocr needs image paths, or --inbox DIR")
        print(json.dumps([scan_image(p).as_dict() for p in args.paths], indent=2))
        return

    if args.cmd == "rag":
        from pathlib import Path

        from factory.rag import answer

        print(json.dumps(answer(args.query, k=args.k, root=Path(args.root) if args.root else None), indent=2))
        return

    if args.cmd == "vault":
        from factory.vault import scan_vault, write_report

        report = scan_vault(args.path)
        md_path, json_path = write_report(report, args.out)
        print(json.dumps({"health_score": report.health_score, "notes": report.notes,
                          "markdown": str(md_path), "json": str(json_path)}, indent=2))
        return

    if args.cmd == "gitmcp":
        from factory.gitmcp import get_doc, list_docs, llms_txt

        if args.llms_txt:
            print(llms_txt(args.target))
        elif args.get:
            print(get_doc(args.target, args.get)["text"])
        else:
            print(json.dumps(list_docs(args.target), indent=2))
        return

    if args.cmd == "gitreverse":
        from factory.gitreverse import render_text, reverse_explain

        print(render_text(reverse_explain(args.target)))
        return

    if args.cmd == "gitingest":
        from factory.gitingest import digest

        result = digest(args.target, max_bytes=args.max_bytes)
        print(result["digest"])
        print(f"\n[files_indexed={result['files_indexed']} files_included={result['files_included']} bytes={result['bytes']}]")
        return

    if args.cmd == "gitdiagram":
        from factory.gitdiagram import build_graph

        result = build_graph(args.target, max_edges=args.max_edges)
        print(result["mermaid"] if args.mermaid else json.dumps(result, indent=2))
        return

    if args.cmd == "mcp":
        from factory.mcp_server import main as mcp_main

        mcp_main()
        return

    if args.cmd == "dag":
        from factory.dag import DagRunner, load_spec

        context = json.loads(args.context) if args.context else None
        report = DagRunner().run(load_spec(args.spec), context)
        print(json.dumps(report.as_dict(), indent=2, default=str))
        raise SystemExit(0 if report.ok else 1)

    from factory.brain import FactoryBrain

    brain = FactoryBrain()
    if args.cmd == "tick":
        print(json.dumps(brain.tick(), indent=2, default=str))
    elif args.cmd == "status":
        snap = brain.snapshot()
        print(json.dumps({"kpis": snap["kpis"], "open_pings": snap["open_pings"]}, indent=2, default=str))


if __name__ == "__main__":
    main()
