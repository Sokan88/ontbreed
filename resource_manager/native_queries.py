"""Local-only Provider access to native projections. No scientific identity promotion."""
from .actions import _open_readonly,_blocked
from .parsers_native import registered,marker_sql,gdr_sql,TABLES,q,E,M,G
from .recovery_queries import recovery_query
import sqlite3

def native_query(db_path,kind,ident,limit=20,purpose='local_display',source=None):
    if purpose!='local_display':return _blocked('native resources local display only')
    if kind=='literature_dual':
        old=recovery_query(db_path,'legacy_literature',ident,limit,purpose)
        new=recovery_query(db_path,'rebuilt_literature',ident,limit,purpose)
        if any(x['status']=='BLOCKED' for x in (old,new)):return _blocked('literature resource unavailable')
        if old.get('source_version')!=new.get('source_version') or old.get('source_sha256')!=new.get('source_sha256'):return _blocked('resource changed between reads')
        return {'status':'OK' if old['count_total'] or new['count_total'] else 'UNKNOWN','legacy':old,'rebuilt':new,'scientific_claim_approved':False,'semantic_status':'separate_versions_not_union_or_causal_claim'}
    specs={'marker_evidence':(marker_sql(),'marker_id','candidate_not_identity'), 'gdr_marker':(gdr_sql(),'marker_id','source_position_not_marker_utility'), 'marker_candidate':('SELECT * FROM native_marker_record','marker_id','candidate_not_identity')}
    if kind=='ppi_endpoint':
        from .parsers_endpoint import TABLES as ET
        sql="SELECT a.*,b.reference_protein,b.annotation_id,b.status AS reference_status,g.gene_id,g.method,g.gene_exists FROM native_ppi_endpoint a LEFT JOIN native_ppi_reference_protein b USING(sequence_sha256) LEFT JOIN native_ppi_reference_gene g ON g.reference_protein=b.reference_protein AND g.sequence_sha256=b.sequence_sha256"
        specs[kind]=(sql,'string_protein','sequence_identity_candidate_not_approved')
    if kind not in specs:return _blocked('unknown native query')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN')
        from .native_snapshot import check,check_end
        proof=check(c)
        if proof:
            rid='rc29_ppi_endpoint' if kind=='ppi_endpoint' else ('gddh13_marker' if kind=='gdr_marker' else 'rc29_marker_bridge')
            from .actions import _permission
            r=c.execute("SELECT r.version,r.license_json,r.source_sha256 FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id=? AND r.status='ACTIVE'",(rid,)).fetchone()
            if not r or _permission(r[1],purpose)['status']!='OK':return _blocked('native source permission/activation missing')
            logical=ET if kind=='ppi_endpoint' else ([G] if kind=='gdr_marker' else [M,E])
            if any(c.execute('SELECT resource_id,version FROM rm_table WHERE table_name=?',(t,)).fetchone()!=(rid,r[0]) for t in logical):return _blocked('native source ownership mismatch')
            reg={'resource_id':rid,'version':r[0],'source_sha256':r[2]}
        else:reg=registered(c,'rc29_ppi_endpoint',ET) if kind=='ppi_endpoint' else registered(c,'rc29_native_storage',TABLES)
        sql,key,sem=specs[kind]; c.row_factory=sqlite3.Row
        n=c.execute(f'SELECT count(*) FROM ({sql}) WHERE {q(key)}=?',(ident,)).fetchone()[0]
        rows=[dict(r) for r in c.execute(f'SELECT * FROM ({sql}) WHERE {q(key)}=? ORDER BY '+('source_file,source_line,match_field,matched_value,match_method,chromosome,start,stop,source_sha256,source_attributes' if kind=='marker_evidence' else ('string_protein,sequence_sha256,reference_protein,gene_id,method' if kind=='ppi_endpoint' else q(key)))+' LIMIT ?',(ident,max(1,min(100,int(limit)))))]
        check_end(c,proof)
        return {'status':'OK' if n else 'UNKNOWN','count_total':n,'count_returned':len(rows),'rows':rows,'source_resource':reg['resource_id'],'source_version':reg['version'],'source_sha256':reg['source_sha256'],'integrity_verified':True,'scientific_claim_approved':False,'semantic_status':sem,'allowed_purpose':'local_display'}
    except Exception as e:return _blocked('native query failed: '+str(e))
    finally:c.close()
