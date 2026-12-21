#!/usr/bin/env python3
"""Install one real OA JATS article into a fresh SQLite DB for CI.

The workflow downloads a single Europe PMC open-access XML file, then runs
this script. It never uploads GDR, Genesys, KEGG or the developer's database.
A typed local-research record is written; redistribution remains DENY.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="extracted package root")
    ap.add_argument("--jats", required=True, help="directory containing exactly one JATS XML")
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--pmcid", default="PMC10059968")
    ap.add_argument("--version", default="cleanhost-2026-12-11")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    jats = Path(args.jats).resolve()
    outdir = Path(args.out).resolve().parent if args.out else root
    outdir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(root))
    from resource_manager.manager import sha256_path

    files = sorted(p.name for p in jats.glob("*.xml"))
    if len(files) != 1:
        raise SystemExit("expected exactly one XML in %s, found %s" % (jats, files))
    from ci_oa_scope import make_recipe_record
    try:
        recipe, record = make_recipe_record(jats, args.pmcid, args.version, sha256_path(jats))
    except (ValueError, OSError) as exc:
        print(json.dumps({"status":"BLOCKED", "reason":"CI_OA_RIGHTS_OR_IDENTITY_UNVERIFIED", "detail":str(exc)}))
        return 2
    recipe_path = outdir / "literature_cleanhost_recipe.json"
    recipe_path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    license_path = outdir / "literature_cleanhost_license.json"
    license_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "resource_manager", "install",
                        "--recipe", str(recipe_path), "--source", str(jats),
                        "--db", str(Path(args.db).resolve()), "--license-record", str(license_path)],
                       cwd=str(root), capture_output=True, text=True, encoding="utf-8", env=env, timeout=600)
    out = (r.stdout or "").strip()
    install = {}
    if out:
        try:
            install = json.loads(out)
        except Exception:
            try:
                install = json.loads(out.splitlines()[-1])
            except Exception:
                install = {"raw": out[-2000:]}
    s = subprocess.run([sys.executable, "-m", "resource_manager", "status", "--db", str(Path(args.db).resolve())],
                       cwd=str(root), capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    status = {}
    try:
        status = json.loads((s.stdout or "").strip())
    except Exception:
        status = {"raw": (s.stdout or "")[-2000:]}
    ok = install.get("status") == "OK"
    result = {"status": "PASS" if ok else "FAIL",
              "install_status": install.get("status"),
              "install": install, "status_summary": status, "recipe": str(recipe_path),
              "license_record": str(license_path), "jats_files": files,
              "pmcid": args.pmcid,
              "limits": ["one OA article, not the 298-file benchmark",
                         "local research only; redistribution DENY"],
              "returncode": r.returncode}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
