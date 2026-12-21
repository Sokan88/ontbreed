"""R2-3 PPI：STRING 无苹果覆盖（实测 taxid 3750 返回空，拟南芥 3702 正常），
改用「拟南芥直系同源桥接转移」策略：
- 仅取苹果↔拟南芥 ortholog_one2one（Ensembl Compara，1,557 个）；
- 这些 AT 蛋白在 STRING 内的互作（含 7 个证据渠道分值）映射回苹果基因对；
- 语义纪律：interaction_transferred_by_orthology（经同源转移的互作，非苹果实验证据）；
  渠道分列（experimental/database/textmining/coexpression/neighborhood/fusion），
  禁止统称物理互作。

原始响应缓存 raw/ppi/string_cache/；速率 <=1 req/s。
"""
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl

API = 'https://cn.string-db.org/api/json'
VER = 'STRING v12.5 via cn.string-db.org; transferred from Arabidopsis thaliana (taxid 3702) through Ensembl Compara one2one orthologs'


def fetch(path, params, cache_dir, timeout=120):
    qs = urllib.parse.urlencode(params)
    key = hashlib.sha256((path + '?' + qs).encode('utf-8')).hexdigest()[:32] + '.json'
    p = os.path.join(cache_dir, key)
    if os.path.exists(p):
        return json.load(open(p, encoding='utf-8'))
    url = API + path + '?' + qs
    req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-etl/2.3 (academic; local KG)'})
    last = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                doc = json.loads(r.read().decode('utf-8'))
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)
            time.sleep(1.0)
            return doc
        except Exception as e:
            last = e
            time.sleep(3)
    raise last


def main():
    ap = db_arg_parser()
    ap.add_argument('--chunk', type=int, default=300)
    args = ap.parse_args()
    cache_dir = os.path.join(args.raw, 'ppi', 'string_cache')
    os.makedirs(cache_dir, exist_ok=True)
    con = open_db(args.db)
    clear_table(con, 'protein_interaction')

    # 1) 苹果 ↔ AT one2one 映射
    rows = con.execute("SELECT gene_id, ortholog_id FROM ortholog WHERE species='Arabidopsis thaliana' AND type='ortholog_one2one'").fetchall()
    at2apple = {}
    for r in rows:
        at2apple.setdefault(r['ortholog_id'], []).append(r['gene_id'])
    at_ids = sorted(at2apple.keys())
    print('AT one2one orthologs: %d' % len(at_ids), file=sys.stderr)

    # 2) AT ID -> STRING ID 解析（分块）
    at2string = {}
    n_chunk = (len(at_ids) + 199) // 200
    for i in range(n_chunk):
        chunk = at_ids[i * 200:(i + 1) * 200]
        try:
            doc = fetch('/get_string_ids', {'identifiers': '\r'.join(chunk), 'species': 3702}, cache_dir)
        except Exception as e:
            print('WARN get_string_ids failed chunk %d: %s' % (i, e), file=sys.stderr)
            continue
        for d in doc:
            q = d.get('queryItem')
            sid = d.get('stringId')
            if q and sid:
                at2string[q] = sid
    print('resolved STRING ids: %d' % len(at2string), file=sys.stderr)

    # 3) network 分块拉互作
    resolved_ats = sorted(at2string.keys())
    n_net = 0
    n_edge = 0
    for i in range(0, len(resolved_ats), args.chunk):
        chunk = resolved_ats[i:i + args.chunk]
        ids = [at2string[a] for a in chunk]
        try:
            doc = fetch('/network', {'identifiers': '\r'.join(ids), 'species': 3702}, cache_dir, timeout=180)
        except Exception as e:
            print('WARN network failed chunk %d: %s' % (i, e), file=sys.stderr)
            continue
        n_net += 1
        string2at = {v: k for k, v in at2string.items()}
        seen = set()
        for e in doc:
            sa, sb = e.get('stringId_A'), e.get('stringId_B')
            ata, atb = string2at.get(sa), string2at.get(sb)
            if not ata or not atb or ata == atb:
                continue
            ga_list = at2apple.get(ata, [])
            gb_list = at2apple.get(atb, [])
            for ga in ga_list:
                for gb in gb_list:
                    if ga == gb:
                        continue
                    key = (ga, gb) if ga < gb else (gb, ga)
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        con.execute('INSERT OR IGNORE INTO protein_interaction VALUES (?,?,?,?,?,?,?,?,?,?)', (
                            key[0], key[1],
                            float(e.get('escore') or 0) * 1000 or None,
                            float(e.get('dscore') or 0) * 1000 or None,
                            float(e.get('tscore') or 0) * 1000 or None,
                            float(e.get('ascore') or 0) * 1000 or None,
                            float(e.get('nscore') or 0) * 1000 or None,
                            float(e.get('fscore') or 0) * 1000 or None,
                            float(e.get('score') or 0) * 1000 or None,
                            VER))
                        n_edge += 1
                    except Exception as ex:
                        print('WARN insert failed: %s' % ex, file=sys.stderr)
        con.commit()
        print('chunk %d done, edges so far %d' % (n_net, n_edge), file=sys.stderr)

    counts = {
        'protein_interaction': con.execute('SELECT COUNT(*) FROM protein_interaction').fetchone()[0],
        'ppi_genes': con.execute('SELECT COUNT(DISTINCT gene_a) FROM protein_interaction').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM protein_interaction ORDER BY combined_score DESC LIMIT 3')]
    stamp_etl(con, 'load_ppi')
    con.close()
    report('load_ppi', counts, samples,
           warnings=['interaction_transferred_by_orthology：苹果无 STRING 覆盖（实测 404/空），本表为经 AT 直系同源转移的互作，非苹果实验证据；'
                     '渠道分列（escore=实验,dscore=数据库,tscore=文本挖掘,ascore=共表达,nscore=邻域,fscore=融合），combined=综合；'
                     'network calls=%d' % n_net])


if __name__ == '__main__':
    main()
