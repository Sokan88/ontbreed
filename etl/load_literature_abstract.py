"""R4 文献摘要入库（零重下载，Europe PMC 已在网络上跑通）：对 literature_edge 里所有真实 PMID
并发拉 Europe PMC core 记录（缓存原始 JSON 到 raw/literature/europepmc_abstract_all/<pmid>.json），
并落 literature_doc(pmid,title,abstract,pmcid,doi,year,journal,cited_by,source_version,fetched_at)。

目的：把此前只有题录级共现的文献边，升级为「有摘要正文 + PMCID 可续取全文」的证据底座。
literature_edge.sentence 已是摘要句级片段（句级证据在边层）；本表补全整段摘要缓存。

语义纪律（literature_doc）：abstract_only —— 论文摘要原文缓存，非全文断言；PMCID 非空者可续取全文 JATS（另行阶段）。
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
VER = 'europepmc-core-abstract'

DDL = '''
CREATE TABLE IF NOT EXISTS literature_doc (
  pmid        TEXT PRIMARY KEY,
  title       TEXT,
  abstract    TEXT,
  pmcid       TEXT,
  doi         TEXT,
  year        INTEGER,
  journal     TEXT,
  cited_by    INTEGER,
  source_version TEXT,
  fetched_at  TEXT
);
'''


def fetch_pmid(pmid, cache_dir, timeout=60):
    p = os.path.join(cache_dir, pmid + '.json')
    if os.path.exists(p):
        try:
            with open(p, encoding='utf-8') as f:
                return json.load(f), True
        except Exception:
            pass
    url = EPMC + '?' + urllib.parse.urlencode({
        'query': 'EXT_ID:%s AND SRC:MED' % pmid, 'format': 'json',
        'resultType': 'core', 'pageSize': 1})
    req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-etl/2.3 (academic; local KG)'})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                doc = json.loads(r.read().decode('utf-8'))
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False)
            return doc, False
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + attempt * 2)
    raise last


def _fetch_safe(pmid, cache_dir):
    try:
        return fetch_pmid(pmid, cache_dir), None
    except Exception as e:  # noqa: BLE001
        return None, e


def year_of(rec):
    for k in ('pubYear', 'firstPublicationDate', 'electronicPublicationDate'):
        v = rec.get(k)
        if v:
            try:
                return int(str(v)[:4])
            except (ValueError, TypeError):
                continue
    return None


def main():
    ap = db_arg_parser()
    ap.add_argument('--sleep', type=float, default=0.0)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--workers', type=int, default=8)
    args = ap.parse_args()
    cache_dir = os.path.join(args.raw, 'literature', 'europepmc_abstract_all')
    os.makedirs(cache_dir, exist_ok=True)
    con = open_db(args.db)
    con.executescript(DDL)

    pmids = [r[0] for r in con.execute(
        "SELECT DISTINCT pmid FROM literature_edge WHERE pmid GLOB '[0-9]*' ORDER BY pmid")]
    if args.limit:
        pmids = pmids[:args.limit]
    print('distinct numeric PMIDs: %d (workers=%d)' % (len(pmids), args.workers), file=sys.stderr)

    # 阶段1：并发抓取（缓存命中瞬时返回）
    fetched = {}
    n_fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(_fetch_safe, pmid, cache_dir): pmid for pmid in pmids}
        done = 0
        for fut in as_completed(futs):
            pmid = futs[fut]
            res, err = fut.result()
            done += 1
            if err is not None:
                n_fail += 1
                print('WARN fetch failed %s: %s' % (pmid, err), file=sys.stderr)
                continue
            fetched[pmid] = res
            if done % 50 == 0:
                print('  fetched %d/%d  ok=%d fail=%d' % (done, len(pmids), len(fetched), n_fail), file=sys.stderr)

    # 阶段2：顺序写库（单写线程，避免 sqlite 争用）
    n_ok = n_hit = n_new = 0
    for pmid in pmids:
        if pmid not in fetched:
            continue
        doc, cached = fetched[pmid]
        n_ok += 1
        hits = ((doc.get('resultList') or {}).get('result')) or []
        if not hits:
            continue
        rec = hits[0]
        before = con.execute('SELECT COUNT(*) FROM literature_doc WHERE pmid=?', (pmid,)).fetchone()[0]
        jr = (rec.get('journalInfo') or {}).get('journal') or {}
        con.execute(
            'INSERT OR REPLACE INTO literature_doc VALUES (?,?,?,?,?,?,?,?,?,?)',
            (pmid, (rec.get('title') or '').strip(), rec.get('abstractText') or '',
             rec.get('pmcid'), rec.get('doi'), year_of(rec),
             (jr.get('title') or jr.get('medlineAbbreviation') or ''),
             int(rec.get('citedByCount') or 0), VER, time.strftime('%Y-%m-%d %H:%M:%S')))
        n_hit += 1
        if before == 0:
            n_new += 1
    con.commit()

    counts = {
        'literature_doc': con.execute('SELECT COUNT(*) FROM literature_doc').fetchone()[0],
        'with_abstract': con.execute("SELECT COUNT(*) FROM literature_doc WHERE abstract IS NOT NULL AND abstract!=''").fetchone()[0],
        'with_pmcid': con.execute("SELECT COUNT(*) FROM literature_doc WHERE pmcid IS NOT NULL AND pmcid!=''").fetchone()[0],
        'pmids_distinct_numeric': len(pmids),
        'fetched_ok': n_ok,
        'failed': n_fail,
        'new_rows': n_new,
    }
    samples = [{'pmid': r['pmid'], 'title': (r['title'] or '')[:60], 'abstract_len': len(r['abstract'] or ''),
                'pmcid': r['pmcid']} for r in con.execute(
        "SELECT * FROM literature_doc WHERE abstract!='' ORDER BY cited_by DESC LIMIT 3")]
    stamp_etl(con, 'load_literature_abstract')
    con.close()
    report('load_literature_abstract', counts, samples,
           warnings=['abstract_only：摘要原文缓存，非全文断言；with_pmcid 可续取 Europe PMC 全文 JATS；'
                     'cooccurrence_not_claim 纪律保持不变。'])


if __name__ == '__main__':
    main()
