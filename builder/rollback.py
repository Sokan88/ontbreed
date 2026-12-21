#!/usr/bin/env python3
"""回退到上一数据库版本（或指定构建），原子更新 data/current。"""
import argparse
import os
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
BUILDS = DATA / "builds"
CURRENT = DATA / "current"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", help="指定构建目录名；缺省回退到 current 的上一版本")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    builds = sorted([p.name for p in BUILDS.iterdir() if p.is_dir()]) if BUILDS.exists() else []
    if a.list:
        cur = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None
        print("builds:", builds)
        print("current:", cur)
        return 0
    if not builds:
        print("no builds", file=sys.stderr)
        return 1
    cur = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None
    target = a.to
    if not target:
        if cur not in builds or builds.index(cur) == 0:
            print("no previous build to roll back to", file=sys.stderr)
            return 1
        target = builds[builds.index(cur) - 1]
    if target not in builds:
        print(f"unknown build {target}", file=sys.stderr)
        return 1
    if not (BUILDS / target / "capability_manifest.json").exists():
        print(f"build {target} has no validated manifest", file=sys.stderr)
        return 1
    tmp = CURRENT.with_suffix(".tmp")
    tmp.write_text(target, encoding="utf-8")
    os.replace(tmp, CURRENT)
    print(f"rolled back: {cur} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
