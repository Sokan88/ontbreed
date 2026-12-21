"""Clone-only native conversion. Logical resource hashes remain unchanged.
Registry and legacy archive stay intact. No source mutation or automatic publication.
"""
import json,sqlite3,os,re,stat,time
from contextlib import closing
from pathlib import Path
from .manager import sha256_file,table_hash,verify_active_tables,write_integrity,sha256_json,now
from .parsers_native import E,M,G,EC,GC,TABLES,marker_sql,gdr_sql,cols,q,parse_native_storage,validate_native_storage
from .native_snapshot import MARK,signature

# Preserve arbitrary observed calls, including NULL, empty, dosage and phase strings.
# No lossy two-bit conversion. Dictionary columns are selected by actual schema.
CANDIDATES={'genotype_call':('dataset','sample','genotype'), 'expression':('gene_id','sample','dataset'),
 'protein_interaction':('gene_a','gene_b','source_version'), 'protein_association_evidence':('gene_a','gene_b','source_version','protein_a','protein_b','semantic_status')}

def ro(p):
    from .professional_storage import register
    return register(sqlite3.connect(Path(p).resolve().as_uri()+'?mode=ro',uri=True))
def stats(c):
    try:return dict(c.execute('SELECT name,sum(pgsize) FROM dbstat GROUP BY name'))
    except sqlite3.DatabaseError:return {}
def physical(c,t):return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone())
def logical_hash(c,t):return {'rows':c.execute('SELECT count(*) FROM '+q(t)).fetchone()[0],'sha256':table_hash(c,t)}
def verify_registry(c):
    active=c.execute("SELECT a.resource_id,a.version FROM rm_active a JOIN rm_resource r USING(resource_id,version) WHERE r.status='ACTIVE'").fetchall()
    if len(active)!=c.execute('SELECT count(*) FROM rm_active').fetchone()[0] or not active: raise ValueError('invalid or empty active registry')
    from .actions import _permission
    if c.execute('SELECT count(*) FROM rm_table t LEFT JOIN rm_active a ON t.resource_id=a.resource_id AND t.version=a.version WHERE a.resource_id IS NULL').fetchone()[0]:raise ValueError('orphan registered table')
    for rid,ver in active:
        lic=c.execute('SELECT license_json FROM rm_resource WHERE resource_id=? AND version=?',(rid,ver)).fetchone()[0]
        if _permission(lic,'local_display')['status']!='OK':raise ValueError('active resource local-use not attested: '+rid)
        v=verify_active_tables(c,rid,ver)
        if v['status']!='OK':raise ValueError('registry verification failed: '+rid)
    return active

def owned(c,t):
    return bool(c.execute("SELECT 1 FROM rm_table t JOIN rm_active a ON t.resource_id=a.resource_id AND t.version=a.version WHERE t.table_name=?",(t,)).fetchone())

def dependencies(c,t):
    # Conservative: refuse foreign-key, trigger or dependent view rewrites.
    for name,typ,sql in c.execute("SELECT name,type,sql FROM sqlite_master WHERE type IN ('view','trigger','table') AND name NOT LIKE 'sqlite_%'"):
        if name==t:continue
        if typ in ('view','trigger') and re.search(r'\b'+re.escape(t)+r'\b',sql or '',re.I):return name
        if typ=='table' and any(r[2].lower()==t.lower() for r in c.execute('PRAGMA foreign_key_list('+q(name)+')')):return name
    if c.execute('PRAGMA foreign_key_list('+q(t)+')').fetchone():return t
    return None

def switch(c,t,sql,before):
    c.execute('DROP TABLE '+q(t));c.execute('CREATE VIEW '+q(t)+' AS '+sql)
    if logical_hash(c,t)!=before:raise ValueError('logical hash mismatch: '+t)
    c.execute('INSERT INTO '+MARK+' VALUES (?,?,?)',(t,before['rows'],before['sha256']))

