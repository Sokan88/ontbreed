#!/usr/bin/env python3
"""Publish the data snapshot as a GitHub Release asset (REST API; no git needed).

Env:
  GITHUB_TOKEN, GITHUB_OWNER, GITHUB_REPO (default ontbreed-v2)
  TAG (default v3.0.0), ASSET (default ontbreed-core-v3.0.0.sqlite.gz)
  ASSET_PATH (default ../data_snapshot/<ASSET> relative to repo root)

Creates the release if missing, uploads the asset (resumable chunks not needed;
single POST stream to uploads.github.com).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = 'https://api.github.com'
UP = 'https://uploads.github.com'
TOKEN = os.environ.get('GITHUB_TOKEN', '')
OWNER = os.environ.get('GITHUB_OWNER', '')
REPO = os.environ.get('GITHUB_REPO', 'ontbreed-v2')
TAG = os.environ.get('TAG', 'v3.0.0')
ASSET = os.environ.get('ASSET', 'ontbreed-core-v3.0.0.sqlite.gz')
HERE = os.path.dirname(os.path.abspath(__file__))
ASSET_PATH = os.environ.get('ASSET_PATH', os.path.join(os.path.dirname(HERE), '..', 'data_snapshot', ASSET))


def call(method, url, payload=None, ct='application/json'):
    data = None
    if payload is not None:
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={
        'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/vnd.github+json',
        'Content-Type': ct, 'User-Agent': 'ontbreed-release'})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            body = r.read().decode()
            return r.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {'raw': body[:300]}


def main():
    if not TOKEN or not OWNER:
        sys.exit('GITHUB_TOKEN and GITHUB_OWNER required')
    path = os.path.abspath(ASSET_PATH)
    if not os.path.exists(path):
        sys.exit('asset missing: ' + path)
    size = os.path.getsize(path)
    print('asset', path, '%.1f MB' % (size / 1048576))

    st, d = call('GET', f'{API}/repos/{OWNER}/{REPO}/releases/tags/{TAG}')
    if st == 404:
        st, d = call('POST', f'{API}/repos/{OWNER}/{REPO}/releases', {
            'tag_name': TAG, 'name': 'OntBreeding v3.0.0 data snapshot',
            'body': 'Ready-made core database.\n\n'
                    'Excluded for license reasons: KEGG annotation (academic/non-commercial), '
                    'REFPOP quality phenotypes. Everything else matches the author build.\n\n'
                    'Install: `python scripts/install_data.py` (downloads this asset).',
            'draft': False, 'prerelease': False})
        print('release created', st, d.get('id') or d.get('message'))
        if st not in (200, 201):
            sys.exit('release creation failed')
    rel = d
    rid = rel.get('id')
    for a in rel.get('assets', []):
        if a.get('name') == ASSET:
            print('asset already uploaded:', a.get('browser_download_url'))
            return
    print('uploading…')
    t0 = time.time()
    with open(path, 'rb') as f:
        data = f.read()
    st, d = call('POST', f'{UP}/repos/{OWNER}/{REPO}/releases/{rid}/assets?name={ASSET}', data,
                 ct='application/gzip')
    print('upload', st, d.get('browser_download_url') or d.get('message'), '%.0fs' % (time.time() - t0))


if __name__ == '__main__':
    main()
