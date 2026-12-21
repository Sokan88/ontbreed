"""R2-1 文献扩面：Europe PMC 性状词查询 × 摘要内基因符号抽取 -> literature_edge（增量）。

与 load_literature.py 的区别：
- 以「性状词 × 蔷薇科物种」为查询单位（而非基因×性状对），pageSize 50；
- 从标题+摘要中抽取真实句子（含符号的句子优先、且优先同时含性状词），不再只存题录；
- 符号词典来自 gene_annot（11k 符号，可与 gddh13_gene 经基因实体页挂接）+ 精选苹果基因符号；
- 增量插入（INSERT OR IGNORE），保留旧 60 条。

语义纪律不变：cooccurs_with = cooccurrence_not_claim（摘要级共现，弱证据）。
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, fail, stamp_etl

EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
VER = 'europepmc-abstract'

# 精选苹果研究基因符号（补充 gene_annot 中 Md 前缀符号的稀疏覆盖）
CURATED = ['MdMYB1', 'MdMYB10', 'MdMYBA', 'MdMYB120', 'MdACS1', 'MdACO1', 'MdERF3',
           'MdARF5', 'MdMYB73', 'ALMT9', 'MdDREB2A', 'MdNAC1', 'MdPIP1', 'MdSOT1',
           'MdAFS1', 'MdUGT88F1', 'MdJAZ8', 'MdWRKY100', 'MdWRKY40', 'MdBAM1', 'MdBAM3',
           'MdSPL13', 'MdARF13', 'MdIAA3', 'MdIAA121', 'MdRGL3', 'MdSNAT', 'MdZAT10',
           'MdCCD4', 'MdNCED1', 'MdMLO18', 'MdMLO19', 'MdERF17', 'MdERF118', 'MdNAC4',
           'MdNAC5', 'MdHXK1', 'MdSWEET9', 'MdSUT1', 'MdTST1', 'MdTDT1', 'MdS6PDH']

# 查询性状词 = 概念展开收录术语（mappings.json，未拒绝）+ GDR QTL 高频词
def clean_term(t):
    # 排除 CO 评分型垃圾词（含数字/%/括号的长度描述），只保留性状描述词
    if not t or len(t) < 4 or len(t) > 60:
        return None
    if any(ch.isdigit() for ch in t):
        return None
    if '%' in t or '(' in t or ',' in t:
        return None
    if not re.search(r'[a-zA-Z]{3,}', t):
        return None
    return t.strip().lower()


def trait_terms(con, mappings_path):
    terms = []
    try:
        data = json.load(open(mappings_path, encoding='utf-8'))
        for m in data.get('mappings', []):
            if m.get('review_status') == 'rejected' or m.get('mapping_type') == 'REJECTED':
                continue
            t = clean_term(m.get('raw_term') or '')
            if t and t not in terms:
                terms.append(t)
    except Exception as e:
        print('WARN mappings load failed: %s' % e, file=sys.stderr)
    for (t,) in con.execute('SELECT "Trait Name" FROM gdr_qtl GROUP BY "Trait Name" ORDER BY COUNT(*) DESC LIMIT 40'):
        t = clean_term(t or '')
        if t and t not in terms:
            terms.append(t)
    return terms

TOKEN_RE = re.compile(r"\bMd[A-Za-z0-9]{1,15}\b|\b[A-Z][A-Za-z0-9]{2,14}\b")
SENT_RE = re.compile(r'[^.!?]{10,600}[.!?]')

def fetch(query, cache_dir, page_size):
    key = hashlib.sha256(query.encode('utf-8')).hexdigest()[:32] + '.json'
    p = os.path.join(cache_dir, key)
    if os.path.exists(p):
        return json.load(open(p, encoding='utf-8')), True
    url = EPMC + '?' + urllib.parse.urlencode({
        'query': query, 'format': 'json', 'pageSize': page_size, 'resultType': 'core'})
    req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-etl/2.3 (academic; local KG)'})
    last = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                doc = json.loads(r.read().decode('utf-8'))
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)
            return doc, False
        except Exception as e:
            last = e
            time.sleep(2)
    raise last

def main():
    ap = db_arg_parser()
    ap.add_argument('--max-terms', type=int, default=999)
    ap.add_argument('--page-size', type=int, default=50)
    ap.add_argument('--sleep', type=float, default=0.4)
    ap.add_argument('--mappings', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mappings.json'))
    args = ap.parse_args()
    cache_dir = os.path.join(args.raw, 'literature', 'europepmc_cache_expand')
    os.makedirs(cache_dir, exist_ok=True)
    con = open_db(args.db)

    # 符号词典：gene_annot 全部符号 + 精选苹果符号
    symbols = set(CURATED)
    for (s,) in con.execute('SELECT DISTINCT symbol FROM gene_annot WHERE symbol IS NOT NULL AND length(symbol) >= 3'):
        if s and re.match(r'^[A-Za-z][A-Za-z0-9]{2,14}$', s):
            symbols.add(s)
    print('symbol dictionary: %d' % len(symbols), file=sys.stderr)

    terms = trait_terms(con, args.mappings)[:args.max_terms]
    print('trait terms to query: %d' % len(terms), file=sys.stderr)

    n_edge, n_query, n_fail, n_papers = 0, 0, 0, 0
    before = con.execute('SELECT COUNT(*) FROM literature_edge').fetchone()[0]
    for term in terms:
        q = 'TITLE_ABS:"%s" AND (TITLE_ABS:malus OR TITLE_ABS:apple OR TITLE_ABS:prunus OR TITLE_ABS:fragaria)' % term.replace('"', '')
        try:
            doc, cached = fetch(q, cache_dir, args.page_size)
        except Exception as e:
            n_fail += 1
            print('WARN fetch failed for %s: %s' % (term, e), file=sys.stderr)
            time.sleep(args.sleep)
            continue
        n_query += 1
        hits = ((doc.get('resultList') or {}).get('result')) or []
        term_l = term.lower()
        for h in hits:
            pmid = h.get('pmid') or h.get('id')
            if not pmid:
                continue
            n_papers += 1
            title = (h.get('title') or '').strip()
            abstract = h.get('abstractText') or ''
            sents = SENT_RE.findall(abstract) or ([title] if title else [])
            seen = set()
            for s in sents:
                for tok in TOKEN_RE.findall(s):
                    if tok in symbols and tok not in seen:
                        seen.add(tok)
                        strong = term_l in s.lower()
                        sent = s.strip()[:400]
                        if not strong and title:
                            sent = (title[:200] + ' ｜ ' + sent)[:400]
                        try:
                            cur = con.execute('INSERT OR IGNORE INTO literature_edge VALUES (?,?,?,?,?,?,?)',
                                              (tok, term, str(pmid), sent, 'abstract_cooccurrence',
                                               float(h.get('citedByCount') or 0), VER))
                            if cur.rowcount > 0:
                                n_edge += 1
                        except Exception as e:
                            n_fail += 1
                            print('WARN insert failed: %s' % e, file=sys.stderr)
                        break  # 每句只取首个符号，避免一句刷屏
        con.commit()
        if not cached:
            time.sleep(args.sleep)
    after = con.execute('SELECT COUNT(*) FROM literature_edge').fetchone()[0]
    counts = {
        'literature_edge_before': before,
        'literature_edge': after,
        'literature_edge_new': n_edge,
        'literature_edge_genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM literature_edge').fetchone()[0],
        'literature_edge_pmids': con.execute('SELECT DISTINCT COUNT(pmid) FROM literature_edge').fetchone()[0] if False else con.execute('SELECT COUNT(DISTINCT pmid) FROM literature_edge').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM literature_edge ORDER BY score DESC LIMIT 3')]
    stamp_etl(con, 'load_literature_expand')
    con.close()
    report('load_literature_expand', counts, samples,
           warnings=['cooccurrence_not_claim：摘要级共现弱证据；sentence 为摘要原句（优先同句含性状词，否则题录+原句）；queries=%d papers=%d failed=%d' % (n_query, n_papers, n_fail)])


if __name__ == '__main__':
    main()
