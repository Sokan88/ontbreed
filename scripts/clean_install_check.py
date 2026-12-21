#!/usr/bin/env python3
"""Install self-check for a machine that has never run OntBreeding before.

Verifies the installation (not the author's machine): files, syntax, interpreter
discovery, provider/rules engine, and - when a database exists - the full WP11
acceptance suite. Writes clean_install_report.json next to this script's parent.

Exit codes: 0 PASS, 2 PASS_NO_DATA (plugin fine, database not installed), 3 FAIL.
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

REQUIRED = ['package.json', 'index.js', 'client.js', 'cordis.patch.yml',
            'data-query.py', 'pack_publish/graph-data.js', 'registry/permissions.json']
OPTIONAL = ['engine/provider.py', 'engine/rules.py', 'tests/wp11_acceptance.py',
            'scripts/install_data.py', 'docs/install.md']

results = []


def rec(name, state, detail):
    results.append({'check': name, 'state': state, 'detail': detail})
    print('%-13s %-34s %s' % (state, name, str(detail)[:150]))


def main():
    rep = {'version': 'wp11-clean-check/1', 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
           'root': ROOT, 'platform': platform.platform(),
           'python': sys.version.split()[0], 'results': []}

    rec('python_version', 'PASS' if sys.version_info >= (3, 9) else 'FAIL',
        sys.version.split()[0])

    missing = [r for r in REQUIRED if not os.path.exists(os.path.join(ROOT, r))]
    rec('required_files', 'PASS' if not missing else 'FAIL', missing or 'all present')
    miss_opt = [r for r in OPTIONAL if not os.path.exists(os.path.join(ROOT, r))]
    if miss_opt:
        rec('optional_files', 'WARN', miss_opt)

    node = shutil.which('node')
    if node:
        p = subprocess.run([node, '--check', os.path.join(ROOT, 'index.js')],
                           capture_output=True, text=True, timeout=60)
        rec('node_syntax_index', 'PASS' if p.returncode == 0 else 'FAIL',
            (p.stderr or 'ok').strip()[:160])
        p2 = subprocess.run([node, '--check', os.path.join(ROOT, 'client.js')],
                            capture_output=True, text=True, timeout=60)
        rec('node_syntax_client', 'PASS' if p2.returncode == 0 else 'FAIL',
            (p2.stderr or 'ok').strip()[:160])
    else:
        rec('node_syntax', 'SKIP', 'node not on PATH (only needed for this check)')

    patch = open(os.path.join(ROOT, 'cordis.patch.yml'), encoding='utf-8').read()
    rec('cordis_config_portable', 'PASS' if 'config: {}' in patch else 'FAIL',
        'config: {}' if 'config: {}' in patch else 'config block carries paths')

    sys.path.insert(0, ROOT)
    from engine.provider import Provider, default_paths, CoverageError  # noqa: E402
    from engine.rules import Rules  # noqa: E402

    db, sci, reg = default_paths(ROOT)
    rep['paths'] = {'database': db, 'science': sci, 'registry': reg}
    has_db = os.path.exists(db)
    rec('database_present', 'PASS' if has_db else 'NEED_DATA', db)

    if has_db:
        p = Provider(db, science_db=sci, registry_dir=reg)
        info = p.inspect(exact_counts=False)
        rec('provider_inspect', 'PASS' if info['tables'] >= 30 else 'FAIL',
            {'tables': info['tables'], 'etl_stamp': info['etl_stamp_max']})
        r = Rules(p)
        g = r.genotype_availability('domestica')
        rec('rule_genotype_availability', 'PASS' if g['state'] == 'SUPPORTED' else 'WARN',
            {'state': g['state'], 'datasets': len(g['evidence'].get('datasets', []))})
        nb = p.neighbors('Gene', 'MD01G1181700', limit=5) if p.query('Gene', 'MD01G1181700')['ok'] else \
            {'ok': False, 'reason': 'reference gene absent'}
        rec('provider_neighbors', 'PASS' if nb.get('ok') and nb.get('count', 0) > 0 else 'WARN',
            {'edges': nb.get('count'), 'state': nb.get('state', 'ok')})

        acc = os.path.join(ROOT, 'tests', 'wp11_acceptance.py')
        if os.path.exists(acc):
            work = os.path.join(ROOT, 'data', 'wp11', 'clean_check')
            p3 = subprocess.run([sys.executable, acc, '--workdir', work],
                                capture_output=True, text=True, timeout=1800, cwd=ROOT)
            ok = p3.returncode == 0
            tail = (p3.stdout or '').strip().splitlines()[-1:] if p3.stdout else []
            rec('wp11_acceptance', 'PASS' if ok else 'FAIL',
                tail[0] if tail else (p3.stderr or '')[:160])

    states = [r['state'] for r in results]
    if 'FAIL' in states:
        result, code = 'FAIL', 3
    elif 'NEED_DATA' in states:
        result, code = 'PASS_NO_DATA', 2
    else:
        result, code = 'PASS', 0
    rep['results'] = results
    rep['result'] = result
    out = os.path.join(ROOT, 'clean_install_report.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print('\nresult: %s (exit %d)  report: %s' % (result, code, out))
    if result == 'PASS_NO_DATA':
        print('next: install legal resources with Resource Manager, not a full-database snapshot:')
        print('  python -m resource_manager list')
        print('  python -m resource_manager install --recipe <recipe> --source <legal source> '
              '--db <user-data>/ontbreed.sqlite --license-record <record>')
    return code


if __name__ == '__main__':
    sys.exit(main())
