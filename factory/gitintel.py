"""GIT-INTEL — meta git intelligence for any repo, in or out of this factory.

One command answers: "is this repo healthy, and what should a done-for-you
(DFY) monitoring engagement watch on it?"

    python -m factory gitintel <path-or-url> [--out DIR]

Outputs a client-ready Markdown brief and a machine-readable JSON manifest.
The brief doubles as the deliverable for a side-hustle / freelance
monitoring retainer: pipeline health, code health, security hygiene,
plus a concrete watch plan with cadences and thresholds.

Everything runs locally with the `git` CLI. No network except the one
`git clone` you implicitly requested when you pass a URL.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from factory.config import DATA_DIR

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key_id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA |PGP )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("openai_style_key", re.compile(r"sk-[A-Za-z0-9_\-]{20,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
)
_MAX_SCAN_BYTES = 256 * 1024
_LARGE_BLOB_BYTES = 5 * 1024 * 1024


class GitIntelError(Exception):
    pass


@dataclass
class GitIntelReport:
    target: str
    path: str
    scanned_at: str
    default_branch: str = ""
    commits_total: int = 0
    commits_90d: int = 0
    contributors: list[dict] = field(default_factory=list)
    last_commit_iso: str = ""
    days_since_commit: int | None = None
    branches_remote: int = 0
    tags: int = 0
    readme: bool = False
    license: bool = False
    ci: bool = False
    tests_present: bool = False
    lockfile: bool = False
    gitignore_present: bool = False
    env_gitignored: bool = False
    env_tracked: bool = False
    secret_findings: list[dict] = field(default_factory=list)
    todo_fixme: int = 0
    largest_blobs: list[dict] = field(default_factory=list)
    health_score: int = 100
    findings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        data = dict(self.__dict__)
        data["monitoring_plan"] = monitoring_plan(self)
        return data


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60,
    )


def _git_ok(args: list[str], cwd: Path) -> str:
    result = _git(args, cwd)
    return result.stdout if result.returncode == 0 else ""


def resolve_target(target: str, work_root: Path | None = None) -> Path:
    candidate = Path(target).expanduser()
    if candidate.exists():
        resolved = candidate.resolve()
        toplevel = _git(["rev-parse", "--show-toplevel"], resolved if resolved.is_dir() else resolved.parent)
        top = toplevel.stdout.strip()
        if toplevel.returncode == 0 and top:
            return Path(top)
        return resolved
    looks_remote = (
        target.startswith(("http://", "https://", "git@", "ssh://"))
        or target.endswith(".git")
        or ("/" in target and " " not in target and ":" not in target.split("/")[0])
    )
    if not looks_remote:
        raise GitIntelError(f"target is neither a local path nor a git URL: {target}")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", target.rstrip("/").rstrip(".git").split("/")[-1]) or "repo"
    root = Path(work_root) if work_root else (DATA_DIR / "gitintel")
    dest = root / slug
    root.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        _git(["fetch", "--prune", "--quiet"], dest)
        return dest
    clone = subprocess.run(
        ["git", "clone", "--quiet", target, str(dest)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if clone.returncode != 0:
        raise GitIntelError(f"git clone failed: {clone.stderr.strip() or clone.stdout.strip()}")
    return dest


def scan_repo(target: str, work_root: Path | None = None) -> GitIntelReport:
    repo = resolve_target(target, work_root)
    if not (repo / ".git").exists() and not _git_ok(["rev-parse", "--is-inside-work-tree"], repo):
        raise GitIntelError(f"not a git repository: {repo}")

    report = GitIntelReport(target=target, path=str(repo), scanned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    tracked = _git_ok(["ls-files"], repo).splitlines()
    tracked_set = set(tracked)

    report.default_branch = (
        _git_ok(["symbolic-ref", "--short", "HEAD"], repo).strip()
        or _git_ok(["rev-parse", "--abbrev-ref", "HEAD"], repo).strip()
    )
    report.commits_total = int(_git_ok(["rev-list", "--count", "HEAD"], repo).strip() or "0")
    report.commits_90d = int(_git_ok(["rev-list", "--count", "--since=90 days ago", "HEAD"], repo).strip() or "0")

    shortlog = _git_ok(["shortlog", "-sne", "HEAD"], repo)
    contributors = []
    for line in shortlog.splitlines():
        match = re.match(r"\s*(\d+)\s+(.*)", line)
        if match:
            contributors.append({"commits": int(match.group(1)), "name": match.group(2).strip()})
    contributors.sort(key=lambda item: item["commits"], reverse=True)
    report.contributors = contributors[:10]

    last_iso = _git_ok(["log", "-1", "--format=%cI", "HEAD"], repo).strip()
    report.last_commit_iso = last_iso
    if last_iso:
        try:
            last_dt = datetime.fromisoformat(last_iso)
            report.days_since_commit = max((datetime.now(timezone.utc) - last_dt).days, 0)
        except ValueError:
            report.days_since_commit = None

    report.branches_remote = len([b for b in _git_ok(["branch", "-r"], repo).splitlines() if b.strip()])
    report.tags = len([t for t in _git_ok(["tag"], repo).splitlines() if t.strip()])

    names_lower = {Path(p).name.lower() for p in tracked}
    dirs_lower = {str(Path(p).parent).lower() for p in tracked}

    report.readme = any(n == "readme.md" or n.startswith("readme.") for n in names_lower)
    report.license = any(n == "license" or n.startswith("license.") or n.startswith("licence") for n in names_lower)
    report.ci = any(d.startswith(".github/workflows") or d == ".github" for d in dirs_lower) or any(
        n in {".gitlab-ci.yml", "azure-pipelines.yml", "jenkinsfile", ".circleci"} for n in names_lower
    ) or any(Path(p).parts and Path(p).parts[0].lower() == ".circleci" for p in tracked)
    report.tests_present = (
        any(part in {"tests", "test", "__tests__", "spec"} for p in tracked for part in Path(p).parts)
        or any(n in {"pytest.ini", "tox.ini", "jest.config.js", "vitest.config.ts", "vitest.config.mjs"} for n in names_lower)
    )
    report.lockfile = any(
        n in {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "requirements.txt", "poetry.lock",
              "gemfile.lock", "go.sum", "cargo.lock", "composer.lock", "uv.lock"}
        for n in names_lower
    )
    gitignore = repo / ".gitignore"
    report.gitignore_present = bool(tracked and (".gitignore" in tracked_set))
    if gitignore.exists():
        ignore_text = gitignore.read_text(encoding="utf-8", errors="ignore")
        report.env_gitignored = bool(re.search(r"(^|\n)\s*\.env(\s|$|\n)", ignore_text))
    report.env_tracked = any(Path(p).name == ".env" or Path(p).name.startswith(".env.") and Path(p).suffix != ".example" for p in tracked)

    report.secret_findings = _scan_secrets(repo, tracked)

    todo_count = 0
    for p in tracked:
        if Path(p).suffix.lower() not in {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".md", ".sh", ".java", ".rb"}:
            continue
        file_path = repo / p
        try:
            if file_path.stat().st_size > _MAX_SCAN_BYTES:
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        todo_count += len(re.findall(r"\b(TODO|FIXME|HACK|XXX)\b", text))
    report.todo_fixme = todo_count

    blobs: list[tuple[int, str]] = []
    for line in _git_ok(["ls-tree", "-r", "-l", "HEAD"], repo).splitlines():
        match = re.match(r"^\S+\s+\S+\s+\S+\s+(\d+)\t(.+)$", line)
        if match:
            blobs.append((int(match.group(1)), match.group(2)))
    blobs.sort(reverse=True)
    report.largest_blobs = [
        {"path": path, "bytes": size, "over_limit": size > _LARGE_BLOB_BYTES} for size, path in blobs[:5]
    ]

    _score(report)
    return report


def _scan_secrets(repo: Path, tracked: list[str]) -> list[dict]:
    findings: list[dict] = []
    for p in tracked:
        file_path = repo / p
        try:
            if not file_path.is_file() or file_path.stat().st_size > _MAX_SCAN_BYTES:
                continue
            text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for label, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(text):
                findings.append({"path": p, "kind": label, "line": text.count("\n", 0, match.start()) + 1})
                if len(findings) >= 25:
                    return findings
    return findings


def _score(report: GitIntelReport) -> None:
    score = 100
    findings: list[str] = []

    def deduct(points: int, message: str) -> None:
        nonlocal score
        score -= points
        findings.append(message)

    if not report.readme:
        deduct(15, "No README — a DFY buyer cannot onboard without one.")
    if not report.license:
        deduct(10, "No LICENSE file — usage rights are undefined.")
    if not report.ci:
        deduct(8, "No CI configuration detected.")
    if not report.tests_present:
        deduct(10, "No tests or test runner configuration detected.")
    if not report.lockfile:
        deduct(5, "No dependency manifest or lockfile detected.")
    if not report.gitignore_present:
        deduct(5, "No .gitignore committed.")
    elif not report.env_gitignored:
        deduct(10, ".gitignore does not exclude .env — secrets are one commit away from leaking.")
    if report.env_tracked:
        deduct(25, "A real .env file is tracked in git. Rotate whatever it contains today.")
    if report.secret_findings:
        deduct(min(50, 25 * len(report.secret_findings)),
               f"{len(report.secret_findings)} possible secret(s) found in tracked files — see JSON manifest.")
    if report.days_since_commit is not None and report.days_since_commit > 180:
        deduct(10, f"No commits in {report.days_since_commit} days.")
    if len(report.contributors) <= 1:
        deduct(5, "Single contributor — bus factor is one.")
    if report.todo_fixme > 100:
        deduct(5, f"{report.todo_fixme} TODO/FIXME markers — maintenance debt is compounding.")
    if any(blob["over_limit"] for blob in report.largest_blobs):
        deduct(10, "Tracked blob(s) over 5 MB — history is bloating.")

    report.health_score = max(0, min(100, score))
    report.findings = findings


def monitoring_plan(report: GitIntelReport) -> dict:
    """DFY monitoring brief — what Xavier's team watches weekly per repo."""
    weekly = [
        {"watch": "Commit activity", "cadence": "weekly", "threshold": "0 commits for 30 days on an active client repo",
         "action": "Ping client (HIGH) only if money/legal/safety-relevant stagnation is confirmed; otherwise dashboard."},
        {"watch": "Open PRs & stale branches", "cadence": "weekly", "threshold": "PR waiting >7 days or >10 stale remote branches",
         "action": "Draft follow-up for client approval; queue in command center."},
        {"watch": "CI / build health", "cadence": "on every push + weekly sweep", "threshold": "2 consecutive red builds",
         "action": "Open an incident note; notify client before they notice publicly."},
        {"watch": "Secret & dependency drift", "cadence": "weekly", "threshold": "new secret pattern, new CVE in lockfile",
         "action": "Rotate/patch first, then notify. Silent unless customer-facing."},
        {"watch": "Health score trend", "cadence": "weekly", "threshold": "score drops >10 points week-over-week",
         "action": "Review findings list; attach remediation to next retainer invoice."},
    ]
    if not report.ci:
        weekly.append({"watch": "CI bootstrap", "cadence": "one-time, this week", "threshold": "n/a",
                       "action": "Add .github/workflows running the project's test suite on push."})
    if not report.tests_present:
        weekly.append({"watch": "Test bootstrap", "cadence": "one-time, this week", "threshold": "n/a",
                       "action": "Seed a smoke test + runner (pytest or vitest) so CI has something to gate on."})
    if report.env_tracked or report.secret_findings:
        weekly.append({"watch": "Secret remediation", "cadence": "immediate", "threshold": "n/a",
                       "action": "CRITICAL: rotate exposed credentials, purge from history, confirm .env in .gitignore."})
    checklist = [
        "Monday 09:00 — `python -m factory gitintel <repo> --out .data/reports` and diff health score.",
        "Skim diff of findings JSON; anything new gets an owner and a due date.",
        "If score fell or a HIGH item fired, draft the client note (Aloha agent drafts; human sends).",
        "Log outcome in events table; HIGH/CRITICAL go to the command center ping queue per frozen contract.",
        "Friday — 5-line client summary: shipped, broke, watched, asked, next.",
    ]
    return {
        "positioning": "DFY Repo Monitoring — done-for-you watch over a client's codebase, bundled with the R/R/R stages (Capture → Qualify → Retain) and sold at the Pro/KK tiers.",
        "suggested_packaging": [
            "Starter Pack ($297) — 4-week watch, weekly email, one remediation PR.",
            "Pro Build ($497) — ongoing monthly watch, CI babysitting, secret sweep, retainer report.",
            "KK OS Setup ($997) — full stack: watch + Aloha retention nudges + Echo lead follow-up for the client's own side hustle.",
        ],
        "watch_items": weekly,
        "operator_checklist": checklist,
        "escalation": "Money, legal, safety, refund → HIGH/CRITICAL ping (frozen contract). Everything else stays silent and lands in the dashboard.",
        "health_score": report.health_score,
        "findings": report.findings,
    }


