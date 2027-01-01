"""GIT-MRI — Meta Repo Intelligence. The final say before a repo ships.

    python -m factory mri <path-or-url>

Runs the full diagnostic panel (built on factory.gitintel) and issues one
of three verdicts:

    MRI-PASS    all gates green — safe to merge/ship
    MRI-REVIEW  non-blocking findings — ship only with eyes open
    MRI-FAIL    blocking findings — do not ship until fixed

Exit codes: 0 = PASS, 1 = REVIEW, 2 = FAIL. Wired for CI and pre-merge
gates. GIT-MRI does not fix anything; it decides. Fixes are Pono's job.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from factory.gitintel import GitIntelReport, scan_repo


@dataclass(frozen=True)
class Finding:
    id: str
    passed: bool
    blocker: bool
    detail: str
    remediation: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "passed": self.passed,
            "blocker": self.blocker,
            "detail": self.detail,
            "remediation": self.remediation,
        }


@dataclass
class MriVerdict:
    target: str
    verdict: str  # MRI-PASS | MRI-REVIEW | MRI-FAIL
    score: int
    findings: list[Finding] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "target": self.target,
            "verdict": self.verdict,
            "score": self.score,
            "findings": [f.as_dict() for f in self.findings],
        }

    def exit_code(self) -> int:
        return {"MRI-PASS": 0, "MRI-REVIEW": 1, "MRI-FAIL": 2}[self.verdict]


def diagnose(target: str, work_root: Path | None = None, run_tests: bool = False) -> MriVerdict:
    report = scan_repo(target, work_root=work_root)
    findings = _panel(report)
    if run_tests:
        findings.append(_test_gate(Path(report.path)))
    verdict = _verdict(report.health_score, findings)
    return MriVerdict(target=target, verdict=verdict, score=report.health_score, findings=findings)


def _panel(report: GitIntelReport) -> list[Finding]:
    findings: list[Finding] = []

    def check(fid: str, passed: bool, blocker: bool, ok: str, bad: str, remediation: str = "") -> None:
        findings.append(Finding(fid, passed, blocker, ok if passed else bad, "" if passed else remediation))

    check("MRI-01 README", report.readme, False,
          "README present.", "README missing.", "Write a README with run/test/deploy instructions.")
    check("MRI-02 LICENSE", report.license, False,
          "LICENSE present.", "LICENSE missing.", "Add a license (MIT unless the client objects).")
    check("MRI-03 CI", report.ci, False,
          "CI configured.", "No CI configuration.", "Add .github/workflows running tests on push.")
    check("MRI-04 .env hygiene", (not report.env_tracked) and report.env_gitignored, True,
          ".env not tracked and gitignored.", ".env risk: tracked file or missing .gitignore rule.",
          "git rm --cached .env; add .env to .gitignore; rotate exposed secrets.")
    check("MRI-05 Secret scan", not report.secret_findings, True,
          "No secret patterns in tracked files.",
          f"{len(report.secret_findings)} possible secret(s) found.",
          "Rotate the exposed credentials and purge them from history.")
    check("MRI-06 Tests", report.tests_present, False,
          "Tests present.", "No tests detected.", "Add a smoke test and wire it into CI.")
    check("MRI-07 Lockfile", report.lockfile, False,
          "Dependency manifest/lockfile present.", "No lockfile or manifest.",
          "Commit requirements.txt / package-lock.json so builds reproduce.")
    check("MRI-08 Large blobs", not any(b["over_limit"] for b in report.largest_blobs), False,
          "No tracked blob over 5 MB.", "Tracked blob(s) over 5 MB.",
          "Move binaries to releases/LFS; keep the tree lean.")
    check("MRI-09 Freshness", report.days_since_commit is None or report.days_since_commit <= 180, False,
          "Commit activity within 180 days.",
          f"No commits in {report.days_since_commit} days.",
          "Confirm the repo is meant to be quiet; archive it if it is done.")
    check("MRI-10 Health score", report.health_score >= 60, report.health_score < 40,
          f"Health score {report.health_score}/100.",
          f"Health score {report.health_score}/100.",
          "Work the gitintel findings list top-down; re-run MRI until green.")
    return findings


_TEST_CMDS: tuple[tuple[str, list[str]], ...] = (
    ("pytest.ini", ["python3", "-m", "pytest", "-x", "-q"]),
    ("package.json", ["npm", "test", "--", "--watchAll=false"]),
)


def _test_gate(repo: Path) -> Finding:
    for marker, cmd in _TEST_CMDS:
        if (repo / marker).exists():
            try:
                proc = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=600)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return Finding("MRI-T1 Tests run", False, False, f"Could not run tests: {exc}",
                               "Run the suite manually and attach the log.")
            passed = proc.returncode == 0
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-1:] or [""]
            return Finding("MRI-T1 Tests run", passed, False,
                           ("Test suite green. " if passed else "Test suite FAILED. ") + tail[0],
                           "Fix the failing tests before shipping.")
    return Finding("MRI-T1 Tests run", True, False, "No test runner markers found — gate skipped.", "")


def _verdict(score: int, findings: list[Finding]) -> str:
    if any((not f.passed) and f.blocker for f in findings):
        return "MRI-FAIL"
    if any(not f.passed for f in findings) or score < 70:
        return "MRI-REVIEW"
    return "MRI-PASS"


def render_text(verdict: MriVerdict) -> str:
    lines = [f"GIT-MRI · {verdict.target} · {verdict.verdict} · score {verdict.score}/100"]
    for finding in verdict.findings:
        mark = "PASS" if finding.passed else ("BLOCK" if finding.blocker else "WARN")
        lines.append(f"  [{mark}] {finding.id}: {finding.detail}")
        if not finding.passed and finding.remediation:
            lines.append(f"         -> {finding.remediation}")
    return "\n".join(lines)


def main_json(verdict: MriVerdict) -> str:
    return json.dumps(verdict.as_dict(), indent=2)
