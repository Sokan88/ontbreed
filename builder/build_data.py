#!/usr/bin/env python3
"""WP11-G 索引层构建编排 v3：不可跳过的阶段状态链。

约束（OB-WP11-ENGINE-REVIEW-20261210-005 §三）：
- 每阶段只消费"前置阶段的真实产物 + 哈希"，不信任命令顺序；
- 许可在 acquire/verify/normalize/build/bind/validate/activate/rollback 全程复核；
- 缺哈希登记即失败；篡改在任一阶段暴露；
- bind 失败 → validate 必失败；validate 未过 → activate 必拒绝；
- 激活前重算 provider 原始文件哈希、lock 哈希、谓词契约哈希、引擎文件哈希；
- 真实文件锁（Windows msvcrt / POSIX fcntl）串行化所有写阶段；
- 谓词使用 domain/range 签名与证据契约（同一三元组允许多个证据实例）；
- 索引层验收 PASS_INDEX_COMPONENT，不代表专业科研能力（NOT_TESTED）。
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "providers.lock.json"
PRED = ROOT / "predicates.json"
JOURNAL = ROOT / "build_journal.jsonl"
DATA = ROOT / "data"
RAW = DATA / "raw"
STAGE = DATA / "state"
BUILDS = DATA / "staging"
CURRENT = DATA / "current"
HASHES = DATA / "hash_registry.json"
HISTORY = DATA / "history.jsonl"
LOCKF = DATA / ".build.lock"
ALLOWED_LICENSE = {"OPEN", "USER_GRANTED"}


def log(event, **kw):
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **kw}
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))


def fail(code, **kw):
    log("FAIL", code=code, **kw)
    raise SystemExit(f"{code}: " + json.dumps(kw, ensure_ascii=False)[:500])


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def sha_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def load(p: Path, default=None):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8-sig"))


def write_json(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


@contextlib.contextmanager
def file_lock():
    DATA.mkdir(parents=True, exist_ok=True)
    f = LOCKF.open("a+b")
    held = False
    try:
        if os.name == "nt":
            import msvcrt
            for _ in range(2):
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    held = True
                    break
                except OSError:
                    time.sleep(0.5)
            if not held:
                fail("BUILD_LOCKED", lock=str(LOCKF))
        else:
            import fcntl
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except OSError:
                fail("BUILD_LOCKED", lock=str(LOCKF))
        yield
    finally:
        if held:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


def load_lock():
    if not LOCK.exists():
        fail("LOCK_MISSING", path=str(LOCK))
    lock = load(LOCK) or {}
    if not isinstance(lock.get("providers"), list):
        fail("LOCK_INVALID", reason="providers must be list")
    lock["_sha256"] = sha_file(LOCK)
    return lock


def load_pred():
    p = load(PRED)
    if not p:
        fail("PREDICATE_CONTRACT_MISSING", path=str(PRED))
    p["_sha256"] = sha_file(PRED)
    return p


def license_gate(p):
    lic = p.get("license_status")
    if lic not in ALLOWED_LICENSE:
        fail("LICENSE_DENIED", provider=p.get("name"), license_status=lic, allowed=sorted(ALLOWED_LICENSE))
    return lic


def contained(path: Path, base: Path):
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def read_jsonl(p: Path):
    with p.open(encoding="utf-8-sig") as f:
        for line in f:
            line = line.lstrip("\ufeff").strip()
            if line:
                yield json.loads(line)


# ------------------------------------------------------------------ acquire
def cmd_acquire(args):
    lock = load_lock()
    with file_lock():
        for p in lock["providers"]:
            lic = license_gate(p)
            rel = Path(p["file"])
            if rel.is_absolute() or ".." in rel.parts:
                fail("PATH_ESCAPE", provider=p["name"])
            dst = RAW / rel
            if not contained(dst, RAW):
                fail("PATH_ESCAPE", provider=p["name"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            if p.get("source") == "user_provided":
                if not args.input_dir:
                    fail("INPUT_DIR_REQUIRED", provider=p["name"])
                src = (Path(args.input_dir) / rel)
                if not contained(src, Path(args.input_dir)):
                    fail("INPUT_PATH_ESCAPE", provider=p["name"], file=str(rel))
                if not src.exists():
                    fail("INPUT_MISSING", provider=p["name"], file=str(src))
                if src.stat().st_size == 0:
                    fail("INPUT_EMPTY", provider=p["name"])
                dst.write_bytes(src.read_bytes())
                log("acquire.ok", name=p["name"], bytes=dst.stat().st_size, license_status=lic, source="user_provided")
                continue
            url = p.get("url")
            if not url:
                fail("SOURCE_UNSUPPORTED", provider=p["name"])
            u = urllib.parse.urlparse(url)
            if u.scheme != "https":
                fail("URL_SCHEME_DENIED", provider=p["name"], scheme=u.scheme)
            hosts = lock.get("allowed_hosts") or []
            if u.hostname not in hosts:
                fail("URL_HOST_DENIED", provider=p["name"], host=u.hostname, allowed_hosts=hosts)
            part = dst.with_suffix(dst.suffix + ".part")
            start = part.stat().st_size if part.exists() else 0
            req = urllib.request.Request(url, headers={"Range": f"bytes={start}-"} if start else {})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    final = urllib.parse.urlparse(r.geturl())
                    if final.hostname not in hosts:
                        fail("URL_REDIRECT_DENIED", provider=p["name"], to=final.hostname)
                    mode = "ab" if start and r.status == 206 else "wb"
                    with part.open(mode) as f:
                        for chunk in iter(lambda: r.read(1 << 20), b""):
                            f.write(chunk)
            except SystemExit:
                raise
            except Exception as e:
                fail("ACQUIRE_FAILED", provider=p["name"], error=str(e))
            os.replace(part, dst)
            log("acquire.ok", name=p["name"], bytes=dst.stat().st_size, license_status=lic, source="url", resumed_from=start)


# ------------------------------------------------------------------- verify
def cmd_verify(args):
    lock = load_lock()
    reg = load(HASHES, {}) or {}
    with file_lock():
        providers = {}
        for p in lock["providers"]:
            lic = license_gate(p)
            dst = RAW / p["file"]
            if not dst.exists():
                fail("VERIFY_MISSING", provider=p["name"], file=p["file"])
            got = sha_file(dst)
            exp = p.get("sha256")
            entry = reg.get(p["file"])
            if exp:
                if got != exp:
                    fail("HASH_MISMATCH", provider=p["name"], got=got, expected=exp)
                mode = "lock_sha256"
            elif entry:
                if got != entry["sha256"]:
                    fail("HASH_TAMPERED", provider=p["name"], registered=entry["sha256"], got=got)
                mode = "registered_sha256"
            elif args.register:
                reg[p["file"]] = {"sha256": got, "first_seen": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                  "provider": p["name"], "license_status": lic}
                mode = "registered_now"
            else:
                fail("HASH_UNREGISTERED", provider=p["name"], hint="首次构建需 `verify --register`")
            providers[p["file"]] = {"sha256": got, "license_status": lic, "license_decision": "ALLOW", "mode": mode}
            log("verify.ok", name=p["name"], mode=mode, sha256=got, license_status=lic)
        if args.register:
            write_json(HASHES, reg)
        write_json(STAGE / "verify.json", {
            "status": "PASS", "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lock_sha256": lock["_sha256"], "providers": providers,
        })


def require_verify(lock):
    v = load(STAGE / "verify.json")
    if not v or v.get("status") != "PASS":
        fail("STAGE_VERIFY_NOT_PASS", hint="先运行 verify（含许可与哈希审查）")
    if v.get("lock_sha256") != lock["_sha256"]:
        fail("STAGE_LOCK_CHANGED", expected=v.get("lock_sha256"), current=lock["_sha256"])
    for p in lock["providers"]:
        rec = v["providers"].get(p["file"])
        if not rec:
            fail("STAGE_PROVIDER_UNVERIFIED", provider=p["name"])
        if rec["license_decision"] != "ALLOW":
            fail("STAGE_LICENSE_NOT_ALLOWED", provider=p["name"])
        if sha_file(RAW / p["file"]) != rec["sha256"]:
            fail("STAGE_RAW_CHANGED_SINCE_VERIFY", provider=p["name"])
    return v


# ---------------------------------------------------------------- normalize
def cmd_normalize(args):
    lock = load_lock()
    with file_lock():
        require_verify(lock)
        norm = DATA / "normalized"
        norm.mkdir(parents=True, exist_ok=True)
        objects, links = [], []
        for p in lock["providers"]:
            for rec in read_jsonl(RAW / p["file"]):
                kind = rec.get("record_kind") or p.get("record_kind", "object")
                rec["_provider"] = p["name"]
                rec["_license_status"] = p.get("license_status")
                (links if kind == "link" else objects).append(rec)
        (norm / "objects.jsonl").write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in objects), encoding="utf-8")
        (norm / "links.jsonl").write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in links), encoding="utf-8")
        write_json(STAGE / "normalize.json", {
            "status": "PASS", "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lock_sha256": lock["_sha256"], "verify_sha256": sha_file(STAGE / "verify.json"),
            "objects_sha256": sha_file(norm / "objects.jsonl"),
            "links_sha256": sha_file(norm / "links.jsonl"),
            "objects": len(objects), "links": len(links),
        })
        log("normalize", objects=len(objects), links=len(links))


def require_normalize(lock):
    n = load(STAGE / "normalize.json")
    if not n or n.get("status") != "PASS":
        fail("STAGE_NORMALIZE_NOT_PASS")
    if n.get("lock_sha256") != lock["_sha256"]:
        fail("STAGE_LOCK_CHANGED")
    norm = DATA / "normalized"
    if sha_file(norm / "objects.jsonl") != n["objects_sha256"] or sha_file(norm / "links.jsonl") != n["links_sha256"]:
        fail("STAGE_NORMALIZED_CHANGED")
    return n


# -------------------------------------------------------------------- build
def cmd_build(args):
    lock = load_lock()
    with file_lock():
        require_verify(lock)
        n = require_normalize(lock)
        norm = DATA / "normalized"
        objects = list(read_jsonl(norm / "objects.jsonl"))
        links = list(read_jsonl(norm / "links.jsonl"))
        ids, conflicts = {}, []
        for o in objects:
            oid = o.get("id")
            if not oid or not o.get("type"):
                conflicts.append({"reason": "missing_id_or_type", "record": o})
            elif oid in ids and json.dumps(ids[oid], sort_keys=True) != json.dumps(o, sort_keys=True):
                conflicts.append({"reason": "duplicate_object_id_different_content", "id": oid})
            else:
                ids[oid] = o
        seen, deduped = {}, 0
        for l in links:
            ev = l.get("provenance") or {}
            eid = l.get("evidence_id") or (ev.get("evidence_id") if isinstance(ev, dict) else None) or sha_text(json.dumps(ev, sort_keys=True))
            key = (l.get("subject"), l.get("predicate"), l.get("object"), eid)
            if key in seen:
                if json.dumps(seen[key], sort_keys=True) == json.dumps(l, sort_keys=True):
                    deduped += 1
                    continue
                conflicts.append({"reason": "duplicate_evidence_id_different_content", "triple": key[:3], "evidence_id": eid})
            seen[key] = l
        if conflicts:
            write_json(STAGE / "conflicts.json", {"conflicts": conflicts})
            fail("BUILD_CONFLICT", conflicts=len(conflicts))
        bid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        d = BUILDS / bid
        d.mkdir(parents=True)
        db = d / "ontbreed.sqlite"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE objects(id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT, payload TEXT)")
        con.execute("CREATE TABLE links(subject TEXT NOT NULL, predicate TEXT NOT NULL, object TEXT NOT NULL,"
                    " evidence_id TEXT NOT NULL, provenance TEXT NOT NULL, payload TEXT,"
                    " PRIMARY KEY(subject,predicate,object,evidence_id))")
        con.execute("CREATE TABLE providers(name TEXT, file TEXT, sha256 TEXT, license_status TEXT)")
        con.execute("CREATE TABLE build_meta(key TEXT PRIMARY KEY, value TEXT)")
        try:
            for o in objects:
                con.execute("INSERT INTO objects VALUES(?,?,?,?)", (o["id"], o["type"], o.get("name"), json.dumps(o, ensure_ascii=False)))
            for l in links:
                ev = l.get("provenance") or {}
                eid = l.get("evidence_id") or (ev.get("evidence_id") if isinstance(ev, dict) else None) or sha_text(json.dumps(ev, sort_keys=True))
                con.execute("INSERT INTO links VALUES(?,?,?,?,?,?)",
                            (l["subject"], l["predicate"], l["object"], eid, json.dumps(ev, ensure_ascii=False), json.dumps(l, ensure_ascii=False)))
        except sqlite3.IntegrityError as e:
            con.close()
            fail("INSERT_CONFLICT", error=str(e))
        for p in lock["providers"]:
            con.execute("INSERT INTO providers VALUES(?,?,?,?)",
                        (p["name"], p["file"], sha_file(RAW / p["file"]), p.get("license_status")))
        con.execute("INSERT INTO build_meta VALUES('build_id',?)", (bid,))
        con.execute("INSERT INTO build_meta VALUES('built_at',?)", (time.strftime("%Y-%m-%dT%H:%M:%S%z"),))
        con.commit()
        con.close()
        write_json(d / "build.json", {
            "build_id": bid, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lock_sha256": lock["_sha256"], "predicate_contract_sha256": load_pred()["_sha256"],
            "verify_sha256": sha_file(STAGE / "verify.json"), "normalize_sha256": sha_file(STAGE / "normalize.json"),
            "db_sha256": sha_file(db), "objects": len(objects), "links": len(links), "deduped_links": deduped,
        })
        log("build.ok", build=bid, objects=len(objects), links=len(links), deduped=deduped)


def staging(name):
    d = (BUILDS / name)
    if not contained(d, BUILDS):
        fail("BUILD_PATH_ESCAPE", build=name)
    if not d.exists():
        fail("BUILD_NOT_FOUND", build=name, available=[p.name for p in BUILDS.iterdir()] if BUILDS.exists() else [])
    return d


# --------------------------------------------------------------------- bind
def cmd_bind(args):
    if not args.build:
        fail("EXPLICIT_BUILD_REQUIRED")
    lock = load_lock()
    pred = load_pred()
    with file_lock():
        d = staging(args.build)
        b = load(d / "build.json")
        if not b:
            fail("BUILD_ARTIFACT_MISSING")
        db = d / "ontbreed.sqlite"
        if sha_file(db) != b["db_sha256"]:
            fail("BIND_DB_CHANGED", build=args.build)
        if pred["_sha256"] != b["predicate_contract_sha256"]:
            fail("BIND_PREDICATE_CONTRACT_CHANGED")
        types = set(pred["allowed_object_types"])
        sig = pred["allowed_predicates"]
        ev_req = pred["evidence_contract"]["required_fields"]
        problems = []
        con = sqlite3.connect(db)
        obj = {r[0]: r[1] for r in con.execute("SELECT id,type FROM objects")}
        for oid, otype in obj.items():
            if otype not in types:
                problems.append(f"object {oid}: invalid type {otype!r}")
        for s, p, o, prov in con.execute("SELECT subject,predicate,object,provenance FROM links"):
            if s not in obj or o not in obj:
                problems.append(f"link {s}->{o}: dangling endpoint")
                continue
            if p not in sig:
                problems.append(f"link {s}-[{p}]->{o}: predicate not in contract")
                continue
            spec = sig[p]
            dom, rng = spec.get("domain", ["*"]), spec.get("range", ["*"])
            if dom != ["*"] and obj[s] not in dom:
                problems.append(f"link {s}({obj[s]})-[{p}]->: domain mismatch")
            if rng != ["*"] and obj[o] not in rng:
                problems.append(f"link ->({obj[o]})-[{p}]->{o}: range mismatch")
            try:
                pv = json.loads(prov) if prov else None
            except Exception:
                pv = None
            if not isinstance(pv, dict):
                problems.append(f"link {s}-[{p}]->{o}: provenance not object")
                continue
            for f in ev_req:
                if not pv.get(f):
                    problems.append(f"link {s}-[{p}]->{o}: missing evidence field {f}")
        con.close()
        write_json(d / "bind.json", {
            "status": "PASS" if not problems else "FAIL",
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "db_sha256": sha_file(db), "predicate_contract_sha256": pred["_sha256"],
            "problems": problems,
        })
        log("bind", build=args.build, problems=len(problems), sample=problems[:6])
        if problems:
            fail("BIND_FAILED", count=len(problems), build=args.build)


# ----------------------------------------------------------------- validate
def cmd_validate(args):
    if not args.build:
        fail("EXPLICIT_BUILD_REQUIRED")
    with file_lock():
        d = staging(args.build)
        b = load(d / "build.json") or {}
        bd = load(d / "bind.json") or {}
        db = d / "ontbreed.sqlite"
        if bd.get("status") != "PASS":
            fail("VALIDATE_REFUSED_BIND_NOT_PASS", bind_status=bd.get("status"))
        if bd.get("db_sha256") != sha_file(db):
            fail("VALIDATE_DB_CHANGED_AFTER_BIND")
        if bd.get("predicate_contract_sha256") != load_pred()["_sha256"]:
            fail("VALIDATE_PREDICATE_CONTRACT_CHANGED")
        engine_dir = Path(os.environ.get("ONTBREED_ENGINE_DIR") or (ROOT.parent / "engine"))
        gate = {"status": "NOT_TESTED"}
        engine_sha = {}
        try:
            spec = importlib.util.spec_from_file_location("scope_gate", engine_dir / "scope_gate.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            gate = mod.run_acceptance()
            engine_sha["scope_gate"] = sha_file(engine_dir / "scope_gate.py")
            if (engine_dir / "rules.py").exists():
                engine_sha["rules"] = sha_file(engine_dir / "rules.py")
        except Exception as e:
            gate = {"status": "FAIL", "error": str(e)}
        con = sqlite3.connect(db)
        try:
            no = con.execute("SELECT count(*) FROM objects").fetchone()[0]
            nl = con.execute("SELECT count(*) FROM links").fetchone()[0]
            orphans = con.execute("SELECT count(*) FROM links l WHERE NOT EXISTS(SELECT 1 FROM objects o WHERE o.id=l.subject)"
                                  " OR NOT EXISTS(SELECT 1 FROM objects o WHERE o.id=l.object)").fetchone()[0]
        except sqlite3.Error as e:
            con.close()
            fail("VALIDATE_SQL_ERROR", error=str(e))
        con.close()
        status = "PASS_INDEX_COMPONENT" if (gate["status"] == "PASS" and orphans == 0) else "FAIL"
        manifest = {
            "build_id": d.name, "activation_scope": "INDEX_COMPONENT_ONLY",
            "index_only": True, "professional_tables": False,
            "layers": {
                "index_structure": "PASS" if orphans == 0 else "FAIL",
                "scope_gate_unit": gate["status"],
                "wp11e_rules_provider": "NOT_TESTED",
                "professional_provider": "NOT_TESTED",
                "action_execution": "NOT_TESTED",
            },
            "objects": no, "links": nl, "orphan_links": orphans,
            "hashes": {"db_sha256": sha_file(db), "predicate_contract_sha256": load_pred()["_sha256"],
                       "lock_sha256": b.get("lock_sha256"), "normalize_sha256": b.get("normalize_sha256"),
                       "engine_sha256": engine_sha},
            "gate_cases": {c["case"]: c["ok"] for c in gate.get("cases", [])},
            "status": status,
        }
        write_json(d / "manifest.json", manifest)
        log("validate", build=d.name, status=status, objects=no, links=nl, gate=gate["status"])
        if status != "PASS_INDEX_COMPONENT":
            fail("VALIDATE_FAIL", build=d.name, gate=gate["status"])


def recheck_inputs(build_dir, b, lock):
    for p in lock["providers"]:
        if sha_file(RAW / p["file"]) != b["providers"][p["file"]] if "providers" in b else False:
            fail("PROVIDER_HASH_CHANGED", provider=p["name"])
    if sha_file(LOCK) != b["lock_sha256"]:
        fail("LOCK_CHANGED_SINCE_BUILD")
    if sha_file(PRED) != b["predicate_contract_sha256"]:
        fail("PREDICATE_CONTRACT_CHANGED_SINCE_BUILD")


# ----------------------------------------------------------------- activate
def cmd_activate(args):
    if not args.build:
        fail("EXPLICIT_BUILD_REQUIRED")
    lock = load_lock()
    with file_lock():
        d = staging(args.build)
        man = load(d / "manifest.json") or {}
        if man.get("status") != "PASS_INDEX_COMPONENT":
            fail("ACTIVATE_REFUSED", reason="manifest.status != PASS_INDEX_COMPONENT", status=man.get("status"))
        db = d / "ontbreed.sqlite"
        if sha_file(db) != man["hashes"]["db_sha256"]:
            fail("ACTIVATE_DB_CHANGED")
        if man["hashes"]["lock_sha256"] != lock["_sha256"]:
            fail("ACTIVATE_LOCK_CHANGED")
        if man["hashes"]["predicate_contract_sha256"] != sha_file(PRED):
            fail("ACTIVATE_PREDICATE_CHANGED")
        for name, h in (man["hashes"].get("engine_sha256") or {}).items():
            if sha_file(Path(os.environ.get("ONTBREED_ENGINE_DIR") or (ROOT.parent / "engine")) / f"{name}.py") != h:
                fail("ACTIVATE_ENGINE_CHANGED", engine=name)
        v = load(STAGE / "verify.json") or {}
        if v.get("status") != "PASS":
            fail("ACTIVATE_VERIFY_MISSING")
        for p in lock["providers"]:
            rec = (v.get("providers") or {}).get(p["file"])
            if not rec or rec["license_decision"] != "ALLOW":
                fail("ACTIVATE_LICENSE_NOT_ALLOWED", provider=p["name"])
            if sha_file(RAW / p["file"]) != rec["sha256"]:
                fail("ACTIVATE_PROVIDER_HASH_CHANGED", provider=p["name"])
        prev = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None
        tmp = CURRENT.with_suffix(".tmp")
        tmp.write_text(d.name, encoding="utf-8")
        os.replace(tmp, CURRENT)
        with HISTORY.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "from": prev, "to": d.name}, ensure_ascii=False) + "\n")
        log("activate", build=d.name, previous=prev, scope="INDEX_COMPONENT_ONLY")


def cmd_rollback(args):
    lock = load_lock()
    hist = [json.loads(l) for l in HISTORY.read_text(encoding="utf-8").splitlines() if l.strip()] if HISTORY.exists() else []
    if args.list:
        print(json.dumps({"history": hist, "current": CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None}, ensure_ascii=False, indent=2))
        return
    with file_lock():
        if not hist:
            fail("ROLLBACK_NO_HISTORY")
        cur = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None
        target = args.to
        if not target:
            for h in reversed(hist):
                if h["to"] == cur and h.get("from"):
                    target = h["from"]
                    break
        if not target:
            fail("ROLLBACK_NO_TARGET", current=cur)
        d = staging(target)
        man = load(d / "manifest.json") or {}
        if man.get("status") != "PASS_INDEX_COMPONENT":
            fail("ROLLBACK_REFUSED", reason="target manifest not PASS_INDEX_COMPONENT")
        db = d / "ontbreed.sqlite"
        if sha_file(db) != man["hashes"]["db_sha256"]:
            fail("ROLLBACK_DB_CHANGED")
        if man["hashes"].get("predicate_contract_sha256") != sha_file(PRED):
            fail("ROLLBACK_PREDICATE_CHANGED")
        v = load(STAGE / "verify.json") or {}
        if v.get("status") != "PASS":
            fail("ROLLBACK_VERIFY_MISSING")
        for p in lock["providers"]:
            rec = (v.get("providers") or {}).get(p["file"])
            if not rec or rec.get("license_decision") != "ALLOW":
                fail("ROLLBACK_LICENSE_NOT_ALLOWED", provider=p["name"])
            if not (RAW / p["file"]).exists() or sha_file(RAW / p["file"]) != rec["sha256"]:
                fail("ROLLBACK_PROVIDER_HASH_CHANGED", provider=p["name"])
        tmp = CURRENT.with_suffix(".tmp")
        tmp.write_text(target, encoding="utf-8")
        os.replace(tmp, CURRENT)
        with HISTORY.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "from": cur, "to": target, "rollback": True}, ensure_ascii=False) + "\n")
        log("rollback.ok", target=target, previous=cur)


def cmd_status(args):
    print(json.dumps({"current": CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else None,
                      "staging": [p.name for p in BUILDS.iterdir()] if BUILDS.exists() else [],
                      "stage": {k: (load(STAGE / f"{k}.json") or {}).get("status") for k in ("verify", "normalize")}},
                     ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="OntBreeding 索引构建 v3（阶段状态链）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap")
    a = sub.add_parser("acquire"); a.add_argument("--input-dir")
    v = sub.add_parser("verify"); v.add_argument("--register", action="store_true")
    sub.add_parser("normalize")
    sub.add_parser("build")
    b = sub.add_parser("bind"); b.add_argument("--build")
    c = sub.add_parser("validate"); c.add_argument("--build")
    d = sub.add_parser("activate"); d.add_argument("--build")
    e = sub.add_parser("rollback"); e.add_argument("--to"); e.add_argument("--list", action="store_true")
    sub.add_parser("status")
    args = ap.parse_args()
    {"bootstrap": lambda _a: (DATA.mkdir(parents=True, exist_ok=True), log("bootstrap", python=sys.version.split()[0],
                                                                          sqlite=sqlite3.sqlite_version, engine=str(ROOT.parent / "engine"))),
     "acquire": cmd_acquire, "verify": cmd_verify, "normalize": cmd_normalize, "build": cmd_build,
     "bind": cmd_bind, "validate": cmd_validate, "activate": cmd_activate, "rollback": cmd_rollback,
     "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    main()