def encode(c,t,fields):
    info=c.execute('PRAGMA table_info('+q(t)+')').fetchall();cs=[r[1] for r in info]
    types={r[1]:(r[2] or '').upper() for r in info}
    # Only encode text fields with actual TEXT storage (or NULL). Preserve
    # non-dictionary affinities, and refuse unexpected schema changes.
    allowed={'','TEXT','INTEGER','REAL','BLOB','NUMERIC','INT','FLOAT','DOUBLE'}
    if any(x not in allowed for x in types.values()):raise ValueError('unsupported column declaration')
    fields=[k for k in fields if types.get(k)=='TEXT' and not c.execute('SELECT 1 FROM '+q(t)+' WHERE '+q(k)+' IS NOT NULL AND typeof('+q(k)+")<>'text' LIMIT 1").fetchone()]
    if not fields:return None
    d='p5_'+t+'_dict';f='p5_'+t+'_fact'
    if any(physical(c,x) for x in (d,f)):raise ValueError('native name collision')
    c.execute('CREATE TABLE '+q(d)+' (id INTEGER PRIMARY KEY,field TEXT NOT NULL,storage TEXT NOT NULL,value,UNIQUE(field,storage,value))')
    for k in fields:
        c.execute(f'INSERT INTO {q(d)}(field,storage,value) SELECT ?,typeof({q(k)}),{q(k)} FROM {q(t)} WHERE {q(k)} IS NOT NULL GROUP BY typeof({q(k)}),{q(k)} ORDER BY 2,3',(k,))
    c.execute('CREATE TABLE '+q(f)+' (native_id INTEGER PRIMARY KEY,'+','.join(q(k)+(' INTEGER' if k in fields else ' '+types[k]) for k in cs)+')')
    select=','.join(f'(SELECT id FROM {q(d)} WHERE field=\'{k}\' AND storage=typeof(m.{q(k)}) AND value=m.{q(k)})' if k in fields else 'm.'+q(k) for k in cs)
    c.execute('INSERT INTO '+q(f)+'('+','.join(map(q,cs))+') SELECT '+select+' FROM '+q(t)+' m')
    parts=[];joins=[]
    for i,k in enumerate(cs):
        if k in fields:
            a='d'+str(i);parts.append('CAST('+a+'.value AS TEXT) AS '+q(k));joins.append(f'LEFT JOIN {q(d)} {a} ON {a}.id=m.{q(k)} AND {a}.field=\'{k}\'')
        else:parts.append('m.'+q(k))
    c.execute('CREATE INDEX '+q(d+'_value')+' ON '+q(d)+'(field,value)')
    # common query keys; dictionary IDs preserve exact original values.
    for k in ('dataset','marker_id','sample','gene_id','gene_a','gene_b'):
        if k in cs:c.execute('CREATE INDEX '+q(f+'_'+k)+' ON '+q(f)+'('+q(k)+')')
    return 'SELECT '+','.join(parts)+' FROM '+q(f)+' m '+' '.join(joins)

ENDPOINT_ID='rc29_ppi_endpoint'
ENDPOINT_DDL={
 'native_ppi_endpoint':'string_protein TEXT,sequence_sha256 TEXT,sequence_length INTEGER,status TEXT,unique_gene_candidate TEXT,PRIMARY KEY(string_protein,sequence_sha256)',
 'native_ppi_reference_protein':'reference_protein TEXT,sequence_sha256 TEXT,sequence_length INTEGER,annotation_id TEXT,status TEXT,PRIMARY KEY(reference_protein,sequence_sha256)',
 'native_ppi_reference_gene':'reference_protein TEXT,sequence_sha256 TEXT,gene_id TEXT,method TEXT,gene_exists INTEGER,PRIMARY KEY(reference_protein,sequence_sha256,gene_id,method)',
 'native_ppi_input':'source_file TEXT PRIMARY KEY,source_sha256 TEXT NOT NULL'}

