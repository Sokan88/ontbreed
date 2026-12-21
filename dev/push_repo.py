#!/usr/bin/env python3
"""Publish a local directory to GitHub through the REST API (no git required).

Useful where `github.com` is unreachable but `api.github.com` works.

Env:
  GITHUB_TOKEN   fine-grained PAT with "Contents: Read and write" on the target repo
                 (and "Administration: write" only if the repo must be created)
  GITHUB_OWNER   GitHub username/org
  GITHUB_REPO    repo name (default: ontbreed-v2)
  GITHUB_BRANCH  branch (default: main)
  REPO_DIR       local dir to publish (default: parent of this script)

Usage:
  python scripts/push_repo.py --dry-run
  python scripts/push_repo.py --message "v3.0.0"
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

API = 'https://api.github.com'
TOKEN = os.environ.get('GITHUB_TOKEN', '')
OWNER = os.environ.get('GITHUB_OWNER', '')
REPO = os.environ.get('GITHUB_REPO', 'ontbreed')
BRANCH = os.environ.get('GITHUB_BRANCH', 'main')
ROOT = os.environ.get('REPO_DIR') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUDE_DIRS = {'.git', 'node_modules', '__pycache__', 'data', 'assets', 'exports', 'qcache'}
EXCLUDE_FILES = {'.DS_Store', 'Thumbs.db', 'package-lock.json'}
EXCLUDE_SUFFIX = ('.sqlite', '.sqlite-journal', '.sqlite-wal', '.pyc')


def call(method, path, payload=None, ok=(200, 201, 204, 409, 422)):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(payload).encode('utf-8') if payload is not None else None,
                                 headers={'Authorization': 'Bearer ' + TOKEN,
                                          'Accept': 'application/vnd.github+json',
                                          'Content-Type': 'application/json',
                                          'User-Agent': 'ontbreed-publisher'})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read().decode('utf-8', 'replace')
            return r.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {'raw': body[:400]}


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace('\\', '/')
        keep = []
        for d in dirnames:
            rel = d if rel_dir == '.' else rel_dir + '/' + d
            if d == '__pycache__' or (rel in EXCLUDE_DIRS):
                continue
            keep.append(d)
        dirnames[:] = keep
        for fn in filenames:
            if fn in EXCLUDE_FILES or fn.endswith(EXCLUDE_SUFFIX):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace('\\', '/')
            yield rel, p


def main():
    dry = '--dry-run' in sys.argv
    msg = 'v3.0.0'
    for i, a in enumerate(sys.argv):
        if a == '--message' and i + 1 < len(sys.argv):
            msg = sys.argv[i + 1]
    files = sorted(iter_files(ROOT))
    total = sum(os.path.getsize(p) for _, p in files)
    print(f'root={ROOT} files={len(files)} bytes={total}')
    if dry:
        for rel, _ in files:
            print(' ', rel)
        return
    if not TOKEN or not OWNER:
        sys.exit('GITHUB_TOKEN and GITHUB_OWNER are required')

    # 1. repo (create only if missing)
    st, d = call('GET', f'/repos/{OWNER}/{REPO}')
    if st == 404:
        st, d = call('POST', '/user/repos', {
            'name': REPO, 'private': False,
            'description': 'OntBreeding v3.0 — fruit-tree breeding research workbench plugin for DeepSeekHarness',
            'license_template': 'mit', 'has_issues': True, 'has_wiki': False,
        })
        print('repo created', st, d.get('full_name') or d.get('message'))
        if st not in (200, 201):
            sys.exit('create repo failed')
    else:
        print('repo exists', d.get('full_name'), 'default_branch=', d.get('default_branch'))

    # 2. blobs
    tree = []
    for rel, p in files:
        b64 = base64.b64encode(open(p, 'rb').read()).decode('ascii')
        st, d = call('POST', f'/repos/{OWNER}/{REPO}/git/blobs', {'content': b64, 'encoding': 'base64'})
        if st not in (200, 201):
            sys.exit(f'blob failed {rel}: {st} {d}')
        tree.append({'path': rel, 'mode': '100644', 'type': 'blob', 'sha': d['sha']})
        print('  blob', rel, d['sha'][:8])

    # 3. tree / commit / ref
    st, d = call('POST', f'/repos/{OWNER}/{REPO}/git/trees', {'tree': tree})
    if st not in (200, 201):
        sys.exit(f'tree failed {st} {d}')
    tree_sha = d['sha']
    st, ref = call('GET', f'/repos/{OWNER}/{REPO}/git/ref/heads/{BRANCH}')
    parents = []
    if st == 200:
        parents = [ref['object']['sha']]
    st, d = call('POST', f'/repos/{OWNER}/{REPO}/git/commits',
                 {'message': msg, 'tree': tree_sha, 'parents': parents})
    if st not in (200, 201):
        sys.exit(f'commit failed {st} {d}')
    commit_sha = d['sha']
    if parents:
        st, d = call('PATCH', f'/repos/{OWNER}/{REPO}/git/refs/heads/{BRANCH}',
                     {'sha': commit_sha, 'force': True})
    else:
        st, d = call('POST', f'/repos/{OWNER}/{REPO}/git/refs',
                     {'ref': f'refs/heads/{BRANCH}', 'sha': commit_sha})
    print('ref', st, commit_sha[:8])
    if st not in (200, 201):
        sys.exit(f'ref failed {st} {d}')
    print(f'https://github.com/{OWNER}/{REPO}/commit/{commit_sha}')


if __name__ == '__main__':
    main()
