#!/usr/bin/env python3
"""Backward-compatible wrapper for the unified Resource Manager.

The old single-resource installer deleted the target database with --force.
That behaviour is removed. Every install now goes through
`resource_manager.manager.install`, which stages, validates and activates only
the tables owned by the declared resource. Existing resources are preserved.

Usage:
  python installers/install_resource.py --recipe data_recipes/gddh13_genome.json \
      --source <GFF3.gz> --data-dir <user-data-dir> \
      --license-record <typed-permission-record.json>
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from resource_manager import manager  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--recipe', required=True)
    ap.add_argument('--source', required=True)
    ap.add_argument('--data-dir', default=None)
    ap.add_argument('--db', default=None)
    ap.add_argument('--license-record', required=True)
    ap.add_argument('--adopt-existing', action='store_true')
    ap.add_argument('--force', action='store_true', help='deprecated: deletion is never performed')
    ap.add_argument('--accept-license', action='store_true', help='deprecated: a boolean is not a permission record')
    a = ap.parse_args()
    if a.force:
        print(json.dumps({'status': 'BLOCKED',
                          'reason': '--force was removed; the resource manager never deletes an existing database',
                          'hint': 'install additional resources into the same DB; use rollback for updates'},
                         ensure_ascii=False))
        return 2
    if a.accept_license and not a.license_record:
        print(json.dumps({'status': 'BLOCKED',
                          'reason': '--accept-license alone is not accepted; supply a typed --license-record'},
                         ensure_ascii=False))
        return 2
    db = a.db
    if not db:
        if not a.data_dir:
            db = str(Path.home() / 'OntBreeding-user-data' / 'databases' / 'ontbreed.sqlite')
        else:
            db = str(Path(a.data_dir) / 'databases' / 'ontbreed.sqlite')
    result = manager.install(a.recipe, a.source, db, a.license_record, a.adopt_existing)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get('status') in ('OK', 'NOOP_ALREADY_INSTALLED') else 2


if __name__ == '__main__':
    sys.exit(main())