def import_endpoint(c,endpoint,expected):
    """Copy a previously installed, verified endpoint resource, not a licence grant.
    Require exact common PPI bundle and annotation source, no ID/table collision.
    The independent endpoint DB is retained as its provenance/rollback archive.
    """
    from .actions import _permission
    with closing(ro(endpoint)) as e:
        active=verify_registry(e)
        if active!=[(ENDPOINT_ID,active[0][1])] or len(active)!=1:raise ValueError('endpoint input must be the single endpoint resource')
        ver=active[0][1]
        if c.execute('SELECT 1 FROM rm_resource WHERE resource_id=?',(ENDPOINT_ID,)).fetchone():raise ValueError('endpoint resource already present')
        owners=e.execute('SELECT table_name FROM rm_table WHERE resource_id=? AND version=?',(ENDPOINT_ID,ver)).fetchall()
        if {r[0] for r in owners}!=set(ENDPOINT_DDL):raise ValueError('unexpected endpoint table ownership')
        ppi=c.execute("SELECT r.source_sha256 FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id='arabidopsis_string_ppi_bundle' AND r.status='ACTIVE'").fetchone()
        meta=e.execute('SELECT source_sha256,license_json FROM rm_resource WHERE resource_id=? AND version=?',(ENDPOINT_ID,ver)).fetchone()
        if not ppi or ppi[0]!=meta[0]:raise ValueError('endpoint and active PPI bundle SHA256 differ')
        annotation=c.execute("SELECT r.source_sha256 FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id='gddh13_annotation' AND r.status='ACTIVE'").fetchone()
        gff=e.execute("SELECT source_sha256 FROM native_ppi_input WHERE source_file='GDDH13_v1.1_gene_models_20170612.gff3.gz'").fetchone()
        if not annotation or not gff or annotation[0]!=gff[0]:raise ValueError('endpoint annotation SHA256 mismatch')
        lic=e.execute('SELECT record_json,record_sha256 FROM rm_license WHERE resource_id=? AND version=?',(ENDPOINT_ID,ver)).fetchone()
        if not lic or sha256_json(json.loads(lic[0]))!=lic[1] or _permission(meta[1],'local_display')['status']!='OK':raise ValueError('endpoint permission record missing, changed or denied')
        for t,ddl in ENDPOINT_DDL.items():
            if c.execute('SELECT 1 FROM sqlite_master WHERE name=?',(t,)).fetchone():raise ValueError('endpoint table collision: '+t)
            c.execute('CREATE TABLE '+q(t)+'('+ddl+')')
            cs=cols(c,t)
            if cs!=cols(e,t):raise ValueError('endpoint schema mismatch: '+t)
            c.executemany('INSERT INTO '+q(t)+' VALUES ('+','.join('?' for _ in cs)+')',e.execute('SELECT * FROM '+q(t)))
            if logical_hash(c,t)!=logical_hash(e,t):raise ValueError('endpoint logical copy mismatch')
        c.execute('CREATE INDEX p5_endpoint_reference_hash ON native_ppi_reference_protein(sequence_sha256)')
        for t in ('rm_resource','rm_active','rm_table','rm_license'):
            cs=cols(c,t)
            if cs!=cols(e,t):raise ValueError('endpoint registry schema mismatch')
            where='resource_id=?'+(' AND version=?' if t!='rm_active' else '')
            args=(ENDPOINT_ID,ver) if t!='rm_active' else (ENDPOINT_ID,)
            c.executemany('INSERT INTO '+q(t)+' VALUES ('+','.join('?' for _ in cs)+')',e.execute('SELECT * FROM '+q(t)+' WHERE '+where,args))
        c.execute('INSERT INTO rm_event VALUES (NULL,?,?,?,?,?)',(now(),ENDPOINT_ID,ver,'CLONE_IMPORTED_FROM_VERIFIED_SNAPSHOT',json.dumps({'endpoint_db_sha256':expected,'source_bundle_sha256':meta[0],'history_archived_in_source':True})))
        return {'resource_id':ENDPOINT_ID,'version':ver,'endpoint_db_sha256':expected,'source_bundle_sha256':meta[0],'annotation_sha256':gff[0],'scientific_identity_approved':False,'source_dbstat':stats(e),'source_table_storage':table_storage(e)}

def table_storage(c):
    sizes=stats(c); out={}
    for name,t in c.execute("SELECT name,tbl_name FROM sqlite_master WHERE type IN ('table','index')"):
        if name in sizes:out[t]=out.get(t,0)+sizes[name]
    return out

