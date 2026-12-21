"""RC29 batch2: historical preservation and reproducible, noncausal retrieval.
No network, no writes to inputs, no claims or permission grants.
"""
from pathlib import Path
import hashlib, json, re, sqlite3, csv
from collections import defaultdict, Counter
from contextlib import closing
from urllib.parse import unquote

LIT_TABLES=['literature_source_legacy','literature_edge_legacy','literature_source_rebuilt','literature_source_locator_v2','literature_edge_rebuilt','literature_rebuild_comparison']
MARKER_TABLES=['marker_bridge_record','marker_bridge_evidence']
DIRS=['europepmc_abstract_all','europepmc_missing_16','europepmc_cache','europepmc_cache_expand']
GENOME='Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation'
APPLE={'Malus x domestica','Malus domestica','Malus × domestica'}
FULL_HASHES={'gdr_markers_malus_x_domestica.tsv':'48fbe645c3c1b20f98386952e45ef1384def17a1e71dedf6346ad1719496c1ef','480K_snp_pos_GDDH13.gff3':'be0883c5f352b1cc746d5eeca057ff742e331dc5c862cc6bd33737d134647670'}
# Curated symbol vocabulary used in existing expand ETL, not resolved gene IDs.
SYMBOLS=set('MdMYB1 MdMYB10 MdMYBA MdMYB120 MdACS1 MdACO1 MdERF3 MdARF5 MdMYB73 ALMT9 MdDREB2A MdNAC1 MdPIP1 MdSOT1 MdAFS1 MdUGT88F1 MdJAZ8 MdWRKY100 MdWRKY40 MdBAM1 MdBAM3 MdSPL13 MdARF13 MdIAA3 MdIAA121 MdRGL3 MdSNAT MdZAT10 MdCCD4 MdNCED1 MdMLO18 MdMLO19 MdERF17 MdERF118 MdNAC4 MdNAC5 MdHXK1 MdSWEET9 MdSUT1 MdTST1 MdTDT1 MdS6PDH'.split())

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()

def ro(path):
    p=Path(path).resolve()
    if not p.is_file():raise ValueError('missing source snapshot')
    c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':c.close();raise ValueError('snapshot integrity failure')
    return c

def copy_table(src,con,table,target,columns):
    actual=[r[1] for r in src.execute(f'PRAGMA table_info({table})')]
    if actual!=columns:raise ValueError('unexpected snapshot schema: '+table)
    # trusted table names/column list from code; do not execute uploaded DDL.
    decl=','.join('"'+x+'"' for x in columns)
    con.execute(f'CREATE TABLE "{target}" ({decl})')
    con.executemany(f'INSERT INTO "{target}" VALUES ({",".join("?" for _ in columns)})',src.execute(f'SELECT * FROM {table}'))

SRC_COLS='pmid title abstract journal pub_year doi source is_open_access fetched_at'.split()
EDGE_COLS='gene_id trait_term pmid sentence method score source_version'.split()

