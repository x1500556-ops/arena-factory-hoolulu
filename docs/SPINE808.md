# SPINE808 — the Frozen Superagent Core

> Operator diagram (2027-01-01): **X-IT / SPINE808** — Frozen Superagent Core.
> Green = governed core services · Gold = interchangeable X-IT modules ·
> Dashed = logical module connection.

Machine-readable source of truth: [`core/SPINE808.json`](../core/SPINE808.json).
Tool contracts: [`config/mcp.io.contract.json`](../config/mcp.io.contract.json).

## The core (green, frozen)

| # | Component | Role | Reality in this repo |
|---|---|---|---|
| 1 | **PINCHY** | Mission router | `factory/dag.py` — DagRunner executes a mission as a JSON DAG, topo order, cycle detection, failed module skips dependents loudly. |
| 2 | **6 TEAMS / 24 departments** | Org structure | Seed is the six-agent roster in `factory/agents.py` (Kai, Echo, Cass, Pono, Aloha, Watch). "SPEC" — assign teams/departments in the manifest before scaling past 6. |
| 3 | **RSIS808** | Proof + gates | `core/FROZEN_CONTRACT.json` + `factory/escalation.py` (HIGH/CRITICAL ping only) + `factory/gitmri.py` (MRI verdict as the ship/merge gate) + `RSIS808_MANUAL_TAP` in the comms-gate config. Human tap is the only proof that counts. |
| 4 | **VAULT808** | Memory | `factory/rag.py` (cited TF-IDF retrieval) + `factory/vault.py` (Obsidian VAULT-INTEL) + `factory/db.py` (SQLite state). Works fully OFFLINE_FALLBACK — no network, no keys. |
| 5 | **BOOMERANG** | Receipts | Pipeline actions → `events` table; repo scans → `.data/reports/*.json`; vault scans → same. Receipts are proof-of-work, never proof-of-payment. |
| 6 | **MCP IO** | Tool contracts | `config/mcp.io.contract.json` — permitted inputs/outputs per tool. **External MCP servers require adapters.** No wildcard tools. Drafts never send. |

## The modules (gold, interchangeable)

| Module | Clone of | Status |
|---|---|---|
| **X-IT** | — (host: the frozen core runs here) | IMPORTED — `apps/x-it` |
| **X-IST** | GitMCP (git docs over MCP) | IMPORTED as pipeline dashboard — GitMCP clone contract NOT implemented; open module work |
| **X-ACTLY** | GitReverse (explain a repo backwards) | IMPORTED as retention tracker — GitReverse contract NOT implemented; open module work |
| **X-EDUS** | GitIngest (repo → vault/corpus) | **NOT FOUND** — no x-edus/x-edust repo in either account; nearest primitive is `factory rag --root` + `factory vault` |
| **X-PERT** | GitDiagram (repo structure diagrams) | **NOT FOUND** — no x-pert repo in either account |

X-EDUS and X-PERT are build targets, not imports — I did not fabricate them.

## Rules that never bend

1. Core is frozen. Changes require a PR titled `SPINE808: …` with explicit
   operator approval, and may not touch `core/FROZEN_CONTRACT.json` in the
   same PR.
2. A module swaps in by shipping its MCP IO adapter **in the same PR** —
   presence in `config/mcp.servers.example.json` is not authorization.
3. Anything that spends, sends, or verifies money is RSIS808-gated:
   manual tap, HIGH/CRITICAL ping, operator's finger on the glass.
4. OFFLINE_FALLBACK never gets silently disabled; a fallback is a
   BOOMERANG receipt.
5. The avatar (`assets/avatar/obsidian-avatar-*.png`) is the mood pillar's
   face — a fictional persona, not a clone of any real person or product.

## Wiring it together

```
mission.json ──▶ PINCHY (factory dag) ──▶ modules (MCP IO adapters)
                                            ├─ gitintel / gitmri   (RSIS808 proof)
                                            ├─ vault / rag         (VAULT808 memory)
                                            ├─ ocr / vision808     (senses)
                                            └─ composio allow-list (hands; drafts only)
                 all actions ──────────────▶ BOOMERANG (events + .data/reports receipts)
                 anything risky ───────────▶ RSIS808 (operator tap; HIGH/CRITICAL pings only)
```