def backing(t,converted):
    if not converted:return [t]
    if t==E:return ['native_mapping_evidence','native_source_record','native_source_file']
    if t==M:return ['native_marker_record']
    if t==G:return ['native_gdr_dictionary','native_gdr_marker']
    return ['p5_'+t+'_dict','p5_'+t+'_fact']

def inventory(c,old,new,report):
    resources={};allocated=set()
    for t,rid,ver,n in c.execute('SELECT table_name,resource_id,version,rows FROM rm_table ORDER BY resource_id,table_name'):
        converted=report['tables'].get(t,{}).get('status')=='CONVERTED'
        targets=backing(t,converted);allocated.update(targets)
        a,b=old.get(t),sum(new.get(x,0) for x in targets) if new else None
        item={'logical_table':t,'rows':n,'mode':'NATIVE_VIEW' if converted else 'PRESERVED_PHYSICAL','physical_tables':targets,'source_bytes_with_indexes':a,'clone_bytes_with_indexes':b}
        resources.setdefault(rid,{'version':ver,'tables':[]})['tables'].append(item)
    for v in resources.values():
        for k in ('source_bytes_with_indexes','clone_bytes_with_indexes'):
            values=[r[k] for r in v['tables']];v[k]=sum(values) if all(x is not None for x in values) else None
    return {'resources':resources,'unallocated_clone_table_bytes':sum(v for k,v in new.items() if k not in allocated) if new else None,
            'unallocated_note':'registry, native manifests, history, unregistered tables; archive not deleted','dbstat_available':bool(old and new)}