def parse_literature_recovery(con,source,prefix,version):
    root=Path(source); cache=root/'2C_literature_cache/literature'; legacy=root/'2A_literature_snapshot/legacy_literature.sqlite'
    with closing(ro(legacy)) as old:
        copy_table(old,con,'literature_source',prefix+LIT_TABLES[0],SRC_COLS)
        copy_table(old,con,'literature_edge',prefix+LIT_TABLES[1],EDGE_COLS)
        oldkeys={(r['gene_id'],r['trait_term'],r['pmid']):dict(r) for r in old.execute('SELECT * FROM literature_edge')}
        oldsrc={r['pmid']:dict(r) for r in old.execute('SELECT * FROM literature_source')}
    def create(t,ddl):con.execute(f'CREATE TABLE "{prefix+t}" ({ddl})')
    create(LIT_TABLES[2],'source TEXT, external_id TEXT, pmid TEXT, pmcid TEXT, doi TEXT, title TEXT, abstract TEXT, journal TEXT, pub_year TEXT, PRIMARY KEY(source,external_id)')
    create(LIT_TABLES[3],'source TEXT,external_id TEXT,relative_path TEXT,result_index INTEGER,source_sha256 TEXT,query TEXT,api_version TEXT,PRIMARY KEY(relative_path,result_index)')
    create(LIT_TABLES[4],'gene_symbol TEXT,trait_term TEXT,source TEXT,external_id TEXT,evidence_text TEXT,relative_path TEXT,result_index INTEGER,source_sha256 TEXT,method TEXT,PRIMARY KEY(gene_symbol,trait_term,source,external_id)')
    create(LIT_TABLES[5],'comparison TEXT PRIMARY KEY,n INTEGER')
    records={};locators=[];edges={};metadata_conflicts=0; aliases=defaultdict(set);query_counts=Counter()
    for folder in DIRS:
        paths=sorted((cache/folder).glob('*.json'))
        if not paths:raise ValueError('missing cache '+folder)
        for path in paths:
            doc=json.loads(path.read_bytes()); digest=sha(path); rel=path.relative_to(cache).as_posix()
            query=(doc.get('request') or {}).get('queryString') or ''
            hits=(doc.get('resultList') or {}).get('result') or []
            if folder in DIRS[:2] and len(hits)!=1:raise ValueError('expected one core hit: '+rel)
            query_counts[folder]+=len(hits)
            quoted=re.findall(r'"([^"\n]+)"',query)
            # Only the known historical query shapes; not arbitrary query inference.
            seed=folder=='europepmc_cache' and len(quoted)==2 and quoted[0] in SYMBOLS
            expand=folder=='europepmc_cache_expand' and len(quoted)==1 and query.startswith('TITLE_ABS:')
            for i,h in enumerate(hits):
                src=str(h.get('source') or '').strip(); eid=str(h.get('id') or '').strip()
                if not src or not eid:raise ValueError('missing source-qualified identity: '+rel)
                key=(src,eid); jr=(h.get('journalInfo') or {}).get('journal') or {}
                row=(src,eid,h.get('pmid'),h.get('pmcid'),h.get('doi'),h.get('title'),h.get('abstractText'),jr.get('title') or h.get('journalTitle'),str(h.get('pubYear') or '') or None)
                if key in records:
                    prev=records[key]
                    if prev[4] and row[4] and prev[4].lower()!=row[4].lower(): metadata_conflicts+=1
                    # preserve higher-priority core record; all raw locators kept
                    if not(prev[4] and row[4] and prev[4].lower()!=row[4].lower()):records[key]=tuple(a if a not in ('',None) else b for a,b in zip(prev,row))
                else:records[key]=row
                aliases[str(h.get('pmid') or eid)].add(key)
                locators.append((*key,rel,i,digest,query,doc.get('version')))
                if not(seed or expand):continue
                term=quoted[-1]; syms={quoted[0]} if seed else SYMBOLS
                # Both tokens must appear in the same actual text segment. No title+sentence montage.
                text_segments=[h.get('title') or '']+re.split(r'(?<=[.!?])\s+',h.get('abstractText') or '')
                for segment in text_segments:
                    if not re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',segment,re.I):continue
                    for sym in sorted(syms.intersection(re.findall(r'\b[A-Za-z][A-Za-z0-9]{2,20}\b',segment))):
                        ek=(sym,term,src,eid)
                        edges.setdefault(ek,(*ek,segment,rel,i,digest,'literal_title_or_abstract_segment_cooccurrence_not_claim'))
    for t,rows in [(LIT_TABLES[2],records.values()),(LIT_TABLES[3],locators),(LIT_TABLES[4],edges.values())]:
        rows=list(rows)
        if rows:con.executemany(f'INSERT INTO "{prefix+t}" VALUES ({",".join("?" for _ in rows[0])})',rows)
    # Only compare unambiguous source-qualified legacy keys; PUBMED/MED alias is explicit.
    legacy_qualified={}; unmatched=0
    for (g,t,p),row in oldkeys.items():
        s=oldsrc.get(p)
        if not s:unmatched+=1;continue
        src='MED' if s['source']=='PUBMED' else s['source']
        matches=[k for k in aliases.get(p,set()) if k[0]==src]
        if len(matches)==1:legacy_qualified[(g,t,*matches[0])]=row
        else:unmatched+=1
    common=set(legacy_qualified)&set(edges)
    stats={'legacy_edges':len(oldkeys),'rebuilt_edges':len(edges),'common_source_qualified_keys':len(common),'legacy_only_qualified':len(set(legacy_qualified)-set(edges)),'rebuilt_only':len(set(edges)-set(legacy_qualified)),'legacy_identity_unmatched':unmatched,'shared_keys_different_evidence_text':sum(legacy_qualified[k]['sentence']!=edges[k][4] for k in common),'bare_id_collisions':sum(len(v)>1 for v in aliases.values()),'metadata_doi_conflicts':metadata_conflicts,'legacy_source_rows':len(oldsrc),'rebuilt_source_rows':len(records)}
    con.executemany(f'INSERT INTO "{prefix+LIT_TABLES[5]}" VALUES (?,?)',stats.items())
    return {'tables':LIT_TABLES,'counts':{t:con.execute(f'SELECT count(*) FROM "{prefix+t}"').fetchone()[0] for t in LIT_TABLES},'stats':stats,'cache_hits':dict(query_counts),'semantic_status':'legacy_unreviewed_and_rebuilt_cooccurrence_only'}

