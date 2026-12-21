"""Execute fixed existing read-only data-query operations locally on A/B DBs.
This is an offline test harness, not a host transport. Only result hashes leave
this module. The host's sealed-clone rejection remains in place.
"""
import importlib.util,sqlite3,time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from resource_manager.native_cutover import ro,backing
from resource_manager.native_snapshot import signature,check,check_end,is_clone
from resource_manager.manager import SAFE
from engine.resource_compat import install_compat_views
from engine.provider import Provider
from scripts.rc29_clone_cutover import digest
ROOT=Path(__file__).resolve().parents[1]

def quote(x):return '"'+x.replace('"','""')+'"'
def owners(reg):
    return {t for r in reg.values() if r['verified'] and r['record_consistent'] and r['purpose_status']['local_display']=='OK' for t in r['tables']}

def connection(path,reg):
    c=ro(path);c.row_factory=sqlite3.Row
    try:
        proof=check(c);allowed=owners(reg)
        for t in list(allowed):
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name=?",(t,)).fetchone():
                from resource_manager.professional_storage import physical_names
                targets=physical_names(c,t)
                allowed.update(targets or backing(t,True))
                if t=='genotype_call' and targets:allowed.add('json_each')
        views=install_compat_views(c)
        for v in views:
            if v['source'].split(' ')[0] in allowed:allowed.add(v['view'])
        c.execute('PRAGMA query_only=ON')
        def authorize(action,a,b,db,src):
            if action==sqlite3.SQLITE_SELECT:return sqlite3.SQLITE_OK
            if action==sqlite3.SQLITE_READ:return sqlite3.SQLITE_OK if a in allowed else sqlite3.SQLITE_DENY
            if action==sqlite3.SQLITE_FUNCTION and str(b).lower() not in ('load_extension','writefile','readfile'):return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        c.set_authorizer(authorize)
        return c
    except Exception:c.close();raise

def build_cases(source,reg):
    ts=owners(reg);cases=[]
    with closing(ro(source)) as c:
        def one(table,col):
            if table not in ts:return None
            r=c.execute('SELECT '+quote(col)+' FROM '+quote(table)+' WHERE '+quote(col)+" IS NOT NULL AND "+quote(col)+"<>'' ORDER BY "+quote(col)+' LIMIT 1').fetchone()
            return r[0] if r else None
        def add(name,dep,table,col,param,extra=None):
            k=one(table,col) if set(dep)<=ts else None
            cases.append((name,{'op':name,param:str(k),'limit':10,**(extra or {})} if k is not None else None,dep))
        add('gene',['gddh13_gene','gddh13_mrna'],'gddh13_gene','gene_id','id')
        add('marker',['gdr_marker'],'gdr_marker','unique_name','name')
        add('qtl',['apple_qtl'],'apple_qtl','trait','trait')
        add('germplasm',['gdr_germplasm'],'gdr_germplasm','Name','q')
        add('phenotype',['phenotype'],'phenotype','accession','q')
        add('pedigree',['pedigree'],'pedigree','accession','q')
        add('trait_terms',['trait_term'],'trait_term','co_id','q')
        add('pathways',['gene_kegg','kegg_pathway'],'kegg_pathway','id','q')
        add('ppi',['protein_interaction'],'protein_interaction','gene_a','id')
        add('orthologs',['ortholog','ensembl_bridge'],'ortholog','gene_id','id')
        add('expression',['expression'],'expression','gene_id','gene')
        add('genotype',['genotype_call','genotype_marker','genotype_source'],'genotype_marker','marker_id','marker')
        for t in sorted(ts & {'genesys_'+x for x in ('apple','malus','citrus','fragaria','fruit_trees','musa','prunus','pyrus','rubus','vitis')}):
            k=one(t,'ACCENUMB');cases.append(('accession:'+t,{'op':'accession','source':t,'q':str(k),'limit':10} if k is not None else None,[t]))
    return cases

