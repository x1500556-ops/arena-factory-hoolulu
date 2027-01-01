# Monorepo layout — arena-factory-hoolulu

One repository, one product: the Arena Factory. The Python factory is the
control plane; the X-series apps are the workbench and client-facing
surfaces.

```
arena-factory-hoolulu/
├── app/                  FastAPI command center (http://localhost:8080)
├── core/                 FROZEN_CONTRACT.json — escalation/ping policy (frozen)
│                         + SPINE808.json — Frozen Superagent Core manifest
├── factory/              Python engine: agents, brain, catalog, db, escalation
│   ├── dag.py            DAG reasoning runner (topo order, cycle detection)
│   ├── rag.py            Offline cited RAG (TF-IDF + cosine, [n] citations)
│   ├── gitintel.py       Meta git intelligence → DFY monitoring brief
│   ├── gitmri.py         GIT-MRI — final-say verdict: PASS / REVIEW / FAIL
│   ├── ocr.py            OCR inbox → outbox (tesseract, or sidecar fallback)
│   ├── gitmcp.py/gitreverse.py/gitingest.py/gitdiagram.py   X-series git-clone roles
│   └── mcp_server.py     MCP stdio server — SPINE808 handshake for external clients
├── adapters/             MCP IO adapter contracts for external MCP servers (placeholders, unverified)
├── apps/
│   ├── x-it/             X-IT — Personal AI Computer Assistant (Next.js, v3.0.0)
│   ├── x-ist/            x ist — opportunity pipeline dashboard (static)
│   └── x-actly/          x actly — retention tracker (static)
├── LICENSE               MIT (operator decision, 2027-01-01)
├── config/               Example configs (never real secrets)
├── docs/                 Architecture, decisions, runbooks
├── tests/                pytest — factory engine + new modules
└── hoolulu               One-command start script
```

## How the X series got in

Imported with `git subtree add --prefix=apps/<name> <url> main --squash`
from `xavierhoolulu13-dotcom/{x-it,x-ist,x-actly}`. `--squash` keeps this
repo's history readable; upstream history remains available at each source
remote.

To pull upstream updates later:

```bash
git fetch https://github.com/xavierhoolulu13-dotcom/x-it.git main
git subtree pull --prefix=apps/x-it https://github.com/xavierhoolulu13-dotcom/x-it.git main --squash
```

## What is deliberately NOT vendored

- **superagent** — no repository named `superagent` exists in either
  GitHub account (x1500556-ops, xavierhoolulu13-dotcom) as of 2027-01-01.
  Closest matches: `x1500556-ops/bot2` (empty, 0 KB) and the X series.
  If you meant a different repo, say the word and it can be subtree-imported
  into `apps/` the same way.
- **hermes-agent / supermemory / Composio** — consumed as upstream
  services/dependencies, not copied in. See `docs/ARCHITECTURE.md`.
- **The `.zip` files inside `apps/x-it`** (`xavOS.zip`, `my 808tion.zip`,
  `sparkgpt.zip`, ~6 MB total) are committed in the upstream repo. They were
  imported as-is; they are flagged in the gitintel brief and should move to
  GitHub Releases or LFS. They were not deleted.

## Working in the monorepo

```bash
./hoolulu                          # command center on :8080
python -m factory tick             # one pipeline cycle
python -m factory gitintel .       # repo health + DFY monitoring brief
python -m factory mri .            # the final say (exit 0/1/2)
python -m factory rag "ping policy"
python -m factory ocr scan.png
cd apps/x-it && npm install && npm run dev   # X-IT workbench (Next.js)
cd apps/x-ist  && python3 -m http.server     # static dashboards
cd apps/x-actly && python3 -m http.server
python -m pytest                   # everything must stay green
```

## Rules of the house

1. `core/FROZEN_CONTRACT.json` is frozen. Changes require an explicit,
   human-approved PR that says so in the title.
2. Money is zero-trust: Cass opens pending, Xavier verifies, Pono delivers
   only after verification. Health scores and GIT-MRI verdicts never
   authorize delivery.
3. `.env` and secrets never enter git. Example configs live in `config/`
   with placeholders only.
4. Each `apps/*` may keep its own stack, lockfile, and CI lane; shared
   Python code belongs in `factory/`.
5. HIGH/CRITICAL pings only for the operator (money, legal, safety,
   refund/chargeback). Everything else is dashboard-silent.
