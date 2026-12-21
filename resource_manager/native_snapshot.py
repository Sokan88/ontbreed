"""Local clone seals. Full hash on first read in each process; optional guarded cache.
Not a defence against an administrator who can modify both code and trusted pins.
No persistent cache, no trust in mtime alone. Normal databases retain old paths.
"""
import os, sqlite3, stat, threading, re
from pathlib import Path

MARK='rc29_native_cutover'
_cache={}
_lock=threading.RLock()

def is_clone(con):
    return con.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?",(MARK,)).fetchone() is not None

def clone_view(con,table):
    if not is_clone(con): return False
    return bool(con.execute('SELECT 1 FROM '+MARK+' WHERE logical_table=?',(table,)).fetchone() and con.execute("SELECT 1 FROM main.sqlite_master WHERE type='view' AND name=?",(table,)).fetchone())

def db_path(con):
    return next((r[2] for r in con.execute('PRAGMA database_list') if r[1]=='main'), '')

def signature(path):
    p=Path(path).resolve()
    if any(Path(str(p)+s).exists() for s in ('-wal','-shm','-journal')): raise ValueError('snapshot has journal/WAL sidecars')
    s=p.stat()
    return (str(p),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode)

def clear_cache():
    with _lock:_cache.clear()

def check(con):
    p=db_path(con); marker=is_clone(con)
    configured=os.environ.get('ONTBREED_NATIVE_PATH','')
    pinned_path=bool(configured and p and Path(configured).resolve()==Path(p).resolve())
    if not marker:
        if pinned_path:raise ValueError('pinned native snapshot marker missing')
        return None
    if not pinned_path or os.environ.get('ONTBREED_NATIVE_LOCAL_TEST')!='1':
        raise ValueError('native clone requires explicit local-test path, pin and purpose')
    from .manager import sha256_file
    expected=os.environ.get('ONTBREED_NATIVE_PIN','').lower()
    if not re.fullmatch('[a-f0-9]{64}',expected): raise ValueError('native clone requires independently recorded ONTBREED_NATIVE_PIN')
    sig=signature(p)
    # Cache is explicit opt-in for a controlled read-only local snapshot.
    cache_ok=os.environ.get('ONTBREED_NATIVE_CACHE')=='1' and not (sig[-1] & (stat.S_IWUSR|stat.S_IWGRP|stat.S_IWOTH))
    key=(sig,expected)
    with _lock:
        hit=cache_ok and key in _cache
        if not hit:
            actual=sha256_file(p)
            if actual!=expected or signature(p)!=sig: raise ValueError('native snapshot hash mismatch or changed during verification')
            if cache_ok:
                _cache.clear();_cache[key]=True
    # Register the decoder only on P7 snapshots and only once per connection.
    # SQLite cannot replace a function while a statement is active.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='p7_storage_manifest'").fetchone():
        from .professional_storage import ensure_decoder
        ensure_decoder(con)
    return {'status':'OK','scheme':'rc29-native-pinned-v1','db_sha256':expected,'cache_hit':hit,'signature':sig}

def check_end(con,proof):
    if proof and signature(db_path(con))!=proof['signature']: raise ValueError('native snapshot changed during query')
