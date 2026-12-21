#!/usr/bin/env python3
"""WP11-A: generate the actual asset & licence inventory (machine readable).

Writes registry/inventory.json from the real database and the derivative
assets on this machine. Unknown redistribution permission is DENIED by the
registry policy; this script reports what exists, never what we hope exists.

Usage:
  python scripts/wp11_inventory.py [--hash-db] [--raw-dir DIR]
"""
import argparse
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine.provider import Provider, default_paths, sha256_file  # noqa: E402


def file_record(path, hash_file=True):
    if not os.path.exists(path):
        return {'path': path, 'state': 'absent'}
    rec = {'path': os.path.basename(path), 'bytes': os.path.getsize(path),
           'mtime': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(os.path.getmtime(path)))}
    if hash_file:
        rec['sha256'] = sha256_file(path)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hash-db', action='store_true')
    ap.add_argument('--raw-dir', default=os.environ.get('ONTBREED_RAW', ''))
    ap.add_argument('--out', default=os.path.join(ROOT, 'registry', 'inventory.json'))
    a = ap.parse_args()

    db, sci, reg = default_paths(ROOT)
    p = Provider(db, science_db=sci, registry_dir=reg)
    info = p.inspect(exact_counts=True)

    perms_path = os.path.join(reg, 'permissions.json')
    perms_digest = sha256_file(perms_path) if os.path.exists(perms_path) else None

    derivatives = []
    snap_dir = os.environ.get('ONTBREED_SNAPSHOT_DIR', os.path.join(ROOT, 'data_snapshot'))
    manifest = os.path.join(snap_dir, 'manifest.json')
    if os.path.exists(manifest):
        with open(manifest, encoding='utf-8') as f:
            m = json.load(f)
        derivatives.append({'asset': 'ontbreed-core-v%ssqlite.gz' % m.get('version', '3.0.0.'),
                            'bytes': m.get('gz_bytes'), 'sha256': m.get('gz_sha256'),
                            'tables': len(m.get('row_counts', {})), 'etl_stamp': m.get('etl_stamp_max'),
                            'manifest': 'data_snapshot/manifest.json'})

    files = []
    raw = a.raw_dir
    if raw and os.path.isdir(raw):
        for dirpath, _dirs, names in os.walk(raw):
            for n in names:
                fp = os.path.join(dirpath, n)
                rel = os.path.relpath(fp, raw)
                size = os.path.getsize(fp)
                files.append({'name': rel.replace('\\', '/'), 'bytes': size,
                              'sha256': sha256_file(fp) if size <= 50 * 1024 * 1024 else 'skipped_large'})

    out = {
        'version': 'wp11-a/1',
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'policy': json.load(open(perms_path, encoding='utf-8')).get('policy') if perms_digest else None,
        'database': {
            'path': os.path.basename(db),
            'bytes': info['db_bytes'],
            'sha256': sha256_file(db) if a.hash_db else 'not_hashed(default)',
            'schema_sha256': info['schema_sha256'],
            'tables': info['tables'],
            'etl_stamp_max': info['etl_stamp_max'],
            'row_counts': info['row_counts'],
        },
        'datasets': info['datasets'],
        'genotype_datasets': info['genotype_datasets'],
        'permissions_sha256': perms_digest,
        'derivative_assets': derivatives,
        'raw_files': files,
        'counts': {'raw_files': len(files), 'tables': info['tables']},
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('inventory written:', a.out)
    print('tables=%d stamp=%s db=%.0f MB raw_files=%d' % (
        info['tables'], info['etl_stamp_max'], info['db_bytes'] / 1048576, len(files)))


if __name__ == '__main__':
    main()
