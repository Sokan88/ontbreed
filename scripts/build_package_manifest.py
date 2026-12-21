#!/usr/bin/env python3
"""Write a complete, byte-level file manifest for an extracted release package.

The manifest itself is intentionally excluded from its own file list (a file
cannot contain its own final hash). The release validator reports the manifest
hash separately. Run this only on a package tree that has already been cleaned.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", "__pycache__", "test-results", ".venv"}
MANIFEST_REL = "baseline/package_file_manifest.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    args = ap.parse_args()
    root = Path(args.package).resolve()
    files = []
    for p in root.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        r = str(p.relative_to(root)).replace("\\", "/")
        if r == MANIFEST_REL:
            continue
        data = p.read_bytes()
        files.append({"path": r, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    files.sort(key=lambda x: x["path"])
    version = None
    pkg = root / "package.json"
    if pkg.is_file():
        version = json.loads(pkg.read_text(encoding="utf-8")).get("version")
    manifest = {
        "schema": "ontbreed.package_file_manifest.v1",
        "package_version": version,
        "files_total": len(files),
        "manifest_excludes_self": True,
        "hash_algorithm": "sha256-raw-bytes",
        "files": files,
        "note": "Complete file-level manifest. The manifest file itself is not self-hashed; its hash is reported separately.",
    }
    out = root / MANIFEST_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": str(out), "files_total": len(files), "version": version}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