def validate_literature_recovery(con,prefix,recipe):
    n=lambda t:con.execute(f'SELECT count(*) FROM "{prefix+t}"').fetchone()[0]
    if not all(n(t)>0 for t in LIT_TABLES):raise ValueError('empty recovery table')
    for t in (LIT_TABLES[3],LIT_TABLES[4]):
        if con.execute(f'SELECT count(*) FROM "{prefix+t}" e LEFT JOIN "{prefix+LIT_TABLES[2]}" s ON e.source=s.source AND e.external_id=s.external_id WHERE s.source IS NULL').fetchone()[0]:raise ValueError('orphan source identity')
    return {'status':'OK','semantic_status':'cooccurrence_not_claim','legacy_build_reproducibility':'PARTIAL'}


def marker_bridge(con,source,prefix,version,sample=False):
    root=Path(source); snap=root/'2D_genotype_marker/genotype_marker.sqlite'; inputs=root/'2E_marker_samples' if sample else root/'marker_full'
    gdr=inputs/('gdr_markers_sample100.tsv' if sample else 'gdr_markers_malus_x_domestica.tsv'); gff=inputs/('480K_snp_pos_GDDH13.sample100.gff3' if sample else '480K_snp_pos_GDDH13.gff3')
    hashes={p.name:sha(p) for p in (gdr,gff)}
    if not sample and hashes!=FULL_HASHES:raise ValueError('full marker source hash mismatch')
    with closing(ro(snap)) as old:
        markers=[dict(r) for r in old.execute('SELECT m.*,s.species FROM genotype_marker m JOIN genotype_source s ON m.dataset=s.dataset')]
        if len(markers)!=old.execute('SELECT count(*) FROM genotype_marker').fetchone()[0]:raise ValueError('orphan genotype marker')
    # Exact case-sensitive identifier only. Leading $ is an explicit candidate normalization, never identity approval.
    want=set()
    for m in markers:
        if m['species'] in APPLE:want.update([m['marker_name'],m['marker_name'].removeprefix('$')])
    matches=defaultdict(list)
    def add(ids,chrom,start,end,path,line,fields):
        if not re.fullmatch(r'Chr(?:0[1-9]|1[0-7])',chrom or ''):return
        try:a,b=int(start),int(end)
        except (ValueError,TypeError):return
        if a<1 or b<a:return
        for field,value in ids:
            if value in want:matches[value].append((chrom,a,b,path.name,line,field,value,hashes[path.name],json.dumps(fields,ensure_ascii=False,sort_keys=True)))
    with gdr.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f,delimiter='\t')
        required={'Unique Name','Marker Name','Array ID','dbSNP ID','Genome','Mapped Organism','Landmark','Genome Position (Start)','Genome Position (Stop)','SNP Array','Marker Type'}
        if not required.issubset(r.fieldnames or []):raise ValueError('unexpected GDR header')
        for row in r:
            if row['Genome']!=GENOME or row['Mapped Organism'] not in APPLE or row['Marker Type']!='SNP':continue
            add([(k,row[k]) for k in ('Unique Name','Marker Name','Array ID','dbSNP ID')],row['Landmark'],row['Genome Position (Start)'],row['Genome Position (Stop)'],gdr,r.line_num,{'array':row['SNP Array'],'source_row':row.get('#'),'organism':row['Mapped Organism'],'genome':row['Genome']})
    with gff.open(encoding='utf-8') as f:
        for line_no,line in enumerate(f,1):
            if line.startswith('#') or not line.strip():continue
            v=line.rstrip('\r\n').split('\t')
            if len(v)!=9:raise ValueError('malformed GFF row')
            attrs=dict((unquote(k),unquote(val)) for k,val in (x.split('=',1) for x in v[8].split(';') if '=' in x))
            add([(k,attrs.get(k)) for k in ('ID','ax','affx')],v[0],v[3],v[4],gff,line_no,{'attributes':attrs,'strand':v[6],'type':v[2]})
    con.execute(f'CREATE TABLE "{prefix+MARKER_TABLES[0]}" (marker_id INTEGER PRIMARY KEY,dataset TEXT,marker_name TEXT,species TEXT,legacy_resolved INTEGER,legacy_landmark TEXT,legacy_start,legacy_stop,legacy_gdr_name TEXT,status TEXT,candidate_chr TEXT,candidate_start INTEGER,candidate_stop INTEGER,assembly_id TEXT,scope TEXT)')
    con.execute(f'CREATE TABLE "{prefix+MARKER_TABLES[1]}" (marker_id INTEGER,chromosome TEXT,start INTEGER,stop INTEGER,source_file TEXT,source_line INTEGER,match_field TEXT,matched_value TEXT,source_sha256 TEXT,source_attributes TEXT,match_method TEXT)')
    stats=Counter();per=defaultdict(Counter); evidence=[];out=[]
    for m in markers:
        name=m['marker_name']; candidates=[]
        if m['species'] not in APPLE:status='OUT_OF_SCOPE_TAXON'
        else:
            for token in dict.fromkeys([name,name.removeprefix('$')]):
                candidates.extend((*e,'EXACT_ID' if token==name else 'LEADING_DOLLAR_REMOVED_CANDIDATE') for e in matches[token])
            positions={x[:3] for x in candidates}
            if len(positions)>1:status='CONFLICTED_POSITION_CANDIDATES'
            elif not positions:status='UNRESOLVED_SAMPLE' if sample else 'UNRESOLVED'
            else:
                pos=next(iter(positions));oldpos=(m['landmark'],m['pos_start'],m['pos_stop'])
                status='LEGACY_POSITION_DISAGREES' if m['resolved'] and oldpos!=pos else 'UNIQUE_POSITION_CANDIDATE'
        pos=next(iter({x[:3] for x in candidates})) if candidates and len({x[:3] for x in candidates})==1 else (None,None,None)
        out.append((m['marker_id'],m['dataset'],name,m['species'],m['resolved'],m['landmark'],m['pos_start'],m['pos_stop'],m['gdr_name'],status,*pos,'GDDH13_v1.1' if pos[0] else None,'SAMPLE_ONLY' if sample else 'FULL_SOURCE_CANDIDATE'))
        evidence.extend((m['marker_id'],*e) for e in candidates);stats[status]+=1;per[m['dataset']][status]+=1
    con.executemany(f'INSERT INTO "{prefix+MARKER_TABLES[0]}" VALUES ({",".join("?" for _ in range(15))})',out)
    con.executemany(f'INSERT INTO "{prefix+MARKER_TABLES[1]}" VALUES ({",".join("?" for _ in range(11))})',evidence)
    return {'tables':MARKER_TABLES,'counts':{MARKER_TABLES[0]:len(out),MARKER_TABLES[1]:len(evidence)},'stats':dict(stats),'by_dataset':{k:dict(v) for k,v in per.items()},'legacy_resolved':sum(m['resolved']==1 for m in markers),'sample_only':sample,'approved_identity_count':0,'semantic_status':'position_candidate_not_identity_or_marker_utility'}

def parse_marker_bridge(con,source,prefix,version):return marker_bridge(con,source,prefix,version,False)
def validate_marker_bridge(con,prefix,recipe):
    a,b=[prefix+t for t in MARKER_TABLES]
    n=con.execute(f'SELECT count(*) FROM "{a}"').fetchone()[0]
    if not n or con.execute(f'SELECT count(*) FROM "{a}" WHERE scope<>\'FULL_SOURCE_CANDIDATE\'').fetchone()[0]:raise ValueError('not a full source bridge')
    if con.execute(f'SELECT count(*) FROM "{b}" e LEFT JOIN "{a}" m ON e.marker_id=m.marker_id WHERE m.marker_id IS NULL').fetchone()[0]:raise ValueError('orphan mapping evidence')
    return {'status':'OK','approved_identity_count':0,'semantic_status':'candidate_only'}
