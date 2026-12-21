"""CI single-article rights evidence; no author/operator attestation is invented.
Only article-level CC BY 3.0/4.0, from the actual JATS front matter. No media
reuse, external transfer, or redistribution. A missing/ambiguous license blocks.
"""
from pathlib import Path
import hashlib, re, xml.etree.ElementTree as ET
from datetime import datetime, timezone


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def local_name(tag):
    return tag.rsplit('}', 1)[-1]


def evidence(directory, pmcid):
    directory = Path(directory)
    if not re.fullmatch(r'PMC[0-9]+', pmcid):
        raise ValueError('explicit PMCID required')
    files = list(directory.iterdir())
    if len(files) != 1 or files[0].name != pmcid + '.xml' or not files[0].is_file() or files[0].is_symlink():
        raise ValueError('exactly one named JATS file required')
    p = files[0]
    raw = p.read_bytes()
    if not 0 < len(raw) <= 32 * 1024 * 1024:
        raise ValueError('JATS size out of bounds')
    # ElementTree does not resolve external entities; reject internal entity declarations too.
    if re.search(br'<!ENTITY\s', raw, re.I):
        raise ValueError('JATS entity declaration rejected')
    try: root = ET.fromstring(raw)
    except ET.ParseError as exc: raise ValueError("invalid JATS XML") from exc
    if local_name(root.tag) != 'article':
        raise ValueError('expected JATS article root')
    front = next((x for x in root if local_name(x.tag)=='front'), None)
    meta = next((x for x in front if local_name(x.tag)=='article-meta'), None) if front is not None else None
    if meta is None:
        raise ValueError('article metadata missing')
    ids = {(x.get('pub-id-type'), (x.text or '').strip()) for x in meta if local_name(x.tag)=='article-id'}
    found = {v if v.startswith('PMC') else 'PMC'+v for k,v in ids if k in ('pmc','pmcid') and v}
    if found != {pmcid}:
        raise ValueError('actual JATS PMCID mismatch')
    licenses=[]
    for perms in meta:
        if local_name(perms.tag)!='permissions': continue
        for lic in perms:
            if local_name(lic.tag)!='license': continue
            vals=[v for k,v in lic.attrib.items() if local_name(k)=='href']
            vals += [v for x in lic.iter() for k,v in x.attrib.items() if local_name(k)=='href']
            text=' '.join(lic.itertext())
            # Accept only a genuine explicit CC BY license URL in the article permissions.
            vals+=re.findall(r'https?://creativecommons\.org/licenses/[^\s<>"\)]+', text, re.I)
            urls={v.rstrip('.,;') for v in vals if 'creativecommons.org/licenses/' in v.lower()}
            good={re.fullmatch(r'https?://creativecommons\.org/licenses/by/(3\.0|4\.0)/?',v,re.I).group(1)
                  for v in urls if re.fullmatch(r'https?://creativecommons\.org/licenses/by/(3\.0|4\.0)/?',v,re.I)}
            if not good or len(good)!=1 or len(urls)!=len([v for v in urls if re.fullmatch(r'https?://creativecommons\.org/licenses/by/(3\.0|4\.0)/?',v,re.I)]):
                raise ValueError('article license is absent, ambiguous or not CC BY')
            if re.search(r'\b(non[- ]commercial|no derivatives|all rights reserved)\b',text,re.I):
                raise ValueError('conflicting license wording')
            licenses.append(next(iter(good)))
    if len(set(licenses))!=1:
        raise ValueError('article-level CC BY license evidence missing or conflicting')
    return {'pmcid':pmcid,'file':p.name,'sha256':sha(p),'bytes':len(raw),
            'license_url':'https://creativecommons.org/licenses/by/'+licenses[0]+'/',
            'license_version':licenses[0], 'evidence_reference':'https://www.ebi.ac.uk/europepmc/webservices/rest/'+pmcid+'/fullTextXML',
            'scope':'article metadata and local textual passage lookup; no figures, media, redistribution, or model transfer',
            'third_party_clearance':'NOT_ESTABLISHED'}


def make_recipe_record(directory, pmcid, version, directory_pin):
    e=evidence(directory,pmcid)
    # Independent singleton recipe, NOT a derivative of the frozen 168-article scope.
    # Existing 6B file_bundle validator enforces exact source set and per-file rights.
    # Do not claim article_subset approval or fabricate a human review.
    rid='literature_fulltext_cleanhost'
    now=datetime.now(timezone.utc).isoformat()
    perm={'local_research':'ALLOW','cache':'ALLOW','derivative_database':'ALLOW',
          'redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}
    basis='Machine-verified explicit article-level CC BY URL in exact downloaded JATS; local metadata/passage CI only; no third-party media rights asserted.'
    recipe={'dataset_id':rid,'resource_id':rid,'name':'Single OA JATS CI resource',
            'version':version,'dataset_version':'one live Europe PMC JATS article, independent CI scope',
            'provides':['publication','fulltext_locator','jats_document_metadata'],'requires':[],
            'source':{'official_portal':'Europe PMC','file_name':'jats/','expected_sha256':directory_pin},
            'acquisition':{'source':e['evidence_reference'],'official_portal':'Europe PMC','file_name':'jats/','expected_sha256':directory_pin},
            'license':{'mode':'verified','record_required':True,'permission':perm,'note':basis},
            'parser':'literature_jats_dir','tables':['literature_fulltext'],
            'indexes':[{'name':'idx_literature_fulltext_pmid','table':'literature_fulltext','columns':['pmid']}],
            'scientific_objects':['Publication','JatsPassageLocator'],'dependent_actions':['literature_passages'],
            'validation':{'expected_counts':{'literature_fulltext':1},'unique_pmcid':True,'file_hash_checked':True,'document_metadata_not_claim':True},
            'status':'CI_SINGLE_ARTICLE_LOCAL_ONLY','rc29_6b_scope':{'kind':'file_bundle','original_source_sha256':directory_pin,'files':[{'file':e['file'],'sha256':e['sha256']}]}}
    record={'resource_id':rid,'version':version,'source_sha256':directory_pin,'original_source_sha256':directory_pin,
            'accepted_by':'CI machine verification (not human attestation)','accepted_at':now,'basis':basis,
            'status':'VERIFIED','terms_url':e['license_url'],'terms_version':e['license_version'],'reviewed_at':now,
            'local_research':True,'redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY',
            'file_decisions':{e['file']:{'sha256':e['sha256'],'allow_local':True,'basis':basis,'evidence_reference':e['evidence_reference']}},
            'machine_evidence':e}
    return recipe,record
