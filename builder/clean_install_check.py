#!/usr/bin/env python3
"""独立安装验收（I0/I1/I2 通用入口）。

检查：无开发者路径、无凭据、当前构建可打开、capability manifest 有效。
不执行网络请求；不读取开发者数据库。
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CURRENT = DATA / "current"
BANNED = ("harness",)  # generic marker; no developer path baked into the public release


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    results = {}
    lock = ROOT / "providers.lock.json"
    text = lock.read_text(encoding="utf-8-sig") if lock.exists() else ""
    results["no_developer_path_in_lock"] = not any(b in text for b in BANNED)
    results["no_env_graph_snapshot"] = "ONTBREED_GRAPH_SNAPSHOT" not in os.environ
    results["no_hardcoded_secret"] = "breeding_password" not in text and "password" not in text.lower()
    build = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None
    results["has_current_build"] = bool(build)
    db_ok = False
    if build:
        base = DATA / "staging" / build
        db = base / "ontbreed.sqlite"
        man = base / "manifest.json"
        try:
            con = sqlite3.connect(db)
            con.execute("SELECT count(*) FROM objects").fetchone()
            con.close()
            db_ok = True
        except Exception:
            db_ok = False
        results["db_openable"] = db_ok
        manifest_ok = False
        if man.exists():
            m = json.loads(man.read_text(encoding="utf-8"))
            import hashlib
            h = hashlib.sha256()
            with db.open("rb") as f:
                for b in iter(lambda: f.read(1 << 22), b""):
                    h.update(b)
            manifest_ok = (m.get("status") == "PASS_INDEX_COMPONENT"
                           and m.get("activation_scope") == "INDEX_COMPONENT_ONLY"
                           and m.get("hashes", {}).get("db_sha256") == h.hexdigest())
        results["manifest_valid_index_component"] = manifest_ok
    ok = all(results.values())
    print(json.dumps(results, indent=2) if a.json else "")
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
