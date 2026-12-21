"""Live, local registered JATS access. Literal hits are evidence locators, not entailment."""
import hashlib,json,re,xml.etree.ElementTree as ET
from pathlib import Path
from .actions import _open_readonly,_permission,_blocked,_owned_table
from .native_snapshot import check,check_end
from .manager import verify_active_tables,sha256_json


def gate(c,rid,table,proof):
    r=c.execute("SELECT r.version,r.source_sha256,r.license_json FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id=? AND r.status='ACTIVE'",(rid,)).fetchone()
    if not r or _permission(r[2],'local_display')['status']!='OK':raise ValueError('resource/permission blocked: '+rid)
    _,err=_owned_table(c,table,rid,r[0])
    if err:raise ValueError('table ownership blocked')
    obj=json.loads(r[2]);rec=obj.get('record') or {}
    lr=c.execute('SELECT record_json,record_sha256,status FROM rm_license WHERE resource_id=? AND version=?',(rid,r[0])).fetchone()
    if not lr or json.loads(lr[0])!=rec or sha256_json(rec)!=lr[1] or lr[2]!=obj.get('mode'):raise ValueError('permission record inconsistent')
    if not proof and verify_active_tables(c,rid,r[0])['status']!='OK':raise ValueError('resource integrity failed')
    return r[0],r[1],rec

def docs(c,pmcid=None):
    sql='SELECT pmid,pmcid,jats_path,sha256,n_bytes FROM literature_fulltext'
    if pmcid:sql+=' WHERE pmcid=?'
    return c.execute(sql+' ORDER BY pmcid',(pmcid,) if pmcid else ())

def checked_document(row,decisions):
    pmid,pmcid,path,sha,nbytes=row
    p=Path(path);d=decisions.get(p.name)
    if not d or d.get('sha256')!=sha or d.get('article_rights_confirmed') is not True or d.get('third_party_reviewed') is not True or not d.get('basis'):raise ValueError('article not scoped and confirmed')
    if d.get('status')!='CC_BY_CANDIDATE_REVIEW_REQUIRED' and not d.get('additional_rights_evidence'):raise ValueError('restricted article lacks additional basis')
    if p.name!=pmcid+'.xml' or nbytes>64*1024*1024 or nbytes<1:raise ValueError('unexpected article file or size')
    raw=p.read_bytes()
    if len(raw)!=nbytes or hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('article source changed')
    # ElementTree does not fetch external entities. Reject internal entity definitions.
    if b'<!ENTITY' in raw.upper():raise ValueError('entity declarations not supported')
    root=ET.fromstring(raw)
    ids=[(a.get('pub-id-type'),(a.text or '').strip()) for a in root.iter('article-id')]
    if not any(kind in ('pmc','pmcid') and ('PMC'+v if v.isdigit() else v).upper()==pmcid.upper() for kind,v in ids):raise ValueError('JATS article identity mismatch')
    if pmid and ('pmid',str(pmid)) not in ids:raise ValueError('JATS PMID mismatch')
    return root

def search(db_path,query,pmcid=None,limit=20,purpose='local_display'):
    if purpose!='local_display':return _blocked('local-only evidence; no model, export or service')
    if not isinstance(query,str) or not query.strip() or len(query)>256 or type(limit) is not int or not 1<=limit<=100:return _blocked('bounded literal query required')
    if pmcid is not None and (not isinstance(pmcid,str) or not re.fullmatch(r'PMC[0-9]+',pmcid)):return _blocked('invalid PMCID')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN');proof=check(c);ver,src,rec=gate(c,'literature_fulltext','literature_fulltext',proof)
        decisions={d['file']:d for d in rec.get('article_decisions',[])}
        rows=[];errors=0;scanned=0;total=0
        for row in docs(c,pmcid):
            try:root=checked_document(row,decisions)
            except (ValueError,OSError,ET.ParseError):errors+=1;continue
            scanned+=1
            for i,p in enumerate(root.iter('p'),1):
                text=''.join(p.itertext()).strip()
                if query.casefold() not in text.casefold():continue
                total+=1
                if len(rows)<limit:rows.append({'pmcid':row[1],'pmid':row[0],'locator':row[1]+'#p.'+str(i),'source_sha256':row[3],'paragraph_sha256':hashlib.sha256(text.encode()).hexdigest(),'text':text,'semantic_status':'literal_match_not_entailment','scientific_claim_approved':False})
        check_end(c,proof)
        return {'status':'PARTIAL_OR_BLOCKED' if errors else 'OK' if rows else 'UNKNOWN','rows':rows,'count_total':total,'scanned_documents':scanned,'blocked_documents':errors,'source_version':ver,'source_sha256':src,'allowed_purpose':'local_display','scientific_claim_approved':False,'judgment':'UNKNOWN','scope':'registered_licensed_subset_only'}
    except Exception as e:return _blocked('registered evidence unavailable: '+str(e))
    finally:c.close()

def route_sources(db_path,source_ids,purpose='local_display'):
    """Inspect exact frozen route source IDs. No title-based or cross-species joins."""
    if purpose!='local_display':return _blocked('local-only route sources')
    c,err=_open_readonly(db_path)
    if err:return err
    try:
        c.execute('BEGIN');proof=check(c);ver,src,rec=gate(c,'literature_fulltext','literature_fulltext',proof)
        ds={d['file']:d for d in rec.get('article_decisions',[])};out=[]
        for ident in source_ids:
            if not re.fullmatch(r'PMC[0-9]+',ident):out.append({'source_id':ident,'status':'OTHER_SOURCE_NOT_TESTED'});continue
            row=docs(c,ident).fetchone()
            if not row:out.append({'source_id':ident,'status':'DATA_GAP_OR_EXCLUDED'});continue
            try:
                root=checked_document(row,ds);n=sum(bool(''.join(p.itertext()).strip()) for p in root.iter('p'))
                out.append({'source_id':ident,'status':'SOURCE_LOCATORS_AVAILABLE' if n else 'EMPTY','paragraph_count':n,'source_sha256':row[3]})
            except (ValueError,OSError,ET.ParseError):out.append({'source_id':ident,'status':'BLOCKED_SOURCE_CHECK'})
        check_end(c,proof)
        return {'status':'SOURCE_COVERAGE_CHECKED','sources':out,'judgment':'UNKNOWN','scientific_claim_approved':False,'full_route_execution':'NOT_TESTED','source_version':ver}
    except Exception as e:return _blocked('route source check failed: '+str(e))
    finally:c.close()
