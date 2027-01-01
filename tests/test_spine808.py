"""The SPINE808 manifest must tell the truth: schema, frozen flags, and
every map_to path that claims to exist actually exists on disk."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPINE = json.loads((ROOT / "core" / "SPINE808.json").read_text())
MCPIO = json.loads((ROOT / "config" / "mcp.io.contract.json").read_text())


def test_spine808_is_frozen():
    assert SPINE["frozen"] is True
    assert SPINE["change_policy"].startswith("Frozen")


def test_core_components_exact():
    ids = [c["id"] for c in SPINE["core"]]
    assert ids == ["PINCHY", "TEAMS6_24", "RSIS808", "VAULT808", "BOOMERANG", "MCPIO"]
    assert all(c["tier"] == "green" for c in SPINE["core"])


def test_modules_and_honesty():
    modules = {m["id"]: m for m in SPINE["modules"]}
    assert modules["X-IT"]["status"] == "IMPORTED"
    for m in modules.values():
        assert m["maps_to"], f"{m['id']} claims no implementation paths"
        for ref in m["maps_to"]:
            assert (ROOT / ref).exists(), f"{m['id']} -> missing {ref}"
    # adapter contracts referenced by the MCP IO contract must exist
    for adapter in MCPIO["external_adapters_required"]:
        token = adapter["status"].split("adapters/")[1].split(" —")[0].strip()
        assert (ROOT / "adapters" / token).exists()


def test_map_to_paths_exist():
    missing = []
    for section in ("core", "modules"):
        for item in SPINE[section]:
            for ref in item.get("maps_to", []):
                path = ref.split("(")[0].strip().split(" —")[0].strip()
                if not path or path.startswith(("core/FROZEN_CONTRACT",)):
                    continue
                if not (ROOT / path).exists():
                    missing.append(f"{item['id']}: {path}")
    assert not missing, f"manifest references missing paths: {missing}"


def test_mcp_io_contract_integrity():
    assert "REQUIRE adapters" in MCPIO["rule"] or "require adapters" in MCPIO["rule"]
    for adapter in MCPIO["adapters"]:
        assert adapter["input_schema"]["type"] == "object"
        assert "output_schema" in adapter
        assert adapter["money"] is False
        assert adapter["sends"] is False
        # every internal adapter maps to a real factory CLI subcommand
        match = re.search(r"-m factory (\w+)", adapter["maps_to"])
        assert match, adapter["name"]
        help_out = (ROOT / "factory" / "__main__.py").read_text()
        assert f'"{match.group(1)}"' in help_out


def test_comms_gate_adapter_is_manual_tap_only():
    gate = [a for a in MCPIO["external_adapters_required"] if "comms-gate" in a["surface"]]
    assert gate and "DRAFT ONLY" in gate[0]["required_adapter"]
    assert any("No adapter, no call" in r for r in MCPIO["hard_rules"])
