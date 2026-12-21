"""Europe PMC 文献共现（摘要级弱证据）-> literature_edge。
语义纪律：cooccurs_with = cooccurrence_not_claim（摘要级共现，弱证据，不做全文断言）。
只读公开 REST API；原始响应缓存在 raw/literature/europepmc_cache/；速率限制 <=3 req/s。
种子为真实已发表的苹果基因符号 x 性状词；找不到就返回 0 条，绝不编造。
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

SEED_PAIRS = [
    # (gene_symbol, trait_term) —— 苹果中真实研究过的基因 x 性状
    ('MdMYB1', 'fruit skin color'),
    ('MdMYB1', 'anthocyanin'),
    ('MdMYB10', 'anthocyanin'),
    ('MdMYBA', 'anthocyanin'),
    ('MdACS1', 'fruit ripening'),
    ('MdACO1', 'ethylene'),
    ('MdERF3', 'ethylene'),
    ('MdARF5', 'fruit size'),
    ('MdMYB73', 'malate'),
    ('ALMT9', 'malate'),
    ('MdDREB2A', 'drought'),
    ('MdNAC1', 'leaf senescence'),
    ('MdPIP1', 'drought'),
    ('MdSOT1', 'sorbitol'),
    ('MdAFS1', 'aroma'),
    ('MdUGT88F1', 'flavonoid'),
    ('MdJAZ8', 'jasmonate'),
    ('MdWRKY100', 'anthocyanin'),
]
EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
VER = 'europepmc-abstract'


def fetch(query, cache_dir):
    key = hashlib.sha256(query.encode('utf-8')).hexdigest()[:32] + '.json'
    p = os.path.join(cache_dir, key)
    if os.path.exists(p):
        return json.load(open(p, encoding='utf-8')), True
    url = EPMC + '?' + urllib.parse.urlencode({
        'query': 'TITLE_ABS:%s' % query, 'format': 'json', 'pageSize': 5,
        'resultType': 'core'})
    req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-etl/2.3 (academic; local KG)'})
    with urllib.request.urlopen(req, timeout=30) as r:
        doc = json.loads(r.read().decode('utf-8'))
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc, False


def main():
    ap = db_arg_parser()
    ap.add_argument('--max-pairs', type=int, default=len(SEED_PAIRS))
    ap.add_argument('--sleep', type=float, default=0.4)
    args = ap.parse_args()
    cache_dir = os.path.join(args.raw, 'literature', 'europepmc_cache')
    os.makedirs(cache_dir, exist_ok=True)
    con = open_db(args.db)
    clear_table(con, 'literature_edge')
    n_edge, n_query, n_fail = 0, 0, 0
    for sym, trait in SEED_PAIRS[:args.max_pairs]:
        q = '"%s" AND "%s"' % (sym, trait)
        try:
            doc, cached = fetch(q, cache_dir)
        except Exception as e:
            n_fail += 1
            print('WARN fetch failed for %s: %s' % (q, e), file=sys.stderr)
            time.sleep(args.sleep)
            continue
        n_query += 1
        hits = ((doc.get('resultList') or {}).get('result')) or []
        for h in hits:
            pmid = h.get('pmid') or h.get('id')
            if not pmid:
                continue
            title = (h.get('title') or '').strip()
            try:
                cur = con.execute('INSERT OR IGNORE INTO literature_edge VALUES (?,?,?,?,?,?,?)',
                                  (sym, trait, str(pmid), title[:400], 'abstract_cooccurrence',
                                   float(h.get('citedByCount') or 0), VER))
                if cur.rowcount > 0:
                    n_edge += 1
            except Exception as e:
                n_fail += 1
                print('WARN insert failed: %s' % e, file=sys.stderr)
        con.commit()
        if not cached:
            time.sleep(args.sleep)
    counts = {
        'literature_edge': con.execute('SELECT COUNT(*) FROM literature_edge').fetchone()[0],
        'literature_edge_genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM literature_edge').fetchone()[0],
        'literature_edge_pmids': con.execute('SELECT COUNT(DISTINCT pmid) FROM literature_edge').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM literature_edge LIMIT 3')]
    stamp_etl(con, 'load_literature')
    con.close()
    report('load_literature', counts, samples,
           warnings=['cooccurrence_not_claim：摘要/标题级共现，弱证据；sentence 为题录（非全文句子）；queries=%d failed=%d' % (n_query, n_fail)])


if __name__ == '__main__':
    main()
