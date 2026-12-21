#!/usr/bin/env python3
"""CLI for the OntBreeding unified resource manager.

Examples (paths are examples, not bundled data):
  python -m resource_manager list
  python -m resource_manager plan --capability qtl_interval_gene_query
  python -m resource_manager install --recipe data_recipes/gddh13_genome.json \
      --source <GFF3.gz> --db <user>/databases/ontbreed.sqlite \
      --license-record <typed-record.json>
  python -m resource_manager status --db <user>/databases/ontbreed.sqlite
  python -m resource_manager verify --db <user>/databases/ontbreed.sqlite
  python -m resource_manager rollback --db <user>/databases/ontbreed.sqlite --resource gdr_qtl_apple
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import actions, manager

HERE = Path(__file__).resolve().parent
RECIPES = HERE.parent / "data_recipes"


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    return code


def db_default(args):
    if getattr(args, "db", None):
        return args.db
    if getattr(args, "data_dir", None):
        return str(Path(args.data_dir) / "databases" / "ontbreed.sqlite")
    return str(Path.home() / "OntBreeding-user-data" / "databases" / "ontbreed.sqlite")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ontbreed-resources")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list")
    p.add_argument("--recipes", default=str(RECIPES))

    p = sub.add_parser("plan")
    p.add_argument("--capability", required=True)
    p.add_argument("--db", default=None)
    p.add_argument("--recipes", default=str(RECIPES))

    p = sub.add_parser("install")
    p.add_argument("--recipe", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--license-record", required=True)
    p.add_argument("--adopt-existing", action="store_true")

    p = sub.add_parser("status")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)

    p = sub.add_parser("verify")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--qtl-id", default=None)

    p = sub.add_parser("rollback")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--resource", required=True)
    p.add_argument("--target-version", default=None)

    p = sub.add_parser("action")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--qtl-id", required=True)
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--purpose", default="local_display",
                   choices=["local_display", "export", "model_transfer", "service", "redistribute"])

    p = sub.add_parser("marker")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--marker-id", required=True)
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--purpose", default="local_display",
                   choices=["local_display", "export", "model_transfer", "service", "redistribute"])

    p = sub.add_parser("sequence")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--gene-id", required=True)
    p.add_argument("--kind", default="cds", choices=["cds", "protein"])
    p.add_argument("--purpose", default="local_display",
                   choices=["local_display", "export", "model_transfer", "service", "redistribute"])

    p = sub.add_parser("region")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--chr", required=True)
    p.add_argument("--start", required=True, type=int)
    p.add_argument("--end", required=True, type=int)
    p.add_argument("--purpose", default="local_display",
                   choices=["local_display", "export", "model_transfer", "service", "redistribute"])

    p = sub.add_parser("annotations")
    p.add_argument("--db", default=None)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--gene-id", required=True)
    p.add_argument("--purpose", default="local_display",
                   choices=["local_display", "export", "model_transfer", "service", "redistribute"])

    a = ap.parse_args(argv)
    if a.cmd == "list":
        return out({"status": "OK", "resources": manager.list_recipes(a.recipes)})
    if a.cmd == "plan":
        recs = manager.list_recipes(a.recipes)
        return out(manager.plan(recs, a.capability, a.db))
    if a.cmd == "install":
        db = db_default(a)
        r = manager.install(a.recipe, a.source, db, a.license_record, a.adopt_existing)
        return out(r, 0 if r.get("status") in ("OK", "NOOP_ALREADY_INSTALLED") else 2)
    if a.cmd == "status":
        return out(manager.status(db_default(a)))
    if a.cmd == "verify":
        db = db_default(a)
        st = manager.status(db)
        if Path(db).is_file():
            import sqlite3
            from contextlib import closing
            from .native_snapshot import is_clone,check
            with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True)) as probe:
                if is_clone(probe):
                    try:
                        check(probe)
                        ver={r['resource_id']:manager.verify_active_tables(probe,r['resource_id'],r['version']) for r in st['resources']}
                        if not ver or any(x['status']!='OK' for x in ver.values()):return out({'status':'BLOCKED','verification':ver},2)
                        st['native_verification']=ver
                    except Exception as e:return out({'status':'BLOCKED','reason':str(e)},2)
        caps = actions.resource_capabilities(db) if Path(db).exists() else {}
        action = None
        if caps.get("qtl_interval_gene_query"):
            qid = a.qtl_id
            if not qid:
                import sqlite3
                c = sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)
                row = c.execute("SELECT qtl_id FROM apple_qtl WHERE chr IN (SELECT DISTINCT chr FROM gddh13_gene) ORDER BY qtl_id LIMIT 1").fetchone()
                c.close()
                qid = row[0] if row else None
            if qid:
                action = actions.qtl_interval_genes(db, qid)
        return out({"status": "OK", "db": db, "resources": st["resources"], "capabilities": caps,
                    "scientific_action": action,"native_verification":st.get("native_verification")})
    if a.cmd == "rollback":
        return out(manager.rollback(db_default(a), a.resource, a.target_version), 0)
    if a.cmd == "action":
        return out(actions.qtl_interval_genes(db_default(a), a.qtl_id, a.limit, a.purpose),
                   0)
    if a.cmd == "marker":
        return out(actions.marker_interval_genes(db_default(a), a.marker_id, a.limit, a.purpose),
                   0)
    if a.cmd == "sequence":
        return out(actions.sequence_record(db_default(a), a.gene_id, a.kind, a.purpose), 0)
    if a.cmd == "region":
        return out(actions.genome_region(db_default(a), a.chr, a.start, a.end, a.purpose), 0)
    if a.cmd == "annotations":
        return out(actions.gene_annotations(db_default(a), a.gene_id, a.purpose), 0)
    return out({"status": "BLOCKED", "reason": "unknown command"}, 2)


if __name__ == "__main__":
    sys.exit(main())
