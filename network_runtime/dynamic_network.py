#!/usr/bin/env python3
"""Dynamic OntBreeding knowledge network from user-installed resources.

No prebuilt pack JSON is read for tree/graph/passage content. The only shipped
framework data is the 19 research-route definition file, which carries titles
and grouping, not scientific instances or evidence. Every entity and relation
below is generated from the live SQLite resource registry and installed tables.

Relations are records/annotations/interval overlaps, never causal claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
ROUTES = PLUGIN / 'release_audit' / 'research_routes.json'


def connect(db):
    p = Path(db).resolve()
    if not p.is_file():
        return None
    try:
        con = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True)
        con.execute('PRAGMA query_only=ON')
        return con
    except sqlite3.Error:
        return None


def has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def cols(con, name):
    return {r[1] for r in con.execute('PRAGMA table_info("%s")' % name)} if has_table(con, name) else set()


def active(con):
    if not has_table(con, 'rm_resource') or not has_table(con, 'rm_active') or not has_table(con, 'rm_table'):
        return None
    out = []
    for row in con.execute(
            "SELECT r.resource_id,r.version,r.assembly_id,r.taxon,r.coordinate_system,r.license_json "
            "FROM rm_resource r JOIN rm_active a ON a.resource_id=r.resource_id AND a.version=r.version "
            "WHERE r.status='ACTIVE' ORDER BY r.resource_id"):
        tables = [dict(zip(['table', 'rows', 'sha256'], t)) for t in con.execute(
            "SELECT table_name,rows,content_hash FROM rm_table WHERE resource_id=? AND version=? ORDER BY table_name",
            (row[0], row[1]))]
        out.append({'resource_id': row[0], 'version': row[1], 'assembly_id': row[2], 'taxon': row[3],
                    'coordinate_system': row[4], 'license_json': row[5], 'tables': tables})
    return out


def node(nodes, nid, label, typ, **attrs):
    if any(n['id'] == nid for n in nodes):
        return nid
    stage_by_type = {'TraitTerm': 1, 'Trait': 1, 'Publication': 6, 'Gene': 4, 'QTLRecord': 4,
                     'Marker': 4, 'Chromosome': 3, 'CDSRecord': 3, 'ProteinRecord': 5,
                     'ProteinDomain': 5, 'Pathway': 5, 'GO term': 5, 'Resource': 0, 'Table': 0,
                     'ResourceSet': 0, 'DataGap': 0, '知识分类': 0}
    n = {'id': nid, 'label': label, 'type': typ, 'topic': typ, 'stage': stage_by_type.get(typ, 7),
         'description': attrs.pop('description', ''),
         'actions': ['inspect', 'copy_context', 'export_context'],
         'research_use': attrs.pop('research_use', '查看已安装资源中的真实记录；不是因果结论'),
         'limitations': attrs.pop('limitations', '记录/注释/位置关系，不证明因果'),
         'search_terms': attrs.pop('search_terms', [])}
    n.update(attrs)
    nodes.append(n)
    return nid


def link(links, n, source, target, predicate, kind='record', statement='', **extra):
    lid = 'E%04d' % (len(links) + 1)
    l = {'id': lid, 'source': source, 'target': target, 'predicate': predicate, 'kind': kind,
         'source_id': None, 'authoritative_release': False, 'automatic_inference': False,
         'actions': ['inspect', 'copy_context', 'export_context'],
         'statement': statement or predicate, 'limitations': '关系来自安装记录；不自动升级为因果或科学结论'}
    l.update(extra)
    links.append(l)
    return lid


def base_tree(con, resources, blocked=None):
    nodes, links = [], []
    node(nodes, 'root', 'OntBreeding 用户资源知识分类', '知识分类',
         description='从当前用户安装的 SQLite 资源动态生成；不是预生成 pack JSON。',
         limitations='知识分类与记录关系图，不是因果网络；缺失资源如实为空。')
    if blocked:
        node(nodes, 'blocked:registry', '资源注册表不可用', 'DataGap',
             description=blocked, limitations='未安装资源时不会回退到开发者预生成图谱。')
        link(links, nodes, 'root', 'blocked:registry', '缺少资源', 'gap', blocked)
        return nodes, links
    node(nodes, 'resource-set:active', '已安装资源', 'ResourceSet', description='来自 rm_resource/rm_active。')
    link(links, nodes, 'root', 'resource-set:active', '包含', 'navigation', '知识分类包含已安装资源')
    for r in resources:
        rid = 'resource:' + r['resource_id']
        node(nodes, rid, r['resource_id'], 'Resource', version=r['version'], assembly_id=r['assembly_id'],
             coordinate_system=r['coordinate_system'], license_recorded=True)
        link(links, nodes, 'resource-set:active', rid, '包含资源', 'registry',
             '资源注册记录；许可仅表示本地记录，不是再分发许可')
        for t in r['tables']:
            tid = 'table:' + t['table']
            node(nodes, tid, t['table'], 'Table', rows=t['rows'], resource_id=r['resource_id'])
            link(links, nodes, rid, tid, '写入表', 'schema', '表由该资源版本写入')
    return nodes, links


def same_assembly(a,b):
    """No position projection without exact registered taxon/assembly/coordinate convention."""
    return all(a.get(k) and a.get(k)==b.get(k) for k in ('assembly_id','taxon','coordinate_system'))


def add_entities(con, resources, nodes, links):
    by_table = {t['table']: r for r in resources for t in r['tables']}
    def table_node(t):
        return 'table:' + t

    # genes and chromosomes
    if 'gddh13_gene' in by_table:
        tn = table_node('gddh13_gene')
        for gid, name, chr_, start, end, strand in con.execute(
                'SELECT gene_id,name,chr,start,end,strand FROM gddh13_gene ORDER BY gene_id LIMIT 30'):
            gn = 'gene:' + gid
            node(nodes, gn, name or gid, 'Gene', gene_id=gid, chr=chr_, start=start, end=end, strand=strand,
                 limitations='gene model; not functional validation')
            link(links, nodes, tn, gn, '包含基因', 'record', '基因模型记录')
            if chr_:
                cn = 'chromosome:' + chr_
                node(nodes, cn, chr_, 'Chromosome', assembly_id='GDDH13_v1.1')
                link(links, nodes, gn, cn, '位于染色体', 'location', '基因模型坐标所在染色体')
    # QTL records and trait labels; overlap is explicitly non-causal
    if 'apple_qtl' in by_table:
        tn = table_node('apple_qtl')
        qrows = con.execute('SELECT qtl_id,label,trait,chr,start,end,assembly_id FROM apple_qtl ORDER BY qtl_id LIMIT 20').fetchall()
        for qid, label, trait, chr_, start, end, row_assembly in qrows:
            qn = 'qtl:' + qid
            node(nodes, qn, label or qid, 'QTLRecord', qtl_id=qid, chr=chr_, start=start, end=end,
                 limitations='QTL/GWAS record; statistic scale may be unknown; not causal proof')
            link(links, nodes, tn, qn, '包含QTL', 'record', 'QTL/GWAS 记录')
            if trait:
                trn = 'trait:' + re.sub(r'\s+', '_', trait)[:80]
                node(nodes, trn, trait, 'TraitTerm', limitations='trait text from record, not a validated ontology mapping')
                link(links, nodes, qn, trn, '关联性状记录', 'association', '记录中的性状字段；不是因果关联')
            if 'gddh13_gene' in by_table and chr_ and isinstance(start,int) and isinstance(end,int) and 1 <= start <= end and same_assembly(by_table['apple_qtl'],by_table['gddh13_gene']) and row_assembly==by_table['apple_qtl']['assembly_id']:
                for gid, in con.execute('SELECT gene_id FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? ORDER BY gene_id LIMIT 5',
                                        (chr_, end, start)):
                    gn = 'gene:' + gid
                    if not any(n['id'] == gn for n in nodes):
                        node(nodes, gn, gid, 'Gene', gene_id=gid, limitations='gene model only')
                    link(links, nodes, qn, gn, '区间重叠候选', 'overlap',
                         '位置重叠仅作候选，不表示该基因导致该性状', positional_candidate_not_causal=True)
    # markers
    if 'gdr_marker' in by_table:
        tn = table_node('gdr_marker')
        for mid, name, landmark, start, end, row_assembly in con.execute(
                'SELECT marker_id,unique_name,landmark,pos_start,pos_stop,assembly_id FROM gdr_marker ORDER BY marker_id LIMIT 20'):
            mn = 'marker:' + mid
            node(nodes, mn, name or mid, 'Marker', marker_id=mid, chr=landmark, start=start, end=end,
                 limitations='marker position; not validated for selection or causality')
            link(links, nodes, tn, mn, '包含标记', 'record', 'GDR marker 记录')
            if 'gddh13_gene' in by_table and landmark and isinstance(start,int) and isinstance(end,int) and 1 <= start <= end and same_assembly(by_table['gdr_marker'],by_table['gddh13_gene']) and row_assembly==by_table['gdr_marker']['assembly_id']:
                for gid, in con.execute('SELECT gene_id FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? ORDER BY gene_id LIMIT 5',
                                        (landmark, end, start)):
                    gn = 'gene:' + gid
                    if not any(n['id'] == gn for n in nodes):
                        node(nodes, gn, gid, 'Gene', gene_id=gid, limitations='gene model only')
                    link(links, nodes, mn, gn, '区间重叠候选', 'overlap',
                         '标记区间与基因模型重叠，不代表标记功能或因果', positional_candidate_not_causal=True)
    # InterPro domains and GO
    if 'gene_domain' in by_table:
        tn = table_node('gene_domain')
        for gid, ipr in con.execute('SELECT gene_id,ipr FROM gene_domain WHERE ipr IS NOT NULL ORDER BY gene_id LIMIT 20'):
            gn = 'gene:' + gid
            if not any(n['id'] == gn for n in nodes):
                node(nodes, gn, gid, 'Gene', gene_id=gid, limitations='gene model only')
            dn = 'domain:' + ipr
            node(nodes, dn, ipr, 'ProteinDomain', limitations='annotation_not_function; domain presence is not experimental validation')
            link(links, nodes, gn, dn, '具有结构域注释', 'annotation',
                 'InterPro annotation; annotation is not function validation', annotation_not_function=True)
    if 'ipr_go' in by_table:
        for ipr, go_id in con.execute('SELECT ipr,go_id FROM ipr_go ORDER BY ipr,go_id LIMIT 20'):
            dn = 'domain:' + ipr
            gn = 'go:' + go_id
            node(nodes, gn, go_id, 'GO term', limitations='GO annotation; not causal')
            if any(n['id'] == dn for n in nodes):
                link(links, nodes, dn, gn, '映射到GO', 'annotation', 'InterPro2GO mapping; annotation not function')
    # KEGG
    if 'gene_kegg' in by_table and 'kegg_pathway' in by_table:
        names = {r[0]: r[1] for r in con.execute('SELECT id,name FROM kegg_pathway')}
        for gid, pw in con.execute("SELECT gene_id,pathway_id FROM gene_kegg WHERE pathway_id IS NOT NULL ORDER BY gene_id LIMIT 20"):
            gn = 'gene:' + gid
            if not any(n['id'] == gn for n in nodes):
                node(nodes, gn, gid, 'Gene', gene_id=gid, limitations='gene model only')
            pn = 'pathway:' + pw
            node(nodes, pn, names.get(pw, pw), 'Pathway', pathway_id=pw,
                 limitations='pathway membership; not causal')
            link(links, nodes, gn, pn, '通路归属', 'annotation',
                 'KEGG pathway membership; membership is not causality', pathway_membership_not_causal=True)
    # sequence tables
    for st, typ in (('gddh13_cds', 'SequenceRecordUnverifiedType'), ('gddh13_protein', 'ProteinRecord')):
        if st in by_table:
            tn = table_node(st)
            for gid, length in con.execute('SELECT gene_id,length FROM "%s" ORDER BY gene_id LIMIT 15' % st):
                sn = 'sequence:%s:%s' % (st, gid)
                node(nodes, sn, '%s (%s aa/nt)' % (gid, length), typ, gene_id=gid, length=length,
                     limitations=('mRNA FASTA source; legacy CDS label not verified' if st=='gddh13_cds' else 'sequence record; not functional validation'))
                link(links, nodes, tn, sn, '包含序列', 'record', 'FASTA sequence record')
    # genome chromosomes
    if 'gddh13_genome_sequence' in by_table:
        tn = table_node('gddh13_genome_sequence')
        for chr_, length in con.execute('SELECT chr,length FROM gddh13_genome_sequence ORDER BY chr LIMIT 20'):
            cn = 'chromosome:' + chr_
            node(nodes, cn, chr_, 'Chromosome', length=length, assembly_id='GDDH13_v1.1')
            link(links, nodes, tn, cn, '包含序列', 'record', 'GDDH13 pseudomolecule sequence record')
    # literature records only; passage text is loaded on demand
    if 'literature_doc' in by_table:
        tn = table_node('literature_doc')
        for pmid, title in con.execute('SELECT pmid,title FROM literature_doc ORDER BY pmid LIMIT 10'):
            pn = 'publication:' + str(pmid)
            node(nodes, pn, title or str(pmid), 'Publication', pmid=pmid, limitations='bibliographic record; no claim extraction')
            link(links, nodes, tn, pn, '包含文献', 'record', '文献题录记录')


def tree(con, resources, blocked=None):
    nodes, links = base_tree(con, resources, blocked)
    if not blocked:
        add_entities(con, resources, nodes, links)
    actions = []
    owners = {t['table']: r for r in resources or [] for t in r['tables']}
    for r in resources or []:
        for t in r.get('tables', []):
            if t['table'] == 'apple_qtl':
                actions.append({'id': 'qtl_interval_genes', 'resource': r['resource_id'], 'status': 'SCOPE_MATCH_CANDIDATE' if 'gddh13_gene' in owners and same_assembly(r,owners['gddh13_gene']) else 'BLOCKED',
                                'positional_candidate_not_causal': True})
            if t['table'] == 'gdr_marker':
                actions.append({'id': 'marker_interval_genes', 'resource': r['resource_id'], 'status': 'SCOPE_MATCH_CANDIDATE' if 'gddh13_gene' in owners and same_assembly(r,owners['gddh13_gene']) else 'BLOCKED',
                                'positional_candidate_not_causal': True})
    return {
        'schema_version': '1.0-dynamic', 'release': 'user-resources-not-authoritative',
        'generated_from': 'sqlite rm_* registry + installed tables', 'prebuilt_pack_json': False,
        'nodes': nodes, 'links': links,
        'tables': [{'id': 'table:' + t['table'], 'table': t['table'], 'rows': t['rows'],
                    'resource_id': r['resource_id'], 'version': r['version']}
                   for r in (resources or []) for t in r['tables']],
        'sources': [{'resource_id': r['resource_id'], 'version': r['version'],
                     'assembly_id': r['assembly_id']} for r in (resources or [])],
        'action_registry': actions,
        'policy': {'automatic_inference': False, 'causal_claims': False,
                   'missing_resource_fallback_to_prebuilt': False,
                   'authoritative_release': False},
        'content_revision': 'dynamic-' + hashlib.sha256(json.dumps([(r['resource_id'], r['version']) for r in (resources or [])]).encode()).hexdigest()[:12],
        'status': 'BLOCKED' if blocked else 'OK',
    }


def graph(con, resources, blocked=None):
    nodes, links = base_tree(con, resources, blocked)
    if not blocked:
        add_entities(con, resources, nodes, links)
    stages = ['育种目标', '性状与问题', '种质与材料', '基因型与表型', '遗传定位', '功能注释', '证据与文献', '应用 Action']
    routes = []
    try:
        d = json.loads(ROUTES.read_text(encoding='utf-8'))
        raw = d.get('routes') or []
        # shipping a route title/group framework is allowed; do not copy its
        # prebuilt evidence ids, node counts or dossiers into a user graph.
        routes = [{'id': x.get('id'), 'title': x.get('title'), 'group': x.get('group'),
                   'status': 'FRAMEWORK_ONLY', 'nodes': [], 'links': []}
                  for x in raw if x.get('id')]
    except Exception:
        routes = []
    return {
        'schema_version': '2.0-dynamic', 'release': 'user-resources-not-authoritative',
        'generated_from': 'sqlite rm_* registry + installed tables', 'prebuilt_pack_json': False,
        'stages': stages, 'nodes': nodes, 'links': links, 'routes': routes,
        'dossiers': {}, 'research_tables': [],
        'sources': [{'resource_id': r['resource_id'], 'version': r['version']} for r in (resources or [])],
        'policy': {'automatic_inference': False, 'workflow_is_fact': False, 'route_is_proof': False,
                   'missing_resource_fallback_to_prebuilt': False, 'authoritative_release': False},
        'status': 'BLOCKED' if blocked else 'OK',
    }


def passages(con, resources, blocked=None):
    if blocked or not resources:
        return {'status': 'BLOCKED', 'reason': blocked or 'no resources installed', 'passages': [],
                'prebuilt_pack_json': False}
    owner = {t['table']: r for r in resources for t in r['tables']}
    if 'literature_fulltext' not in owner:
        return {'status': 'BLOCKED', 'reason': 'literature_fulltext resource is not installed',
                'passages': [], 'prebuilt_pack_json': False}
    out = []
    c = cols(con, 'literature_fulltext')
    if not {'pmcid', 'jats_path', 'sha256'}.issubset(c):
        return {'status': 'BLOCKED', 'reason': 'literature_fulltext schema lacks pmcid/jats_path/sha256',
                'passages': [], 'prebuilt_pack_json': False}
    for pmid, pmcid, jats, sha in con.execute(
            'SELECT pmid,pmcid,jats_path,sha256 FROM literature_fulltext ORDER BY pmcid LIMIT 5'):
        p = Path(jats or '')
        if not p.is_file():
            continue
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        # preserve document order and a stable paragraph locator
        for i, para in enumerate(root.iter('p'), 1):
            text = ''.join(para.itertext()).strip()
            if len(text) < 80:
                continue
            out.append({'pmcid': pmcid, 'pmid': pmid, 'locator': '%s#p.%d' % (pmcid, i),
                        'section': '', 'text': text[:4000], 'jats_path': str(p),
                        'content_sha256': sha, 'source': 'local_jats_fulltext',
                        'claim_support': 'NOT_ASSESSED'})
            if len(out) >= 50:
                break
        if len(out) >= 50:
            break
    return {'status': 'OK' if out else 'DATA_GAP', 'passages': out, 'prebuilt_pack_json': False,
            'note': 'paragraphs are locators from local fulltext; not claims or causal evidence'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=os.environ.get('ONTBREED_DB', ''))
    ap.add_argument('--op', default='tree', choices=['tree', 'graph', 'passages'])
    a = ap.parse_args()
    con = connect(a.db) if a.db else None
    if con is None:
        payload = {'status': 'BLOCKED', 'reason': 'database not found or unreadable', 'prebuilt_pack_json': False}
        if a.op == 'passages':
            payload = {'status': 'BLOCKED', 'reason': 'database not found or unreadable', 'passages': [],
                       'prebuilt_pack_json': False}
        print(json.dumps(payload, ensure_ascii=True))
        return 0
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='rc29_native_cutover' AND type='table'").fetchone():
            print(json.dumps({'status':'BLOCKED','reason':'native clone local-test only; graph host transport not cleared','prebuilt_pack_json':False}));return 0
        res = active(con)
        blocked = None if res is not None else 'resource registry (rm_*) not installed'
        if a.op == 'tree':
            payload = tree(con, res or [], blocked)
        elif a.op == 'graph':
            payload = graph(con, res or [], blocked)
        else:
            payload = passages(con, res or [], blocked)
    finally:
        con.close()
    print(json.dumps(payload, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())


def local_route_evidence_overlay(base, route_results, action):
    """Local graph projection of actual source checks/paragraph retrieval.

    Uses existing graph schema. Not a route execution, scientific approval,
    or host transport. No text is embedded; locators are resolved by Provider.
    """
    import copy
    g=copy.deepcopy(base);ns,ls=g['nodes'],g['links']
    for route in g['routes']:
        rid=route['id'];result=route_results.get(rid,{})
        route['status']='SOURCE_COVERAGE_CHECKED_NOT_SCIENTIFIC_EXECUTION' if result.get('status')=='SOURCE_COVERAGE_CHECKED' else 'SOURCE_COVERAGE_BLOCKED'
        route['source_coverage']=[{'source_id':s['source_id'],'status':s['status']} for s in result.get('sources',[])]
        route['scientific_judgment']='UNKNOWN';rnode='research-route:'+rid
        node(ns,rnode,route.get('title') or rid,'ResearchRoute',limitations='route framework and checked source references only')
        route['nodes']=[rnode];route['links']=[]
        for s in result.get('sources',[]):
            if s['status']!='SOURCE_LOCATORS_AVAILABLE':continue
            sn='checked-source:'+s['source_id'];node(ns,sn,s['source_id'],'Publication',source_sha256=s['source_sha256'],limitations='verified local document identity, not entailment')
            eid=link(ls,ns,rnode,sn,'references_checked_document','source_reference','route baseline references an available exact document',source_id=s['source_id'],source_sha256=s['source_sha256'])
            route['nodes'].append(sn);route['links'].append(eid)
    if action.get('status') in ('OK','PARTIAL_OR_BLOCKED'):
        for rel in action.get('relations',[]):
            query='retrieval:'+hashlib.sha256(rel['subject_id'].encode()).hexdigest();loc='locator:'+rel['object_id']+':'+rel['source_sha256']
            node(ns,query,rel['subject_id'],'QueryLiteral',limitations='literal query, not gene identity');node(ns,loc,rel['object_id'],'EvidenceLocator',paragraph_sha256=rel['paragraph_sha256'],source_sha256=rel['source_sha256'],limitations='verified locator, not claim support')
            link(ls,ns,query,loc,'literal_mention_in','retrieval','exact literal paragraph hit; no entailment',source_sha256=rel['source_sha256'],paragraph_sha256=rel['paragraph_sha256'])
    g['policy']['local_only']=True;g['policy']['scientific_route_execution']='NOT_TESTED';return g
