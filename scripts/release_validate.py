#!/usr/bin/env python3
"""Release-package validation with a complete file manifest and content checks.

This gate deliberately does not rely on file extensions alone. It rejects:
  * database/backup artifacts;
  * the monolithic knowledge/breeding pages that embed bulk research data;
  * local bindings/route mapping files;
  * private developer paths, including escaped JSON backslashes;
  * oversized HTML or inline JSON data payloads;
  * install docs that still recommend the legacy full-snapshot download;
  * files absent from baseline/package_file_manifest.json or with changed bytes.

A PASS here is a packaging/licence-hygiene gate only. It is not scientific
approval, data-licence clearance, or host-GUI acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TEXT_SUFFIXES = {".json", ".jsonl", ".js", ".mjs", ".py", ".yml", ".yaml",
                 ".html", ".css", ".md", ".txt", ".svg", ".xml"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "test-results", ".venv"}
FORBIDDEN_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".bak", ".BAK"}
FORBIDDEN_NAMES = {
    "network_runtime/index.html", "breeding_runtime/index.html",
    "breeding_runtime/bindings.local.json", "breeding_runtime/route_mappings.local.json",
}
MANIFEST_REL = "baseline/package_file_manifest.json"
RELEASE_MANIFEST_REL = "baseline/release_manifest.json"
PRIVATE_PATTERNS = [
    re.compile(r"D:\s*harness", re.I),
    re.compile(r"C:\s*Users", re.I),
    re.compile(r"\.dsh\s*[/\\]\s*dsh-runtimes", re.I),
    re.compile(r"graph-snapshots", re.I),
]
OLD_DOC_MARKERS = ["3.0.0-rc.1", "292 MB", "260 节点", "452 边", "install_data.py"]
MAX_HTML_BYTES = 120_000
MAX_INLINE_JSON_BYTES = 5_000
# Explicit build templates whose placeholder is substituted at build time.
TEMPLATE_DATA_ALLOWLIST = {"breeding_runtime/template.html"}


def sha_raw(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_baseline(path: Path) -> str:
    """Legacy baseline hash: normalized newlines and trailing newline for text files."""
    data = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b"\r\n", b"\n").rstrip(b"\n")
    return sha_raw(data)


def rel(p: Path, root: Path) -> str:
    return str(p.relative_to(root)).replace("\\", "/")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-manifest", action="store_true",
                    help="diagnostic only: do not require the complete manifest")
    args = ap.parse_args()
    root = Path(args.package).resolve()
    problems: list[str] = []
    checks: list[dict] = []
    private_hits: list[dict] = []
    forbidden_artifacts: list[str] = []
    embedded_data_hits: list[dict] = []
    unlisted_files: list[str] = []
    missing_files: list[str] = []
    manifest_hash_mismatches: list[str] = []

    base = root / "baseline"
    release_path = base / "release_manifest.json"
    release = json.loads(release_path.read_text(encoding="utf-8")) if release_path.is_file() else {}
    for item in release.get("files") or []:
        if item["path"] == RELEASE_MANIFEST_REL:
            continue  # a manifest cannot contain its own hash
        p = root / item["path"]
        ok = p.is_file() and sha_baseline(p) == item.get("sha256")
        checks.append({"path": item["path"], "status": "PASS" if ok else "FAIL"})
        if not ok:
            problems.append("file hash mismatch/missing: " + item["path"])
    for item in release.get("fingerprints", {}).get("ontology", []) or []:
        p = root / item["path"]
        ok = p.is_file() and sha_baseline(p) == item.get("sha256")
        checks.append({"path": item["path"], "status": "PASS" if ok else "FAIL"})
        if not ok:
            problems.append("ontology hash mismatch/missing: " + item["path"])

    # Every file (except the manifest itself) must be declared and byte-identical.
    manifest = None
    manifest_path = root / MANIFEST_REL
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append("package manifest is not valid JSON: " + str(exc))
    elif not args.no_manifest:
        problems.append("complete package manifest missing: " + MANIFEST_REL)

    current_files = {}
    for p in root.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        r = rel(p, root)
        current_files[r] = p
        data = p.read_bytes()
        low = r.lower()
        if p.suffix in FORBIDDEN_SUFFIXES or p.name.endswith((".BAK", ".bak")):
            forbidden_artifacts.append(r)
        if r in FORBIDDEN_NAMES or low.endswith(".local.json"):
            forbidden_artifacts.append(r)
        if low.endswith(".html"):
            if len(data) > MAX_HTML_BYTES:
                embedded_data_hits.append({"path": r, "reason": "html_bytes", "bytes": len(data)})
            text = data.decode("utf-8", "ignore")
            for m in re.finditer(r'<script[^>]*type=["\']application/json["\'][^>]*>(.*?)</script>',
                                 text, re.I | re.S):
                body = m.group(1)
                if len(body.strip()) > MAX_INLINE_JSON_BYTES:
                    embedded_data_hits.append({"path": r, "reason": "inline_json", "bytes": len(body.strip())})
            if "__DATA__" in text or re.search(r"const\s+DATA\s*=\s*\{", text):
                # breeding_runtime/template.html is a build template: __DATA__ is replaced by
                # render.py at build time. It carries no bulk data and is intentionally shipped.
                if r not in TEMPLATE_DATA_ALLOWLIST:
                    embedded_data_hits.append({"path": r, "reason": "data_placeholder_or_literal"})
        if p.suffix.lower() in TEXT_SUFFIXES or p.name in {"package.json", "cordis.patch.yml"}:
            if r == "scripts/release_validate.py":
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            normalized = text.replace("\\\\", "\\")
            for pat in PRIVATE_PATTERNS:
                if pat.search(normalized):
                    private_hits.append({"path": r, "pattern": pat.pattern})
                    break

    if manifest is not None:
        declared = {e["path"]: e for e in manifest.get("files") or []}
        for r, p in current_files.items():
            if r in (MANIFEST_REL, RELEASE_MANIFEST_REL):
                continue
            if r not in declared:
                unlisted_files.append(r)
                continue
            expected = declared[r].get("sha256")
            actual = sha_raw(p.read_bytes())
            if expected != actual:
                manifest_hash_mismatches.append(r)
        for r in declared:
            if r not in current_files:
                missing_files.append(r)
        if unlisted_files:
            problems.append("files not in package manifest: " + ", ".join(sorted(unlisted_files)))
        if missing_files:
            problems.append("manifest files missing: " + ", ".join(sorted(missing_files)))
        if manifest_hash_mismatches:
            problems.append("manifest hash mismatches: " + ", ".join(sorted(manifest_hash_mismatches)))

    if forbidden_artifacts:
        problems.append("database/backup/local-config artifacts in package")
    if private_hits:
        problems.append("private developer paths found in package text")
    if embedded_data_hits:
        problems.append("embedded bulk data found in HTML")
    old_docs = []
    for doc in ("docs/install.md", "docs/data-build.md"):
        p = root / doc
        if p.is_file():
            text = p.read_text(encoding="utf-8", errors="ignore")
            for marker in OLD_DOC_MARKERS:
                if marker in text:
                    old_docs.append({"path": doc, "marker": marker})
    if old_docs:
        problems.append("install docs still contain legacy snapshot/version markers")

    feature_path = root / "release_audit/feature_inventory.json"
    route_path = root / "release_audit/research_routes.json"
    action_path = base / "action_baseline.json"
    counts = {
        "features": len(json.loads(feature_path.read_text(encoding="utf-8"))["features"]) if feature_path.is_file() else 0,
        "routes": int(json.loads(route_path.read_text(encoding="utf-8"))["actual"]) if route_path.is_file() else 0,
        "actions": int(json.loads(action_path.read_text(encoding="utf-8"))["actions_total"]) if action_path.is_file() else 0,
    }
    if counts["features"] != 151:
        problems.append("feature count != 151")
    if counts["routes"] != 19:
        problems.append("route count != 19")
    if counts["actions"] != 14:
        problems.append("action count != 14")

    status = "PASS" if not problems else "FAIL"
    report = {
        "schema": "ontbreed.release_validation.v2",
        "status": status,
        "package": str(root),
        "version": release.get("version"),
        "baseline_git_commit": release.get("git_commit"),
        "counts": counts,
        "checked_files": len(checks),
        "package_files": len(current_files),
        "manifest_files": len((manifest or {}).get("files") or []),
        "manifest_excludes_self": True,
        "manifest_sha256": sha_raw(manifest_path.read_bytes()) if manifest_path.is_file() else None,
        "problems": problems,
        "private_path_hits": private_hits,
        "forbidden_artifacts": sorted(set(forbidden_artifacts)),
        "embedded_data_hits": embedded_data_hits,
        "unlisted_files": unlisted_files,
        "missing_files": missing_files,
        "manifest_hash_mismatches": manifest_hash_mismatches,
        "old_doc_markers": old_docs,
        "checks": checks,
        "limits": ["No data licence review is performed here.",
                   "No host GUI interaction is performed here.",
                   "Package hash identity is separate from scientific approval.",
                   "PASS requires the complete package file manifest and content checks; it is not a licence grant."],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({"status": status, "counts": counts,
                      "problems": problems, "package_files": len(current_files),
                      "private_path_hits": len(private_hits),
                      "forbidden_artifacts": sorted(set(forbidden_artifacts)),
                      "embedded_data_hits": len(embedded_data_hits),
                      "unlisted_files": len(unlisted_files),
                      "manifest_hash_mismatches": len(manifest_hash_mismatches)},
                     ensure_ascii=False))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
