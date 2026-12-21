"""Read-only local source-record lookup, not an interval or identity claim."""
from .actions import _open_readonly,_blocked,_permission,_owned_table
from .native_snapshot import check,check_end
from .manager import verify_active_tables
import sqlite3

def qtl_catalog_query(db_path,source_row,purpose='local_display'):
    if purpose!='local_display':return _blocked('catalogue local-only; model/service/export not cleared')
    if isinstance(source_row,bool) or not isinstance(source_row,int) or source_row<1:return _blocked('positive source_row integer required')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN');proof=check(c);rid='gdr_qtl_catalog';t='gdr_qtl_catalog'
        reg=c.execute('SELECT r.version,r.source_sha256,r.license_json FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id=? AND r.status=\'ACTIVE\'',(rid,)).fetchone()
        if not reg:return _blocked('catalogue not active')
        if _permission(reg[2],purpose)['status']!='OK':return _blocked('catalogue permission denied')
        _,err=_owned_table(c,t,rid,reg[0])
        if err:return err
        if not proof and verify_active_tables(c,rid,reg[0])['status']!='OK':return _blocked('catalogue integrity failed')
        c.row_factory=sqlite3.Row;r=c.execute('SELECT * FROM gdr_qtl_catalog WHERE source_row=?',(source_row,)).fetchone();check_end(c,proof)
        return {'status':'OK' if r else 'UNKNOWN','record':dict(r) if r else None,'source_resource':rid,'source_version':reg[0],'source_sha256':reg[1],'integrity_verified':True,'scientific_claim_approved':False,'semantic_status':'source_catalogue_record_not_verified_coordinate_or_causal_claim'}
    except Exception as e:return _blocked('catalogue query failed: '+str(e))
    finally:c.close()
