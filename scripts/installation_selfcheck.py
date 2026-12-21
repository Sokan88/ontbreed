#!/usr/bin/env python3
"""User-facing installation self-check.

Run from the installed package root:
    python scripts/installation_selfcheck.py --db <user-data>/databases/ontbreed.sqlite

It compares the installed files/registries with the release baseline, lists
installed/missing resources and writes installation_report.json and
capability_manifest.json. Software presence is not data availability.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path


TEXT_SUFFIXES = {".json", ".jsonl", ".js", ".mjs", ".py", ".yml", ".yaml",
                  ".html", ".css", ".md", ".txt", ".svg", ".xml"}


def sha(path: Path) -> str:
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n").rstrip(b"\n")
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default=".")
    ap.add_argument("--db", default=None)
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--outdir", default=".")
    args = ap.parse_args()
    env = Path(args.env).resolve()
    base = Path(args.baseline).resolve() if args.baseline else env / "baseline"
    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    release = read_json(base / "release_manifest.json")
    feature = read_json(base / "feature_baseline.json")
    routes = read_json(base / "research_routes_baseline.json")
    actions = read_json(base / "action_baseline.json")

    file_checks = []
    for item in release.get("files") or []:
        p = env / item["path"]
        actual = sha(p) if p.is_file() else None
        file_checks.append({"path": item["path"], "expected": item["sha256"],
                            "actual": actual,
                            "status": "PASS" if actual == item["sha256"] else "MISSING_OR_CHANGED"})
    changed = [x for x in file_checks if x["status"] != "PASS"]
    env_features = env / "release_audit/feature_inventory.json"
    env_routes = env / "release_audit/research_routes.json"
    actual_features = len(read_json(env_features)["features"]) if env_features.is_file() else 0
    actual_routes = len(read_json(env_routes)["routes"]) if env_routes.is_file() else 0
    expected_features = int(feature.get("features_total") or 0)
    expected_routes = int(routes.get("actual") or 19)

    resources = []
    resource_note = "NOT_INITIALIZED (no local database selected)"
    db = Path(args.db).resolve() if args.db else None
    if db and db.is_file():
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "rm_resource" in tables:
                for row in con.execute("SELECT resource_id, version, status, row_counts_json FROM rm_resource ORDER BY resource_id"):
                    resources.append({"resource_id": row[0], "version": row[1],
                                      "status": row[2], "rows": json.loads(row[3] or "{}")})
            resource_note = "LOCAL_DATABASE_READ_ONLY"
        finally:
            con.close()
    elif db:
        resource_note = "DB_NOT_FOUND (software can still be inspected; data is not initialized)"

    fingerprint = hashlib.sha256(
        "\n".join(f"{x['path']}={x['expected']}" for x in file_checks).encode("utf-8")
    ).hexdigest()
    software_ok = not changed and actual_features == expected_features and actual_routes == expected_routes
    report = {
        "schema": "ontbreed.installation_report.v1",
        "generated_at": "2026-12-11T17:45:00+0800",
        "installed_version": (read_json(env / "package.json").get("version")
                              if (env / "package.json").is_file() else None),
        "baseline_version": release.get("version"),
        "baseline_git_commit": release.get("git_commit"),
        "software_fingerprint": fingerprint,
        "software": {
            "status": "MATCH" if software_ok else "MISMATCH_OR_INCOMPLETE",
            "files_checked": len(file_checks),
            "files_changed_or_missing": len(changed),
            "changed": changed,
            "features_expected": expected_features,
            "features_actual": actual_features,
            "routes_expected": expected_routes,
            "routes_actual": actual_routes,
            "actions_expected": len(actions.get("actions") or []),
        },
        "data": {"status": resource_note, "resources": resources,
                 "missing_or_unavailable_is_not_a_deleted_feature": True},
        "result": "SOFTWARE_MATCH_DATA_PARTIAL" if software_ok and not resources else (
            "SOFTWARE_MATCH" if software_ok and resources else "SOFTWARE_MISMATCH_OR_INCOMPLETE"),
        "limits": ["Software presence is not a data licence.",
                   "No route is upgraded to causal proof by this report.",
                   "Resources absent from this profile remain visible in the capability manifest as unavailable."],
    }
    capability = {
        "schema": "ontbreed.capability_manifest.v1",
        "installed_version": report["installed_version"],
        "features_total": expected_features,
        "feature_ids": feature.get("feature_ids") or [],
        "routes_total": expected_routes,
        "route_ids": routes.get("ids") or [],
        "actions_total": len(actions.get("actions") or []),
        "action_ids": [a["id"] for a in actions.get("actions") or []],
        "resources": resources,
        "availability": {
            "software_registry": "PRESENT" if software_ok else "INCOMPLETE",
            "genome_annotation": "UNKNOWN_NOT_CHECKED", "germplasm": "UNKNOWN_NOT_CHECKED",
            "phenotype": "UNKNOWN_NOT_CHECKED", "kegg": "UNKNOWN_NOT_CHECKED",
            "literature": "UNKNOWN_NOT_CHECKED",
        },
        "resource_note": resource_note,
    }
    (outdir / "installation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (outdir / "capability_manifest.json").write_text(
        json.dumps(capability, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": report["result"], "software": report["software"]["status"],
                      "features": f"{actual_features}/{expected_features}",
                      "routes": f"{actual_routes}/{expected_routes}",
                      "resources": len(resources), "data": resource_note},
                     ensure_ascii=False))
    return 0 if software_ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
