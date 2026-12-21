"""Unified, multi-resource OntBreeding resource manager.

Design goals:
  * never delete an existing user database or an unrelated resource table
  * parse into staging tables, validate, then activate in one SQLite transaction
  * keep the previous table set for explicit rollback
  * require a typed permission record; a boolean --accept-license is not enough
  * record source/recipe hashes, row counts, per-table content hashes and events
  * use only real source files and real scientific parsers
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path

from .parsers import PARSERS, VALIDATORS

SAFE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
META = [
    """CREATE TABLE IF NOT EXISTS rm_resource (
        resource_id TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL,
        installed_at TEXT NOT NULL, source_sha256 TEXT NOT NULL, recipe_sha256 TEXT NOT NULL,
        tables_json TEXT NOT NULL, row_counts_json TEXT NOT NULL, content_hash TEXT NOT NULL,
        license_json TEXT NOT NULL, assembly_id TEXT, taxon TEXT, coordinate_system TEXT,
        PRIMARY KEY(resource_id, version))""",
    """CREATE TABLE IF NOT EXISTS rm_active (
        resource_id TEXT PRIMARY KEY, version TEXT NOT NULL, activated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rm_table (
        table_name TEXT PRIMARY KEY, resource_id TEXT NOT NULL, version TEXT NOT NULL,
        rows INTEGER NOT NULL, content_hash TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rm_prev (
        resource_id TEXT NOT NULL, from_version TEXT NOT NULL, table_name TEXT NOT NULL,
        prev_table TEXT NOT NULL, created_at TEXT NOT NULL, to_version TEXT, prev_hash TEXT)""",
    """CREATE TABLE IF NOT EXISTS rm_event (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, resource_id TEXT NOT NULL,
        version TEXT NOT NULL, event TEXT NOT NULL, detail_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rm_license (
        resource_id TEXT NOT NULL, version TEXT NOT NULL, record_json TEXT NOT NULL,
        record_sha256 TEXT NOT NULL, accepted_at TEXT NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(resource_id, version))""",
]


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def sha256_path(path):
    """Hash one file or a directory tree (sorted relative path + content)."""
    p = Path(path)
    if p.is_file():
        return sha256_file(p)
    if not p.is_dir():
        raise FileNotFoundError(str(p))
    h = hashlib.sha256()
    for f in sorted((x for x in p.rglob("*") if x.is_file()), key=lambda x: x.relative_to(p).as_posix()):
        h.update(f.relative_to(p).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(bytes.fromhex(sha256_file(f)))
    return h.hexdigest()


def integrity_path(db_path):
    p = Path(db_path)
    return p.with_name(p.name + ".rm_integrity.json")


def write_integrity(db_path):
    """Write a small sidecar binding the whole DB file to its install state.

    Scientific actions use this cheap file-identity check instead of hashing a
    1.5 GB database on every query. The sidecar is outside the database, so the
    action itself never writes to the DB and never creates a missing DB file.
    """
    p = Path(db_path)
    con = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
    try:
        resources = []
        for rid, ver, at, sha, assembly_id, cs in con.execute(
                "SELECT r.resource_id,r.version,r.installed_at,r.source_sha256,r.assembly_id,r.coordinate_system "
                "FROM rm_resource r JOIN rm_active a ON a.resource_id=r.resource_id AND a.version=r.version "
                "ORDER BY r.resource_id"):
            tables = con.execute("SELECT table_name,rows,content_hash FROM rm_table WHERE resource_id=? AND version=? ORDER BY table_name",
                                 (rid, ver)).fetchall()
            resources.append({"resource_id": rid, "version": ver, "installed_at": at,
                              "source_sha256": sha, "assembly_id": assembly_id,
                              "coordinate_system": cs,
                              "tables": [{"table": t, "rows": n, "content_hash": h} for t, n, h in tables]})
    finally:
        con.close()
    st = p.stat()
    payload = {"scheme": "ontbreed-rm-integrity-v1", "db": str(p), "bytes": st.st_size,
               "mtime_ns": st.st_mtime_ns, "db_sha256": sha256_file(p),
               "generated_at": now(), "resources": resources}
    side = integrity_path(p)
    tmp = side.with_name(side.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, side)
    return {"path": str(side), "bytes": payload["bytes"], "mtime_ns": payload["mtime_ns"],
            "db_sha256": payload["db_sha256"], "resources": len(resources)}



def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def table_hash(con, table):
    cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
    order = ", ".join('"%s"' % c for c in cols)
    h = hashlib.sha256()
    h.update(json.dumps(cols).encode("utf-8"))
    for row in con.execute('SELECT * FROM "%s" ORDER BY %s' % (table, order)):
        h.update(repr(tuple(row)).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def ensure_meta(con):
    for ddl in META:
        con.execute(ddl)
    # additive migrations only; never drop user tables or registry history
    rcols = {r[1] for r in con.execute("PRAGMA table_info(rm_resource)")}
    for col in ("assembly_id", "taxon", "coordinate_system"):
        if col not in rcols:
            con.execute("ALTER TABLE rm_resource ADD COLUMN %s TEXT" % col)
    pcols = {r[1] for r in con.execute("PRAGMA table_info(rm_prev)")}
    for col in ("to_version", "prev_hash"):
        if col not in pcols:
            con.execute("ALTER TABLE rm_prev ADD COLUMN %s TEXT" % col)
    con.commit()


def table_exists(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def owner(con, table):
    try:
        return con.execute("SELECT resource_id, version FROM rm_table WHERE table_name=?", (table,)).fetchone()
    except sqlite3.OperationalError:
        return None


def verify_active_tables(con, resource_id, version):
    """Check that the currently registered tables still match their install hashes."""
    rows = con.execute("SELECT table_name,rows,content_hash FROM rm_table WHERE resource_id=? AND version=?", (resource_id, version)).fetchall()
    if not rows:
        return {"status": "BLOCKED", "reason": "no registered tables for active resource"}
    issues = []
    for table, expected_rows, expected_hash in rows:
        if not table_exists(con, table):
            from .native_snapshot import clone_view, check
            if clone_view(con, table):
                check(con)
            else:
                issues.append({"table": table, "reason": "missing"})
                continue
        n = con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
        h = table_hash(con, table)
        if n != expected_rows or h != expected_hash:
            issues.append({"table": table, "reason": "changed", "expected_rows": expected_rows,
                           "actual_rows": n, "expected_sha256": expected_hash, "actual_sha256": h})
    if issues:
        return {"status": "BLOCKED", "reason": "active resource tables were modified outside the manager", "issues": issues}
    return {"status": "OK", "tables_checked": len(rows)}


def load_recipe(path):
    r = json.loads(Path(path).read_text(encoding="utf-8"))
    rid = r.get("resource_id") or r.get("dataset_id")
    if not rid or not SAFE.match(rid):
        raise ValueError("recipe needs a safe resource_id")
    if not r.get("version"):
        raise ValueError("recipe needs version")
    if r.get("parser") not in PARSERS:
        raise ValueError("unknown parser: %s" % r.get("parser"))
    tables = r.get("tables") or []
    if not tables or any(not SAFE.match(t) for t in tables):
        raise ValueError("recipe needs safe table names")
    return r


def license_check(recipe, record_path):
    req = recipe.get("license") or {}
    mode = req.get("mode", "user_attestation")
    if not record_path:
        return {"status": "BLOCKED", "reason": "typed permission record required (--license-record)"}
    try:
        rec = json.loads(Path(record_path).read_text(encoding="utf-8"))
    except Exception as e:
        return {"status": "BLOCKED", "reason": "cannot read permission record: %s" % e}
    rid = recipe["resource_id"]
    if rec.get("resource_id") != rid:
        return {"status": "BLOCKED", "reason": "permission record resource_id mismatch"}
    for f in ("accepted_by", "accepted_at", "basis"):
        if not rec.get(f):
            return {"status": "BLOCKED", "reason": "permission record missing " + f}
    if mode == "verified":
        if rec.get("status") != "VERIFIED" or not rec.get("terms_url") or not rec.get("terms_version") or not rec.get("reviewed_at"):
            return {"status": "BLOCKED", "reason": "verified permission needs status=VERIFIED, terms_url, terms_version, reviewed_at"}
        effective = dict(req.get("permission") or {})
        effective["redistribute"] = "DENY" if effective.get("redistribute") != "ALLOW" else "ALLOW"
        return {"status": "OK", "mode": "verified", "record": rec, "effective": effective,
                "note": "verified term record supplied; redistribution still separately approved"}
    # user attestation: local research only; never grants redistribution
    if rec.get("local_research") not in (True, "true", "ALLOW", "ALLOWED"):
        return {"status": "BLOCKED", "reason": "permission record must explicitly allow local_research"}
    if str(rec.get("redistribute", "")).upper() in ("ALLOW", "YES", "TRUE"):
        return {"status": "BLOCKED", "reason": "user attestation cannot grant redistribution"}
    effective = dict(req.get("permission") or {})
    effective["local_research"] = "USER_ATTESTED_LOCAL_RESEARCH"
    effective["redistribute"] = "DENY"
    effective["service_provision"] = "DENY"
    effective["external_model_transfer"] = "DENY"
    return {"status": "OK", "mode": "user_attestation", "record": rec, "effective": effective,
            "note": "user attests lawful local access; no redistribution or service right is granted"}


def install(recipe_path, source_path, db_path, license_record_path, adopt_existing=False, log=print):
    from .native_snapshot import is_clone
    if Path(db_path).is_file():
        from contextlib import closing
        with closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro",uri=True)) as probe:
            if is_clone(probe):return {"status":"BLOCKED","reason":"native clone is sealed; rebuild from mutable source"}
    recipe = load_recipe(recipe_path)
    rid, ver = recipe["resource_id"], recipe["version"]
    source = Path(source_path)
    db_path = Path(db_path)
    if not source.exists():
        return {"status": "BLOCKED", "reason": "source not found", "source": str(source)}
    expected = (recipe.get("source") or {}).get("expected_sha256")
    if not expected:
        return {"status": "BLOCKED", "reason": "recipe has no source.expected_sha256"}
    got = sha256_path(source)
    if got.lower() != expected.lower():
        return {"status": "BLOCKED", "reason": "source sha256 mismatch", "expected": expected, "actual": got}
    auxiliary = []
    for aux in (recipe.get("source") or {}).get("auxiliary") or []:
        aux_path = source.with_name(aux.get("file_name") or "")
        if not aux_path.is_file():
            return {"status": "BLOCKED", "reason": "auxiliary source not found: " + str(aux_path)}
        aux_hash = sha256_file(aux_path)
        if aux.get("expected_sha256") and aux_hash.lower() != aux["expected_sha256"].lower():
            return {"status": "BLOCKED", "reason": "auxiliary source sha256 mismatch: " + aux_path.name,
                    "expected": aux["expected_sha256"], "actual": aux_hash}
        auxiliary.append({"file_name": aux_path.name, "sha256": aux_hash, "bytes": aux_path.stat().st_size})
    lic = license_check(recipe, license_record_path)
    if lic["status"] != "OK":
        return {"status": "BLOCKED", "reason": lic["reason"], "license": lic}

    if recipe.get("rc29_6b_scope") is not None:
        try:
            from .rc29_6b_scope import validate_scope
            validate_scope(recipe, lic["record"], source, sha256_file)
        except (ValueError, KeyError, TypeError, OSError) as e:
            return {"status": "BLOCKED", "reason": "6B scope validation: " + str(e)}

    db_path.parent.mkdir(parents=True, exist_ok=True)
    recipe_sha = sha256_file(recipe_path)
    assembly = recipe.get("assembly") or {}
    con = sqlite3.connect(str(db_path))
    con.execute("PRAGMA foreign_keys=ON")
    ensure_meta(con)
    # Hold one immediate write transaction from duplicate check through activation.
    # This serializes concurrent installs of the same resource/table set.
    con.execute("BEGIN IMMEDIATE")
    existing = con.execute(
        "SELECT version, source_sha256, content_hash, recipe_sha256 FROM rm_resource "
        "WHERE resource_id=? AND status='ACTIVE'", (rid,)).fetchone()
    if existing and existing[0] == ver:
        if existing[1] == got:
            if existing[3] and existing[3] != recipe_sha:
                con.rollback(); con.close()
                return {"status": "BLOCKED", "reason": "same version/source but recipe changed; bump the recipe version",
                        "resource_id": rid, "version": ver}
            integrity = verify_active_tables(con, rid, ver)
            con.rollback(); con.close()
            if integrity["status"] != "OK":
                return {"status": "BLOCKED", "reason": integrity["reason"],
                        "resource_id": rid, "version": ver, "integrity": integrity}
            side = write_integrity(db_path)
            return {"status": "NOOP_ALREADY_INSTALLED", "resource_id": rid, "version": ver,
                    "db": str(db_path), "content_hash": existing[2], "integrity": integrity,
                    "integrity_sidecar": side,
                    "note": "same resource version and source hash already active; tables verified and not rewritten"}
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "same version with different source hash; bump recipe version",
                "resource_id": rid, "version": ver}

    stage = "stage_%s_%s_" % (rid, hashlib.sha256((got + now()).encode()).hexdigest()[:8])
    stage_tables = []
    t0 = time.time()
    try:
        parser = PARSERS[recipe["parser"]]
        parsed = parser(con, str(source), stage, ver)
        stage_tables = [stage + t for t in parsed["tables"]]
        validator = VALIDATORS[recipe["parser"]]
        validation = validator(con, stage, recipe)
    except Exception as e:
        con.rollback()
        con.close()
        return {"status": "BLOCKED", "reason": "parse/validate failed: %s" % e,
                "resource_id": rid, "version": ver}

    # Pre-flight: never silently overwrite an unowned table.
    targets = list(parsed["tables"])
    planned = []
    for t in targets:
        if table_exists(con, t):
            own = owner(con, t)
            if own and own[0] == rid:
                planned.append((t, "replace_previous", own[1]))
            elif own is None and adopt_existing:
                planned.append((t, "adopt_legacy", None))
            else:
                con.rollback()
                con.close()
                return {"status": "BLOCKED", "reason": "target table exists and is not owned by this resource: " + t,
                        "resource_id": rid, "hint": "rerun with --adopt-existing only after inspecting the legacy table"}
        else:
            planned.append((t, "new", None))
    try:
        for t, action, oldver in planned:
            st = stage + t
            if action in ("replace_previous", "adopt_legacy"):
                prev = "__prev_%s_%s" % (t, re.sub(r"[^A-Za-z0-9_]", "_", oldver or "legacy"))
                prev_hash = table_hash(con, t)
                con.execute('ALTER TABLE "%s" RENAME TO "%s"' % (t, prev))
                con.execute("INSERT INTO rm_prev VALUES (?,?,?,?,?,?,?)",
                            (rid, oldver or "legacy", t, prev, now(), ver, prev_hash))
            con.execute('ALTER TABLE "%s" RENAME TO "%s"' % (st, t))
        # versioned indexes keep old and new table indexes from colliding
        for ix in recipe.get("indexes") or []:
            name = ix["name"] + "__" + re.sub(r"[^A-Za-z0-9_]", "_", ver)
            cols = ", ".join('"%s"' % c for c in ix["columns"])
            con.execute('CREATE INDEX IF NOT EXISTS "%s" ON "%s" (%s)' % (name, ix["table"], cols))
        counts = {t: con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] for t in targets}
        hashes = {t: table_hash(con, t) for t in targets}
        aggregate = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode("utf-8")).hexdigest()
        tables_json = json.dumps({t: {"table": t, "columns": [r[1] for r in con.execute('PRAGMA table_info("%s")' % t)]} for t in targets}, ensure_ascii=False)
        con.execute("INSERT OR REPLACE INTO rm_resource "
                    "(resource_id,version,status,installed_at,source_sha256,recipe_sha256,tables_json,"
                    "row_counts_json,content_hash,license_json,assembly_id,taxon,coordinate_system) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rid, ver, "ACTIVE", now(), got, recipe_sha, tables_json,
                     json.dumps(counts), aggregate, json.dumps(lic, ensure_ascii=False),
                     assembly.get("assembly_id"), assembly.get("taxon"), assembly.get("coordinate_system")))
        con.execute("UPDATE rm_resource SET status='SUPERSEDED' WHERE resource_id=? AND version<>? AND status='ACTIVE'", (rid, ver))
        con.execute("INSERT OR REPLACE INTO rm_active VALUES (?,?,?)", (rid, ver, now()))
        for t in targets:
            con.execute("INSERT OR REPLACE INTO rm_table VALUES (?,?,?,?,?)", (t, rid, ver, counts[t], hashes[t]))
        # staging indexes are renamed with the table but keep their staging names;
        # drop only those, never a user index that predates this install.
        for (ixname,) in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE ?", (stage + "%",)).fetchall():
            con.execute('DROP INDEX IF EXISTS "%s"' % ixname)
        rec_json = json.dumps(lic.get("record") or {}, ensure_ascii=False)
        con.execute("INSERT OR REPLACE INTO rm_license VALUES (?,?,?,?,?,?)",
                    (rid, ver, rec_json, sha256_json(lic.get("record") or {}), now(), lic["mode"]))
        con.execute("INSERT INTO rm_event VALUES (NULL,?,?,?,?,?)",
                    (now(), rid, ver, "INSTALL_ACTIVATED", json.dumps({"counts": counts, "hashes": hashes}, ensure_ascii=False)))
        con.commit()
    except Exception as e:
        con.rollback()
        con.close()
        return {"status": "BLOCKED", "reason": "activation failed and was rolled back: %s" % e,
                "resource_id": rid, "version": ver}
    con.close()
    side = write_integrity(db_path)
    return {"status": "OK", "resource_id": rid, "version": ver, "db": str(db_path),
            "bytes": db_path.stat().st_size, "source_sha256": got, "counts": counts,
            "content_hash": aggregate, "license": lic["effective"], "license_mode": lic["mode"],
            "assembly": assembly, "validation": validation, "auxiliary": auxiliary,
            "elapsed_s": round(time.time() - t0, 1), "integrity_sidecar": side,
            "note": "staged, validated, then activated; unrelated resources untouched"}


def status(db_path):
    p = Path(db_path)
    if not p.exists():
        return {"status": "OK", "db": str(p), "exists": False, "resources": []}
    con = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
    has_registry = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rm_resource'").fetchone()
    if not has_registry:
        con.close()
        return {"status": "OK", "db": str(p), "bytes": p.stat().st_size, "resources": [],
                "registry_present": False,
                "note": "no resource-manager registry in this database; nothing was written"}
    rows = con.execute("SELECT resource_id, version, installed_at, source_sha256, row_counts_json, "
                       "assembly_id, taxon, coordinate_system FROM rm_resource WHERE status='ACTIVE' ORDER BY resource_id").fetchall()
    out = []
    for rid, ver, at, sha, counts, assembly_id, taxon, coordinate_system in rows:
        tables = con.execute("SELECT table_name, rows, content_hash FROM rm_table WHERE resource_id=? AND version=? ORDER BY table_name", (rid, ver)).fetchall()
        lic = con.execute("SELECT status FROM rm_license WHERE resource_id=? AND version=?", (rid, ver)).fetchone()
        out.append({"resource_id": rid, "version": ver, "installed_at": at, "source_sha256": sha,
                    "assembly_id": assembly_id, "taxon": taxon, "coordinate_system": coordinate_system,
                    "counts": json.loads(counts), "tables": [{"table": t, "rows": n, "sha256": h} for t, n, h in tables],
                    "license_status": lic[0] if lic else "UNKNOWN"})
    con.close()
    return {"status": "OK", "db": str(p), "bytes": p.stat().st_size, "resources": out,
            "registry_present": True}


def rollback(db_path, resource_id, target_version=None):
    p = Path(db_path)
    if not p.is_file():
        return {"status": "BLOCKED", "reason": "database not found"}
    from .native_snapshot import is_clone
    from contextlib import closing
    with closing(sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)) as probe:
        if is_clone(probe):return {"status":"BLOCKED","reason":"native clone is sealed; use archive rollback"}
    con = sqlite3.connect(str(p))
    ensure_meta(con)
    con.execute("BEGIN IMMEDIATE")
    active = con.execute("SELECT version FROM rm_active WHERE resource_id=?", (resource_id,)).fetchone()
    if not active:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "resource not active"}
    current = active[0]
    if target_version is None:
        row = con.execute("SELECT from_version FROM rm_prev WHERE resource_id=? ORDER BY created_at DESC LIMIT 1", (resource_id,)).fetchone()
        if not row:
            con.rollback(); con.close()
            return {"status": "BLOCKED", "reason": "no previous table set for this resource"}
        target_version = row[0]
    if target_version == current:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "target version is already active"}
    target = con.execute("SELECT status,tables_json FROM rm_resource WHERE resource_id=? AND version=?", (resource_id, target_version)).fetchone()
    if not target:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "target version is not registered", "target_version": target_version}
    if target[0] not in ("SUPERSEDED", "ROLLED_BACK"):
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "target version status is not rollback-eligible", "target_status": target[0]}
    lic = con.execute("SELECT status FROM rm_license WHERE resource_id=? AND version=?", (resource_id, target_version)).fetchone()
    if not lic:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "target version has no permission record"}
    prev = con.execute(
        "SELECT table_name,prev_table,prev_hash FROM rm_prev WHERE resource_id=? AND from_version=? ORDER BY table_name",
        (resource_id, target_version)).fetchall()
    if not prev:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "no previous table set for target version", "target_version": target_version}
    try:
        expected = set((json.loads(target[1]) or {}).keys())
    except Exception:
        expected = set()
    if expected and expected != {r[0] for r in prev}:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "previous table set is incomplete/mixed", "target_version": target_version,
                "expected_tables": sorted(expected), "previous_tables": sorted(r[0] for r in prev)}
    try:
        stamp = re.sub(r"[^A-Za-z0-9_]", "_", now()) + "_" + uuid.uuid4().hex[:8]
        unverified = []
        for table, prev_table, prev_hash in prev:
            if not table_exists(con, prev_table):
                raise ValueError("previous table missing: " + prev_table)
            own = owner(con, table)
            if own and own[0] != resource_id:
                raise ValueError("current table is owned by another resource: " + table)
            if prev_hash:
                actual = table_hash(con, prev_table)
                if actual != prev_hash:
                    raise ValueError("previous table content changed: " + prev_table)
            else:
                unverified.append(table)
            if table_exists(con, table):
                con.execute('ALTER TABLE "%s" RENAME TO "%s"' % (table, "__rolled_%s_%s" % (table, stamp)))
            con.execute('ALTER TABLE "%s" RENAME TO "%s"' % (prev_table, table))
            con.execute("DELETE FROM rm_table WHERE table_name=?", (table,))
            rows = con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
            con.execute("INSERT INTO rm_table VALUES (?,?,?,?,?)", (table, resource_id, target_version, rows, table_hash(con, table)))
        con.execute("UPDATE rm_active SET version=?, activated_at=? WHERE resource_id=?", (target_version, now(), resource_id))
        con.execute("UPDATE rm_resource SET status='ROLLED_BACK' WHERE resource_id=? AND version=?", (resource_id, current))
        con.execute("UPDATE rm_resource SET status='ACTIVE' WHERE resource_id=? AND version=?", (resource_id, target_version))
        con.execute("INSERT INTO rm_event VALUES (NULL,?,?,?,?,?)",
                    (now(), resource_id, target_version, "ROLLBACK",
                     json.dumps({"from_version": current, "to_version": target_version, "unverified_legacy_tables": unverified})))
        con.execute("DELETE FROM rm_prev WHERE resource_id=? AND from_version=?", (resource_id, target_version))
        con.commit()
    except Exception as e:
        con.rollback(); con.close()
        return {"status": "BLOCKED", "reason": "rollback failed: %s" % e, "target_version": target_version}
    con.close()
    side = write_integrity(p)
    return {"status": "OK", "resource_id": resource_id, "active_version": target_version,
            "from_version": current, "integrity_verified": not unverified,
            "unverified_legacy_tables": unverified, "integrity_sidecar": side,
            "note": "one complete target version restored; current tables retained as __rolled_* for audit"}


def list_recipes(dir_path):
    out = []
    for p in sorted(Path(dir_path).glob("*.json")):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if "resource_id" not in r or not r.get("version") or not r.get("parser"):
            continue
        out.append({"resource_id": r["resource_id"], "name": r.get("name"), "version": r.get("version"),
                    "provides": r.get("provides") or [], "requires": r.get("requires") or [],
                    "tables": r.get("tables") or [], "status": r.get("status"),
                    "license_mode": (r.get("license") or {}).get("mode")})
    return out


def plan(recipes, capability, db_path=None):
    items = [r for r in recipes if capability in (r.get("provides") or [])]
    active = set()
    if db_path and Path(db_path).exists():
        con = sqlite3.connect(Path(db_path).as_uri() + "?mode=ro", uri=True)
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rm_active'").fetchone():
            active = {x[0] for x in con.execute("SELECT resource_id FROM rm_active")}
        con.close()
    return {"status": "OK", "capability": capability,
            "available": [{**r, "installed": r["resource_id"] in active} for r in items],
            "requires": sorted({q for r in items for q in (r.get("requires") or [])})}
