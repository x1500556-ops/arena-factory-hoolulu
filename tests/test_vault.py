from pathlib import Path

from factory import rag, vault


def make_vault(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    root.mkdir()
    (root / "MOC.md").write_text(
        "# Map of Content\nCentral hub. Links to [[Alpha]] and [[Beta]] and [[Gamma]].\n" + "hub " * 40
    )
    (root / "Alpha.md").write_text(
        "# Alpha\nLinks to [[Beta]]. " + "alpha retrieval retention " * 30
    )
    (root / "Beta.md").write_text(
        "# Beta\nLinks to [[Gamma]]. " + "beta pipeline leads close " * 30
    )
    (root / "Gamma.md").write_text("# Gamma\nNo outbound links here. " + "gamma deliver retain " * 30)
    (root / "lonely.md").write_text("# Lonely\n" + "orphan " * 40)
    (root / "empty.md").write_text("")
    (root / ".obsidian").mkdir()
    (root / ".obsidian" / "workspace.md").write_text("hidden workspace file, must be skipped")
    return root


def test_vault_scan_finds_notes_and_links(tmp_path):
    report = vault.scan_vault(make_vault(tmp_path))
    assert report.notes == 6  # .obsidian skipped
    assert report.total_links >= 5


def test_vault_orphans_and_empty(tmp_path):
    report = vault.scan_vault(make_vault(tmp_path))
    assert any("lonely" in o for o in report.orphans)
    assert any("empty" in e for e in report.empty_notes)


def test_vault_hubs_rank_moc_first(tmp_path):
    report = vault.scan_vault(make_vault(tmp_path))
    assert report.hubs and report.hubs[0]["note"] == "moc"


def test_vault_report_written(tmp_path):
    report = vault.scan_vault(make_vault(tmp_path))
    md_path, json_path = vault.write_report(report, tmp_path / "out")
    assert "VAULT-INTEL" in md_path.read_text()
    assert json_path.exists()


def test_rag_root_indexes_vault_notes(tmp_path):
    root = make_vault(tmp_path)
    result = rag.answer("retention retrieval alpha", k=2, root=root)
    assert result["hits"], "vault root should yield cited hits"
    sources = [h["source"] for h in result["hits"]]
    assert any(s.endswith(".md") for s in sources)
    assert all(".obsidian" not in s for s in sources)
