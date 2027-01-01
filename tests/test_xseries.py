import json
import subprocess
from pathlib import Path

import pytest

from factory import gitdiagram, gitingest, gitmcp, gitreverse


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample"
    repo.mkdir()
    env = {"GIT_AUTHOR_NAME": "Dev", "GIT_AUTHOR_EMAIL": "d@e.c",
           "GIT_COMMITTER_NAME": "Dev", "GIT_COMMITTER_EMAIL": "d@e.c",
           "PATH": "/usr/bin:/bin:/usr/local/bin"}

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True, env=env, capture_output=True)

    git("init", "-q", "-b", "main")
    (repo / "README.md").write_text("# Sample\nOverview of the sample project.\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "GUIDE.md").write_text("# Guide\nHow to use the sample.\n")
    (repo / "pkg").mkdir()
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "core.py").write_text("import pkg.util\nprint('core')\n")
    (repo / "pkg" / "util.py").write_text("X = 1\n")
    (repo / "app.js").write_text("import { x } from './lib.js';\nconsole.log(x);\n")
    (repo / "lib.js").write_text("export const x = 1;\n")
    git("add", ".")
    git("commit", "-q", "-m", "feat: initial import")
    (repo / "pkg" / "util.py").write_text("X = 2\n")
    git("add", ".")
    git("commit", "-q", "-m", "fix: correct util constant")
    return repo


def test_gitmcp_lists_and_reads_docs(tmp_path):
    repo = make_repo(tmp_path)
    docs = gitmcp.list_docs(str(repo))
    paths = {d["path"] for d in docs}
    assert "README.md" in paths and "docs/GUIDE.md" in paths
    assert all("title" in d for d in docs)

    outline = gitmcp.llms_txt(str(repo))
    assert "README.md" in outline

    doc = gitmcp.get_doc(str(repo), "README.md")
    assert "Sample" in doc["text"]
    with pytest.raises(ValueError):
        gitmcp.get_doc(str(repo), "../outside.md")


def test_gitreverse_explains_history(tmp_path):
    repo = make_repo(tmp_path)
    result = gitreverse.reverse_explain(str(repo))
    assert result["commits"] == 2
    assert result["conventional_commits"].get("feat") == 1
    assert result["conventional_commits"].get("fix") == 1
    assert "narrative" in result and "pkg" in result["top_directories"]


def test_gitingest_digest_contains_tree_and_files(tmp_path):
    repo = make_repo(tmp_path)
    result = gitingest.digest(str(repo))
    assert "## Tree" in result["digest"]
    assert "pkg/core.py" in result["digest"]
    assert result["files_included"] >= 4


def test_gitdiagram_resolves_imports(tmp_path):
    repo = make_repo(tmp_path)
    graph = gitdiagram.build_graph(str(repo))
    mermaid = graph["mermaid"]
    assert mermaid.startswith("graph LR")
    # python edge pkg/core.py -> pkg/util.py and js edge app.js -> lib.js
    pairs = {(e["from"], e["to"]) for e in graph["edges"]}
    assert ("pkg/core.py", "pkg/util.py") in pairs
    assert ("app.js", "lib.js") in pairs
