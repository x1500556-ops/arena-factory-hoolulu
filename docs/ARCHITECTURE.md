# Arena Factory Hoolulu — Architecture & Build Plan

**Date:** 2027-01-01 · **Branch:** `arena/97c9b78b-arena-factory-hoolulu` · **Status:** living document

This document answers two questions: (1) what is actually built and tested
right now, and (2) how the full vision you described — "a Perplexity-style
supercomputer with RAG + DAG reasoning, meta git intelligence, OCR
scanning, Gemini reasoning/vision, Artemis + Hermes/Composio, the Muse
pillars, the 3-D voice/vision avatar, operated from X-IT through a WebUI
wrapper on a Tailscale-reachable VPS" — fits together as one solid system.

Every section carries an explicit status. If it says **PLANNED**, it is a
design, not code. Nothing here fakes completeness.

## 0. Status board

| Component | Status | Verified by |
|---|---|---|
| Arena Factory pipeline (Kai→Echo→Cass→Pono→Aloha→Watch) | **IMPLEMENTED (pre-existing)** | `tests/test_pipeline.py` |
| Escalation contract (HIGH/CRITICAL only) | **IMPLEMENTED (pre-existing), frozen** | `tests/test_escalation.py` · `core/FROZEN_CONTRACT.json` |
| FastAPI command center | **IMPLEMENTED (pre-existing)** | `tests/test_api.py` |
| X series imported as monorepo `apps/` (x-it, x-ist, x-actly) | **IMPORTED** | `git subtree`, builds/tests upstream |
| DAG reasoning runner (`factory/dag.py`) | **IMPLEMENTED + TESTED** | `tests/test_dag.py` |
| Cited local RAG (`factory/rag.py`) | **IMPLEMENTED + TESTED** | `tests/test_rag.py` |
| Meta git intelligence + DFY monitoring brief (`factory/gitintel.py`) | **IMPLEMENTED + TESTED** | `tests/test_gitintel.py` |
| GIT-MRI final-say verdict (`factory/gitmri.py`) | **IMPLEMENTED + TESTED** | `tests/test_gitintel.py` |
| OCR scanning with honest fallback (`factory/ocr.py`) | **IMPLEMENTED + TESTED** | `tests/test_ocr.py` |
| VAULT-INTEL + vault-rooted RAG (`factory/vault.py`, `rag --root`) | **IMPLEMENTED + TESTED** | `tests/test_vault.py` · `docs/VAULT.md` |
| SPINE808 frozen-core manifest + MCP IO tool contracts | **IMPLEMENTED (spec + guard tests)** | `core/SPINE808.json` · `config/mcp.io.contract.json` · `tests/test_spine808.py` · `docs/SPINE808.md` |
| Avatar mood-pillar assets (fictional persona) | **CONCEPT IMAGES GENERATED** | `assets/avatar/obsidian-avatar-a.png` (bust) · `assets/avatar/obsidian-avatar-b.png` (wide graph) |
| X-series git-clone roles (gitmcp/gitreverse/gitingest/gitdiagram) | **IMPLEMENTED + TESTED** | `factory/git{mcp,reverse,ingest,diagram}.py` · `tests/test_xseries.py` |
| MCP stdio server (SPINE808 handshake) | **IMPLEMENTED + TESTED** | `factory/mcp_server.py` · `tests/test_mcp_server.py` · `python -m factory mcp` |
| External MCP adapter contracts (5x) | **WRITTEN — UNVERIFIED against live services** | `adapters/*.contract.json` |
| CI for this repo (`.github/workflows/ci.yml`) | **IMPLEMENTED** | runs pytest + hard secret scan on push/PR; `git mri .` → **MRI-PASS 100/100** |
| Gemini reasoning + vision bridge | **CONFIGURED (optional, off by default)** | needs `GEMINI_API_KEY`; see §5 |
| Hermes (`xavierhoolulu13-dotcom/hermes-agent` fork) | **EXTERNAL DEPENDENCY — not vendored** | see §6 |
| Composio tool broker | **PLANNED** | needs `COMPOSIO_API_KEY`; see §6 |
| Artemis orchestration layer | **PLANNED / ASSUMPTION FLAGGED** | see §7 |
| Muse pillars (memory/understanding/sense/motion/mood/meaning) | **PARTIAL** — senses and memory real, mood/meaning design-only | see §8 |
| 3-D spatial voice/vision avatar, "obsidian" persona | **PLANNED — not implemented** | needs brand assets + runtime choice; see §9 |
| "Mixed-cultural star business" one-person brand | **PLAN — not code** | needs your positioning inputs; see §10 |
| SFTP / VPS / Tailscale exposure, Granola–Fathom–Napkin ingestion | **PLANNED + runbook** | see §11 |
| `gitmcp` WebUI wrapper around git-MRI/gitintel | **PLANNED** | X-IT is the wrapper; see §12 |

