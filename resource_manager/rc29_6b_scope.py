"""Install-time scope enforcement for 6B-generated recipes only.
Not an authority to grant rights; requires explicit local operator records.
"""
from pathlib import Path
import json

def _nonempty(v):return isinstance(v,str) and bool(v.strip())

def validate_scope(recipe,rec,source,sha_file):
    scope=recipe.get('rc29_6b_scope')
    if scope is None:return
    if rec.get('version')!=recipe['version'] or rec.get('source_sha256')!=recipe['source']['expected_sha256'] or rec.get('original_source_sha256')!=scope['original_source_sha256']:
        raise ValueError('6B exact version/source permission mismatch')
    if rec.get('local_research') is not True or any(rec.get(k)!='DENY' for k in ('redistribute','external_model_transfer','service_provision')):raise ValueError('6B local-only permission required')
    if not _nonempty(rec.get('accepted_by')) or not _nonempty(rec.get('basis')):raise ValueError('6B operator basis required')
    p=Path(source); files=scope['files']; expected={f['file']:f['sha256'] for f in files}
    if len(expected)!=len(files):raise ValueError('duplicate scope file')
    actual={f.relative_to(p).as_posix():sha_file(f) for f in p.rglob('*') if f.is_file()} if p.is_dir() else {p.name:sha_file(p)}
    if actual!=expected:raise ValueError('6B file set or bytes differ')
    kind=scope['kind']
    if kind=='article_subset':
        decisions=rec.get('article_decisions',[])
        if len(decisions)!=len(expected) or {d['file']:d['sha256'] for d in decisions}!=expected:raise ValueError('6B article decisions do not match exact subset')
        for d in decisions:
            if d.get('status')!=scope.get('article_statuses',{}).get(d['file']):raise ValueError('6B article status differs from reviewed recipe')
            if d.get('article_rights_confirmed') is not True or not _nonempty(d.get('basis')) or d.get('third_party_reviewed') is not True:raise ValueError('6B article approval missing')
            if d.get('status')!='CC_BY_CANDIDATE_REVIEW_REQUIRED' and not _nonempty(d.get('additional_rights_evidence')):raise ValueError('6B restricted article needs additional basis')
    elif kind=='bibliographic_only':
        if rec.get('scope_limit')!='bibliographic fields only; no abstracts':raise ValueError('6B bibliographic-only record required')
        for f in p.rglob('*.json'):
            doc=json.loads(f.read_text(encoding='utf-8')); rr=doc['resultList']['result']
            allowed={'source','id','pmid','pmcid','doi','title','pubYear','firstPublicationDate','electronicPublicationDate','citedByCount','journalInfo','abstractText'}
            if set(doc)!={'resultList'} or set(doc['resultList'])!={'result'} or len(rr)!=1 or set(rr[0])-allowed or rr[0].get('abstractText')!='':raise ValueError('6B metadata-only payload violated')
            jr=rr[0].get('journalInfo',{}); j=jr.get('journal',{})
            if set(jr)-{'journal'} or set(j)-{'title','medlineAbbreviation'}:raise ValueError('6B metadata-only journal payload violated')
    elif kind=='file_bundle':
        ds=rec.get('file_decisions',{})
        if set(ds)!=set(expected):raise ValueError('6B per-file permissions incomplete')
        for n,d in ds.items():
            if d.get('sha256')!=expected[n] or d.get('allow_local') is not True or not _nonempty(d.get('basis')) or not _nonempty(d.get('evidence_reference')):raise ValueError('6B file rights missing: '+n)
    else:raise ValueError('unknown 6B scope')
