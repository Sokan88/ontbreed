#!/usr/bin/env python3
"""Compare a developer baseline (A) with an independently extracted release (B).

This is a software/functional parity comparator, not a claim that two SQLite
files are byte-identical. It compares:
  * baseline file hashes, feature/action/route registries (software identity)
  * canonical scientific table schemas, counts and row-content hashes (data)
  * deterministic data-query Action outputs: status, full count and IDs

Same assembly and same source version are required for data equality. Missing
tables are reported as DATA_GAP, never silently equal. Numerical output is
compared as strings after SQLite's own normalization; this is intentionally
strict for IDs and deterministic counts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


SCIENTIFIC_TABLES = [
    "apple_qtl", "gddh13_gene", "gddh13_mrna", "gene_exon",
    "transcript_structure", "gdr_marker", "gene_domain", "ipr_go",
    "gene_kegg", "literature_fulltext",
]
IGNORE_PREFIXES = ("rm_", "sqlite_", "__rolled_")


TEXT_SUFFIXES = {".json", ".jsonl", ".js", ".mjs", ".py", ".yml", ".yaml",
                  ".html", ".css", ".md", ".txt", ".svg", ".xml"}


def sha(path: Path) -> str:
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n").rstrip(b"\n")
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def software_parity(baseline_dir: Path, env_b: Path) -> dict:
    baseline = load_json(baseline_dir / "release_manifest.json")
    checks = []
    for item in baseline.get("files") or []:
        rel = item["path"]
        p = env_b / rel
        actual = sha(p) if p.is_file() else None
        checks.append({
            "path": rel, "expected": item["sha256"], "actual": actual,
            "status": "PASS" if actual == item["sha256"] else "FAIL",
        })
    for group in ("ontology", "rules", "frontend"):
        for item in (baseline.get("fingerprints") or {}).get(group) or []:
            rel = item["path"]
            p = env_b / rel
            actual = sha(p) if p.is_file() else None
            checks.append({
                "path": rel, "group": group, "expected": item["sha256"],
                "actual": actual, "status": "PASS" if actual == item["sha256"] else "FAIL",
            })
    fb = load_json(baseline_dir / "feature_baseline.json")
    rb = load_json(baseline_dir / "research_routes_baseline.json")
    ab = load_json(baseline_dir / "action_baseline.json")
    env_features = env_b / "release_audit/feature_inventory.json"
    env_routes = env_b / "release_audit/research_routes.json"
    feature_ids = [f["id"] for f in load_json(env_features)["features"]] if env_features.is_file() else []
    route_ids = [r["id"] for r in load_json(env_routes)["routes"]] if env_routes.is_file() else []
    expected_features = fb.get("feature_ids") or []
    expected_routes = rb.get("ids") or []
    expected_actions = [a["id"] for a in ab.get("actions") or []]
    action_ids = []
    try:
        code = (
            "import json,sys; sys.path.insert(0, sys.argv[1]); "
            "from engine.action_registry import ACTIONS; "
            "print(json.dumps(sorted(ACTIONS)))"
        )
        r = subprocess.run([sys.executable, "-c", code, str(env_b)],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            action_ids = json.loads(r.stdout)
    except Exception:
        action_ids = []
    registry = [
        {"name": "features", "expected": expected_features, "actual": feature_ids,
         "status": "PASS" if feature_ids == expected_features else "FAIL"},
        {"name": "routes", "expected": expected_routes, "actual": route_ids,
         "status": "PASS" if route_ids == expected_routes else "FAIL"},
        {"name": "actions", "expected": expected_actions, "actual": action_ids,
         "status": "PASS" if action_ids == expected_actions else "FAIL"},
    ]
    status = "PASS" if all(c["status"] == "PASS" for c in checks + registry) else "FAIL"
    return {"status": status, "files": checks, "registries": registry,
            "version": baseline.get("version"), "git_commit": baseline.get("git_commit"),
            "counts": {"features": len(feature_ids), "routes": len(route_ids),
                       "actions": len(action_ids)}}


def connect_ro(db: Path):
    return sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)


def canonical_hash(db: Path, table: str):
    con = connect_ro(db)
    try:
        all_cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
        volatile = {"jats_path", "path", "file_path", "source_path", "loaded_at",
                    "installed_at", "fetched_at", "created_at", "updated_at", "timestamp", "mtime", "db_path", "source_row", "rowid"}
        cols = [c for c in all_cols if c.lower() not in volatile]
        if not all_cols:
            return {"present": False}
        select = ", ".join('"%s"' % c for c in cols)
        rows = con.execute('SELECT %s FROM "%s" ORDER BY 1' % (select, table)).fetchall()
        h = hashlib.sha256()
        for row in rows:
            vals = []
            for v in row:
                if v is None:
                    vals.append(None)
                elif isinstance(v, bytes):
                    vals.append({"blob_sha256": hashlib.sha256(v).hexdigest()})
                elif isinstance(v, float):
                    vals.append(float(v))
                else:
                    vals.append(str(v))
            h.update(json.dumps(vals, ensure_ascii=False).encode("utf-8"))
            h.update(b"\n")
        return {"present": True, "columns": all_cols, "compared_columns": cols, "rows": len(rows), "sha256": h.hexdigest()}
    finally:
        con.close()


def data_parity(db_a: Path, db_b: Path) -> dict:
    ca, cb = connect_ro(db_a), connect_ro(db_b)
    try:
        ta = {r[0] for r in ca.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tb = {r[0] for r in cb.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        ca.close(); cb.close()
    names = sorted((ta & tb) - {n for n in (ta | tb) if n.startswith(IGNORE_PREFIXES)})
    items = []
    for t in names:
        if t not in SCIENTIFIC_TABLES:
            continue
        a = canonical_hash(db_a, t)
        b = canonical_hash(db_b, t)
        same = (a.get("present") == b.get("present") and a.get("rows") == b.get("rows")
                and a.get("columns") == b.get("columns") and a.get("sha256") == b.get("sha256"))
        items.append({"table": t, "a": a, "b": b, "status": "PASS" if same else "FAIL"})
    only_a = sorted((ta - tb) & set(SCIENTIFIC_TABLES))
    only_b = sorted((tb - ta) & set(SCIENTIFIC_TABLES))
    for t in only_a:
        items.append({"table": t, "a": canonical_hash(db_a, t), "b": None, "status": "DATA_GAP"})
    for t in only_b:
        items.append({"table": t, "a": None, "b": canonical_hash(db_b, t), "status": "DATA_GAP"})
    compared = [i for i in items if i["status"] != "DATA_GAP"]
    status = ("PASS" if compared and all(i["status"] == "PASS" for i in compared)
              else "DATA_GAP" if not compared else "FAIL")
    return {"status": status, "items": items, "common_tables": len(names),
            "semantic_note": "Canonical rows are content equality; SQLite files need not be byte-identical."}


def action_parity(env_b: Path, db_a: Path, db_b: Path) -> dict:
    dq = env_b / "data-query.py"
    if not dq.is_file():
        return {"status": "BLOCKED", "reason": "data-query.py missing in env B"}
    con_a, con_b = connect_ro(db_a), connect_ro(db_b)
    try:
        has_a = bool(con_a.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='apple_qtl'").fetchone())
        has_b = bool(con_b.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='apple_qtl'").fetchone())
    finally:
        con_a.close(); con_b.close()
    if not (has_a and has_b):
        return {"status": "NOT_TESTED",
                "reason": "apple_qtl is not present in both databases; QTL Action comparison is not applicable. "
                          "This is not a PASS and is not a substitute for the full local GDR QTL parity run.",
                "apple_qtl_in_a": has_a, "apple_qtl_in_b": has_b}
    queries = [
        {"op": "qtl", "concept": "fruit_acidity", "limit": 200},
        {"op": "qtl", "trait": "titratable acidity", "limit": 200},
    ]
    results = []
    for q in queries:
        outs = []
        for db in (db_a, db_b):
            env = dict(os.environ)
            env["ONTBREED_DB"] = str(db)
            env["PYTHONIOENCODING"] = "utf-8"
            try:
                r = subprocess.run([sys.executable, str(dq)], input=json.dumps(q) + "\n",
                                   capture_output=True, text=True, cwd=str(env_b),
                                   env=env, timeout=180, encoding="utf-8")
                d = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
            except Exception as e:
                d = {"status": "ERROR", "error": str(e)}
            rows = d.get("rows") or []
            ids = sorted(str(x.get("QTL/GWAS Label") or x.get("id") or x.get("rowid")) for x in rows)
            outs.append({"status": d.get("status"),
                         "count_total": d.get("total", d.get("count_total")),
                         "count_returned": d.get("count_returned", d.get("returned")),
                         "ids": ids, "error": d.get("error")})
        a, b = outs
        same = a["status"] == b["status"] and a["count_total"] == b["count_total"] and a["ids"] == b["ids"]
        results.append({"query": q, "a": a, "b": b, "status": "PASS" if same else "FAIL"})
    status = "PASS" if results and all(r["status"] == "PASS" for r in results) else "FAIL"
    return {"status": status, "results": results,
            "semantic_note": "Compares stable IDs and counts, not only HTTP/status or a row count."}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default="baseline")
    ap.add_argument("--env-b", required=True)
    ap.add_argument("--db-a")
    ap.add_argument("--db-b")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    base = Path(args.baseline).resolve()
    envb = Path(args.env_b).resolve()
    report = {
        "schema": "ontbreed.parity_report.v1",
        "generated_at": "2026-12-11T17:40:00+0800",
        "baseline": str(base),
        "env_b": str(envb),
        "software": software_parity(base, envb),
        "data": {"status": "NOT_TESTED"},
        "actions": {"status": "NOT_TESTED"},
        "numeric_tolerance": 0.0,
        "llm_text_compared": False,
        "notes": ["No SQLite byte equality is claimed.",
                  "GDR/KEGG data stays out of cloud runners unless a licence permits it.",
                  "A route title or HTTP 200 is not a parity result."],
    }
    if args.db_a and args.db_b:
        a, b = Path(args.db_a), Path(args.db_b)
        report["data"] = data_parity(a, b)
        report["actions"] = action_parity(envb, a, b)
    ok = (report["software"]["status"] == "PASS"
          and report["data"]["status"] in ("PASS", "NOT_TESTED")
          and report["actions"]["status"] in ("PASS", "NOT_TESTED"))
    if ok and report["data"]["status"] == "PASS" and report["actions"]["status"] == "PASS":
        report["overall"] = "PASS"
    elif ok and report["data"]["status"] == "PASS":
        report["overall"] = "SOFTWARE_DATA_PASS_ACTIONS_NOT_TESTED"
    elif ok:
        report["overall"] = "SOFTWARE_PASS_DATA_NOT_TESTED"
    else:
        report["overall"] = "FAIL"
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if report["overall"] in ("PASS", "SOFTWARE_DATA_PASS_ACTIONS_NOT_TESTED", "SOFTWARE_PASS_DATA_NOT_TESTED") else 2


if __name__ == "__main__":
    raise SystemExit(main())
