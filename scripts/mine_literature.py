"""Mine gene x trait co-occurrence from harvested abstracts; write edges to literature_edge."""
import json, os, re, sqlite3, sys

import os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.environ.get('ONTBREED_DB', os.path.join(ROOT, 'data', 'ontbreed.sqlite'))
RAW = os.environ.get('ONTBREED_RAW', os.path.join(ROOT, 'assets', 'raw'))
CORPUS = os.path.join(RAW, 'europepmc', 'apple_traits_corpus.jsonl')
OUT = os.path.join(RAW, 'europepmc', 'literature_edges_v2.jsonl')

c = sqlite3.connect(DB)
rows = c.execute('SELECT gene_id, symbol FROM gene_annot WHERE symbol IS NOT NULL AND symbol != ""').fetchall()
by_symbol = {}
for gid, sym in rows:
    by_symbol.setdefault(sym.lower(), []).append((gid, sym))
print('annotated genes', len(rows), 'unique symbols', len(by_symbol))

# token -> candidates; variants: symbol (exact case), Md+symbol
tok = {}
for sym, cands in by_symbol.items():
    raw = [s for g, s in cands if len(s) >= 2]
    for v in set(raw):
        tok.setdefault(v, []).extend(cands)
        if not v.startswith('Md') and len(v) >= 3:
            tok.setdefault('Md' + v, []).extend(cands)
print('token variants', len(tok))

def sentences(text, pat):
    out = []
    for s in re.split(r'(?<=[.!?])\s+', text):
        if pat.search(s):
            out.append(s.strip()[:400])
    return out

BLACK = set('sup sub i b em br p a ul li ol table tr td div span font nbsp amp lt gt quot apos spp sp cv var subsp ssp al et fig figure tab table suppl'.split())

def clean(text):
    text = re.sub(r'<[^>]{1,40}>', ' ', text or '')
    text = re.sub(r'&[a-zA-Z]+;|&#\d+;', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()

edges = []
articles = 0
genes_hit = set()
if not os.path.exists(CORPUS):
    print('corpus missing'); sys.exit(1)
for line in open(CORPUS, encoding='utf-8'):
    try:
        a = json.loads(line)
    except Exception:
        continue
    text = ((a.get('title') or '') + '. ' + (a.get('abstract') or ''))
    text = clean(text)
    if len(text) < 40:
        continue
    if not a.get('trait_query'):
        continue
    articles += 1
    low = text.lower()
    if 'malus' not in low and 'apple' not in low:
        continue
    toks = set(re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text))
    toks = {t for t in toks if t.lower() not in BLACK}
    hits = {}
    for t in toks:
        cands = tok.get(t)
        if not cands:
            continue
        if len({g for g, s in cands}) > 5:
            continue
        for gid, sym in cands:
            hits.setdefault(gid, sym)
        if len(hits) >= 120:
            break
    for gid, sym in hits.items():
        variants = {sym, 'Md' + sym}
        pat = re.compile(r'\b(' + '|'.join(re.escape(v) for v in variants) + r')\b', re.I)
        ss = sentences(text, pat)
        if not ss:
            continue
        title_hit = 1 if pat.search(a.get('title') or '') else 0
        sent = ss[0]
        md_hit = bool(re.search(r'\bMd' + re.escape(sym) + r'\b', sent))
        ctx = re.search(r'\b(gene|genes|allele|alleles|mutant|mutants|transcription factor|expression|expressed|overexpress\w*|knock\w*|protein|haplotype|QTL|candidate)\b', sent, re.I)
        if md_hit:
            method = 'abstract_cooccurrence_md'
            score = 40 + (10 if title_hit else 0)
        elif ctx:
            method = 'abstract_cooccurrence_gene_context'
            score = 25 + (10 if title_hit else 0)
        else:
            method = 'abstract_cooccurrence_symbol'
            score = 10 + (10 if title_hit else 0)
        edges.append({
            'gene_id': gid, 'symbol': sym, 'trait_term': a.get('trait_query'),
            'pmid': a.get('pmid'), 'sentence': sent, 'method': method,
            'score': score, 'source_version': 'europepmc-abstract-v2',
        })
        genes_hit.add(gid)

print('articles scanned', articles, 'edges', len(edges), 'genes', len(genes_hit))
with open(OUT, 'w', encoding='utf-8') as f:
    for e in edges:
        f.write(json.dumps(e, ensure_ascii=False) + '\n')

ins = 0
cur = c.cursor()
for e in edges:
    try:
        cur.execute('INSERT INTO literature_edge (gene_id, trait_term, pmid, sentence, method, score, source_version) VALUES (?,?,?,?,?,?,?)',
                    (e['gene_id'], e['trait_term'], e['pmid'], e['sentence'], e['method'], e['score'], e['source_version']))
        ins += 1
    except Exception as ex:
        print('insert fail', ex)
c.commit()
print('inserted', ins)
print('total rows', c.execute('SELECT COUNT(*) FROM literature_edge').fetchone()[0])
print('distinct genes', c.execute('SELECT COUNT(DISTINCT gene_id) FROM literature_edge').fetchone()[0])