def execute(source,clone,source_registry,clone_registry):
    spec=importlib.util.spec_from_file_location('rc29_p6_existing_query_dispatch',ROOT/'data-query.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    cases=build_cases(source,source_registry);out={};sig_a=signature(source);sig_b=signature(clone)
    for name,req,dep in cases:
        if req is None or not set(dep)<=owners(clone_registry):out[name]={'status':'DATA_GAP_OR_PERMISSION_BLOCKED','dependencies':dep};continue
        vals=[];times=[]
        for path,reg in ((source,source_registry),(clone,clone_registry)):
            t=time.monotonic()
            # Private test-only transport substitution: actual operation code,
            # no network, no review/write, no data-query cache, no raw output.
            with patch.object(mod,'connect',lambda:connection(path,reg)):
                v=mod._dispatch_read_or_review(dict(req))
            vals.append(v);times.append(time.monotonic()-t)
        statuses=[v.get('status') for v in vals]
        nonempty=[]
        for v in vals:
            nonempty.append(bool(v.get('rows')) or bool(v.get('n_calls')) or bool(v.get('n_found')))
        same=digest(vals[0])==digest(vals[1]);out[name]={'status':'PASS_EXECUTED_LOCAL_OPERATION' if same and statuses==['OK','OK'] and all(nonempty) else ('OUTPUT_DIFF_REVIEW_REQUIRED' if not same else 'BLOCKED_OR_EMPTY_NOT_PASS'),'dependencies':dep,'statuses':statuses,'nonempty':nonempty,'output_sha256':[digest(v) for v in vals],'elapsed_s':times,'input_sha256':digest(req)}
    if signature(source)!=sig_a or signature(clone)!=sig_b:raise ValueError('source or clone changed during local operation probes')
    return {'status':'LOCAL_OPERATION_PROBES_COMPLETED_NOT_FULL_PARITY','checks':out,'host_status':'NOT_TESTED','no_raw_rows_in_report':True,'scope':'fixed existing data-query operations, no GS, no claims review, no host, no model transfer'}

def graph_probe(source,clone,source_registry,clone_registry,expected_ids):
    from network_runtime.dynamic_network import graph,tree
    def run(path,reg):
        # Active resources filtered by verified local permission; graph is an
        # in-process acceptance call, not CLI/host transport. No passages read.
        allowed=owners(reg)
        with closing(ro(path)) as c:
            check(c)
            resources=[]
            for rid,v in sorted(reg.items()):
                if not v['verified'] or not v['record_consistent'] or v['purpose_status']['local_display']!='OK':continue
                resources.append({'resource_id':rid,'version':v['version'],'assembly_id':v['assembly'],'taxon':v['taxon'],'coordinate_system':v['coordinate_system'],'tables':[{'table':t,**x} for t,x in sorted(v['tables'].items()) if t in allowed]})
            g=graph(c,resources);t=tree(c,resources)
            return {'graph_sha256':digest(g),'tree_sha256':digest(t),'nodes':len(g['nodes']),'links':len(g['links']),'routes':[{'id':r['id'],'status':r['status']} for r in g['routes']],'authoritative_release':g['policy']['authoritative_release'],'prebuilt_pack_json':g['prebuilt_pack_json']}
    # Endpoint import adds resource metadata intentionally; compare source
    # common registry vs clone common registry, also inspect full clone graph.
    try:
        a=run(source,source_registry);b=run(clone,{k:v for k,v in clone_registry.items() if k in source_registry});full=run(clone,clone_registry)
        routes_ok=[r['id'] for r in full['routes']]==expected_ids and all(r['status']=='FRAMEWORK_ONLY' for r in full['routes'])
        return {'status':'PASS_LOCAL_GRAPH_AND_FRAMEWORK' if a==b and routes_ok and not full['authoritative_release'] and not full['prebuilt_pack_json'] else 'DIFF_OR_BLOCKED','common_resource_graph_equal':a==b,'source':a,'clone_common':b,'clone_all':full,'route_framework_preserved':routes_ok,'scientific_path_execution':'NOT_TESTED','host':'NOT_TESTED'}
    except Exception as e:return {'status':'BLOCKED','error_type':type(e).__name__,'error':str(e),'host':'NOT_TESTED'}
