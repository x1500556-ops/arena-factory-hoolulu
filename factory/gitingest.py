"""X-EDUS / GitIngest — one prompt-ready digest of a whole repo.

GitIngest's pitch: paste a repo to an LLM in one blob. This walks the
tracked tree, draws it as an ASCII tree, and fences the important files'
contents — skipping binaries, lockfiles, and giants — under a byte cap.

    python -m factory gitingest <path-or-url> [--max-bytes N]
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from factory.gitintel import resolve_target

_SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "dist", "build", ".next", "coverage", ".data"}
_SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "cargo.lock"}
_SKIP_SUFFIXES = {".zip", ".gz", ".tar", ".7z", ".png", ".jpg", ".jpeg", ".gif", ".webp",
                  ".ico", ".pdf", ".mov", ".mp4", ".woff", ".woff2", ".ttf", ".otf", ".db", ".sqlite"}


def _tracked(repo: Path) -> list[str]:
    proc = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True, timeout=60)
    files = []
    for line in proc.stdout.splitlines():
        p = Path(line)
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.name in _SKIP_NAMES or p.suffix.lower() in _SKIP_SUFFIXES:
            continue
        files.append(line)
    return sorted(files)


def _tree(files: list[str]) -> str:
    lines = []
    seen: set[str] = set()
    for f in files:
        parts = f.split("/")
        prefix = ""
        for i, part in enumerate(parts):
            key = "/".join(parts[: i + 1])
            if key in seen:
                prefix += "    "
                continue
            seen.add(key)
            is_file = i == len(parts) - 1
            lines.append(f"{prefix}{part}" + ("" if is_file else "/"))
            prefix += "    "
    return "\n".join(lines)


def digest(target: str, max_bytes: int = 600_000, max_files: int = 150) -> dict:
    repo = resolve_target(target)
    files = _tracked(repo)
    blob = [f"# GitIngest digest — {repo.name}", "", "## Tree", "", "```", _tree(files), "```", "", "## Files", ""]
    used = sum(len(p) for p in blob)
    included = 0
    for rel in files:
        if included >= max_files or used >= max_bytes:
            break
        path = repo / rel
        try:
            size = path.stat().st_size
            if size > 64_000:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        section = f"### {rel}\n\n```\n{text}\n```\n\n"
        if used + len(section) > max_bytes:
            blob.append(f"[truncated at {max_bytes} bytes]")
            break
        blob.append(section)
        used += len(section)
        included += 1
    digest_text = "".join(blob)
    return {
        "target": target,
        "files_indexed": len(files),
        "files_included": included,
        "bytes": len(digest_text),
        "digest": digest_text,
    }