## 1. Control planes

There are exactly two planes. Keep them separate; talk over HTTP/files only.

**Plane A — Factory engine (Python).** `factory/` + `app/` + `core/`.
Owns: leads, offers, payments (zero-trust), escalation gate, git intel,
OCR, RAG, DAG. Persists to SQLite (`.data/factory.db`) plus report files
under `.data/reports/` and OCR JSON under your vision outbox.

**Plane B — X-IT workbench (Next.js) + X series (static).** `apps/x-it` is
the human cockpit: chat, sandbox execution, tool loop, approvals, audit
trail, live preview. `apps/x-ist` and `apps/x-actly` are the client-facing
light apps (pipeline + retention). They never hold factory secrets; they
call local services or read exported JSON.

Data flows one way for money: **agents propose, Xavier disposes.** Nothing
in Plane B can mark a payment complete, and nothing in Plane A pings the
operator below HIGH.

## 2. The reasoning stack — RAG + DAG, offline-first

**Retrieval (RAG).** `factory/rag.py` builds a TF-IDF index over the repo
corpus (README, `docs/`, `core/FROZEN_CONTRACT.json`, the offer catalog,
the agent roster) and answers with `[n]`-cited chunks — the Perplexity
pattern ("here are the sources, judge them yourself") without a network
call. Your scanned OCR output and meeting notes are designed to be dropped
into the same corpus via the OCR outbox (§11).

**Orchestration (DAG).** `factory/dag.py` executes JSON-specified DAGs in
topological order with cycle detection. Built-in actions let one DAG spec
chain the whole intelligence pipeline:

```json
{
  "nodes": [
    {"id": "scan",  "action": "gitintel.scan",  "args": {"target": "."}},
    {"id": "mri",   "action": "gitmri.verdict", "args": {"target": "."}, "deps": ["scan"]},
    {"id": "brief", "action": "rag.query", "args": {"query": "DFY monitoring brief", "k": 3}, "deps": ["mri"]}
  ]
}
```

`python -m factory dag spec.json` runs it; exit code is 0/1 for the
pipeline verdict. This is the "RAG DAG reasoning" spine: **retrieval feeds
reasoning; the DAG decides order and failure propagation** (a failed node
skips its dependents, loudly, never silently).

**Honesty boundary.** The RAG module retrieves and cites; it is not an LLM
and does not hallucinate fluent prose. Composing final prose is the
reasoning model's job (Gemini, §5, or a local model), which receives the
cited context and the DAG's structured outputs. That separation is what
makes the system auditable: every claim in a generated brief traces to a
chunk, a metric, or a human approval.

## 3. Meta git intelligence — the productized core

**GIT-INTEL** (`factory/gitintel.py`) scans any repo — this one, a client's,
or a URL — and emits:

- engineering health: commit count/velocity, contributors + bus factor,
  recency, remote branches, tags, TODO/FIXME debt, largest blobs
- hygiene: README/LICENSE/CI/tests/lockfile/.gitignore/.env checks
- security: regex sweep for AWS keys, private key blocks, GitHub/OpenAI/
  Slack/Google tokens in tracked files (counts and locations only — never
  the secrets themselves)
- a **DFY Monitoring Plan**: weekly watch items with cadences and
  thresholds, an operator checklist, and packaging suggestions wired to the
  house catalog (Starter $297 / Pro $497 / KK OS $997) so the report is
  literally sellable as a side-hustle/freelance deliverable for a client's
  repo

**GIT-MRI** (`factory/gitmri.py`) is the final say. Ten gates
(MRI-01…MRI-10) plus an optional test-run gate produce exactly one verdict:

| Verdict | Meaning | Exit |
|---|---|---|
| `MRI-PASS` | all gates green | 0 |
| `MRI-REVIEW` | non-blocking warnings | 1 |
| `MRI-FAIL` | blocker (secrets, tracked `.env`, health < 40) | 2 |

GIT-MRI never fixes anything and never authorizes delivery — it decides.
Fixes route to Pono; money decisions remain zero-trust (§1). Wire `python -m
factory mri .` into CI and it becomes the merge gate.

## 4. OCR & Vision-808

`factory/ocr.py` implements the same contract as your Termux
`vision808-local-ocr` module: inbox in → `<stem>.ocr.json` out, with the
same OFFLINE_FALLBACK posture:

1. If `tesseract` is installed → real OCR (`status: "ocr"`).
2. Else if a sibling `.txt`/`.md` exists (human- or Gemini-transcribed) →
   ingest it (`status: "sidecar"`).
3. Else → `status: "unavailable"` with exact remediation. Never invented
   text.

Images are also probed for dimensions (PNG/JPEG/BMP headers) with zero
dependencies. The outbox JSON is corpus-ready for RAG (§2): receipts,
contracts, whiteboards, and meeting screenshots become retrievable, cited
context.

## 5. Gemini reasoning + vision (optional, off by default)

The factory's offline guarantee is never traded away; Gemini is an
**enhancement lane**:

- **Vision:** for scans where tesseract fails (photos of receipts,
  handwriting, whiteboards), POST the image to Gemini's multimodal
  endpoint and store the transcription as a `.sidecar` next to the image;
  re-run `factory ocr` and it ingests normally. This keeps Gemini out of
  the hot path and inside your OFFLINE_FALLBACK contract.
- **Reasoning:** compose final prose from RAG `context` + DAG outputs with
  a system prompt that demands `[n]` citations. If `GEMINI_API_KEY` is
  blank, the factory prints the context and stays silent — same as today.
- **Config:** `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-2.5-flash`)
  live in `.env` only — see `.env.example`. No key ships in the repo.

Note on naming: we build an offline answer engine *in the style of*
Perplexity (retrieval + cited synthesis). "Perplexity" is their trademark;
nothing here is named or branded as Perplexity, and no Perplexity systems
or weights are copied.

## 6. Hermes + Composio — the tool broker layer

