"""Local-first RAG — cited, Perplexity-style answers with zero network calls.

Retrieval is TF-IDF + cosine over a corpus built from this repository
(README, docs, frozen contract, catalog, agent roster) plus any extra
documents you point at it (scanned OCR text, meeting notes, briefs).
No API keys. No embeddings service. Fully offline, which is deliberate:
the factory must run on a phone-tethered Termux box the same as on a VPS.

Answers carry [n] citations that map to source chunks so a human can
verify every claim. This is the retrieval half of the "answer engine"
the factory is growing toward; the reasoning half lives in factory.dag.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from factory.config import ROOT

_WORD = re.compile(r"[a-z0-9][a-z0-9\-]{1,}")
_STOPWORDS = frozenset(
    "a an and are as at be by for from has have how i if in into is it its of on or "
    "that the to was what when which will with you your our we they this".split()
)


def tokenize(text: str) -> list[str]:
    return [tok for tok in _WORD.findall(text.lower()) if tok not in _STOPWORDS]


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    source: str
    ordinal: int
    text: str


def chunk_text(doc_id: str, source: str, text: str, max_chars: int = 900, overlap: int = 150) -> list[Chunk]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks: list[Chunk] = []
    start = 0
    ordinal = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        piece = text[start:end]
        # Prefer to break on a sentence boundary inside the window.
        if end < len(text):
            cut = piece.rfind(". ")
            if cut > max_chars // 2:
                end = start + cut + 1
                piece = text[start:end]
        chunks.append(Chunk(doc_id=doc_id, source=source, ordinal=ordinal, text=piece.strip()))
        ordinal += 1
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


class TfidfIndex:
    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self._idf: dict[str, float] = {}
        self._doc_vectors: list[dict[str, float]] = []

    def fit(self, chunks: list[Chunk]) -> "TfidfIndex":
        self.chunks = list(chunks)
        docs = [Counter(tokenize(c.text)) for c in self.chunks]
        n_docs = max(len(docs), 1)
        df: Counter[str] = Counter()
        for doc in docs:
            for term in doc:
                df[term] += 1
        self._idf = {term: math.log((1 + n_docs) / (1 + freq)) + 1 for term, freq in df.items()}
        self._doc_vectors = [self._vectorize(doc) for doc in docs]
        return self

    def _vectorize(self, counts: Counter[str]) -> dict[str, float]:
        total = max(sum(counts.values()), 1)
        vec = {term: (count / total) * self._idf.get(term, 0.0) for term, count in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm == 0.0:
            return vec
        return {term: v / norm for term, v in vec.items()}

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        query_vec = self._vectorize(Counter(tokenize(query)))
        if not query_vec:
            return []
        scored: list[tuple[int, float]] = []
        for idx, doc_vec in enumerate(self._doc_vectors):
            score = sum(query_vec.get(term, 0.0) * value for term, value in doc_vec.items())
            if score > 0.0:
                scored.append((idx, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        return [(self.chunks[idx], score) for idx, score in scored[: max(k, 1)]]


def _iter_markdown(base: Path, max_files: int = 2000, max_bytes: int = 256 * 1024):
    skip_dirs = {".git", ".obsidian", ".trash", "node_modules", "apps", ".venv", "venv", "dist", "build"}
    count = 0
    for path in sorted(base.rglob("*.md")):
        rel = path.relative_to(base)
        if any(part in skip_dirs or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if rel.parts[0] in {"apps", "node_modules", ".venv"}:
            continue
        try:
            if path.stat().st_size > max_bytes:
                continue
        except OSError:
            continue
        yield path, rel
        count += 1
        if count >= max_files:
            return


def default_corpus(root: Path | None = None) -> list[Chunk]:
    base = Path(root) if root else ROOT
    custom_root = root is not None
    chunks: list[Chunk] = []

    def add(source: str, text: str) -> None:
        chunks.extend(chunk_text(doc_id=source, source=source, text=text))

    if custom_root:
        # Arbitrary corpus root (e.g. an Obsidian vault): chunk every note.
        for path, rel in _iter_markdown(base):
            add(str(rel), path.read_text(encoding="utf-8", errors="ignore"))
        return chunks

    readme = base / "README.md"
    if readme.exists():
        add("README.md", readme.read_text(encoding="utf-8", errors="ignore"))

    for docs_dir in (base / "docs", base / "core"):
        if not docs_dir.is_dir():
            continue
        for path in sorted(docs_dir.rglob("*")):
            if path.suffix.lower() not in {".md", ".txt", ".json"} or path.is_dir():
                continue
            add(str(path.relative_to(base)), path.read_text(encoding="utf-8", errors="ignore"))

    try:
        from factory.catalog import OFFERS

        add(
            "factory/catalog",
            "\n".join(f"{o.name} (${o.price}, {o.tier}): {o.pitch} Deliverable: {o.deliverable}" for o in OFFERS.values()),
        )
    except Exception:
        pass

    try:
        from factory.agents import AGENTS

        add(
            "factory/agents",
            "\n".join(
                f"{name}: {getattr(agent, 'role', agent.__class__.__doc__ or '').strip()}"
                for name, agent in sorted(AGENTS.items())
            ),
        )
    except Exception:
        pass

    return chunks


def answer(query: str, k: int = 4, root: Path | None = None) -> dict:
    """Retrieve cited context for `query`. Offline; deterministic."""
    index = TfidfIndex().fit(default_corpus(root))
    hits = index.search(query, k=k)
    citations = [
        {
            "n": i + 1,
            "source": chunk.source,
            "ordinal": chunk.ordinal,
            "score": round(score, 4),
            "excerpt": chunk.text[:400],
        }
        for i, (chunk, score) in enumerate(hits)
    ]
    context_lines = [f"[{c['n']}] ({c['source']}) {c['excerpt']}" for c in citations]
    return {
        "query": query,
        "hits": citations,
        "context": "\n\n".join(context_lines),
        "answer": (
            "Offline retrieval only — no LLM call was made. "
            "Feed `context` to your reasoning model (Gemini via GEMINI_API_KEY, "
            "or a local model) to compose the final answer."
            if citations
            else "No matching chunks found in the corpus."
        ),
    }