def build(source,destination,extra=True,endpoint=None):
    source,destination=Path(source).resolve(),Path(destination).resolve()
    if not source.is_file() or destination.exists() or source==destination:raise ValueError('need existing source and new clone path')
    signature(source);h=sha256_file(source);start=time.monotonic()
    endpoint=Path(endpoint).resolve() if endpoint else None
    if endpoint and (not endpoint.is_file() or endpoint in (source,destination)):raise ValueError('endpoint must be a distinct existing file')
    if endpoint:signature(endpoint)
    eh=sha256_file(endpoint) if endpoint else None
    sentinel=Path(str(destination)+'.rc29_local_only.json')
    if sentinel.exists() or Path(str(destination)+'.rm_integrity.json').exists():raise ValueError('output sidecar already exists')
    # Exclusive output reservation; source is only opened read-only.
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open('xb'):pass
    report={'source_sha256':h,'source_bytes':source.stat().st_size,'tables':{},'production_migration':False}
    try:
        with closing(ro(source)) as src,closing(sqlite3.connect(destination)) as c:
            active=verify_registry(src);src.backup(c);before_sizes=stats(c);before_tables=table_storage(c)
            if physical(c,MARK):raise ValueError('source is already a native clone')
            c.execute('BEGIN IMMEDIATE');c.execute('CREATE TABLE '+MARK+' (logical_table TEXT PRIMARY KEY,rows INTEGER,content_hash TEXT)')
            if endpoint:
                ep=import_endpoint(c,endpoint,eh);report['endpoint_import']=ep
                before_tables.update(ep['source_table_storage']);active.append((ENDPOINT_ID,ep['version']))
            if all(physical(c,t) and owned(c,t) for t in (E,M,G)):
                if any(dependencies(c,t) for t in (E,M,G)):raise ValueError('marker dependencies require explicit adapter')
                before={t:logical_hash(c,t) for t in (E,M,G)}
                # Reuse verified Patch 4 parser. This is a representation change, not a new source/permission.
                parsed=parse_native_storage(c,source,'','p5');report['marker_native_validation']=validate_native_storage(c,'',{});report['marker_native_counts']=parsed['counts']
                for t,sql in [(E,marker_sql()),(M,'SELECT * FROM native_marker_record'),(G,gdr_sql())]:
                    switch(c,t,sql,before[t]);report['tables'][t]={'status':'CONVERTED','logical':before[t]}
                for t,k in [('native_mapping_evidence','marker_id'),('native_marker_record','marker_id'),('native_gdr_marker','marker_id'),('native_gdr_marker','marker_name'),('native_gdr_marker','unique_name')]:c.execute('CREATE INDEX '+q('p5_'+t+'_'+k)+' ON '+q(t)+'('+q(k)+')')
            else:raise ValueError('required Patch 2 marker bridge and normalized GDR tables must be registered in staging')
            for t,fields in CANDIDATES.items():
                if not extra or not physical(c,t) or not owned(c,t):report['tables'].setdefault(t,{'status':'NOT_CONVERTED','reason':'absent, unregistered or disabled'});continue
                dep=dependencies(c,t)
                if dep:report['tables'][t]={'status':'NOT_CONVERTED','reason':'dependency: '+dep};continue
                c.execute('SAVEPOINT encode_one')
                try:
                    before=logical_hash(c,t);old_storage=table_storage(c).get(t);sql=encode(c,t,fields)
                    if not sql:raise ValueError('no supported columns')
                    switch(c,t,sql,before)
                    current=table_storage(c);encoded=sum(current.get(x,0) for x in backing(t,True)) if current else None
                    if old_storage is None or encoded is None or encoded>=old_storage:
                        c.execute('ROLLBACK TO encode_one');c.execute('RELEASE encode_one')
                        report['tables'][t]={'status':'PRESERVED_NOT_SMALLER_OR_UNMEASURED','source_bytes_with_indexes':old_storage,'candidate_bytes_with_indexes':encoded};continue
                    c.execute('RELEASE encode_one');report['tables'][t]={'status':'CONVERTED','logical':before,'source_bytes_with_indexes':old_storage,'candidate_bytes_with_indexes':encoded}
                except Exception as exc:
                    c.execute('ROLLBACK TO encode_one');c.execute('RELEASE encode_one');report['tables'][t]={'status':'NOT_CONVERTED','reason':str(exc)}
            c.commit();c.execute('VACUUM');after_sizes=stats(c)
            # Explicit full verification of logical views against original registry, including untouched resources.
            for rid,ver in active:
                for t,n,hash_ in c.execute('SELECT table_name,rows,content_hash FROM rm_table WHERE resource_id=? AND version=?',(rid,ver)).fetchall():
                    if logical_hash(c,t)!={'rows':n,'sha256':hash_}:raise ValueError('final logical registry mismatch: '+t)
            if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('SQLite integrity failed')
            report['active_resources']=len(active);report['source_dbstat']=before_sizes;report['native_dbstat']=after_sizes
            report['registered_logical_hashes_verified']=True;report['storage_scope']='installed_active_resources_and_preserved_clone_contents_not_full_production'
            report['inventory']=inventory(c,before_tables,table_storage(c),report)
            report['unchanged_tables']=[t for t in before_sizes if physical(c,t) and t not in report['tables']]
        if sha256_file(source)!=h:raise ValueError('source changed during build')
        signature(source)
        if endpoint and (sha256_file(endpoint)!=eh):raise ValueError('endpoint source changed during build')
        if endpoint:signature(endpoint)
        write_integrity(destination)
        report.update(status='PASS_CLONE_STORAGE',source_unchanged=True,native_bytes=destination.stat().st_size,native_sha256=sha256_file(destination),elapsed_s=time.monotonic()-start,
                      endpoint_source_unchanged=True if endpoint else None,endpoint_source_bytes=endpoint.stat().st_size if endpoint else 0)
        report['input_combined_bytes']=report['source_bytes']+report['endpoint_source_bytes']
        report['fraction_saved_vs_inputs']=1-report['native_bytes']/report['input_combined_bytes']
        with sentinel.open('x',encoding='utf-8') as f:json.dump({'schema':'rc29-local-only-v1','sha256':report['native_sha256'],'host_cutover_approved':False},f)
        # The archive source remains the rollback target; clone is intentionally read-only.
        destination.chmod(stat.S_IREAD if os.name=='nt' else 0o444)
        return report
    except Exception:
        # Keep failed clone for inspection, never auto-activate or touch source.
        raise
