"""Real literature_doc parser from the Europe PMC core-abstract cache.

The cache contains one JSON response per PMID. Only the first core record is
used. This is abstract metadata, not a full-text conclusion and not a causal
claim. Full-text/JATS and literature edges remain separate resources.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


def _year(rec):
    for key in ('pubYear', 'firstPublicationDate', 'electronicPublicationDate'):
        v = rec.get(key)
        if v:
            try:
                return int(str(v)[:4])
            except (TypeError, ValueError):
                pass
    return None


def parse_literature_doc(conn, source, prefix, version):
    root = Path(source)
    files = sorted(root.rglob('*.json')) if root.is_dir() else [root]
    rows = []
    missing = 0
    for p in files:
        try:
            doc = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            missing += 1
            continue
        hits = ((doc.get('resultList') or {}).get('result')) or []
        if not hits:
            missing += 1
            continue
        rec = hits[0]
        pmid = rec.get('pmid') or rec.get('id')
        if not pmid:
            missing += 1
            continue
        jr = (rec.get('journalInfo') or {}).get('journal') or {}
        rows.append((
            str(pmid),
            (rec.get('title') or '').strip(),
            rec.get('abstractText') or '',
            rec.get('pmcid'),
            rec.get('doi'),
            _year(rec),
            (jr.get('title') or jr.get('medlineAbbreviation') or ''),
            int(rec.get('citedByCount') or 0),
            'europepmc-core-abstract',
            time.strftime('%Y-%m-%d %H:%M:%S'),
        ))
    if not rows:
        raise ValueError('no literature_doc rows in ' + str(source))
    conn.execute('CREATE TABLE "%sliterature_doc" '
                 '(pmid TEXT, title TEXT, abstract TEXT, pmcid TEXT, doi TEXT, year INTEGER, '
                 'journal TEXT, cited_by INTEGER, source_version TEXT, fetched_at TEXT)' % prefix)
    conn.executemany('INSERT OR REPLACE INTO "%sliterature_doc" VALUES (?,?,?,?,?,?,?,?,?,?)' % prefix, rows)
    return {
        'tables': ['literature_doc'],
        'counts': {'literature_doc': conn.execute(
            'SELECT COUNT(*) FROM "%sliterature_doc"' % prefix).fetchone()[0]},
        'stats': {'cache_files': len(files), 'skipped': missing,
                  'with_abstract': sum(1 for r in rows if r[2]),
                  'with_pmcid': sum(1 for r in rows if r[3])},
        'semantic_status': 'abstract_metadata_not_fulltext_conclusion_or_causal_claim',
    }


def validate_literature_doc(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    n = conn.execute('SELECT COUNT(*) FROM "%sliterature_doc"' % prefix).fetchone()[0]
    exp = expected.get('literature_doc')
    checks = [{'check': 'literature_doc.count', 'value': n, 'expected': exp,
               'status': 'OK' if n > 0 and (exp is None or n == exp) else 'FAIL'}]
    if n <= 0 or (exp is not None and n != exp):
        raise ValueError('literature_doc count %s != expected %s' % (n, exp))
    bad = conn.execute('SELECT COUNT(*) FROM "%sliterature_doc" WHERE TRIM(COALESCE(pmid,""))=""' % prefix).fetchone()[0]
    checks.append({'check': 'literature_doc.blank_pmid', 'value': bad, 'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('literature_doc blank pmid: %d' % bad)
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'abstract_metadata_not_fulltext_conclusion_or_causal_claim'}


# Keep the production literature_source schema, plus composite source identity
# and exact input locators. No implicit seed/expand -> biological claim.
CACHE_DIRS = ('europepmc_abstract_all','europepmc_missing_16','europepmc_cache_expand')


def parse_literature_sources(conn, source, prefix, version):
    import hashlib
    root = Path(source)
    records, locators, legacy_keys = {}, [], {}
    for dirname in CACHE_DIRS:
        folder = root / dirname
        if not folder.is_dir(): raise ValueError('missing cache directory: '+dirname)
        files = sorted(folder.glob('*.json'))
        if not files: raise ValueError('empty cache directory: '+dirname)
        for path in files:
            raw = path.read_bytes(); doc = json.loads(raw)
            hits = (doc.get('resultList') or {}).get('result') or []
            if dirname != 'europepmc_cache_expand' and len(hits) != 1:
                raise ValueError('expected single core record: '+path.name)
            for i, rec in enumerate(hits):
                src, ident = str(rec.get('source') or '').strip(), str(rec.get('id') or '').strip()
                if not src or not ident: raise ValueError('missing source/id: '+path.name)
                key = (src,ident)
                legacy = str(rec.get('pmid') or ident)
                if legacy in legacy_keys and legacy_keys[legacy] != key:
                    raise ValueError('legacy identifier collision; explicit crosswalk required: '+legacy)
                legacy_keys[legacy] = key
                jr = (rec.get('journalInfo') or {}).get('journal') or {}
                row = (legacy,rec.get('title'),rec.get('abstractText'),jr.get('title') or rec.get('journalTitle'),
                       str(_year(rec)) if _year(rec) is not None else None,rec.get('doi'),src,
                       1 if rec.get('isOpenAccess')=='Y' else 0 if rec.get('isOpenAccess')=='N' else None,
                       None)
                if key in records:
                    prev = records[key]
                    if prev[0] != legacy or (prev[5] and row[5] and prev[5].lower()!=row[5].lower()):
                        raise ValueError('conflicting identity metadata: '+repr(key))
                    # Explicit precedence: dedicated core > missing core > expand.
                    # Fill blanks only, retain every source locator.
                    records[key] = tuple(a if a not in (None,'') else b for a,b in zip(prev,row))
                else: records[key] = row
                locators.append((src,ident,legacy,rec.get('pmid'),rec.get('pmcid'),rec.get('doi'),path.relative_to(root).as_posix(),i,hashlib.sha256(raw).hexdigest()))
    p,e = prefix+'literature_source',prefix+'literature_source_locator'
    conn.execute(f'CREATE TABLE "{p}" (pmid TEXT PRIMARY KEY,title TEXT,abstract TEXT,journal TEXT,pub_year TEXT,doi TEXT,source TEXT,is_open_access INTEGER,fetched_at TEXT)')
    conn.execute(f'CREATE TABLE "{e}" (source TEXT NOT NULL,external_id TEXT NOT NULL,legacy_id TEXT NOT NULL,pmid TEXT,pmcid TEXT,doi TEXT,relative_path TEXT NOT NULL,result_index INTEGER NOT NULL,source_sha256 TEXT NOT NULL,PRIMARY KEY(relative_path,result_index))')
    conn.executemany(f'INSERT INTO "{p}" VALUES (?,?,?,?,?,?,?,?,?)',records.values())
    conn.executemany(f'INSERT INTO "{e}" VALUES (?,?,?,?,?,?,?,?,?)',locators)
    return {'tables':['literature_source','literature_source_locator'],'counts':{'literature_source':len(records),'literature_source_locator':len(locators)},'semantic_status':'bibliographic_metadata_not_claim'}


def validate_literature_sources(conn, prefix, recipe):
    p,e=prefix+'literature_source',prefix+'literature_source_locator'
    n=conn.execute(f'SELECT COUNT(*) FROM "{p}"').fetchone()[0]
    bad=conn.execute(f'SELECT COUNT(*) FROM "{e}" e LEFT JOIN "{p}" p ON e.legacy_id=p.pmid WHERE p.pmid IS NULL').fetchone()[0]
    expected=(recipe.get('validation') or {}).get('expected_counts',{}).get('literature_source')
    if not n or bad or (expected is not None and n!=expected): raise ValueError(f'literature source validation failed: count={n}, orphan={bad}, expected={expected}')
    return {'status':'OK','count':n,'locator_orphans':bad,'semantic_status':'bibliographic_metadata_not_claim'}
