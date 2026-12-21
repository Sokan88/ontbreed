"""CO_370 苹果 53 变量 -> trait_term（候选映射，status=candidate）。
不许同义强配：term 用 CO 官方性状描述原文；与源数据性状字段的匹配由检索层做候选提示。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl


def main():
    args = db_arg_parser().parse_args()
    path = os.path.join(args.raw, 'cropontology', 'CO_370-variables.json')
    if not os.path.exists(path):
        fail('load_co370', 'missing file: ' + path)
    doc = json.load(open(path, encoding='utf-8'))
    data = doc.get('data') or {}
    by_id = {}
    for co_id, v in data.items():
        v['_co_id'] = co_id
        by_id[co_id] = v
    variables = [v for v in data.values() if v.get('type') == 'variable']
    if not variables:
        fail('load_co370', 'no variable entries found')
    con = open_db(args.db)
    clear_table(con, 'trait_term')
    rows = []
    for v in variables:
        co_id = v['_co_id']
        trait_desc, scale_desc, method_desc = None, None, None
        for d in v.get('depends') or []:
            ref = by_id.get(d.get('name'))
            desc = (ref or {}).get('desc') or d.get('desc')
            link = d.get('link') or ''
            if 'VARIABLE_OF' in link:
                if ref and ref.get('type') == 'trait':
                    trait_desc = desc
                elif ref and ref.get('type') == 'method':
                    method_desc = desc
                elif ref and ref.get('type') == 'scale':
                    scale_desc = desc
        rows.append((trait_desc or v.get('desc') or co_id, co_id, v.get('desc'), scale_desc or method_desc, 'CO_370', 'candidate'))
    con.executemany('INSERT OR REPLACE INTO trait_term VALUES (?,?,?,?,?,?)', rows)
    con.commit()
    counts = {
        'trait_term': con.execute('SELECT COUNT(*) FROM trait_term').fetchone()[0],
        'trait_term_with_unit': con.execute('SELECT COUNT(*) FROM trait_term WHERE unit IS NOT NULL').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM trait_term LIMIT 3')]
    stamp_etl(con, 'load_co370')
    con.close()
    report('load_co370', counts, samples,
           warnings=['全部 status=candidate：标准术语映射须人工审后才可升 validated；不做同义强配。variables=%d' % len(variables)])


if __name__ == '__main__':
    main()
