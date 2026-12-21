"""Read-only local retrieval of recovery resources; no automatic scientific joins.
Use only through explicit local context; not registered as external model tools.
"""
from .actions import _open_readonly,_blocked,_permission,_owned_table
from .manager import verify_active_tables

SPECS={
 'legacy_literature':('rc29_literature_recovery','literature_edge_legacy','gene_id','legacy_unreviewed_not_claim'),
 'rebuilt_literature':('rc29_literature_recovery','literature_edge_rebuilt','gene_symbol','literal_cooccurrence_not_claim'),
 'literature_identity':('rc29_literature_recovery','literature_source_rebuilt','external_id','source_qualified_metadata_not_claim'),
 'marker_candidate':('rc29_marker_bridge','marker_bridge_record','marker_id','candidate_not_identity_or_marker_utility'),
}

def recovery_query(db_path,kind,ident,limit=20,purpose='local_display',source=None):
    if kind not in SPECS:return _blocked('unknown recovery query')
    if purpose!='local_display':return _blocked('recovery data are local only; external model transfer/export/service/redistribution not cleared')
    if kind=='literature_identity' and not source:return _blocked('source-qualified identity requires source')
    rid,table,key,sem=SPECS[kind]
    con,err=_open_readonly(db_path)
    if err:return err
    try:
        reg=con.execute('SELECT r.version,r.license_json,r.source_sha256 FROM rm_resource r JOIN rm_active a ON a.resource_id=r.resource_id AND a.version=r.version WHERE r.resource_id=? AND r.status=\'ACTIVE\'',(rid,)).fetchone()
        if not reg:return _blocked('recovery resource not active',resource_id=rid)
        permission=_permission(reg[1],purpose)
        if permission['status']!='OK':return permission
        own,err=_owned_table(con,table,rid,reg[0])
        if err:return err
        from .native_snapshot import check,check_end
        proof=check(con)
        integrity=proof or verify_active_tables(con,rid,reg[0])
        if integrity['status']!='OK':return integrity
        con.row_factory=__import__('sqlite3').Row
        where=f'"{key}"=?';args=[ident]
        if kind=='literature_identity':where+=' AND source=?';args.append(source)
        n=con.execute(f'SELECT count(*) FROM "{table}" WHERE {where}',args).fetchone()[0]
        rows=[dict(r) for r in con.execute(f'SELECT * FROM "{table}" WHERE {where} ORDER BY rowid LIMIT ?',(*args,max(1,min(100,int(limit)))))]
        check_end(con,proof)
        return {'status':'OK' if n else 'UNKNOWN','count_total':n,'count_returned':len(rows),'rows':rows,'semantic_status':sem,'source_resource':rid,'source_version':reg[0],'source_sha256':reg[2],'integrity_verified':True,'scientific_claim_approved':False,'allowed_purpose':'local_display'}
    except Exception as e:return _blocked('recovery query failed: '+str(e))
    finally:con.close()
