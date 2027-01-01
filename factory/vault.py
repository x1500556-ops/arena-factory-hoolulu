"""VAULT-INTEL — meta intelligence for an Obsidian vault.

Same philosophy as GIT-INTEL, for the Muse memory pillar: one command
answers "is my vault healthy, what's my graph actually made of, and what
should I fix before pointing the RAG at it?"

    python -m factory vault <path-to-vault> [--out DIR]

Parses every markdown note, extracts [[wikilinks]], and reports:
notes, words, links, orphans (no links in or out), hub notes (most
connected), empty notes, and a health score with concrete remediation.
Outputs Markdown (client-readable) + JSON (machine-readable).

Nothing leaves the machine. Nothing is modified.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from factory.config import DATA_DIR

_WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
_WORD = re.compile(r"[A-Za-z0-9']{2,}")
_SKIP_DIRS = {".git", ".obsidian", ".trash", "node_modules", ".venv", "venv", "dist", "build"}


@dataclass
class VaultReport:
    path: str
    scanned_at: str
    notes: int = 0
    total_words: int = 0
    total_links: int = 0
    empty_notes: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    hubs: list[dict] = field(default_factory=list)
    top_terms: list[dict] = field(default_factory=list)
    health_score: int = 100
    findings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def scan_vault(path: str | Path) -> VaultReport:
    root = Path(path).expanduser()
    if not root.is_dir():
        raise NotADirectoryError(f"vault not found: {root}")

    report = VaultReport(path=str(root.resolve()), scanned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    note_files: list[tuple[Path, str]] = []
    for md in sorted(root.rglob("*.md")):
        rel = md.relative_to(root)
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel.parts):
            continue
        try:
            if md.stat().st_size > 512 * 1024:
                continue
        except OSError:
            continue
        note_files.append((md, str(rel)))

    outbound: dict[str, set[str]] = {}
    inbound: Counter[str] = Counter()
    total_words = 0
    total_links = 0

    for md, rel in note_files:
        text = md.read_text(encoding="utf-8", errors="ignore")
        body = _WORD.findall(text)
        total_words += len(body)
        if len(body) == 0:
            report.empty_notes.append(rel)
        targets = {t.strip().lower() for t in _WIKILINK.findall(text)}
        outbound[rel] = targets
        total_links += len(targets)
        for t in targets:
            inbound[t] += 1

    report.notes = len(note_files)
    report.total_words = total_words
    report.total_links = total_links

    note_keys = {Path(rel).stem.lower() for rel in outbound}
    all_linked = set(inbound) | {t for s in outbound.values() for t in s}

    report.orphans = sorted(rel for rel, outs in outbound.items()
                            if not outs and Path(rel).stem.lower() not in all_linked)

    hub_counts = []
    for rel in outbound:
        key = Path(rel).stem.lower()
        hub_counts.append((key, len(outbound[rel]) + inbound.get(key, 0), len(outbound[rel]), inbound.get(key, 0)))
    hub_counts.sort(key=lambda item: (item[1], item[2], item[3]), reverse=True)
    report.hubs = [{"note": key, "degree": deg, "outbound": out, "inbound": inn}
                   for key, deg, out, inn in hub_counts[:10] if deg > 0]

    terms = Counter()
    for md, _ in note_files:
        terms.update(w.lower() for w in _WORD.findall(md.read_text(encoding="utf-8", errors="ignore")))
    for term, count in terms.most_common(500):
        if term not in _STOP:
            report.top_terms.append({"term": term, "count": count})
        if len(report.top_terms) >= 12:
            break

    _score(report, note_keys, total_links)
    return report


_STOP = frozenset(
    "the a an and or of to in for on with is are was were be as at by from that this it "
    "your you not but all can will has have how what when where which ".split()
)


def _score(report: VaultReport, note_keys: set[str], total_links: int) -> None:
    score = 100
    findings: list[str] = []

    def deduct(points: int, message: str) -> None:
        nonlocal score
        score -= points
        findings.append(message)

    if report.notes == 0:
        deduct(100, "No markdown notes found.")
    else:
        empty_pct = len(report.empty_notes) / report.notes
        if empty_pct > 0.25:
            deduct(15, f"{len(report.empty_notes)} empty notes ({empty_pct:.0%}) — the graph is lying to you.")
        if report.notes >= 20 and total_links < report.notes // 2:
            deduct(15, f"Sparse linking: {total_links} wikilinks for {report.notes} notes. Hub notes are missing or abandoned.")
        orphan_pct = len(report.orphans) / report.notes if report.notes else 0
        if orphan_pct > 0.4:
            deduct(15, f"{len(report.orphans)} orphan notes ({orphan_pct:.0%}) — unlinked knowledge is invisible to retrieval.")
        if not report.hubs and report.notes >= 10:
            deduct(10, "No hub note detected — build a Maps-of-Content note linking the major clusters.")
        avg_words = report.total_words / report.notes if report.notes else 0
        if avg_words < 30:
            deduct(10, f"Average note is {avg_words:.0f} words — capture more or consolidate aggressively.")

    report.health_score = max(0, min(100, score))
    report.findings = findings


def render_markdown(report: VaultReport) -> str:
    empty = "\n".join(f"- {n}" for n in report.empty_notes[:10]) or "- (none)"
    orphans = "\n".join(f"- {n}" for n in report.orphans[:15]) or "- (none)"
    hubs = "\n".join(f"- [[{h['note']}]] — degree {h['degree']} ({h['outbound']} out / {h['inbound']} in)"
                     for h in report.hubs) or "- (none)"
    terms = ", ".join(f"{t['term']} ({t['count']})" for t in report.top_terms) or "(none)"
    findings = "\n".join(f"- {f}" for f in report.findings) or "- Vault is healthy."

    return f"""# VAULT-INTEL — {report.path}

**Scanned:** {report.scanned_at} · **Notes:** {report.notes} · **Words:** {report.total_words} · **Wikilinks:** {report.total_links} · **Health:** {report.health_score}/100

## Top terms (the graph's vocabulary)
{terms}

## Hub notes (where the clusters meet)
{hubs}

## Empty notes
{empty}

## Orphans (no links in or out — retrieval cannot see these)
{orphans}

## Findings
{findings}

## Feeding the Muse memory pillar
1. Point retrieval at the vault: `python -m factory rag --root <vault> "your question"`
2. Fix orphans first — retrieval ranks linked, well-written notes above isolated stubs.
3. Keep one Maps-of-Content note; it becomes the anchor chunk for broad factory questions.
4. Re-scan weekly: `python -m factory vault <vault> --out .data/reports` and diff the score.
"""


def write_report(report: VaultReport, out_dir: str | Path | None = None) -> tuple[Path, Path]:
    out = Path(out_dir) if out_dir else (DATA_DIR / "reports")
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", Path(report.path).name) or "vault"
    stamp = report.scanned_at.replace(":", "").replace("+", "").replace("-", "")[:15]
    md_path = out / f"vault-intel-{slug}-{stamp}.md"
    json_path = out / f"vault-intel-{slug}-{stamp}.json"
    md_path.write_text(render_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
    return md_path, json_path