**Hermes** (`xavierhoolulu13-dotcom/hermes-agent`, your fork of "the agent
that grows with you") is the long-running agent runtime candidate. Keep it
**external**: run it as its own service (own venv, own Tailscale identity),
and let X-IT / the factory call it over its API. Do not vendor it into this
repo — two agent runtimes in one dependency tree will fight over config,
logging, and secrets.

**Composio** is the tool catalog: 250+ SaaS integrations (Gmail, Google
Drive/Docs, Notion, Slack, GitHub…) exposed as tool calls. Integration
shape:

```
X-IT chat → hermes (reasoning) → Composio MCP server (tools) → SaaS APIs
                                    ↘ factory DAG (gitintel/gitmri/ocr) as local tools
```

Requirements: `COMPOSIO_API_KEY`, per-tool OAuth scopes granted by the
human, and an **allow-list** — the tools that can touch money or send
messages stay behind the frozen contract. Composio can draft the email;
only Xavier sends it. Set `COMPOSIO_ALLOWED_TOOLS` explicitly; never ship
"all tools".

## 7. Artemis — assumption flagged

No repo or package named "Artemis" was found in either of your GitHub
accounts, and I don't want to guess silently. Current mapping:

- If you mean an **Artemis-style task/queue orchestrator**: that role is
  filled by `factory/dag.py` + the Watch agent + X-IT approvals. No extra
  dependency needed to reach parity for the DFY monitoring use case.
- If you mean **Apache Apollo Artemis** (message broker): only add it when
  the factory needs durable, multi-node queues (>1 runner). Until then it
  is operational overhead with no payoff.
- If you mean a specific GitHub repo, name it and I'll subtree-import it
  into `apps/` and wire it per §12.

## 8. The Muse pillars — mapped to real components

Six pillars, each pinned to something that exists or to an explicit gap:

| Pillar | Muse meaning | This system | Status |
|---|---|---|---|
| **Memory** | what it knows | RAG corpus (SQLite + docs + OCR outbox) + VAULT-INTEL over the Obsidian vault (`factory vault`, `rag --root`) | **IMPLEMENTED (vault path)** |
| **Understanding** | how it reasons | RAG citations + DAG ordering + gitintel metrics | PARTIAL |
| **Sense** | what it perceives | OCR inbox, X-IT browser automation, vision bridge (§5) | PARTIAL |
| **Motion** | what it does | X-IT sandbox tool loop, factory agents, Composibilities via Composio | PARTIAL |
| **Mood** | how it feels | avatar persona (§9), tone system in X-IT prompts | **PLANNED** |
| **Meaning** | why it matters | the DFY monitoring brief, the offer catalog, your brand story (§10) | **PLANNED** |

Practical operating rule: every new capability must name its pillar, its
status, and its escalation level. If it can't, it doesn't ship.

## 9. The 3-D spatial voice/vision avatar — blueprint, not code

I cannot honestly deliver a Nuance Lab–class expressive avatar (viseme
sync, emotion transfer, cross-lingual persona blending) as a few files in
this repo, and I won't pretend to. What is real today: OCR, vision bridge,
voice-adjacent text pipeline. What this section defines is the **build
order**:

1. **Reference sheet** — one obsidian-black/violet/gold portrait set
   (front, ¾, profile) generated once, consistency-locked, stored as
   `apps/x-it/public/avatar/` assets. Obsidian = near-black garments,
   violet glow rim, single gold accent. *You own this likeness; do not
   clone a real person's face or voice without written consent.*
2. **Persona spec** — one page: name, voice register, 3 languages
   (Hawaiian/English/Tagalog or your mix), what it refuses, latency
   budget, on-device vs cloud render target.
3. **Runtime** — pick one: browser (three.js + waapi visemes, cheap, ships
   in X-IT) vs dedicated service (TalkingHead/LivePortrait/HeyGen class,
   better sync, monthly cost). Browser-first is the right v1.
4. **Spatial reasoning** — "3-D" here means avatar state lives on an x-,
   y-, z-axis mental model: gaze, proximity, orientation relative to the
   user (close = sell, mid = explain, far = observe). Implement as a
   finite state machine in X-IT (`apps/x-it/lib/avatar-fsm.ts`, future),
   driven by conversation phase + sentiment, not by free-form geometry
   math in the hot path.
5. **Voice** — `generate_speech`-class TTS per language; store staples
   (`welcome`, `objection-handling`, `close`, `retention-nudge`) as cached
   clips; live TTS only for novel lines. Note: synthesis here is spoken
   word, not singing.

**IP honesty:** "Nuance Lab" is a real product company; we build *in the
style of* top-tier expressive avatars, we do not clone their model, their
brand, or anyone's voice likeness. Same rule for "Perplexity"/"Superagent".

## 10. One person → mixed-cultural star business — positioning plan

This is a business design, not a library. Working skeleton, ready for your
inputs:

- **Who:** one founder, multi-cultural Hawaii identity, tech-for-local-
  business operator. The avatar is the multiplier, not the mask.
- **What you sell first:** DFY repo monitoring (§3) at the R/R/R stages —
  productized, deliverable in a week, retainer-priced.
- **What the avatar sells:** trust at scale — same face, same voice,
  EN/Hawaiian/Tagalog greetings, on every channel, 24/7, with human Xavier
  one tap away via the comms-gate (§11).
- **Content engine:** X-IT generates drafts → Aloha schedules → you approve
  weekly (never auto-post money claims).
- **Proof loop:** gitintel brief (client repo) → fix → MRI-PASS badge in
  the client report → case study → next client.
- **Inputs I need from you:** your obsidian reference image, 2–3 sentences
  of founder story, language priorities, and which island/market first.

## 11. Reach — SFTP, VPS, Tailscale, Granola/Fathom/Napkin

**Network posture (non-negotiable):** nothing admin-facing binds to
0.0.0.0 on a public VPS. Admin/MCP/comms surfaces bind to the Tailscale
interface (`tailscale0`, 100.64.0.0/10) with ACLs; the only public surface
is the marketing site and the HTTPS webhook receiver.

- **VPS + Tailscale:** install tailscaled, `tailscale up`, ACL to your own
  devices only; SSH by key only; `PasswordAuthentication no`; fail2ban
  optional. SFTP is plain OpenSSH subsystem — use it for file drops into
  `.data/inbox/`; never for app traffic.
- **Command center:** keep `HOST=0.0.0.0` locally, or bind to the tailnet
  IP on the VPS. Put it behind `tailscale serve` if you want HTTPS without
  opening ports.
- **Granola / Fathom / Napkin:** all three can export meeting notes. Point
  their webhooks (or a cron SFTP pull) at `POST /api/inbox/notes` on the
  command center → writes to `.data/inbox/meetings/*.md` → add that dir to
  the RAG corpus → Aloha drafts follow-ups → human approves → send.
  *That endpoint does not exist yet; it is a 1-file FastAPI route, tracked
  as the next build step.*
- **Your pasted MCP config, reviewed:**

  | Module | Good | Must fix |
  |---|---|---|
  | `vision808-local-ocr` | `OFFLINE_FALLBACK=true`, outbox pattern | venv per module; parameterize `/data/data/com.termux/...`; outbox on encrypted storage if receipts contain PII |
  | `phone-hands-adb` | lives on-device | wrap every adb action in the same 3-tier approval x-it uses; never autonomous sends |
  | `pc-emulator-bridge` | `DISPLAY=:1` isolation is right | bind VNC to tailnet only; no port 5900 open publicly; kill on idle |
  | `comms-gate-outbox` | `GATE_MODE=RSIS808_MANUAL_TAP` — correct, keep it | SQL SSOT needs WAL + nightly backup; outbox encrypted at rest; retention policy; audit log readable by Watch agent |

  A hardened template lives in `config/mcp.servers.example.json` —
  placeholders only, no real paths, no secrets.

## 12. The gitmcp WebUI wrapper

X-IT is the wrapper. Register the SPINE808 MCP server as one stdio server —
`factory/mcp_server.py` implements initialize / tools/list / tools/call over
newline-delimited JSON-RPC stdio (tested by `tests/test_mcp_server.py`):

```
X-IT Settings → MCP / Tools → add stdio server:
  name: spine808   command: <factory-venv>/bin/python   args: -m factory mcp
```

It exposes gitintel_scan, gitmri_verdict, vault_scan, rag_query,
gitmcp_list_docs, gitmcp_get_doc, gitreverse_explain, gitingest_digest,
gitdiagram_generate, dag_run. It contains **no send/comms/money tools by
design** — comms stay behind the RSIS808 manual tap (adapters/comms-gate.contract.json).
External MCP servers require adapters — see `config/mcp.io.contract.json`
and `adapters/`.

**Own venv per module** (your requirement): `/opt/factory/venvs/{gitintel,
vision808,comms-gate}/` on the VPS, one per MCP process, created from
`requirements.txt`. Updates: `pip install -r` + `git pull` + `mri .` gate
— if MRI fails, the deploy doesn't happen. That *is* the git intelligence
system supervising itself.

## 13. Risks, non-goals, decision log

- **No human out of the money loop, ever.** GIT-MRI, RAG citations, health
  scores, and avatar confidence levels are advisory. Xavier verifies money.
- **Trademarks:** Perplexity, Nuance, Superagent — referenced as style
  goals, never as names for our artifacts.
- **Voice/likeness:** avatar uses your reference, your consent; no real
  person's clone.
- **Data:** OCR outbox and meetings dir are PII by default — encrypt at
  rest on the VPS (e.g., LUKS volume or `gocryptfs`), retention ≤ 90 days.
- **Repo hygiene debt found by our own MRI:** LICENSE added (MIT) after operator
  decision; `apps/x-it` carries ~6 MB of committed zips — move to Releases.
- **Decision log:** X series imported by `git subtree --squash` (§
  `docs/MONOREPO.md`); superagent not found → not imported; Gemini lane
  optional; Hermes external; Composio allow-listed; Artemis = DAG unless
  you name the repo.

### Next steps (in order)
1. LICENSE done (MIT) → MRI-PASS 100/100. 2. `factory/mcp_server.py` shipped and tested.
3. `/api/inbox/notes` ingestion endpoint for
Granola/Fathom/Napkin. 4. Gemini vision bridge behind `OFFLINE_FALLBACK`.
5. Avatar reference sheet + FSM in X-IT. 6. Composio allow-list for Gmail
+ Drive, drafts only. 7. Verify the five `adapters/*.contract.json` against the
live services on first call each.