def render_markdown(report: GitIntelReport) -> str:
    plan = monitoring_plan(report)
    contributors = "\n".join(f"- {c['name']} — {c['commits']} commits" for c in report.contributors) or "- (none)"
    blobs = "\n".join(f"- {b['path']} — {b['bytes']} bytes{' ⚠️ over 5 MB' if b['over_limit'] else ''}" for b in report.largest_blobs) or "- (none)"
    findings = "\n".join(f"- {f}" for f in report.findings) or "- No issues detected."
    watch = "\n".join(f"| {w['watch']} | {w['cadence']} | {w['threshold']} | {w['action']} |" for w in plan["watch_items"])
    packaging = "\n".join(f"- {p}" for p in plan["suggested_packaging"])
    checklist = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(plan["operator_checklist"]))

    return f"""# GIT-INTEL Brief — {report.target}

**Scanned:** {report.scanned_at} · **Path:** `{report.path}` · **Branch:** {report.default_branch}

## Verdict snapshot

| Metric | Value |
|---|---|
| Health score | **{report.health_score}/100** |
| Commits (total / last 90d) | {report.commits_total} / {report.commits_90d} |
| Days since last commit | {report.days_since_commit if report.days_since_commit is not None else 'unknown'} |
| Remote branches / tags | {report.branches_remote} / {report.tags} |
| TODO/FIXME markers | {report.todo_fixme} |

### Contributors
{contributors}

### Largest tracked blobs
{blobs}

### Hygiene
- README: {'yes' if report.readme else 'NO'} · LICENSE: {'yes' if report.license else 'NO'} · CI: {'yes' if report.ci else 'NO'}
- Tests: {'yes' if report.tests_present else 'NO'} · Lockfile/manifest: {'yes' if report.lockfile else 'NO'} · .gitignore: {'yes' if report.gitignore_present else 'NO'} · .env ignored: {'yes' if report.env_gitignored else 'NO'} · real .env tracked: {'YES — ROTATE' if report.env_tracked else 'no'}
- Possible secrets in tracked files: **{len(report.secret_findings)}**

### Findings
{findings}

---

# DFY Monitoring Plan (done-for-you, side-hustle / freelance ready)

{plan['positioning']}

**Packaging**
{packaging}

**Escalation**
{plan['escalation']}

**Weekly watch items**

| Watch | Cadence | Threshold | Action |
|---|---|---|---|
{watch}

**Operator checklist**
{checklist}
"""


def write_report(report: GitIntelReport, out_dir: str | Path | None = None) -> tuple[Path, Path]:
    out = Path(out_dir) if out_dir else (DATA_DIR / "reports")
    out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", Path(report.path).name) or "repo"
    stamp = report.scanned_at.replace(":", "").replace("+", "").replace("-", "")[:15]
    md_path = out / f"gitintel-{slug}-{stamp}.md"
    json_path = out / f"gitintel-{slug}-{stamp}.json"
    md_path.write_text(render_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report.as_dict(), indent=2, default=str), encoding="utf-8")
    return md_path, json_path
