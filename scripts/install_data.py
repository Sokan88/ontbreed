#!/usr/bin/env python3
"""LEGACY compatibility installer for an old full-database snapshot.

NOT the recommended installation path. Round 29+ uses Resource Manager:

  python -m resource_manager list
  python -m resource_manager install --recipe ... --source ... \
      --db <user-data>/ontbreed.sqlite --license-record <record.json>

This legacy tool is disabled unless --legacy-snapshot is given explicitly.
It must only be used with a snapshot whose redistribution/use rights the user
has independently verified. The default target is outside the plugin tree.

Usage:
  python scripts/install_data.py --legacy-snapshot --from <file.gz>
  python scripts/install_data.py --legacy-snapshot   # old Release asset, if present
"""
import argparse
import gzip
import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.request


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def default_db():
    """User data lives outside the plugin tree; deletion of the plugin must not delete it."""
    if os.environ.get('ONTBREED_DB'):
        return os.environ['ONTBREED_DB']
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'OntBreeding', 'ontbreed.sqlite')
    return os.path.join(os.path.expanduser('~'), 'OntBreeding', 'ontbreed.sqlite')


ASSET = 'ontbreed-core-v3.0.0.sqlite.gz'
TAG = 'v3.0.0'
DEFAULT_REPO = os.environ.get('ONTBREED_GITHUB_REPO', 'Sokan88/ontbreed-v2-plugin')
API = 'https://api.github.com'

REFERENCE = {
    'gddh13_gene': 52741,
    'gdr_qtl': 32656,
    'gdr_marker': 292269,
    'ortholog': 34435,
    'protein_interaction': 246495,
    'gene_domain': 213479,
    'phenotype': 41372,
    'literature_edge': 1732,
    'genotype_call': 12249048,
}


def human(n):
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024:
            return '%.1f %s' % (n, u)
        n /= 1024.0
    return '%.1f TB' % n


def api_json(url):
    req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
                                               'User-Agent': 'ontbreed-install/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def release_assets(repo, tag):
    rel = api_json('%s/repos/%s/releases/tags/%s' % (API, repo, tag))
    return {a['name']: a for a in rel.get('assets', [])}


def download_asset(asset, dest, repo, retries=3):
    url = '%s/repos/%s/releases/assets/%d' % (API, repo, asset['id'])
    part = dest + '.part'
    start = os.path.getsize(part) if os.path.exists(part) else 0
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                'Accept': 'application/octet-stream', 'User-Agent': 'ontbreed-install/1.0'})
            if start:
                req.add_header('Range', 'bytes=%d-' % start)
            with urllib.request.urlopen(req, timeout=120) as r:
                total = int(r.headers.get('Content-Length') or 0) + (start if r.status == 206 else 0)
                mode = 'ab' if (start and r.status == 206) else 'wb'
                got = start
                t0 = time.time()
                with open(part, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if total:
                            sys.stdout.write('\r  %-46s %5.1f%%  %s/%s  %.0fs' % (
                                asset['name'][-46:], got * 100.0 / total,
                                human(got), human(total), time.time() - t0))
                            sys.stdout.flush()
            sys.stdout.write('\n')
            os.replace(part, dest)
            return True
        except Exception as ex:
            print('\n  attempt %d/%d failed: %s' % (attempt, retries, ex))
            start = os.path.getsize(part) if os.path.exists(part) else 0
            time.sleep(3 * attempt)
    return False


def unpack(src, db):
    os.makedirs(os.path.dirname(db), exist_ok=True)
    tmp = db + '.tmp'
    if src.endswith('.gz'):
        print('unpacking', os.path.basename(src), '->', db)
        with gzip.open(src, 'rb') as f, open(tmp, 'wb') as out:
            shutil.copyfileobj(f, out, 1 << 22)
    else:
        shutil.copy2(src, tmp)
    os.replace(tmp, db)


def verify(db):
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    bad = 0
    print('%-26s %12s %12s' % ('table', 'actual', 'expected'))
    for t, ref in sorted(REFERENCE.items(), key=lambda kv: -kv[1]):
        if t not in tables:
            print('%-26s %12s %12d  MISSING' % (t, '-', ref))
            bad += 1
            continue
        n = con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
        flag = '' if abs(n - ref) <= max(5, ref * 0.02) else '  DIFF'
        print('%-26s %12d %12d%s' % (t, n, ref, flag))
        if flag:
            bad += 1
    print('\nverdict:', 'OK' if not bad else '%d mismatch(es)' % bad)
    return bad == 0


def fetch_snapshot(repo, tag, workdir):
    assets = release_assets(repo, tag)
    if ASSET in assets:
        names = [ASSET]
    else:
        parts = [n for n in assets if n.startswith(ASSET + '.part')]

        def idx(n):
            tail = n.rsplit('part', 1)[1]
            return int(tail) if tail.isdigit() else 0
        names = sorted(parts, key=idx)
        if not names:
            sys.exit('snapshot asset not found in release %s (%d assets)' % (tag, len(assets)))
        print('found %d chunk(s): %s' % (len(names), ', '.join(names)))
    os.makedirs(workdir, exist_ok=True)
    paths = []
    for name in names:
        a = assets[name]
        dest = os.path.join(workdir, name)
        if os.path.exists(dest) and os.path.getsize(dest) == a['size']:
            print('skip (already downloaded)', name)
        else:
            print('download %s  (~%s)' % (name, human(a['size'])))
            if not download_asset(a, dest, repo):
                sys.exit('download failed: ' + name)
        paths.append(dest)
    if len(paths) == 1:
        return paths[0], None
    joined = os.path.join(workdir, ASSET)
    with open(joined, 'wb') as out:
        for p in paths:
            with open(p, 'rb') as f:
                shutil.copyfileobj(f, out, 1 << 22)
    return joined, paths


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from', dest='from_path', default='')
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--tag', default=TAG)
    ap.add_argument('--db', default=default_db())
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--legacy-snapshot', action='store_true',
                    help='explicitly enable the old full-snapshot compatibility path')
    args = ap.parse_args()

    if not args.legacy_snapshot:
        print('This legacy full-snapshot installer is disabled by default.')
        print('Use Resource Manager instead:')
        print('  python -m resource_manager list')
        print('  python -m resource_manager install --recipe <recipe> --source <legal source> '
              '--db <user-data>/ontbreed.sqlite --license-record <record>')
        print('Only use --legacy-snapshot with a snapshot whose rights you independently verified.')
        sys.exit(2)

    if os.path.exists(args.db) and not args.force:
        print('database already present:', args.db)
        print('re-run with --force to replace it')
        sys.exit(0 if verify(args.db) else 1)

    if args.from_path:
        unpack(args.from_path, args.db)
    else:
        workdir = os.path.join(os.path.dirname(args.db), '.download')
        gz, parts = fetch_snapshot(args.repo, args.tag, workdir)
        unpack(gz, args.db)
        if parts:
            print('\nkept chunks in %s (delete to save %.0f MB)' % (
                workdir, sum(os.path.getsize(p) for p in parts) / 1048576))

    print('installed', args.db, human(os.path.getsize(args.db)))
    sys.exit(0 if verify(args.db) else 1)


if __name__ == '__main__':
    main()
