#!/usr/bin/env python3
"""Build a deterministic software/feature baseline for OntBreeding releases.

The baseline records what the current plugin actually contains. It is not a
scientific claim and it does not grant data or redistribution rights.

Usage (from the plugin root):
    python scripts/build_baseline.py
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "baseline"


TEXT_SUFFIXES = {".json", ".jsonl", ".js", ".mjs", ".py", ".yml", ".yaml",
                  ".html", ".css", ".md", ".txt", ".svg", ".xml"}


def canonical_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n").rstrip(b"\n")
    return data


def sha(path: Path) -> str:
    return hashlib.sha256(canonical_bytes(path)).hexdigest()


def entry(rel: str) -> dict:
    p = ROOT / rel
    return {"path": rel, "sha256": sha(p), "bytes": p.stat().st_size}


def read_json(rel: str):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "UNKNOWN_NOT_A_GIT_CHECKOUT"


def source_version() -> str:
    return json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]


def action_manifest() -> list[dict]:
    sys.path.insert(0, str(ROOT))
    from engine.action_registry import ACTIONS
    return [
        {
            "id": aid,
            "required_conditions": list(spec.get("required_conditions") or []),
            "optional_conditions": list(spec.get("optional_conditions") or []),
            "caller_override": spec.get("caller_override"),
            "description": spec.get("description"),
        }
        for aid, spec in sorted(ACTIONS.items())
    ]


def rule_methods() -> list[str]:
    sys.path.insert(0, str(ROOT))
    from engine.rules import Rules
    return sorted(
        n for n, v in inspect.getmembers(Rules, inspect.isfunction)
        if not n.startswith("_")
    )


def provider_contracts() -> dict:
    sys.path.insert(0, str(ROOT))
    from engine.provider import Provider
    methods = sorted(
        n for n, v in inspect.getmembers(Provider, inspect.isfunction)
        if not n.startswith("_")
    )
    return {
        "schema": "ontbreed.provider_contracts.v1",
        "source": entry("engine/provider.py"),
        "entities": ["Gene", "Marker", "QTL", "Accession", "Cultivar", "Trait"],
        "methods": methods,
        "semantic_rules": {
            "annotation_not_function": True,
            "pathway_membership_not_causation": True,
            "homology_not_identity": True,
            "cooccurrence_not_claim": True,
            "overlap_not_causal": True,
        },
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    feature_inv = read_json("release_audit/feature_inventory.json")
    routes = read_json("release_audit/research_routes.json")

    features = feature_inv.get("features") or []
    feature_ids = [f["id"] for f in features]
    if len(features) != 151:
        print("WARNING: feature count is %d, expected 151 from the frozen audit" % len(features), file=sys.stderr)
    feature_baseline = {
        "schema": "ontbreed.feature_baseline.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "source_version": source_version(),
        "source_inventory": entry("release_audit/feature_inventory.json"),
        "summary": feature_inv.get("summary"),
        "features_total": len(features),
        "feature_ids": feature_ids,
        "features": features,
        "note": "151 entries include multiple UI/API/tool entrances for the same scientific capability; "
                "this baseline keeps all entrances and does not claim 151 independent capabilities.",
    }
    (OUT / "feature_baseline.json").write_text(
        json.dumps(feature_baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    actions = action_manifest()
    action_baseline = {
        "schema": "ontbreed.action_baseline.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "source": entry("engine/action_registry.py"),
        "actions_total": len(actions),
        "actions": actions,
        "caller_override_forbidden": all(a["caller_override"] == "forbidden" for a in actions),
    }
    (OUT / "action_baseline.json").write_text(
        json.dumps(action_baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    route_items = routes.get("routes") or []
    route_ids = [r["id"] for r in route_items]
    if len(route_ids) != 19:
        print("WARNING: route count is %d, expected 19" % len(route_ids), file=sys.stderr)
    routes_baseline = {
        "schema": "ontbreed.research_routes_baseline.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "source": entry("release_audit/research_routes.json"),
        "expected": 19,
        "actual": len(route_ids),
        "ids": route_ids,
        "routes": route_items,
        "preserve_all": True,
        "route_status_semantics": "RESEARCH_ROUTE_NOT_CAUSAL_PROOF",
    }
    (OUT / "research_routes_baseline.json").write_text(
        json.dumps(routes_baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ontology_files = [
        "pack_publish/graph-data.js", "pack_publish/subgraph.json",
        "pack_publish/manifest.json", "pack_publish/published_manifest.json",
        "breeding_runtime/data/research_graph.json",
        "breeding_runtime/route_dossiers.json", "mappings.json", "zh_aliases.json",
    ]
    ontology = {
        "schema": "ontbreed.ontology_manifest.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "files": [entry(p) for p in ontology_files if (ROOT / p).is_file()],
        "route_count": len(route_ids),
        "route_ids": route_ids,
        "note": "Source knowledge pack. Hash equality proves identical packaged ontology; "
                "it does not upgrade any route to causal proof.",
    }
    (OUT / "ontology_manifest.json").write_text(
        json.dumps(ontology, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    rule_files = ["engine/rules.py", "engine/action_registry.py", "engine/phenotype_actions.py",
                  "engine/scope_gate.py"]
    rules = {
        "schema": "ontbreed.rule_manifest.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "files": [entry(p) for p in rule_files if (ROOT / p).is_file()],
        "rule_methods": rule_methods(),
        "action_ids": [a["id"] for a in actions],
        "four_states": ["SUPPORTED", "REFUTED", "UNKNOWN", "CONFLICTED"],
        "semantic_note": "Missing data is UNKNOWN; a user assertion is never upgraded to verified fact.",
    }
    (OUT / "rule_manifest.json").write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    frontend_files = [
        "index.js", "client.js",
        "breeding_runtime/index_decoupled.html",
        "network_runtime/index_decoupled.html", "icon.svg",
    ]
    locale_files = sorted(str(p.relative_to(ROOT)).replace("\\", "/")
                          for p in (ROOT / "locale").glob("*.json"))
    frontend = {
        "schema": "ontbreed.frontend_manifest.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "files": [entry(p) for p in frontend_files + locale_files if (ROOT / p).is_file()],
        "pages": 5,
        "page_routes": ["/network_ui", "/breeding_ui", "/network_ui_decoupled",
                        "/breeding_ui_decoupled", "/"],
        "note": "Front-end presence and byte identity; this manifest does not claim every page interaction passed.",
    }
    (OUT / "frontend_manifest.json").write_text(
        json.dumps(frontend, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    contracts = provider_contracts()
    (OUT / "provider_contracts.json").write_text(
        json.dumps(contracts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    release_files = [
        "package.json", "index.js", "client.js", "data-query.py",
        "engine/provider.py", "engine/rules.py", "engine/action_registry.py",
        "release_audit/feature_inventory.json", "release_audit/research_routes.json",
    ]
    release = {
        "schema": "ontbreed.release_manifest.v1",
        "generated_at": "2026-12-11T17:30:00+0800",
        "version": source_version(),
        "git_commit": git_commit(),
        "package_sha256": None,
        "fingerprints": {
            "feature_registry": feature_baseline["source_inventory"]["sha256"],
            "actions": action_baseline["source"]["sha256"],
            "research_routes": routes_baseline["source"]["sha256"],
            "ontology": ontology["files"],
            "rules": rules["files"],
            "frontend": frontend["files"],
            "provider_contracts": contracts["source"]["sha256"],
        },
        "files": [entry(p) for p in release_files if (ROOT / p).is_file()],
        "feature_count": len(features),
        "action_count": len(actions),
        "route_count": len(route_ids),
        "note": "One release for developer and user; no developer-only thin/full split. "
                "Hash identity is software identity, not data licence clearance.",
    }
    (OUT / "release_manifest.json").write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "out": str(OUT), "features": len(features), "actions": len(actions),
        "routes": len(route_ids), "version": release["version"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
