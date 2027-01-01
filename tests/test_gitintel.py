import json
import subprocess
from pathlib import Path

import pytest

from factory import gitintel, gitmri


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample"
    repo.mkdir()
    env = {
        "GIT_AUTHOR_NAME": "Test Dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
        "GIT_COMMITTER_NAME": "Test Dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True, env=env,
                       capture_output=True, text=True)

    git("init", "-q", "-b", "main")
    (repo / "README.md").write_text("# Sample\nA test repo.\n")
    (repo / "LICENSE").write_text("MIT\n")
    (repo / ".gitignore").write_text(".env\nnode_modules/\n")
    (repo / "requirements.txt").write_text("fastapi\n")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_smoke.py").write_text("def test_ok():\n    assert True\n")
    (repo / "app.py").write_text("# TODO: tighten this\nprint('hi')\n")
    git("add", ".")
    git("commit", "-q", "-m", "initial")
    return repo


def test_scan_repo_healthy(tmp_path):
    repo = make_repo(tmp_path)
    report = gitintel.scan_repo(str(repo))
    assert report.commits_total == 1
    assert report.readme and report.license and report.tests_present and report.lockfile
    assert report.health_score >= 70
    plan = report.as_dict()["monitoring_plan"]
    assert plan["watch_items"] and plan["operator_checklist"]


def test_secret_detection(tmp_path):
    repo = make_repo(tmp_path)
    fake_aws_key = "AKIA" + "IOSFODNN7EXAMPLE"  # split so scanners don't flag the fixture itself
    (repo / "leak.py").write_text(f"AWS = '{fake_aws_key}'\n")
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "add", "."], cwd=repo, check=True, env=env, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "leak"], cwd=repo, check=True, env=env, capture_output=True)
    report = gitintel.scan_repo(str(repo))
    assert any(f["kind"] == "aws_access_key_id" for f in report.secret_findings)


def test_write_report(tmp_path):
    repo = make_repo(tmp_path)
    report = gitintel.scan_repo(str(repo))
    md_path, json_path = gitintel.write_report(report, tmp_path / "out")
    assert md_path.exists() and json_path.exists()
    md = md_path.read_text()
    assert "DFY Monitoring Plan" in md
    payload = json.loads(json_path.read_text())
    assert payload["health_score"] == report.health_score
    assert payload["monitoring_plan"]["suggested_packaging"]


def test_mri_verdict_on_healthy_repo(tmp_path):
    repo = make_repo(tmp_path)
    verdict = gitmri.diagnose(str(repo))
    assert verdict.verdict in {"MRI-PASS", "MRI-REVIEW"}
    assert verdict.exit_code() in (0, 1)
    ids = [f.id for f in verdict.findings]
    assert "MRI-05 Secret scan" in ids


def test_mri_fail_on_secret(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "keys.py").write_text("TOKEN = 'ghp_" + "a" * 36 + "'\n")
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "add", "."], cwd=repo, check=True, env=env, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "keys"], cwd=repo, check=True, env=env, capture_output=True)
    verdict = gitmri.diagnose(str(repo))
    assert verdict.verdict == "MRI-FAIL"
    assert verdict.exit_code() == 2


def test_resolve_target_rejects_garbage(tmp_path):
    with pytest.raises(gitintel.GitIntelError):
        gitintel.resolve_target("definitely not a repo path !!!")
