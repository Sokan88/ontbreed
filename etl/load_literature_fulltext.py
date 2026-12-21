"""R4 文献全文入库：对 literature_doc 中带 PMCID 的论文，取 Europe PMC fullTextXML（JATS）落盘并登记
literature_fulltext(pmid,pmcid,jats_path,sha256,n_bytes,fetched_at,source_version)。

gap 6「全文获取」：摘要（literature_doc）之上再补整篇 JATS 正文（PMC 开放获取子集），供后续句级/实体标注挖掘。
语义纪律（literature_fulltext）：fulltext_oa_subset —— 仅开放获取 PMC 子集有全文；JATS 原文，非结论；
sha256 供完整性校验；cooccurrence_not_claim 不变。

数据落 raw/literature/fulltext/<PMCID>.xml（本地，KB~MB 级，无需远程存储）。
"""
import hashlib
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

BASE = 'https://www.ebi.ac.uk/europepmc/webservices/rest'
VER = 'europepmc-fulltextXML'

DDL = '''
CREATE TABLE IF NOT EXISTS literature_fulltext (
  pmid TEXT, pmcid TEXT PRIMARY KEY, jats_path TEXT, sha256 TEXT, n_bytes INTEGER,
  fetched_at TEXT, source_version TEXT
);
'''


def fetch_fulltext(pmcid, outdir, timeout=60):
    p = os.path.join(outdir, pmcid + '.xml')
    if os.path.exists(p) and os.path.getsize(p) > 0:
        with open(p, 'rb') as f:
            return f.read(), True
    url = '%s/%s/fullTextXML' % (BASE, pmcid)
    req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-etl/2.3 (academic; local KG)'})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            if body and b'<article' in body[:2000] or b'<article' in body:
                with open(p, 'wb') as f:
                    f.write(body)
                return body, False
            raise RuntimeError('no JATS body (%d bytes)' % len(body or b''))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + attempt * 2)
    raise last


def _safe(pmcid, outdir):
    try:
        body, cached = fetch_fulltext(pmcid, outdir)
        return pmcid, body, cached, None
    except Exception as e:  # noqa: BLE001
        return pmcid, None, False, e


def main():
    ap = db_arg_parser()
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    outdir = os.path.join(args.raw, 'literature', 'fulltext')
    os.makedirs(outdir, exist_ok=True)
    con = open_db(args.db)
    con.executescript(DDL)

    rows = list(con.execute(
        "SELECT pmid, pmcid FROM literature_doc WHERE pmcid IS NOT NULL AND pmcid!='' ORDER BY pmcid"))
    if args.limit:
        rows = rows[:args.limit]
    print('PMCID-bearing docs: %d (workers=%d)' % (len(rows), args.workers), file=sys.stderr)

    fetched = {}
    n_fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(_safe, pc, outdir): (pm, pc) for pm, pc in rows}
        done = 0
        for fut in as_completed(futs):
            pmcid, body, cached, err = fut.result()
            done += 1
            if err is not None:
                n_fail += 1
                print('WARN %s: %s' % (pmcid, err), file=sys.stderr)
                continue
            fetched[pmcid] = body
            if done % 50 == 0:
                print('  fetched %d/%d ok=%d fail=%d' % (done, len(rows), len(fetched), n_fail), file=sys.stderr)

    n_new = 0
    for pmid, pmcid in rows:
        body = fetched.get(pmcid)
        if not body:
            continue
        before = con.execute('SELECT COUNT(*) FROM literature_fulltext WHERE pmcid=?', (pmcid,)).fetchone()[0]
        sha = hashlib.sha256(body).hexdigest()
        path = os.path.join(outdir, pmcid + '.xml')
        con.execute('INSERT OR REPLACE INTO literature_fulltext VALUES (?,?,?,?,?,?,?)',
                    (pmid, pmcid, path, sha, len(body), time.strftime('%Y-%m-%d %H:%M:%S'), VER))
        if before == 0:
            n_new += 1
    con.commit()

    counts = {
        'literature_fulltext': con.execute('SELECT COUNT(*) FROM literature_fulltext').fetchone()[0],
        'total_bytes': con.execute('SELECT COALESCE(SUM(n_bytes),0) FROM literature_fulltext').fetchone()[0],
        'pmcids_attempted': len(rows),
        'fetched_ok': len(fetched),
        'failed': n_fail,
        'new_rows': n_new,
    }
    samples = [{'pmcid': r['pmcid'], 'pmid': r['pmid'], 'n_bytes': r['n_bytes']}
               for r in con.execute('SELECT * FROM literature_fulltext ORDER BY n_bytes DESC LIMIT 3')]
    stamp_etl(con, 'load_literature_fulltext')
    con.close()
    tot_mb = counts['total_bytes'] / (1024 * 1024)
    report('load_literature_fulltext', counts, samples,
           warnings=['fulltext_oa_subset：仅 PMC 开放获取子集有 JATS 全文；sha256 供完整性校验；'
                     '原文非结论，cooccurrence_not_claim 不变。total=%.1f MB' % tot_mb])


if __name__ == '__main__':
    main()
