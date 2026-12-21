"""Parallel Europe PMC harvest: 6 workers, per-worker shards, then merge."""
import json, os, sqlite3, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

import os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.environ.get('ONTBREED_DB', os.path.join(ROOT, 'data', 'ontbreed.sqlite'))
OUT = os.environ.get('ONTBREED_RAW', os.path.join(ROOT, 'assets', 'raw')) + os.sep + 'europepmc'
os.makedirs(OUT, exist_ok=True)
API = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'
UA = {'User-Agent': 'OntBreeding/2.3 (local research)'}

c = sqlite3.connect(DB)
traits = [r[0] for r in c.execute('SELECT "Trait Name", COUNT(*) n FROM gdr_qtl WHERE "Trait Name" IS NOT NULL AND "Trait Name" != "" GROUP BY 1 ORDER BY n DESC LIMIT 600')]
print('traits', len(traits), flush=True)

lock = threading.Lock()
done = [0]

def fetch(q):
    url = API + '?' + urllib.parse.urlencode({'query': q, 'format': 'json', 'pageSize': 100, 'resultType': 'core'})
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode('utf-8'))

def work(shard_idx, my_traits):
    path = os.path.join(OUT, f'shard_{shard_idx}.jsonl')
    have = set()
    if os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            try:
                have.add(json.loads(line).get('pmid'))
            except Exception:
                pass
    f = open(path, 'a', encoding='utf-8')
    for t in my_traits:
        q = f'("Malus domestica" OR "Malus x domestica" OR "Malus pumila") AND "{t}"'
        try:
            d = fetch(q)
        except Exception as e:
            print('ERR shard', shard_idx, t, str(e)[:80], flush=True)
            time.sleep(2)
            continue
        for x in ((d.get('resultList') or {}).get('result') or []):
            pmid = x.get('id')
            if not pmid or pmid in have:
                continue
            have.add(pmid)
            f.write(json.dumps({
                'pmid': pmid, 'pmcid': x.get('pmcid'), 'doi': x.get('doi'),
                'title': x.get('title'), 'abstract': x.get('abstractText'),
                'year': x.get('pubYear'), 'journal': x.get('journalTitle'),
                'trait_query': t,
            }, ensure_ascii=False) + '\n')
        f.flush()
        with lock:
            done[0] += 1
            if done[0] % 20 == 0:
                print('done', done[0], '/', len(traits), flush=True)

SHARDS = 6
chunks = [traits[i::SHARDS] for i in range(SHARDS)]
with ThreadPoolExecutor(max_workers=SHARDS) as ex:
    list(ex.map(lambda p: work(p[0], p[1]), enumerate(chunks)))

merged = os.path.join(OUT, 'apple_traits_corpus.jsonl')
seen = set()
n = 0
with open(merged, 'w', encoding='utf-8') as out:
    for i in range(SHARDS):
        p = os.path.join(OUT, f'shard_{i}.jsonl')
        if not os.path.exists(p):
            continue
        for line in open(p, encoding='utf-8'):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get('pmid') in seen:
                continue
            seen.add(d.get('pmid'))
            out.write(line if line.endswith('\n') else line + '\n')
            n += 1
print('MERGED articles', n, flush=True)
