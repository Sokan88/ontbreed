"""Explicit local Provider operations for compact sequence and retained QTL events."""
from .actions import _open_readonly,_blocked
from .native_snapshot import check,check_end
from .professional_storage import SEQ,physical_names,slice_sequence,quote
from .p7_evidence import gate


def sequence_query(db_path,table,ident,start,stop,purpose='local_display'):
    if purpose!='local_display' or table not in SEQ:return _blocked('unsupported table or purpose')
    if type(start) is not int or type(stop) is not int or start<0 or stop<=start or stop-start>1000000 or not isinstance(ident,str):return _blocked('invalid sequence slice')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN');proof=check(c);ver,src,_=gate(c,table,table,proof)
        if physical_names(c,table):
            if not proof:raise ValueError('compact backing requires pinned clone')
            seq=slice_sequence(c,table,ident,start,stop)
        else:
            row=c.execute('SELECT length,substr(sequence,?,?) FROM '+quote(table)+' WHERE '+quote(SEQ[table])+'=?',(start+1,stop-start,ident)).fetchone()
            if row and stop>row[0]:raise ValueError('slice beyond stored sequence')
            seq=row[1] if row else None
        check_end(c,proof)
        return {'status':'OK' if seq is not None else 'UNKNOWN','sequence':seq,'record_id':ident,'start':start,'stop':stop,'offset_convention':'zero_based_half_open_stored_sequence','sequence_semantics':'MRNA_SOURCE_CDS_LABEL_UNVERIFIED' if table=='gddh13_cds' else 'stored_sequence_record','source_version':ver,'source_sha256':src,'scientific_claim_approved':False}
    except Exception as e:return _blocked('sequence query failed: '+str(e))
    finally:c.close()


def qtl_events(db_path,source_row=None,limit=25,purpose='local_display'):
    if purpose!='local_display':return _blocked('local-only source evidence')
    if type(limit) is not int or not 1<=limit<=100 or (source_row is not None and (type(source_row) is not int or source_row<1)):return _blocked('invalid QTL event query')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN');proof=check(c)
        if not proof:raise ValueError('QTL source archive requires pinned local clone')
        ver,src,_=gate(c,'gdr_qtl_catalog','gdr_qtl_catalog',proof)
        if not c.execute('SELECT 1 FROM p7_qtl_raw_archive WHERE sha256=?',(src,)).fetchone():raise ValueError('exact original export not archived')
        import sqlite3
        c.row_factory=sqlite3.Row;where=' WHERE source_row=?' if source_row is not None else '';args=(source_row,) if source_row is not None else ()
        total=c.execute('SELECT count(*) FROM p7_qtl_source_event'+where,args).fetchone()[0]
        rows=[dict(r) for r in c.execute('SELECT * FROM p7_qtl_source_event'+where+' ORDER BY source_row LIMIT ?',args+(limit,))]
        check_end(c,proof)
        return {'status':'OK' if rows else 'UNKNOWN','count_total':total,'rows':rows,'source_version':ver,'source_sha256':src,'semantic_status':'UNASSIGNED_SOURCE_EVENTS_NOT_CITATION_ATTRIBUTION','scientific_claim_approved':False}
    except Exception as e:return _blocked('QTL events unavailable: '+str(e))
    finally:c.close()
