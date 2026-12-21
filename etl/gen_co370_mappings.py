"""把 CO_370 53 变量（trait_term 表）登记进 mappings.json，逐条标 CANDIDATE。
不许同义强配：raw_term 用 CO 官方性状描述原文；review_status 全部 pending。
可重复运行（按 mapping_id 去重更新）。"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DEFAULT_DB

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP_PATH = os.path.join(PLUGIN_DIR, 'mappings.json')
NEW_VERSION = '2.3.0-1'


def main():
    doc = json.load(open(MAP_PATH, encoding='utf-8'))
    con = sqlite3.connect(DEFAULT_DB)
    con.row_factory = sqlite3.Row
    rows = con.execute('SELECT * FROM trait_term ORDER BY co_id').fetchall()
    existing = {m['mapping_id']: m for m in doc['mappings']}
    n_add = n_up = 0
    for r in rows:
        mid = 'co370_' + r['co_id'].replace(':', '_')
        entry = {
            'mapping_id': mid,
            'concept': 'co370_trait_dictionary',
            'raw_term': (r['term'] or '').lower(),
            'canonical_concept_id': r['co_id'],
            'mapping_type': 'CANDIDATE',
            'taxonomic_scope': 'Malus x domestica',
            'anatomical_scope': '',
            'restrictions': ['candidate_not_validated', 'no_synonym_forcing', 'variable=' + (r['variable'] or '')],
            'provenance': 'etl/load_co370.py -> trait_term',
            'review_status': 'pending',
            'version': NEW_VERSION,
        }
        if mid in existing:
            existing[mid].update(entry); n_up += 1
        else:
            doc['mappings'].append(entry); n_add += 1
    doc['version'] = NEW_VERSION
    doc['co370_terms'] = len(rows)
    with open(MAP_PATH, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({'added': n_add, 'updated': n_up, 'total_mappings': len(doc['mappings']), 'version': NEW_VERSION}, ensure_ascii=False))


if __name__ == '__main__':
    main()
