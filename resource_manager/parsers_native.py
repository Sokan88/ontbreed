"""RC29 native storage prototype. Separate resource; no production replacement.
Lossless for registered staging tables, not for discarded raw source columns.
"""
import hashlib,json,sqlite3
from contextlib import closing
from .actions import _open_readonly,_permission

E='marker_bridge_evidence'; M='marker_bridge_record'; G='gdr_marker'
EC='marker_id chromosome start stop source_file source_line match_field matched_value source_sha256 source_attributes match_method'.split()
GC='marker_id source_row unique_name marker_name organism mapped_organism marker_type map linkage_group map_start map_stop genome landmark pos_start pos_stop snp_array array_id dbsnp_id publication source_version assembly_id'.split()
DICT='organism mapped_organism marker_type map linkage_group genome landmark snp_array publication source_version assembly_id'.split()
TABLES=['native_marker_record','native_source_file','native_source_record','native_mapping_evidence','native_gdr_dictionary','native_gdr_marker','native_storage_manifest']
def q(x):return '"'+x.replace('"','""')+'"'
def cols(c,t):return [r[1] for r in c.execute('PRAGMA table_info('+q(t)+')')]
def registered(c,rid,tables):
    from .manager import verify_active_tables
    row=c.execute("SELECT r.version,r.license_json,r.source_sha256 FROM rm_resource r JOIN rm_active a ON r.resource_id=a.resource_id AND r.version=a.version WHERE r.resource_id=? AND r.status='ACTIVE'",(rid,)).fetchone()
    if not row:raise ValueError('source not ACTIVE: '+rid)
    if _permission(row[1],'local_display')['status']!='OK':raise ValueError('source local use denied: '+rid)
    for t in tables:
        if c.execute('SELECT resource_id,version FROM rm_table WHERE table_name=?',(t,)).fetchone()!=(rid,row[0]):raise ValueError('source ownership mismatch: '+t)
    v=verify_active_tables(c,rid,row[0]);
    if v['status']!='OK':raise ValueError('source integrity failed: '+rid)
    return {'resource_id':rid,'version':row[0],'source_sha256':row[2],'license':json.loads(row[1])}
def digest(c,sql,columns):
    # Sorted by value and SQLite storage class; duplicates retained.
    order=','.join(q(x) for x in columns)+','+','.join('typeof('+q(x)+')' for x in columns)
    h=hashlib.sha256();h.update(json.dumps(columns).encode());n=0
    for r in c.execute('SELECT * FROM ('+sql+') ORDER BY '+order):
        h.update(repr(tuple(r)).encode('utf-8'));h.update(b'\n');n+=1
    return {'rows':n,'sha256':h.hexdigest()}
def marker_sql(p=''):
    return f'''SELECT e.marker_id,e.chromosome,e.start,e.stop,f.source_file,r.source_line,e.match_field,e.matched_value,f.source_sha256,r.source_attributes,e.match_method FROM {q(p+TABLES[3])} e JOIN {q(p+TABLES[2])} r ON r.record_id=e.record_id JOIN {q(p+TABLES[1])} f ON f.file_id=r.file_id'''
def gdr_sql(p=''):
    parts=[];joins=[]
    for i,k in enumerate(GC):
        if k in DICT:
            alias='d'+str(i);parts.append(f'{alias}.value AS {q(k)}');joins.append(f'LEFT JOIN {q(p+TABLES[4])} {alias} ON {alias}.dictionary_id=m.{q(k)} AND {alias}.field=\'{k}\'')
        else:parts.append('m.'+q(k))
    return 'SELECT '+','.join(parts)+' FROM '+q(p+TABLES[5])+' m '+' '.join(joins)
