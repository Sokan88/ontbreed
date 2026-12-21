"""WP11 engine CLI.

python -m engine.cli inspect
python -m engine.cli coverage Gene
python -m engine.cli query QTL 8401
python -m engine.cli neighbors Gene MD01G1181700
python -m engine.cli authorize kegg_annotation
python -m engine.cli plan
python -m engine.cli evaluate --taxon domestica --trait acidity --assembly GDDH13
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.provider import Provider, default_paths  # noqa: E402
from engine.rules import Rules  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=None)
    ap.add_argument('--science', default=None)
    ap.add_argument('cmd')
    ap.add_argument('args', nargs='*')
    ap.add_argument('--taxon', default='domestica')
    ap.add_argument('--trait', default='acidity')
    ap.add_argument('--assembly', default='GDDH13')
    ap.add_argument('--limit', type=int, default=20)
    a = ap.parse_args()

    db, sci, reg = default_paths()
    p = Provider(a.db or db, science_db=a.science or sci, registry_dir=reg)

    if a.cmd == 'inspect':
        out = p.inspect(exact_counts=False)
    elif a.cmd == 'coverage':
        out = p.coverage(a.args[0] if a.args else 'Gene')
    elif a.cmd == 'query':
        out = p.query(a.args[0], a.args[1])
    elif a.cmd == 'find':
        out = p.find(a.args[0], a.args[1], limit=a.limit)
    elif a.cmd == 'neighbors':
        out = p.neighbors(a.args[0], a.args[1], limit=a.limit)
    elif a.cmd == 'provenance':
        out = p.provenance(a.args[0], a.args[1])
    elif a.cmd == 'authorize':
        out = p.authorize(a.args[0])
    elif a.cmd == 'plan':
        out = p.acquire_plan()
    elif a.cmd == 'evaluate':
        r = Rules(p)
        out = r.backcross_applicability(a.taxon, a.trait, assembly=a.assembly)
    elif a.cmd == 'sidecar':
        out = p.sidecar_stats()
    else:
        ap.error('unknown command ' + a.cmd)
    print(json.dumps(out, ensure_ascii=False, indent=2)[:6000])


if __name__ == '__main__':
    main()
