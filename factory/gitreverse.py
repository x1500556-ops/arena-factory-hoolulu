"""X-ACTLY / GitReverse — understand a repo backwards, from its commits.

GitReverse's pitch: instead of reading a codebase forward, derive what it
*is* from how it got *here*. This module reads the full history and
produces: the commit span, conventional-commit type counts, the top
directories by churn, the author distribution, and theme buckets (what the
project spent its life on), plus a plain-English narrative.

    python -m factory gitreverse <path-or-url>
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path

from factory.gitintel import resolve_target

_TYPE = re.compile(r"^(feat|fix|docs|refactor|test|chore|style|perf|build|ci|revert)(\([^)]*\))?!?:\s*", re.I)
_THEMES = {
    "revenue & sales": ("sale", "revenue", "payment", "invoice", "checkout", "offer", "funnel", "lead", "crm"),
    "ui & experience": ("ui", "css", "style", "layout", "page", "button", "modal", "theme", "avatar", "design"),
    "infra & deploy": ("deploy", "ci", "docker", "build", "release", "pipeline", "workflow", "env", "config"),
    "reliability & safety": ("fix", "bug", "crash", "error", "retry", "fallback", "security", "auth", "test"),
    "data & storage": ("db", "database", "sqlite", "schema", "migration", "model", "prisma", "store"),
    "ai & agents": ("agent", "llm", "prompt", "model", "rag", "embedding", "mcp", "tool", "gemini", "ollama"),
}


def _git(args: list[str], repo: Path) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=120)
    return proc.stdout if proc.returncode == 0 else ""


def reverse_explain(target: str) -> dict:
    repo = resolve_target(target)
    log = _git(["log", "--name-only", "--pretty=format:%x1e%H|%an|%cI|%s"], repo)

    commits = []
    files: Counter[str] = Counter()
    for chunk in log.split("\x1e"):
        chunk = chunk.strip()
        if not chunk:
            continue
        header, _, file_block = chunk.partition("\n")
        parts = header.split("|", 3)
        if len(parts) < 4:
            continue
        sha, author, iso, subject = parts
        touched = [l.strip() for l in file_block.splitlines() if l.strip()]
        commits.append({"sha": sha[:10], "author": author.strip(), "iso": iso.strip(), "subject": subject.strip()})
        for f in touched:
            files[f] += 1

    if not commits:
        raise ValueError(f"no commits found in {repo}")

    types: Counter[str] = Counter()
    themes: Counter[str] = Counter()
    for c in commits:
        match = _TYPE.match(c["subject"])
        types[match.group(1).lower() if match else "other"] += 1
        low = c["subject"].lower()
        for theme, keywords in _THEMES.items():
            if any(k in low for k in keywords):
                themes[theme] += 1

    dir_churn: Counter[str] = Counter()
    for f, count in files.items():
        top = f.split("/")[0] if "/" in f else "."
        dir_churn[top] += count

    authors = Counter(c["author"] for c in commits)
    span = {"first": commits[-1]["iso"], "last": commits[0]["iso"]}
    result = {
        "target": target,
        "repo": str(repo),
        "commits": len(commits),
        "span": span,
        "conventional_commits": dict(types.most_common()),
        "themes": dict(themes.most_common()),
        "top_directories": dict(dir_churn.most_common(10)),
        "authors": dict(authors.most_common(10)),
        "narrative": _narrative(target, len(commits), span, types, themes, dir_churn, authors),
    }
    return result


def _narrative(target, n, span, types, themes, dirs, authors) -> str:
    lead = types.most_common(1)[0] if types else ("other", 0)
    main_theme = themes.most_common(1)[0][0] if themes else "general development"
    top_dir = dirs.most_common(1)[0][0] if dirs else "."
    lines = [
        f"{target}: {n} commits from {span['first'][:10]} to {span['last'][:10]}.",
        f"Most of its life was spent on '{main_theme}' ({themes.most_common(1)[0][1] if themes else 0} commits mention it), "
        f"dominated by '{lead[0]}' changes ({lead[1]}).",
        f"The heaviest churn lives in '{top_dir}/'. "
        f"{len(authors)} author(s); most active: {authors.most_common(1)[0][0] if authors else 'unknown'}.",
    ]
    if themes.get("revenue & sales", 0):
        lines.append("This repo carries commercial gravity — changes repeatedly touch revenue paths; review payment-adjacent commits first.")
    if themes.get("reliability & safety", 0) > (n * 0.3):
        lines.append("Over a third of history is fixes/reliability — the codebase is being stabilized, not expanded.")
    return " ".join(lines)


def render_text(result: dict) -> str:
    lines = [result["narrative"], "", "Conventional commits:"]
    lines += [f"  {k}: {v}" for k, v in result["conventional_commits"].items()]
    lines += ["Themes:"]
    lines += [f"  {k}: {v}" for k, v in result["themes"].items()] or ["  (none matched)"]
    lines += ["Top directories by churn:"]
    lines += [f"  {k}/: {v} file-touches" for k, v in result["top_directories"].items()]
    return "\n".join(lines)