def parse_native_storage(c,source,p,version):
    src,err=_open_readonly(source)
    if err:raise ValueError(err['reason'])
    with closing(src):
        src.execute('BEGIN')
        provenance=[registered(src,'rc29_marker_bridge',[M,E]),registered(src,'gddh13_marker',[G])]
        if cols(src,E)!=EC or cols(src,G)!=GC:raise ValueError('unexpected source schema; no implicit coercion')
        mc=cols(src,M)
        if not mc or mc[0]!='marker_id':raise ValueError('unexpected marker record schema')
        # Copy data to transaction-local TEMP tables, no source writes.
        for t,columns in [(E,EC),(G,GC),(M,mc)]:
            c.execute('CREATE TEMP TABLE '+q(p+t)+' ('+','.join(q(x) for x in columns)+')')
            c.executemany('INSERT INTO '+q(p+t)+' VALUES ('+','.join('?' for _ in columns)+')',src.execute('SELECT * FROM '+q(t)))
        before={t:digest(src,'SELECT * FROM '+q(t),cs) for t,cs in [(E,EC),(G,GC),(M,mc)]}
        c.execute('CREATE TABLE '+q(p+TABLES[0])+' AS SELECT * FROM '+q(p+M))
        f,r,e=[q(p+t) for t in TABLES[1:4]]; old=q(p+E)
        if c.execute(f'SELECT count(*) FROM {old} WHERE source_file IS NULL OR source_sha256 IS NULL OR source_line IS NULL OR source_attributes IS NULL').fetchone()[0]:raise ValueError('missing evidence locator')
        c.execute(f'CREATE TABLE {f}(file_id INTEGER PRIMARY KEY,source_file TEXT NOT NULL,source_sha256 TEXT NOT NULL,UNIQUE(source_file,source_sha256))')
        c.execute(f'INSERT INTO {f}(source_file,source_sha256) SELECT DISTINCT source_file,source_sha256 FROM {old} ORDER BY 1,2')
        c.execute(f'CREATE TABLE {r}(record_id INTEGER PRIMARY KEY,file_id INTEGER NOT NULL,source_line INTEGER NOT NULL,source_attributes TEXT NOT NULL,UNIQUE(file_id,source_line,source_attributes))')
        c.execute(f'INSERT INTO {r}(file_id,source_line,source_attributes) SELECT DISTINCT f.file_id,e.source_line,e.source_attributes FROM {old} e JOIN {f} f USING(source_file,source_sha256) ORDER BY 1,2,3')
        c.execute(f'CREATE TABLE {e}(evidence_id INTEGER PRIMARY KEY,marker_id INTEGER,chromosome TEXT,start INTEGER,stop INTEGER,record_id INTEGER NOT NULL,match_field TEXT,matched_value TEXT,match_method TEXT)')
        c.execute(f'INSERT INTO {e}(marker_id,chromosome,start,stop,record_id,match_field,matched_value,match_method) SELECT e.marker_id,e.chromosome,e.start,e.stop,r.record_id,e.match_field,e.matched_value,e.match_method FROM {old} e JOIN {f} f USING(source_file,source_sha256) JOIN {r} r ON r.file_id=f.file_id AND r.source_line=e.source_line AND r.source_attributes=e.source_attributes ORDER BY e.rowid')
        d,g=q(p+TABLES[4]),q(p+TABLES[5]);oldg=q(p+G)
        c.execute(f'CREATE TABLE {d}(dictionary_id INTEGER PRIMARY KEY,field TEXT NOT NULL,value,UNIQUE(field,value))')
        for k in DICT:c.execute(f'INSERT INTO {d}(field,value) SELECT ?,{q(k)} FROM {oldg} WHERE {q(k)} IS NOT NULL GROUP BY {q(k)} ORDER BY {q(k)}',(k,))
        c.execute(f'CREATE TABLE {g}(native_row_id INTEGER PRIMARY KEY,'+','.join(q(k)+(' INTEGER' if k in DICT else '') for k in GC)+')')
        # Correlated lookup uses unique dictionary index, preserving null/empty distinction.
        select=','.join(f'(SELECT dictionary_id FROM {d} WHERE field=\'{k}\' AND value=m.{q(k)})' if k in DICT else 'm.'+q(k) for k in GC)
        c.execute(f'INSERT INTO {g}('+','.join(map(q,GC))+f') SELECT {select} FROM {oldg} m ORDER BY m.rowid')
        after={E:digest(c,marker_sql(p),EC),G:digest(c,gdr_sql(p),GC),M:digest(c,'SELECT * FROM '+q(p+TABLES[0]),mc)}
        if before!=after:raise ValueError('lossless reconstruction failed')
        c.execute('CREATE TABLE '+q(p+TABLES[6])+' (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        meta={'before':before,'after':after,'source_registry':provenance,'semantic_status':'candidate_only_no_identity_approval','storage_scope':'registered_staging_tables_only'}
        c.executemany('INSERT INTO '+q(p+TABLES[6])+' VALUES (?,?)',[(k,json.dumps(v,sort_keys=True,ensure_ascii=False)) for k,v in meta.items()])
        for t in (E,G,M):c.execute('DROP TABLE '+q(p+t))
        return {'tables':TABLES,'counts':{t:c.execute('SELECT count(*) FROM '+q(p+t)).fetchone()[0] for t in TABLES},'stats':meta}
def validate_native_storage(c,p,recipe):
    meta=dict(c.execute('SELECT key,value FROM '+q(p+TABLES[6])))
    before=json.loads(meta['before']);after={E:digest(c,marker_sql(p),EC),G:digest(c,gdr_sql(p),GC),M:digest(c,'SELECT * FROM '+q(p+TABLES[0]),cols(c,p+TABLES[0]))}
    if before!=after:raise ValueError('native validation failed')
    return {'status':'OK','lossless':True,'counts_and_hashes':after,'scientific_identity_approved':False}
