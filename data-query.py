import sys, json, sqlite3, os, gzip, time, hashlib, re
from pathlib import Path
from engine.resource_compat import install_compat_views

try:
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

def _default_user_db():
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    else:
        base = os.path.join(os.path.expanduser('~'), '.local', 'share')
    return os.path.join(base, 'OntBreeding', 'ontbreed.sqlite')


DB = os.environ.get('ONTBREED_DB', os.environ.get('ONTBREED_DATA_DB', _default_user_db()))
BASE = os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'raw'))
GENESYS = {'genesys_malus', 'genesys_apple', 'genesys_prunus', 'genesys_vitis', 'genesys_pyrus',
           'genesys_fragaria', 'genesys_citrus', 'genesys_musa', 'genesys_rubus', 'genesys_fruit_trees'}
LIMIT_MAX = 500

# tissue words that must NOT match a fruit-scoped concept (FIX-02)
TISSUE_EXCLUDE = ['leaf', 'leaves', 'shoot', 'root', 'stem', 'seed', 'pollen', 'bark', 'petiole', 'trunk']
MAPPING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mappings.json')


def _load_mappings():
    try:
        with open(MAPPING_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'version': 'none', 'mappings': []}


_MAPDOC = _load_mappings()
MAPPING_VERSION = _MAPDOC.get('version', 'none')
MAPPINGS = _MAPDOC.get('mappings', [])


def _load_aliases():
    """WP5-R R02/R05：统一实体解析别名层 + 性状语义边界（人工策划，可审计）。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'zh_aliases.json')
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        return doc.get('aliases') or []
    except Exception:
        return []


ALIASES = _load_aliases()


def _alias_lookup(q):
    """精确/别名命中；返回 (alias_row, match_kind)。match_kind ∈ exact_match/alias_match/broader_concept。"""
    qq = (q or '').strip()
    if not qq:
        return []
    hits = []
    for a in ALIASES:
        cands = [a.get('alias')] + (a.get('alt_aliases') or [])
        if any(c and c.lower() == qq.lower() for c in cands):
            mk = a.get('match') or 'alias_match'
            hits.append((a, mk))
    return hits


def _alias_by_concept(concept_id):
    """取某概念的主别名行（含 boundary_note / distinct_from），无则返回 None。"""
    for a in ALIASES:
        if a.get('concept_id') == concept_id and a.get('type') == 'trait_concept':
            return a
    return None


def _build_concepts():
    out = {}
    for m in MAPPINGS:
        key = m.get('concept')
        if not key:
            continue
        c = out.setdefault(key, {'terms': [], 'exclude': [], 'tissue_exclude': list(TISSUE_EXCLUDE)})
        raw = (m.get('raw_term') or '').strip().lower()
        if not raw:
            continue
        mt = (m.get('mapping_type') or '').upper()
        scope = (m.get('anatomical_scope') or '').lower()
        if mt == 'REJECTED':
            c['exclude'].append(raw)
        elif scope in ('leaf', 'shoot', 'root', 'seed', 'non_fruit'):
            c['tissue_exclude'].append(raw)
        else:
            c['terms'].append(raw)
    return out


CONCEPTS = _build_concepts()
AGG_ALLOW = {
    'gdr_germplasm': ['Country', 'Dataset', 'Cultivar'],
    'gdr_qtl': ['Organism', 'Trait Category', 'Dataset', 'Type', 'Linkage Group', 'Location', 'Map', 'Published Symbol', 'Chromosome'],
    'gdr_marker': ['Landmark', 'Marker Type', 'Genome', 'Linkage Group', 'Map'],
}


def connect():
    # Scientific reads must never create a DB, journal, or WAL side effect.
    # The URI mode=ro is enforced here even when the caller owns the file.
    p = Path(DB).resolve()
    c = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    from resource_manager.native_snapshot import is_clone
    if is_clone(c):
        c.close();raise RuntimeError('native clone host/data-query transport not cleared; use local cutover tests')
    install_compat_views(c)
    c.execute('PRAGMA query_only=1')
    return c


# v2.3: small disk cache for repeated identical queries (survives process spawn;
# auto-invalidates when the DB file (or its WAL) changes).
QCACHE_DIR = os.environ.get('ONTBREED_QCACHE', os.path.join(os.path.dirname(DB), 'qcache'))
QCACHE_TTL = int(os.environ.get('ONTBREED_QCACHE_TTL', '600'))
CACHEABLE_OPS = {'region_candidates', 'paths', 'entity', 'entity_graph', 'annotations',
                 'pathways', 'literature', 'resolve', 'orthologs', 'trait_terms', 'gene_network',
                 'trait_overview', 'ppi', 'phenotype', 'pedigree', 'relations',
                 'genotype', 'assoc_scan', 'enrich', 'graph_overview'}


def _db_stamp():
    """ETL 代际版本号：loader 每次运行自增；读操作不改变它，避免 WAL 检查点
    引起的 mtime 抖动导致缓存反复失效。"""
    try:
        rows = run('SELECT version FROM etl_stamp ORDER BY version DESC LIMIT 1', ())
        if rows:
            return rows[0]['version']
    except Exception:
        pass
    return 0


_CODE_STAMP = None

def _code_stamp():
    """代码与配置版本戳：data-query.py / mappings.json / zh_aliases.json 的 mtime 组合。
    WP5-R R09 正确性修复——查询缓存键必须随代码与语义配置变化失效，否则语义修复不生效。"""
    global _CODE_STAMP
    if _CODE_STAMP is not None:
        return _CODE_STAMP
    parts = []
    for p in (os.path.abspath(__file__), MAPPING_PATH,
              os.path.join(os.path.dirname(os.path.abspath(__file__)), 'zh_aliases.json')):
        try:
            parts.append('%d' % int(os.path.getmtime(p)))
        except Exception:
            parts.append('x')
    _CODE_STAMP = '|'.join(parts)
    return _CODE_STAMP


def _qc_key(req):
    try:
        payload = json.dumps(req, sort_keys=True, ensure_ascii=False)
        p = Path(DB).resolve()
        st = p.stat()
        identity = (str(p), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        # A live SQLite WAL can change data without changing the main file.
        if any(Path(str(p)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            return None
        h = hashlib.sha256(('%s|%s|%s|%s' % (identity, _db_stamp(), _code_stamp(), payload)).encode('utf-8')).hexdigest()[:40]
        return os.path.join(QCACHE_DIR, h + '.json')
    except Exception:
        return None


def _qc_get(req):
    k = _qc_key(req)
    if not k:
        return None
    try:
        with open(k, encoding='utf-8') as f:
            d = json.load(f)
        if time.time() - d.get('created', 0) > QCACHE_TTL:
            return None
        return d.get('body')
    except Exception:
        return None


def _qc_put(req, body):
    k = _qc_key(req)
    if not k:
        return
    try:
        os.makedirs(QCACHE_DIR, exist_ok=True)
        tmp = k + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'created': time.time(), 'body': body}, f, ensure_ascii=False)
        os.replace(tmp, k)
    except Exception:
        pass


def run(sql, args):
    c = connect()
    try:
        cur = c.execute(sql, args)
        names = [d[0] for d in cur.description] if cur.description else []
        return [dict(zip(names, row)) for row in cur.fetchall()]
    finally:
        c.close()


def count(base_sql, args):
    c = connect()
    try:
        return c.execute('SELECT COUNT(*) FROM (' + base_sql + ')', args).fetchone()[0]
    finally:
        c.close()


def seq(path, sid):
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace') as f:
        grab = False
        buf = []
        for line in f:
            if line.startswith('>'):
                if grab:
                    break
                if line[1:].split()[0] == sid:
                    grab = True
            elif grab:
                buf.append(line.strip())
        if grab:
            return ''.join(buf)
    return None


def _core_symbol(name):
    k = name.lower()
    for fam in ('wrky', 'myb', 'mdh', 'almt', 'ma'):
        if k.startswith('md' + fam):
            return k[2:]
    return k


def _expand_alias(name):
    k = name.lower()
    if 'almt' in k or 'malate transporter' in k:
        return 'malate transporter'
    if 'wrky' in k:
        return 'wrky'
    if 'myb' in k:
        return 'myb'
    if 'mdh' in k or 'dehydrogenase' in k:
        return 'malate dehydrogenase'
    return name


def _taxon_clause(org):
    """FIX-01: exact species scope. 'apple' -> cultivated 'malus domestica',
    hybrid 'x'/'×' collapsed. Genus-only input stays genus-wide (explicit)."""
    if not org:
        return None, None
    k = org.strip().lower().replace('×', ' ').replace(' x ', ' ').replace('  ', ' ').strip()
    alias = {'apple': 'malus domestica', '苹果': 'malus domestica', 'pear': 'pyrus communis',
             'peach': 'prunus persica', 'grape': 'vitis vinifera', 'strawberry': 'fragaria',
             'citrus': 'citrus', 'banana': 'musa', 'raspberry': 'rubus'}
    k = alias.get(k, k)
    expr = "replace(replace(lower(Organism),'×',' '),' x ',' ')"
    expr = "replace(replace(%s,'  ',' '),'   ',' ')" % expr
    return expr + ' LIKE ?', '%' + k + '%'


def _limits(req):
    try:
        limit = int(req.get('limit', 20))
    except Exception:
        raise ValueError('limit 必须为整数')
    try:
        offset = int(req.get('offset', 0))
    except Exception:
        raise ValueError('offset 必须为整数')
    if limit < 1 or limit > LIMIT_MAX:
        raise ValueError('limit 必须在 1..%d 之间（收到 %s）' % (LIMIT_MAX, limit))
    if offset < 0:
        raise ValueError('offset 必须 >= 0（收到 %s）' % offset)
    return limit, offset


ASSEMBLY = 'Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation'


def _edge(subject, predicate, obj, provenance, source_version, semantic_status='asserted',
          taxon=None, assembly=None, evidence_type=None, note=None):
    d = {'subject_id': subject, 'predicate': predicate, 'object_id': obj,
         'provenance': provenance, 'source_version': source_version,
         'semantic_status': semantic_status}
    if taxon: d['taxon'] = taxon
    if assembly: d['assembly'] = assembly
    if evidence_type: d['evidence_type'] = evidence_type
    if note: d['note'] = note
    return d


def _gene_entity(gid):
    rows = run('SELECT * FROM gddh13_gene WHERE gene_id=?', (gid,))
    if not rows:
        rows = run('SELECT * FROM gddh13_gene WHERE name=?', (gid,))
    if not rows:
        return None, None
    g = rows[0]; gid = g['gene_id']
    nodes = [{'type': 'Gene', 'id': gid, 'label': g.get('name') or gid, 'attributes': g}]
    edges, absent = [], []
    tx = run('SELECT mrna_id FROM gddh13_mrna WHERE gene_id=? ORDER BY mrna_id', (gid,))
    seq_gz = os.path.join(BASE, 'gdr', 'GDDH13_v1.1_mrna.fasta.gz')
    for t in tx:
        nodes.append({'type': 'Transcript', 'id': t['mrna_id']})
        edges.append(_edge(gid, 'has_transcript', t['mrna_id'], 'gddh13_mrna', 'GDDH13 v1.1', assembly='GDDH13', taxon='Malus x domestica'))
        if os.path.exists(seq_gz):
            edges.append(_edge(t['mrna_id'], 'has_sequence', 'sequence:' + t['mrna_id'], 'GDDH13_v1.1_mrna.fasta.gz', 'GDDH13 v1.1', evidence_type='sequence'))
    if not tx:
        absent.append({'relation': 'has_transcript', 'reason': '该基因无登记转录本（gddh13_mrna）'})
    try:
        an = run('SELECT * FROM gene_annot WHERE gene_id=?', (gid,))
    except sqlite3.OperationalError:
        # The normalized Round-28 annotation tables do not include the legacy
        # homology-summary table; domains/GO/KEGG below remain queryable.
        an = []
    if an:
        nodes.append({'type': 'Annotation', 'id': 'annot:' + gid, 'attributes': an[0]})
        edges.append(_edge(gid, 'has_homology_annotation', 'annot:' + gid, 'gene_annot', 'v2.3',
                           semantic_status='homology_not_identity', evidence_type='sequence_similarity',
                           note=(an[0].get('description') or '')[:160]))
    else:
        absent.append({'relation': 'has_homology_annotation', 'reason': '本地无该基因同源注释（gene_annot）'})
    # v2.3 P0: InterPro domains（annotation_not_function：注释非功能验证）
    doms = run('SELECT ipr, MIN(name) AS name, MIN(signature) AS signature, MIN(method) AS method FROM gene_domain WHERE gene_id=? GROUP BY ipr ORDER BY ipr LIMIT 30', (gid,))
    for d in doms:
        did = 'ipr:' + d['ipr']
        nodes.append({'type': 'Domain', 'id': did, 'label': d.get('name') or d['ipr'],
                      'attributes': {'signature': d.get('signature'), 'method': d.get('method')}})
        edges.append(_edge(gid, 'has_domain', did, 'gene_domain', 'GDDH13 v1.1 / InterPro (GDR)',
                           semantic_status='annotation_not_function', evidence_type='interpro'))
    if not doms:
        absent.append({'relation': 'has_domain', 'reason': '该基因无 InterPro 结构域注释'})
    # v2.3 P0: InterPro2GO
    gos = run('SELECT DISTINCT g.go_id FROM gene_domain d JOIN ipr_go g ON g.ipr=d.ipr WHERE d.gene_id=? ORDER BY g.go_id LIMIT 40', (gid,))
    for go in gos:
        nodes.append({'type': 'GO_Term', 'id': go['go_id'], 'label': go['go_id']})
        edges.append(_edge(gid, 'annotated_by_go', go['go_id'], 'gene_domain ∩ ipr_go', 'InterPro2GO',
                           semantic_status='annotation_not_function', evidence_type='interpro_go'))
    if not gos:
        absent.append({'relation': 'annotated_by_go', 'reason': '该基因无 InterPro2GO 注释'})
    # v2.3 P0: KEGG 直系同源与通路（pathway_membership：归属非因果）
    kos = run('SELECT DISTINCT ko, ko_name FROM gene_kegg WHERE gene_id=? AND ko IS NOT NULL ORDER BY ko LIMIT 30', (gid,))
    for k in kos:
        kid = 'ko:' + k['ko']
        nodes.append({'type': 'KO', 'id': kid, 'label': k.get('ko_name') or k['ko']})
        edges.append(_edge(gid, 'has_ko', kid, 'gene_kegg', 'GDDH13 v1.1 / KEGG (GDR)',
                           semantic_status='pathway_membership', note='KEGG 学术许可（非商用）'))
    pws = run('SELECT DISTINCT k.pathway_id, p.name FROM gene_kegg k LEFT JOIN kegg_pathway p ON p.id=k.pathway_id WHERE k.gene_id=? AND k.pathway_id IS NOT NULL ORDER BY k.pathway_id LIMIT 30', (gid,))
    for pw in pws:
        pid = 'pathway:' + pw['pathway_id']
        nodes.append({'type': 'Pathway', 'id': pid, 'label': pw.get('name') or pw['pathway_id']})
        edges.append(_edge(gid, 'member_of_pathway', pid, 'gene_kegg', 'GDDH13 v1.1 / KEGG (GDR)',
                           semantic_status='pathway_membership', note='通路归属非因果'))
    if not pws:
        absent.append({'relation': 'member_of_pathway', 'reason': '该基因无 KEGG 通路归属'})
    # v2.3 P0: GFF3 转录本结构（exon 级）
    txs = run('SELECT transcript_id, bio_type, exon_count FROM transcript_structure WHERE gene_id=? ORDER BY transcript_id LIMIT 20', (gid,))
    for t in txs:
        edges.append(_edge(gid, 'has_transcript_structure', 'tx:' + t['transcript_id'],
                           'transcript_structure (GFF3 gene models 20170612)', 'GDDH13 v1.1',
                           assembly='GDDH13', note='type=' + str(t.get('bio_type')) + '; exons=' + str(t.get('exon_count'))))
    # v2.3 P1: 文献共现弱证据（cooccurrence_not_claim）
    sym = (an[0].get('symbol') if an else None)
    if sym:
        try:
            lits = run('SELECT trait_term, pmid, sentence, method, score FROM literature_edge WHERE gene_id=? OR gene_id=? ORDER BY score DESC LIMIT 20', (gid, sym))
        except sqlite3.OperationalError:
            lits = []
        for li in lits:
            tn = 'trait:' + li['trait_term']
            if tn not in [n['id'] for n in nodes]:
                nodes.append({'type': 'Trait', 'id': tn, 'label': li['trait_term']})
            edges.append(_edge(gid, 'cooccurs_with', tn, 'literature_edge (Europe PMC)', 'europepmc-abstract',
                               semantic_status='cooccurrence_not_claim', evidence_type='abstract_cooccurrence',
                               note='PMID ' + li['pmid'] + '：' + (li.get('sentence') or '')[:120]))
    # v2.3 R2: 直系同源（Ensembl Compara 经坐标桥；orthology_not_identity）
    try:
        orthos = run('SELECT species, ortholog_id, type, score, source_version FROM ortholog WHERE gene_id=? ORDER BY score DESC LIMIT 25', (gid,))
    except sqlite3.OperationalError:
        orthos = []
    for o in orthos:
        oid = ('ortholog:' + o['ortholog_id']) if o['ortholog_id'] else None
        if not oid:
            continue
        nodes.append({'type': 'Gene', 'id': oid, 'label': o['ortholog_id'],
                      'species': o['species']})
        edges.append(_edge(gid, 'has_ortholog', oid, 'ortholog (Ensembl Plants Compara)', o.get('source_version') or 'EnsemblPlants',
                           semantic_status='orthology_not_identity',
                           note=o['species'] + ' ' + o['ortholog_id'] + '; ' + (o.get('type') or '') + '; identity=' + (str(round(o['score'], 1)) if o.get('score') is not None else 'n/a')))
    if not orthos:
        absent.append({'relation': 'has_ortholog', 'reason': '该基因无 Ensembl Compara 同源记录（未过坐标桥或无同源）'})
    # v2.3 R2: PPI（STRING 经拟南芥直系同源转移；interaction_transferred_by_orthology）
    try:
        ppis = run('SELECT gene_a, gene_b, combined_score, textmining, experimental, source_version FROM protein_interaction WHERE gene_a=? OR gene_b=? ORDER BY combined_score DESC LIMIT 25', (gid, gid))
    except sqlite3.OperationalError:
        ppis = []
    for p in ppis:
        partner = p['gene_b'] if p['gene_a'] == gid else p['gene_a']
        edges.append(_edge(gid, 'functionally_associated_with', partner, 'protein_interaction (STRING)', p.get('source_version') or 'UNKNOWN',
                           semantic_status='interaction_transferred_by_orthology' if 'transferred' in (p.get('source_version') or '') else 'functional_association_not_physical_interaction',
                           note='combined=' + (str(p['combined_score']) if p.get('combined_score') is not None else 'n/a') + '; textmining=' + (str(p['textmining']) if p.get('textmining') is not None else 'n/a') + '; experimental(AT)=' + (str(p['experimental']) if p.get('experimental') is not None else 'n/a')))
    if not ppis:
        absent.append({'relation': 'interacts_with', 'reason': '该基因无 PPI 记录（STRING 经 AT 同源转移层仅覆盖部分基因）'})
    if g.get('chr') and g.get('start') is not None and g.get('end') is not None:
        mk = run('SELECT "Marker Name" AS name, "Genome Position (Start)" AS pos FROM gdr_marker WHERE Genome=? AND Landmark=? AND CAST("Genome Position (Start)" AS INTEGER) BETWEEN ? AND ? LIMIT 20',
                 (ASSEMBLY, g['chr'], g['start'], g['end']))
        for m in mk:
            nodes.append({'type': 'Marker', 'id': m['name']})
            edges.append(_edge(gid, 'overlaps_marker_interval', m['name'], 'gdr_marker', 'GDDH13 v1.1',
                               assembly='GDDH13', semantic_status='interval_overlap_not_causal'))
        if not mk:
            absent.append({'relation': 'overlaps_marker_interval', 'reason': '该基因区间内无已登记标记（GDDH13 v1.1）'})
        qo = _qtl_overlaps_gene(g['chr'], g['start'], g['end'], 10)
        for r in qo:
            nodes.append({'type': 'GWAS' if 'GWAS' in (r.get('id') or '') else 'QTL', 'id': r['id'], 'label': r['id']})
            edges.append(_edge(gid, 'overlaps_qtl_interval', r['id'], 'gdr_qtl.Location ∩ gddh13_gene', 'GDDH13 v1.1',
                               assembly='GDDH13', semantic_status='candidate_interval_overlap_not_causal',
                               note='Trait=' + (r.get('trait') or '') + '; Dataset=' + (r.get('ds') or '')))
        if not qo:
            absent.append({'relation': 'overlaps_qtl_interval', 'reason': '该基因区间内无 QTL/GWAS 区间重叠（GDDH13 v1.1）'})
        # R2_03：邻近区间（2Mb 窗口，显式 distance_bp）；邻近≠重叠≠证据
        qn = _qtl_near_gene(g['chr'], int(g['start']), int(g['end']), 2000000, 8)
        for r in qn:
            nodes.append({'type': 'GWAS' if 'GWAS' in (r.get('id') or '') else 'QTL', 'id': r['id'], 'label': r['id']})
            edges.append(_edge(gid, 'near_interval', r['id'], 'gdr_qtl.Location ~ gddh13_gene (window 2Mb)', 'GDDH13 v1.1',
                               assembly='GDDH13', semantic_status='proximity_not_overlap_not_evidence',
                               note='distance_bp=%d; Trait=%s; 邻近不构成定位候选证据（R2_03）' % (r['distance_bp'], r.get('trait') or '')))
        if not qo and not qn:
            absent.append({'relation': 'near_interval', 'reason': '2Mb 窗口内亦无邻近 QTL/GWAS'})
    return {'center': gid, 'type': 'Gene', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, g


def _qtl_entity(label):
    rows = run('SELECT * FROM gdr_qtl WHERE "QTL/GWAS Label"=? LIMIT 1', (label,))
    if not rows:
        return None, None
    q = rows[0]; qid = q['QTL/GWAS Label']
    attrs = {k: q[k] for k in ('Trait Name', 'Trait Category', 'Organism', 'Type', 'Published Symbol', 'Dataset', 'Genome', 'Map', 'Linkage Group', 'Start (cM)', 'Stop (cM)', 'QTL Peak', 'Location', 'P value', 'LOD', 'R2', 'Population/GWAS panel', 'Maternal Parent', 'Paternal Parent', 'Citation')}
    nodes = [{'type': 'GWAS' if (q.get('Type') or '').upper() == 'GWAS' else 'QTL', 'id': qid, 'label': qid, 'attributes': attrs}]
    edges, absent = [], []
    if q.get('Trait Name'):
        edges.append(_edge(qid, 'associates_trait', 'trait:' + q['Trait Name'], 'gdr_qtl.Trait Name', 'GDR 2024',
                           semantic_status='association_not_causation', note='Trait Category=' + (q.get('Trait Category') or '')))
    else:
        absent.append({'relation': 'associates_trait', 'reason': '该记录无 Trait Name（源数据缺失）'})
    if q.get('Citation'):
        pub = 'citation:' + q['Citation'][:80]
        nodes.append({'type': 'Publication', 'id': pub, 'label': q['Citation'][:200]})
        edges.append(_edge(qid, 'cites', pub, 'gdr_qtl.Citation', 'GDR 2024', evidence_type='bibliographic'))
    else:
        absent.append({'relation': 'cites', 'reason': '该记录无 Citation 字段内容'})
    if q.get('Location'):
        edges.append(_edge(qid, 'located_at', 'location:' + q['Location'], 'gdr_qtl.Location', 'GDR 2024',
                           assembly=(q.get('Genome') or 'unknown'), semantic_status='coordinate_assertion'))
    return {'center': qid, 'type': nodes[0]['type'], 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, q


def _marker_entity(name):
    rows = run('SELECT * FROM gdr_marker WHERE "Marker Name"=? LIMIT 1', (name,))
    if not rows:
        return None, None
    m = rows[0]; mid = m['Marker Name']
    attrs = {k: m[k] for k in ('Marker Type', 'Organism', 'Map', 'Linkage Group', 'Landmark', 'Genome Position (Start)', 'Genome Position (Stop)', 'Genome', 'SNP Array')}
    nodes = [{'type': 'Marker', 'id': mid, 'label': mid, 'attributes': attrs}]
    edges, absent = [], []
    if m.get('Genome') and m.get('Landmark'):
        edges.append(_edge(mid, 'located_on_assembly', 'location:' + m['Landmark'] + ':' + str(m.get('Genome Position (Start)')),
                           'gdr_marker Genome/Landmark', 'GDDH13 v1.1', assembly='GDDH13', semantic_status='coordinate_assertion'))
    else:
        absent.append({'relation': 'located_on_assembly', 'reason': '该标记无基因组位置（Genome/Landmark 为空）'})
    if m.get('Publications'):
        pub = 'citation:' + m['Publications'][:80]
        nodes.append({'type': 'Publication', 'id': pub, 'label': m['Publications'][:200]})
        edges.append(_edge(mid, 'cites', pub, 'gdr_marker.Publications', 'GDR', evidence_type='bibliographic'))
    if m.get('SNP Array'):
        edges.append(_edge(mid, 'typed_by_array', 'array:' + m['SNP Array'], 'gdr_marker.SNP Array', 'GDR', evidence_type='platform'))
    return {'center': mid, 'type': 'Marker', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, m


def _accession_entity(acc):
    rows = []
    if ':' in acc:
        inst, num = acc.split(':', 1)
        rows = run('SELECT * FROM genesys_malus WHERE INSTCODE=? AND ACCENUMB=? LIMIT 1', (inst, num))
    if not rows:
        rows = run('SELECT * FROM genesys_malus WHERE ACCENUMB=? OR INSTCODE=? LIMIT 1', (acc, acc))
    if not rows:
        rows = run('SELECT * FROM genesys_malus WHERE ACCENAME=? LIMIT 1', (acc,))
    if not rows:
        return None, None
    a = rows[0]; aid = a['INSTCODE'] + ':' + a['ACCENUMB']
    attrs = {k: a[k] for k in ('INSTCODE', 'ACCENUMB', 'ACCENAME', 'GENUS', 'SPECIES', 'ORIGCTY', 'CROPNAME', 'SAMPSTAT', 'DOI')}
    nodes = [{'type': 'Accession', 'id': aid, 'label': a.get('ACCENAME') or aid, 'attributes': attrs}]
    edges = [_edge(aid, 'belongs_to_taxon', 'taxon:' + ((a.get('GENUS') or '') + ' ' + (a.get('SPECIES') or '')).strip(),
                   'genesys_malus GENUS/SPECIES', 'Genesys 2024', taxon=(a.get('GENUS') or '')),
             _edge(aid, 'held_by_institute', 'institute:' + a['INSTCODE'], 'genesys_malus.INSTCODE', 'Genesys 2024')]
    return {'center': aid, 'type': 'Accession', 'nodes': nodes, 'edges': edges, 'absent_relations': []}, a


def _cultivar_entity(name):
    rows = run('SELECT * FROM gdr_germplasm WHERE Name=? OR "Unique Name"=? LIMIT 1', (name, name))
    if not rows:
        return None, None
    g = rows[0]; gid = g.get('Unique Name') or g.get('Name')
    attrs = {k: g[k] for k in ('Name', 'Unique Name', 'Type', 'Organism', 'Accession', 'Institutional Name', 'Cultivar', 'Country', 'Citation')}
    nodes = [{'type': 'Cultivar', 'id': gid, 'label': g.get('Name') or gid, 'attributes': attrs}]
    edges, absent = [], []
    org = (g.get('Organism') or '').strip()
    if org:
        edges.append(_edge(gid, 'belongs_to_taxon', 'taxon:' + org, 'gdr_germplasm.Organism', 'GDR', taxon=org))
    else:
        absent.append({'relation': 'belongs_to_taxon', 'reason': '该种质无 Organism 字段'})
    if g.get('Institutional Name'):
        edges.append(_edge(gid, 'held_by_institute', 'institute:' + g['Institutional Name'], 'gdr_germplasm.Institutional Name', 'GDR'))
    if g.get('Citation'):
        pub = 'citation:' + g['Citation'][:80]
        nodes.append({'type': 'Publication', 'id': pub, 'label': g['Citation'][:200]})
        edges.append(_edge(gid, 'cites', pub, 'gdr_germplasm.Citation', 'GDR', evidence_type='bibliographic'))
    return {'center': gid, 'type': 'Cultivar', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, g


def _domain_entity(ipr):
    """InterPro 结构域实体：基因归属 + GO 注释。"""
    ipr = (ipr or '').replace('ipr:', '').strip()
    rows = run('SELECT name FROM gene_domain WHERE ipr=? LIMIT 1', (ipr,))
    if not rows:
        return None, None
    nodes = [{'type': 'Domain', 'id': 'ipr:' + ipr, 'label': rows[0].get('name') or ipr}]
    edges, absent = [], []
    genes = run('SELECT DISTINCT gene_id FROM gene_domain WHERE ipr=? ORDER BY gene_id LIMIT 50', (ipr,))
    for r in genes:
        nodes.append({'type': 'Gene', 'id': r['gene_id']})
        edges.append(_edge(r['gene_id'], 'has_domain', 'ipr:' + ipr, 'gene_domain', 'GDDH13 v1.1 / InterPro (GDR)',
                           semantic_status='annotation_not_function', evidence_type='interpro'))
    gos = run('SELECT go_id FROM ipr_go WHERE ipr=? ORDER BY go_id LIMIT 40', (ipr,))
    for g in gos:
        nodes.append({'type': 'GO_Term', 'id': g['go_id'], 'label': g['go_id']})
        edges.append(_edge('ipr:' + ipr, 'annotated_by_go', g['go_id'], 'ipr_go', 'InterPro2GO',
                           semantic_status='annotation_not_function', evidence_type='interpro_go'))
    if not genes:
        absent.append({'relation': 'has_domain', 'reason': '无基因携带该结构域'})
    return {'center': 'ipr:' + ipr, 'type': 'Domain', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, {'ipr': ipr}


def _pathway_entity(pw):
    """KEGG 通路实体：成员基因（pathway_membership）。"""
    pw = (pw or '').replace('pathway:', '').strip()
    rows = run('SELECT name FROM kegg_pathway WHERE id=? LIMIT 1', (pw,))
    if not rows:
        return None, None
    nodes = [{'type': 'Pathway', 'id': 'pathway:' + pw, 'label': rows[0].get('name') or pw}]
    edges, absent = [], []
    genes = run('SELECT DISTINCT gene_id FROM gene_kegg WHERE pathway_id=? ORDER BY gene_id LIMIT 50', (pw,))
    for r in genes:
        nodes.append({'type': 'Gene', 'id': r['gene_id']})
        edges.append(_edge(r['gene_id'], 'member_of_pathway', 'pathway:' + pw, 'gene_kegg', 'GDDH13 v1.1 / KEGG (GDR)',
                           semantic_status='pathway_membership', note='通路归属非因果'))
    if not genes:
        absent.append({'relation': 'member_of_pathway', 'reason': '本地无该通路的成员基因'})
    return {'center': 'pathway:' + pw, 'type': 'Pathway', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, {'id': pw, 'name': rows[0].get('name')}


def _trait_term_entity(co):
    """CO_370 标准性状术语实体：候选映射 + 源数据性状匹配（candidate 提示，非同义强配）。"""
    co = (co or '').strip()
    rows = run('SELECT * FROM trait_term WHERE co_id=? OR term=? LIMIT 1', (co, co))
    if not rows:
        return None, None
    t = rows[0]
    tid = t['co_id']
    nodes = [{'type': 'TraitTerm', 'id': tid, 'label': t['term'],
              'attributes': {k: t[k] for k in ('variable', 'unit', 'ontology', 'status')}}]
    edges, absent = [], []
    src = run('SELECT DISTINCT "Trait Name" AS tname, COUNT(*) AS n FROM gdr_qtl WHERE lower("Trait Name") LIKE ? GROUP BY "Trait Name" ORDER BY n DESC LIMIT 20',
              ('%' + t['term'].lower() + '%',))
    for r in src:
        edges.append(_edge(tid, 'candidate_matches_source_trait', 'trait:' + r['tname'],
                           'trait_term.term LIKE gdr_qtl.Trait Name', 'CO_370 ' + (t.get('ontology') or ''),
                           semantic_status='candidate_mapping', note='候选映射，须人工审；非同义强配；n_qtl=' + str(r['n'])))
    if not src:
        absent.append({'relation': 'candidate_matches_source_trait', 'reason': 'GDR 性状字段无文本包含匹配（可仍语义相关，待人工映射）'})
    return {'center': tid, 'type': 'TraitTerm', 'nodes': nodes, 'edges': edges, 'absent_relations': absent}, t


ENTITY_FUNCS = {'gene': _gene_entity, 'qtl': _qtl_entity, 'marker': _marker_entity,
                'accession': _accession_entity, 'cultivar': _cultivar_entity,
                'domain': _domain_entity, 'pathway': _pathway_entity, 'trait_term': _trait_term_entity}


def resolve_entity(q, limit=8):
    q = (q or '').strip()
    if not q:
        return []
    out = []
    # WP5-R R02 第 0 优先：统一别名层（中文/英文/别名 → 概念或方法）
    for a, mk in _alias_lookup(q):
        if a.get('type') == 'trait_concept':
            out.append({'type': 'trait', 'id': a.get('concept_id'), 'label': a.get('alias'),
                        'detail': ('%s · %s · 概念解析（%s）' % (a.get('en_label') or '', a.get('canonical_id') or '', mk)),
                        'score': 92, 'match_kind': mk,
                        'canonical_id': a.get('canonical_id'),
                        'boundary_note': a.get('boundary_note')})
        elif a.get('type') == 'breeding_method':
            out.append({'type': 'breeding_method', 'id': a.get('concept_id'), 'label': a.get('alias'),
                        'detail': ('%s · 育种方法（%s）' % (a.get('en_label') or '', mk)),
                        'score': 92, 'match_kind': mk,
                        'canonical_id': a.get('canonical_id'),
                        'boundary_note': a.get('boundary_note')})
    # WP5-R R02：系谱编号（Howard stock id，如 146_11_09）纳入统一解析
    for r in run('SELECT accession, maternal_parent, paternal_parent FROM pedigree WHERE accession=? LIMIT ?', (q, limit)):
        out.append({'type': 'accession', 'id': r['accession'], 'label': r['accession'],
                    'detail': '系谱编号（Howard 2021）· 非 Genesys 护照号', 'score': 88, 'match_kind': 'exact_match'})
    for r in run('SELECT gene_id, name, chr, start, end FROM gddh13_gene WHERE gene_id=? OR name=? LIMIT ?', (q, q, limit)):
        out.append({'type': 'gene', 'id': r['gene_id'], 'label': r.get('name') or r['gene_id'],
                    'detail': '%s:%s-%s' % (r.get('chr'), r.get('start'), r.get('end')), 'score': 100,
                    'match_kind': 'exact_match'})
    for r in run('SELECT "Marker Name" AS name, Landmark, "Genome Position (Start)" AS pos FROM gdr_marker WHERE "Marker Name"=? LIMIT ?', (q, limit)):
        out.append({'type': 'marker', 'id': r['name'], 'label': r['name'],
                    'detail': '%s:%s' % (r.get('Landmark'), r.get('pos')), 'score': 100,
                    'match_kind': 'exact_match'})
    for r in run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, Dataset FROM gdr_qtl WHERE "QTL/GWAS Label"=? LIMIT ?', (q, limit)):
        out.append({'type': 'qtl', 'id': r['id'], 'label': r['id'],
                    'detail': '%s · %s' % (r.get('trait'), r.get('Dataset')), 'score': 100,
                    'match_kind': 'exact_match'})
    for r in run('SELECT INSTCODE, ACCENUMB, ACCENAME FROM genesys_malus WHERE ACCENUMB=? LIMIT ?', (q, limit)):
        out.append({'type': 'accession', 'id': r['INSTCODE'] + ':' + r['ACCENUMB'],
                    'label': r.get('ACCENAME') or r['ACCENUMB'], 'detail': r['INSTCODE'], 'score': 100,
                    'match_kind': 'exact_match'})
    # 品种名检索：先精确（不区分大小写），不足再用前缀/包含模糊补位（R2 可用性修补）
    for r in run('SELECT INSTCODE, ACCENUMB, ACCENAME FROM genesys_malus WHERE lower(ACCENAME)=lower(?) LIMIT ?', (q, limit)):
        out.append({'type': 'accession', 'id': r['INSTCODE'] + ':' + r['ACCENUMB'],
                    'label': r.get('ACCENAME') or r['ACCENUMB'], 'detail': r['INSTCODE'] + ' · 品种名精确', 'score': 95,
                    'match_kind': 'exact_match'})
    _have = len(out)
    if _have < limit:
        for r in run('SELECT INSTCODE, ACCENUMB, ACCENAME FROM genesys_malus WHERE ACCENAME LIKE ? LIMIT ?', ('%' + q + '%', max(1, limit - _have))):
            out.append({'type': 'accession', 'id': r['INSTCODE'] + ':' + r['ACCENUMB'],
                        'label': r.get('ACCENAME') or r['ACCENUMB'], 'detail': r['INSTCODE'] + ' · 品种名模糊', 'score': 80,
                        'match_kind': 'fuzzy_match'})
    for r in run('SELECT DISTINCT "Trait Name" AS t FROM gdr_qtl WHERE lower("Trait Name")=lower(?) LIMIT ?', (q, limit)):
        if r.get('t'):
            out.append({'type': 'trait', 'id': r['t'], 'label': r['t'], 'detail': '源性状术语', 'score': 90,
                        'match_kind': 'exact_match'})
    qq = q.replace('ipr:', '').replace('pathway:', '')
    for r in run('SELECT DISTINCT ipr FROM gene_domain WHERE ipr=? OR ipr LIKE ? LIMIT ?', (qq.upper(), '%' + qq.upper() + '%', limit)):
        out.append({'type': 'domain', 'id': 'ipr:' + r['ipr'], 'label': r['ipr'], 'detail': 'InterPro 结构域', 'score': 85,
                    'match_kind': 'exact_match' if r['ipr'] == qq.upper() else 'fuzzy_match'})
    for r in run('SELECT id, name FROM kegg_pathway WHERE id=? OR lower(name) LIKE lower(?) LIMIT ?', (qq, '%' + qq + '%', limit)):
        out.append({'type': 'pathway', 'id': 'pathway:' + r['id'], 'label': r.get('name') or r['id'], 'detail': 'KEGG 通路', 'score': 85,
                    'match_kind': 'exact_match' if r['id'] == qq else 'fuzzy_match'})
    for r in run('SELECT co_id, term, status FROM trait_term WHERE co_id=? OR lower(term) LIKE lower(?) LIMIT ?', (q, '%' + q + '%', limit)):
        out.append({'type': 'trait_term', 'id': r['co_id'], 'label': r['term'], 'detail': 'CO_370 标准术语（' + (r.get('status') or '') + '）', 'score': 85,
                    'match_kind': 'exact_match' if r['co_id'] == q else 'fuzzy_match'})
    if len(out) < limit:
        for r in run('SELECT gene_id, name FROM gddh13_gene WHERE gene_id LIKE ? OR name LIKE ? LIMIT ?', ('%' + q + '%', '%' + q + '%', max(1, limit - len(out)))):
            out.append({'type': 'gene', 'id': r['gene_id'], 'label': r.get('name') or r['gene_id'], 'detail': '模糊匹配', 'score': 50,
                        'match_kind': 'fuzzy_match'})
    seen, uniq = set(), []
    for c in out:
        k = (c['type'], c['id'])
        if k in seen: continue
        seen.add(k); uniq.append(c)
    return uniq[:limit]


def _concept_terms(key):
    """mappings.json 中概念键 → 映射行列表；键不存在返回 None。结果带缓存（文件 mtime 失效）。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mappings.json')
    try:
        mt = os.path.getmtime(path)
        cache = getattr(_concept_terms, '_cache', None)
        if cache and cache[0] == mt:
            data = cache[1]
        else:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            _concept_terms._cache = (mt, data)
        rows = [r for r in (data.get('mappings') or []) if r.get('concept') == key]
        return rows if rows else None
    except Exception:
        return None


def _concept_termset(key):
    """R2_01 统一概念展开口径：qtl / aggregate / trait_overview / relations(trait)
    四个端点共用同一术语集合判定与同一精确匹配口径，保证同一概念的计数可直接比较。
    排除规则（全部一致）：
      - review_status=='rejected' 或 mapping_type=='REJECTED' → 拒绝；
      - review_status 缺失时按 mapping_type 兼容判定；
      - anatomical_scope ∈ leaf/shoot/root/seed/non_fruit → 组织范围外排除。
    返回 (included_rows, excluded_rows, terms_lower) ；概念键不存在返回 None。"""
    rows = _concept_terms(key)
    if rows is None:
        return None

    def _rej(r):
        if r.get('review_status') is not None:
            return r.get('review_status') == 'rejected' or (r.get('mapping_type') or '').upper() == 'REJECTED'
        return (r.get('mapping_type') or '').upper() == 'REJECTED'

    TISSUE_SCOPES = ('leaf', 'shoot', 'root', 'seed', 'non_fruit')
    included, excluded, terms, seen = [], [], [], set()
    for r in rows:
        if _rej(r):
            excluded.append(r)
        elif (r.get('anatomical_scope') or '').lower() in TISSUE_SCOPES:
            excluded.append(r)
        else:
            included.append(r)
            t = (r.get('raw_term') or '').strip().lower()
            if t and t not in seen:
                seen.add(t)
                terms.append(t)
    return included, excluded, terms


def _concept_stats(terms):
    """R2_01：概念术语集合的规范计数（exact IN，四个端点共用的头条数字）。
    同时给出 LIKE 扩展口径的数字与多出的源术语名，用于口径透明，不参与头条计数。"""
    if not terms:
        return {'n_exact_union': 0, 'n_like_union': 0, 'like_extension_trait_names': []}
    db = connect()
    ph = ','.join('?' * len(terms))
    low = tuple(terms)
    n_exact = db.execute('SELECT COUNT(*) n FROM gdr_qtl WHERE lower("Trait Name") IN (' + ph + ')', low).fetchone()['n']
    likes = ' OR '.join(['lower("Trait Name") LIKE ?'] * len(terms))
    largs = ['%' + t + '%' for t in low]
    n_like = db.execute('SELECT COUNT(*) n FROM gdr_qtl WHERE ' + likes, largs).fetchone()['n']
    extra = [r[0] for r in db.execute('SELECT DISTINCT "Trait Name" t FROM gdr_qtl WHERE ' + likes +
                                      ' AND lower("Trait Name") NOT IN (' + ph + ')', largs + list(low)).fetchall()]
    return {'n_exact_union': n_exact, 'n_like_union': n_like, 'like_extension_trait_names': sorted(extra)}


def _parse_loc(s):
    """'Chr16:3186825..3186825' -> ('Chr16', 3186825, 3186825); tolerant of -, : separators."""
    try:
        t = (s or '').strip()
        if ':' not in t:
            return None
        chr_, rest = t.split(':', 1)
        rest = rest.replace('..', '-')
        parts = [p for p in rest.replace(':', '-').split('-') if p.strip()]
        if not parts:
            return None
        a = int(float(parts[0]))
        b = int(float(parts[-1]))
        return (chr_, min(a, b), max(a, b))
    except Exception:
        return None


def _qtl_overlaps_gene(chr, start, end, limit=10):
    rows = run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, "Location" AS loc, "Dataset" AS ds, Citation AS cit FROM gdr_qtl WHERE Genome=? AND Location LIKE ? LIMIT 4000',
               (ASSEMBLY, (chr or '') + ':%'))
    out = []
    seen = set()
    for r in rows:
        p = _parse_loc(r['loc'])
        if not p:
            continue
        _, a, b = p
        if b < start or a > end:
            continue
        if r['id'] in seen:
            continue
        seen.add(r['id'])
        out.append(r)
        if len(out) >= limit:
            break
    return out


def _qtl_near_gene(chr, start, end, window_bp=2000000, limit=10):
    """R2_03 邻近≠重叠：返回同染色体上与基因区间不重叠、但距离 ≤ window_bp 的 QTL，
    带显式 distance_bp（区间间距，bp）。邻近仅表示基因组位置接近，不构成定位候选证据。"""
    rows = run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, "Location" AS loc, "Dataset" AS ds, Citation AS cit FROM gdr_qtl WHERE Genome=? AND Location LIKE ? LIMIT 4000',
               (ASSEMBLY, (chr or '') + ':%'))
    out = []
    seen = set()
    for r in rows:
        p = _parse_loc(r['loc'])
        if not p:
            continue
        _, a, b = p
        if b < start or a > end:
            dist = (start - b) if b < start else (a - end)
            if dist > window_bp:
                continue
            r['distance_bp'] = dist
        else:
            continue  # 重叠的由 overlaps 谓词负责，不在 near 中重复
        if r['id'] in seen:
            continue
        seen.add(r['id'])
        out.append(r)
    out.sort(key=lambda x: x['distance_bp'])
    return out[:limit]


def _genes_near_interval(chr_, s, e, window_bp=2000000, limit=20):
    """R2_03 邻近≠重叠（QTL 侧）：同染色体上与 QTL 区间不重叠、距离 ≤ window_bp 的基因，
    带显式 distance_bp。邻近不构成定位候选证据。"""
    rows = run('SELECT gene_id, name, start, end FROM gddh13_gene WHERE chr=? LIMIT 20000', (chr_,))
    out = []
    for g in rows:
        gs, ge = int(g['start']), int(g['end'])
        if ge < s or gs > e:
            dist = (s - ge) if ge < s else (gs - e)
            if dist <= window_bp:
                out.append({'gene_id': g['gene_id'], 'name': g['name'], 'distance_bp': dist})
    out.sort(key=lambda x: x['distance_bp'])
    return out[:limit]


def _trait_stats(terms, limit=50):
    out = []
    for t in terms:
        t = t.strip()
        if not t:
            continue
        rows = run('SELECT COUNT(*) AS n, COUNT(DISTINCT Dataset) AS ds, GROUP_CONCAT(DISTINCT Organism) AS orgs FROM gdr_qtl WHERE lower("Trait Name")=?', (t.lower(),))
        r = rows[0] if rows else {}
        out.append({'trait': t, 'n_records': r.get('n', 0), 'n_datasets': r.get('ds', 0), 'organisms': r.get('orgs') or ''})
        if len(out) >= limit:
            break
    return out


def _markers_overlapping(chr, start, end, limit=10):
    rows = run('SELECT "Unique Name" AS id, "Marker Name" AS name, "Genome Position (Start)" AS s, "Genome Position (Stop)" AS e FROM gdr_marker WHERE Genome=? AND Landmark=? LIMIT 4000',
               (ASSEMBLY, chr))
    out = []
    for r in rows:
        try:
            a = int(float(r['s'])); b = int(float(r['e']))
        except Exception:
            continue
        if b < start or a > end:
            continue
        out.append(r)
        if len(out) >= limit:
            break
    return out


def _region_candidates(chr_, start, end, keywords, limit=50):
    kws = [k.strip().lower() for k in (keywords or []) if k.strip()]
    genes = run('SELECT gene_id, name, chr, start, end FROM gddh13_gene WHERE chr=? AND end>=? AND start<=? ORDER BY start LIMIT 300', (chr_, start, end))
    qtl_rows = run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, "Location" AS loc, "Dataset" AS ds, Citation AS cit FROM gdr_qtl WHERE Genome=? AND Location LIKE ? LIMIT 4000', (ASSEMBLY, (chr_ or '') + ':%'))
    qtls = []
    for r in qtl_rows:
        p = _parse_loc(r['loc'])
        if p:
            qtls.append((r, p[1], p[2]))
    mk_rows = run('SELECT "Unique Name" AS id, "Marker Name" AS name, "Genome Position (Start)" AS s, "Genome Position (Stop)" AS e FROM gdr_marker WHERE Genome=? AND Landmark=? LIMIT 4000', (ASSEMBLY, chr_))
    markers = []
    for r in mk_rows:
        try:
            markers.append((r, int(float(r['s'])), int(float(r['e']))))
        except Exception:
            pass
    center = (start + end) / 2.0
    half = max(1.0, (end - start) / 2.0)
    # v2.3: bulk-prefetch functional evidence (one pass per region, not per gene)
    gids = [g['gene_id'] for g in genes]
    dom_ct, go_ct, pw_ct, tx_ct = {}, {}, {}, {}
    if gids:
        ph = ','.join('?' * len(gids))
        for r in run('SELECT gene_id, COUNT(DISTINCT ipr) AS n FROM gene_domain WHERE gene_id IN (%s) GROUP BY gene_id' % ph, tuple(gids)):
            dom_ct[r['gene_id']] = r['n']
        for r in run('SELECT d.gene_id AS gid, COUNT(DISTINCT g.go_id) AS n FROM gene_domain d JOIN ipr_go g ON g.ipr=d.ipr WHERE d.gene_id IN (%s) GROUP BY d.gene_id' % ph, tuple(gids)):
            go_ct[r['gid']] = r['n']
        for r in run('SELECT gene_id, COUNT(DISTINCT pathway_id) AS n FROM gene_kegg WHERE pathway_id IS NOT NULL AND gene_id IN (%s) GROUP BY gene_id' % ph, tuple(gids)):
            pw_ct[r['gene_id']] = r['n']
        for r in run('SELECT gene_id, COUNT(*) AS n FROM transcript_structure WHERE gene_id IN (%s) GROUP BY gene_id' % ph, tuple(gids)):
            tx_ct[r['gene_id']] = r['n']
    out = []
    for g in genes:
        try:
            gs = int(g['start']); ge = int(g['end'])
        except Exception:
            continue
        gf = [(r, a, b) for (r, a, b) in qtls if not (b < gs or a > ge)]
        gm = [(r, a, b) for (r, a, b) in markers if not (b < gs or a > ge)]
        ann = run('SELECT symbol, description, evalue FROM gene_annot WHERE gene_id=? LIMIT 1', (g['gene_id'],))
        ann = ann[0] if ann else None
        kw_hits = 0
        matched = []
        for (r, a, b) in gf:
            t = (r.get('trait') or '').lower()
            if kws and any(k in t for k in kws):
                kw_hits += 1
                matched.append(r.get('trait'))
        if ann and kws and any(k in (ann.get('description') or '').lower() for k in kws):
            kw_hits += 1
            matched.append('annotation:' + (ann.get('symbol') or ''))
        gid = g['gene_id']
        parts = {
            'evidence_qtl': min(len(gf), 5) * 1.0,
            'evidence_marker': min(len(gm), 5) * 0.2,
            'annotation': 1.0 if ann else 0.0,
            'keyword': min(kw_hits, 3) * 1.5,
            'evidence_go': round(min(go_ct.get(gid, 0), 4) * 0.25, 3),
            'evidence_pathway': round(min(pw_ct.get(gid, 0), 2) * 0.5, 3),
            'evidence_structure': 0.2 if tx_ct.get(gid) else 0.0,
            'distance': round(max(0.0, 1.0 - abs(((gs + ge) / 2.0) - center) / half), 3),
        }
        out.append({
            'gene_id': gid, 'chr': g['chr'], 'start': gs, 'end': ge,
            'symbol': (ann or {}).get('symbol'), 'description': (ann or {}).get('description'),
            'score': round(sum(parts.values()), 3), 'score_parts': parts,
            'n_qtl': len(gf), 'n_marker': len(gm),
            'n_domain': dom_ct.get(gid, 0), 'n_go': go_ct.get(gid, 0), 'n_pathway': pw_ct.get(gid, 0),
            'matched_traits': matched,
            'traits': [{'label': r['id'], 'trait': r.get('trait'), 'dataset': r.get('ds')} for (r, a, b) in gf],
        })
    out.sort(key=lambda x: -x['score'])
    return out[:limit]


def _merge_graphs(center, parts, node_cap=300, edge_cap=500):
    """把多个 {nodes, edges} 子图合并成一张去重后的节点/边集合（gene_network 用）。"""
    nodes, node_seen = [], set()
    edges, edge_seen = [], set()
    for part in parts:
        for n in part.get('nodes', []):
            if n.get('id') in node_seen:
                continue
            node_seen.add(n.get('id'))
            if len(nodes) >= node_cap:
                continue
            nodes.append(n)
        for e in part.get('edges', []):
            key = (e.get('subject_id'), e.get('predicate'), e.get('object_id'))
            if key in edge_seen:
                continue
            edge_seen.add(key)
            if len(edges) >= edge_cap:
                continue
            edges.append(e)
    truncated = len(node_seen) > len(nodes) or len(edge_seen) > len(edges)
    return nodes, edges, truncated


def _gene_network(gene_id, keywords, hop_qtl=12, hop_path=20):
    """基因中心合并子图：1 跳实体图 + 2 跳 QTL→性状→文献路径，合成一张 nodes/edges。"""
    graph, g = _gene_entity(gene_id)
    if graph is None:
        return None
    pr = _paths_for_gene(gene_id, keywords, hop_path)
    parts = [graph] + [p for p in (pr or {}).get('paths', [])]
    # QTL/GWAS 节点补属性（来自 2 跳路径的边沿用 paths 里的语义标注）
    nodes, edges, truncated = _merge_graphs(graph['center'], parts)
    by_pred, by_status = {}, {}
    for e in edges:
        by_pred[e['predicate']] = by_pred.get(e['predicate'], 0) + 1
        by_status[e['semantic_status']] = by_status.get(e['semantic_status'], 0) + 1
    return {'center': graph['center'], 'nodes': nodes, 'edges': edges,
            'stats': {'n_nodes': len(nodes), 'n_edges': len(edges),
                      'by_predicate': by_pred, 'by_semantic_status': by_status},
            'truncated': truncated,
            'absent_relations': graph['absent_relations']}


def _rel_contract(subject_id, subject_type, predicate, object_id, object_type, source,
                  source_version, evidence_type, generation_method, semantic_status,
                  source_record_ids=None, taxon=None, assembly=None, publication_id=None,
                  score=None, confidence=None, confidence_basis=None, qualifiers=None,
                  confidence_profile=None):
    """v3.0 WP2 统一关系契约（Biolink 式）。一条边 = 一条可解释的科学关系。
    前端 edge_click、Agent 工具、动态图谱共用此结构；禁止把推断画成事实的语义在 semantic_status 显式声明。
    WP5-R R06：confidence_profile 承载拆分置信（身份映射/同源推断/功能迁移），与单一 confidence 互斥优先。"""
    import hashlib
    rid_src = '|'.join([subject_id or '', predicate, object_id or '', source])
    rid = 'rel_' + hashlib.sha1(rid_src.encode('utf-8')).hexdigest()[:12]
    d = {'relationship_id': rid,
         'subject_id': subject_id, 'subject_type': subject_type,
         'predicate': predicate,
         'object_id': object_id, 'object_type': object_type,
         'source': source, 'source_version': source_version,
         'evidence_type': evidence_type, 'generation_method': generation_method,
         'semantic_status': semantic_status}
    if source_record_ids: d['source_record_ids'] = source_record_ids
    if taxon: d['taxon'] = taxon
    if assembly: d['assembly'] = assembly
    if publication_id: d['publication_id'] = publication_id
    if score is not None: d['score'] = score
    if confidence_profile:
        d['confidence_profile'] = confidence_profile
    elif confidence:
        d['confidence'] = confidence
    if confidence_basis: d['confidence_basis'] = confidence_basis
    if qualifiers: d['qualifiers'] = qualifiers
    return d


def _bridge_confidence(gene_id):
    """v3.0 WP0-a 处置：坐标桥三级置信。>=500bp 高；100-499 中；<100 低。
    WP5-R R06 注意：此置信仅描述"基因身份映射"，不得用作同源推断或功能迁移的置信度。"""
    r = run('SELECT overlap_bp, n_candidates FROM ensembl_bridge WHERE gene_id=? LIMIT 1', (gene_id,))
    if not r:
        return None, 'no_bridge'
    ob = r[0]['overlap_bp'] or 0
    if ob >= 500: return 'high', 'overlap_%dbp' % ob
    if ob >= 100: return 'medium', 'overlap_%dbp' % ob
    return 'low', 'overlap_%dbp_tiny' % ob


def _confidence_profile(gene_id, provider_score=None, orthology_type=None):
    """WP5-R R06：同源边置信度三拆——身份映射 / 同源推断 / 功能迁移分别评估，
    禁止以重叠碱基数单独认定高置信同源或功能等价。"""
    r = run('SELECT overlap_bp, n_candidates FROM ensembl_bridge WHERE gene_id=? LIMIT 1', (gene_id,))
    if r:
        ob = r[0]['overlap_bp'] or 0
        ident = {'status': 'evaluated', 'method': 'coordinate_overlap',
                 'overlap_bp': ob,
                 'reciprocal_overlap': None,
                 'strand_compatibility': 'not_evaluated',
                 'mapping_cardinality': ('one_to_one' if (r[0]['n_candidates'] or 0) <= 1 else 'one_to_many_ambiguous'),
                 'ambiguity_status': 'unambiguous' if (r[0]['n_candidates'] or 0) <= 1 else 'ambiguous'}
    else:
        ident = {'status': 'unresolved', 'method': None,
                 'note': '无坐标桥记录；苹果基因模型身份未独立验证'}
    orth = {'provider': 'EnsemblPlants Compara', 'provider_confidence': provider_score,
            'orthology_type': orthology_type or 'unspecified',
            'basis': 'preserve_original_provider_assignment'}
    return {'identity_mapping': ident,
            'orthology_inference': orth,
            'functional_transfer': {'status': 'not_established_by_orthology_alone',
                                    'note': '同源≠同功能；功能等价需实验证据'}}


DERIVED_DIR = os.path.join(os.path.dirname(DB), 'derived')


def _derived_scan(file_name, match_fn, limit):
    """扫描 derived jsonl（全文索引/命题候选）；文件未构建返回 None。"""
    path = os.path.join(DERIVED_DIR, file_name)
    if not os.path.exists(path):
        return None
    out = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if match_fn(rec):
                out.append(rec)
                if len(out) >= limit:
                    break
    return out


def op_fulltext_search(req):
    """WP5-R R07 本地全文检索：段落级定位（locator/section/species/content_hash）。"""
    q = (req.get('q') or '').strip().lower()
    pmcid_f = (req.get('pmcid') or '').strip()
    limit = min(int(req.get('limit') or 20), 100)
    if not q:
        return {'ok': False, 'error': 'missing q'}
    rows = _derived_scan('fulltext_index.jsonl',
                         lambda r: (q in (r.get('preview') or '').lower()) and
                                   (not pmcid_f or r.get('pmcid') == pmcid_f), limit)
    if rows is None:
        return {'ok': False, 'error': 'fulltext index not built; run etl/build_fulltext_index.py'}
    return {'ok': True, 'op': 'fulltext_search', 'status': 'OK', 'rows': rows, 'total': len(rows),
            'index_manifest': _read_json(os.path.join(DERIVED_DIR, 'fulltext_index.manifest.json')),
            'warnings': ['全文来自 Europe PMC OA（合法访问）；content_sha256 可校验来源同一性；'
                         '段落级定位非实验结论。']}


def op_claims(req):
    """WP5-R R07 科学命题候选：句级实验观察（functional_test/expression/association），
    含物种与 entailment 边界；不自动升级为权威结论。"""
    q = (req.get('q') or '').strip()
    ctype = (req.get('claim_type') or '').strip()
    species = (req.get('species') or '').strip().lower()
    limit = min(int(req.get('limit') or 20), 100)
    if not q:
        return {'ok': False, 'error': 'missing q (gene symbol or keyword)'}
    ql = q.lower()

    def match(r):
        if ctype and r.get('claim_type') != ctype:
            return False
        if species and not any(species in (s or '').lower() for s in (r.get('species_detected') or [])):
            return False
        if q.upper() in (r.get('gene_mentions') or []):
            return True
        return ql in (r.get('sentence') or '').lower()

    rows = _derived_scan('claims.jsonl', match, limit)
    if rows is None:
        return {'ok': False, 'error': 'claims file not built; run etl/build_fulltext_index.py'}
    # R2_08：附审核状态（candidate / approved / rejected），候选与已验显式区分
    reviews = _claim_reviews()
    for r in rows:
        v = reviews.get(_claim_key(r))
        r['review_status'] = (v or {}).get('review_status') or 'candidate'
        r['claim_key'] = _claim_key(r)
    return {'ok': True, 'op': 'claims', 'status': 'OK', 'rows': rows, 'total': len(rows),
            'review_stats': {s: sum(1 for r in rows if r['review_status'] == s)
                             for s in ('candidate', 'approved', 'rejected')},
            'warnings': ['claim 为句级实验观察候选：支持引用该句所述结果；claim_taxon 见 R2_05 五字段；'
                         '跨物种推广需独立证据；不自动升级为权威结论；审核经 claim_review 端点（release_gate）。']}


CLAIM_REVIEW_PATH = os.path.join(DERIVED_DIR, 'claims_review.json')


def _claim_key(rec):
    """命题身份 = 内容哈希 + 句首 80 字符（去空白），deduplicate_by_scientific_claim_identity。"""
    s = re.sub(r'\s+', ' ', (rec.get('sentence') or ''))[:80]
    return (rec.get('content_sha256') or '') + ':' + s


def _claim_reviews():
    return _read_json(CLAIM_REVIEW_PATH) or {}


def op_claim_review(req):
    """R2_08 命题审核门：科研→图谱候选循环的 release_gate。
    GET：查某命题/全部审核状态；POST（action=approve|reject）：写审核结论。
    automatic_promotion=false：approved 也只是 verified_candidate，进权威图谱仍需 release_policy。"""
    action = (req.get('action') or '').strip()
    if action in ('approve', 'reject'):
        key = (req.get('key') or '').strip()
        reviewer = (req.get('reviewer') or 'anonymous').strip()
        note = (req.get('note') or '').strip()
        if not key:
            return {'ok': False, 'error': 'missing key (content_sha256:sentence_prefix80)'}
        reviews = _claim_reviews()
        reviews[key] = {'review_status': 'approved' if action == 'approve' else 'rejected',
                        'reviewer': reviewer, 'note': note,
                        'reviewed_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
        with open(CLAIM_REVIEW_PATH, 'w', encoding='utf-8') as f:
            json.dump(reviews, f, ensure_ascii=False, indent=1)
        return {'ok': True, 'op': 'claim_review', 'action': action, 'key': key,
                'n_reviews': len(reviews),
                'warnings': ['release_gate：审核写盘即时生效（derived 文件，非权威库）；'
                             'approved=verified_candidate，不自动写入权威图谱（automatic_promotion=false）。']}
    # 查询模式
    reviews = _claim_reviews()
    key = (req.get('key') or '').strip()
    if key:
        return {'ok': True, 'op': 'claim_review', 'review': reviews.get(key),
                'known_keys': len(reviews)}
    status = (req.get('status') or '').strip()
    out = {k: v for k, v in reviews.items() if not status or v.get('review_status') == status}
    return {'ok': True, 'op': 'claim_review', 'total': len(out),
            'by_status': {s: sum(1 for v in reviews.values() if v.get('review_status') == s)
                          for s in ('approved', 'rejected')},
            'rows': [{'key': k, **v} for k, v in list(out.items())[:min(int(req.get('limit') or 50), 200)]]}


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


# R2_02 已发表符号身份登记：只收「文献确证但我们库内无坐标桥」的符号。
# 状态必须为 resolved（有 GDDH13 坐标依据）或 unresolved（不硬连）。
# basis 必须写明证据来源；无任何依据的同名基因不得登记为 resolved。
PUBLISHED_SYMBOL_IDENTITIES = {
    'Ma1': {'status': 'unresolved',
            'symbol': 'Ma1',
            'published_role': '苹果酸含量主效位点（Bai et al.；2024 年 cMa1 过表达功能验证 PMID:38514904）',
            'gddh13_gene_id': None,
            'basis': '本地库 gene_annot 无 Ma1 符号行；literature_edge/claims 中 Ma1 命题未挂任何 MD 基因号；'
                     '文献中 Ma1 定位区间与 GDDH13 基因模型的对应关系未在库内登记',
            'action': '不得把 Ma1 等同于任何 MD 基因；如需桥接须先做符号→坐标→基因模型的三级核验并留证',
            'references': ['PMID:38514904']},
}


def op_relations(req):
    """统一科学关系服务：给定实体，返回规范关系契约列表。谓词表见 v3.0_spec.yaml relation_service.predicates。"""
    etype = (req.get('type') or '').strip()
    eid = (req.get('id') or '').strip()
    pred_filter = (req.get('predicate') or '').strip()
    limit = min(int(req.get('limit') or 60), 200)
    if not eid:
        return {'ok': False, 'error': 'missing id', 'applied_filters': {'type': etype, 'id': eid}}
    edges, absent = [], []
    def emit(e):
        if pred_filter and e['predicate'] != pred_filter: return
        if len(edges) < limit: edges.append(e)
    APPLE_TAXON = 'Malus x domestica'

    if etype == 'gene':
        rows = run('SELECT * FROM gddh13_gene WHERE gene_id=? OR name=? LIMIT 1', (eid, eid))
        if not rows:
            # R2_02：已发表符号按登记身份如实响应， unresolved 不硬连
            sym = PUBLISHED_SYMBOL_IDENTITIES.get(eid)
            if sym:
                return {'ok': False, 'error': 'gene symbol not resolved to GDDH13: ' + eid,
                        'identity': sym, 'applied_filters': {'id': eid},
                        'warnings': ['identity_unresolved：' + sym['basis']]}
            return {'ok': False, 'error': 'gene not found: ' + eid, 'applied_filters': {'id': eid}}
        g = rows[0]; gid = g['gene_id']
        subject = {'id': gid, 'type': 'Gene', 'label': g.get('name') or gid}
        if g.get('chr'):
            emit(_rel_contract(gid, 'Gene', 'located_on', 'chr:%s:%s-%s' % (g['chr'], g['start'], g['end']), 'GenomicRegion',
                               'gddh13_gene', 'GDDH13 v1.1', 'gene_model', 'database_import', 'asserted',
                               taxon=APPLE_TAXON, assembly='GDDH13 v1.1', source_record_ids=[gid]))
        for t in run('SELECT mrna_id FROM gddh13_mrna WHERE gene_id=? ORDER BY mrna_id LIMIT 30', (gid,)):
            emit(_rel_contract(gid, 'Gene', 'has_transcript', t['mrna_id'], 'Transcript',
                               'gddh13_mrna', 'GDDH13 v1.1', 'gene_model', 'database_import', 'asserted',
                               taxon=APPLE_TAXON, assembly='GDDH13 v1.1'))
        for d in run('SELECT ipr, MIN(name) AS name FROM gene_domain WHERE gene_id=? GROUP BY ipr ORDER BY ipr LIMIT 40', (gid,)):
            emit(_rel_contract(gid, 'Gene', 'has_domain', 'ipr:' + d['ipr'], 'Domain',
                               'gene_domain', 'GDDH13 v1.1 / InterPro (GDR)', 'protein_family_annotation', 'database_import',
                               'annotation_not_function', taxon=APPLE_TAXON))
        for go in run('SELECT DISTINCT g.go_id FROM gene_domain d JOIN ipr_go g ON g.ipr=d.ipr WHERE d.gene_id=? ORDER BY g.go_id LIMIT 40', (gid,)):
            emit(_rel_contract(gid, 'Gene', 'annotated_to', go['go_id'], 'GOTerm',
                               'gene_domain ∩ ipr_go', 'InterPro2GO', 'go_annotation', 'computational_inference',
                               'annotation_not_function', taxon=APPLE_TAXON,
                               confidence='medium', confidence_basis='interpro2go_projection_not_curated_go'))
        for pw in run('SELECT DISTINCT k.pathway_id, p.name FROM gene_kegg k LEFT JOIN kegg_pathway p ON p.id=k.pathway_id WHERE k.gene_id=? AND k.pathway_id IS NOT NULL ORDER BY k.pathway_id LIMIT 30', (gid,)):
            emit(_rel_contract(gid, 'Gene', 'participates_in', 'pathway:' + pw['pathway_id'], 'Pathway',
                               'gene_kegg', 'GDDH13 v1.1 / KEGG (GDR)', 'pathway_membership', 'database_import',
                               'pathway_membership_not_causal', taxon=APPLE_TAXON))
        for o in run('SELECT species, ortholog_id, type, score, source_version FROM ortholog WHERE gene_id=? ORDER BY score DESC LIMIT 30', (gid,)):
            if not o['ortholog_id']: continue
            # R06：同源边不再用单一 confidence 字段；三拆为 identity/orthology/functional_transfer
            prof = _confidence_profile(gid, provider_score=o.get('score'), orthology_type=o.get('type'))
            emit(_rel_contract(gid, 'Gene', 'ortholog_of', 'ortholog:' + o['ortholog_id'], 'Gene',
                               'ortholog (Ensembl Plants Compara)', o.get('source_version') or 'EnsemblPlants rel63',
                               'orthology', 'database_import_via_coordinate_bridge', 'orthology_not_identity',
                               taxon=APPLE_TAXON, score=o.get('score'),
                               confidence_profile=prof,
                               qualifiers={'ortholog_species': o['species'], 'orthology_type': o.get('type')}))
        for p in run('SELECT gene_a, gene_b, combined_score, experimental, textmining, source_version FROM protein_interaction WHERE gene_a=? OR gene_b=? ORDER BY combined_score DESC LIMIT 40', (gid, gid)):
            partner = p['gene_b'] if p['gene_a'] == gid else p['gene_a']
            transferred = 'transferred' in (p.get('source_version') or '')
            cs = p.get('combined_score')
            tier = 'high' if (cs or 0) >= 700 else ('medium' if (cs or 0) >= 400 else 'low')
            if transferred:
                gm, conf, basis = 'computational_transfer', 'low', 'arabidopsis_ortholog_transfer_not_apple_evidence'
            else:
                gm, conf, basis = 'database_import', tier, 'string_combined_score_%s_no_channel_decomposition' % cs
            emit(_rel_contract(gid, 'GeneProduct', 'functionally_associated_with', partner, 'GeneProduct',
                               'protein_interaction (STRING)', p.get('source_version') or 'STRING', 'functional_association', gm,
                               'interaction_transferred_by_orthology' if transferred else 'functional_association_not_physical_interaction',
                               taxon=APPLE_TAXON, score=cs, confidence=conf, confidence_basis=basis))
        an = run('SELECT symbol FROM gene_annot WHERE gene_id=? LIMIT 1', (gid,))
        sym = an[0]['symbol'] if an else None
        lit_args = (gid, sym) if sym else (gid, gid)
        seen_lit = set()
        for li in run('SELECT trait_term, pmid, sentence, score FROM literature_edge WHERE gene_id=? OR gene_id=? ORDER BY score DESC LIMIT 30', lit_args):
            key = (li['trait_term'], li['pmid'])
            if key in seen_lit: continue
            seen_lit.add(key)
            emit(_rel_contract(gid, 'Gene', 'mentioned_in', 'trait:' + li['trait_term'], 'Trait',
                               'literature_edge (Europe PMC)', 'europepmc-abstract', 'literature_cooccurrence', 'literature_cooccurrence_l0',
                               'cooccurrence_not_claim', publication_id=li['pmid'], score=li.get('score'),
                               confidence='lead_only', confidence_basis='L0_discovery_not_functional_evidence'))
        if g.get('chr') and g.get('start') is not None:
            for r in _qtl_overlaps_gene(g['chr'], int(g['start']), int(g['end']), 15):
                emit(_rel_contract(gid, 'Gene', 'overlaps_interval', r['id'], 'QTL',
                                   'gdr_qtl.Location ∩ gddh13_gene', 'GDDH13 v1.1', 'positional_overlap', 'deterministic_interval_overlap',
                                   'candidate_interval_overlap_not_causal', taxon=APPLE_TAXON, assembly='GDDH13 v1.1',
                                   source_record_ids=[r['id']], qualifiers={'trait': r.get('trait'), 'dataset': r.get('ds')}))
            # R2_03：邻近区间，显式 distance_bp；proximity 不构成证据
            for r in _qtl_near_gene(g['chr'], int(g['start']), int(g['end']), 2000000, 10):
                emit(_rel_contract(gid, 'Gene', 'near_interval', r['id'], 'QTL',
                                   'gdr_qtl.Location ~ gddh13_gene (window 2Mb)', 'GDDH13 v1.1', 'genomic_proximity', 'deterministic_window_scan',
                                   'proximity_not_overlap_not_evidence', taxon=APPLE_TAXON, assembly='GDDH13 v1.1',
                                   source_record_ids=[r['id']], qualifiers={'trait': r.get('trait'), 'dataset': r.get('ds'),
                                                                            'distance_bp': r.get('distance_bp')}))
        if not edges:
            absent.append({'relation': '*', 'reason': '该基因无任何已登记关系；如实为空'})
    elif etype == 'accession':
        acc = eid
        # 兼容 resolve 的复合 ID（INSTCODE:ACCENUMB）与纯品种名
        acc_query = eid.split(':', 1)[1] if ':' in eid and not eid.startswith('parent:') else eid
        rows = run('SELECT INSTCODE, ACCENUMB, ACCENAME, GENUS, SPECIES, ORIGCTY FROM genesys_malus WHERE ACCENUMB=? OR lower(ACCENAME)=lower(?) LIMIT 1', (acc_query, acc_query))
        label = acc_query
        if rows:
            label = rows[0].get('ACCENAME') or acc_query
            acc = rows[0]['ACCENUMB']
        subject = {'id': acc, 'type': 'Accession', 'label': label}
        if rows:
            emit(_rel_contract(acc, 'Accession', 'held_by', 'institute:' + rows[0]['INSTCODE'], 'Institute',
                               'genesys_malus', 'Genesys 2024', 'germplasm_registry', 'database_import', 'asserted',
                               source_record_ids=[rows[0]['INSTCODE'] + ':' + acc]))
        for pr in run('SELECT accession, maternal_parent, paternal_parent, source FROM pedigree WHERE accession=? OR accession=? LIMIT 1', (acc, label)):
            for side, pred in (('maternal_parent', 'has_parent'), ('paternal_parent', 'has_parent')):
                par = pr.get(side)
                if not par: continue
                known = run('SELECT 1 FROM genesys_malus WHERE ACCENUMB=? OR lower(ACCENAME)=lower(?) LIMIT 1', (par, par))
                emit(_rel_contract(acc, 'Accession', pred, 'parent:' + par, 'Accession',
                                   'pedigree (Howard 2021)', 'Howard 2021 breeding collection', 'pedigree_record', 'database_import', 'asserted',
                                   confidence='high' if known else 'unresolved',
                                   confidence_basis='matched_genesys_passport' if known else 'stock_id_not_linked_to_passport',
                                   qualifiers={'parent_role': 'maternal' if side == 'maternal_parent' else 'paternal'}))
        for ph in run('SELECT trait, value, year, treatment, method, source FROM phenotype WHERE accession=? LIMIT 40', (label,)):
            emit(_rel_contract(acc, 'Accession', 'has_observation', 'obs:%s:%s:%s' % (label, ph['trait'], ph.get('year') or ''), 'PhenotypicObservation',
                               'phenotype (GDR publication datasets)', 'GDR publication_datasets', 'phenotypic_observation', 'database_import',
                               'observation_not_genetic_estimate', taxon=APPLE_TAXON,
                               qualifiers={'trait': ph['trait'], 'value': ph['value'], 'unit': ph.get('unit'), 'year': ph.get('year'), 'treatment': ph.get('treatment'), 'method': ph.get('method')}))
        if not edges:
            absent.append({'relation': '*', 'reason': '该材料无护照/系谱/表型记录（或为未解析 stock 编号）'})
        # R2_02 跨源身份核验：护照(Genesys/GDR) ↔ 系谱(Howard 2021) ↔ 表型(Vanderzande 等)
        # 同名≠同材料；此处只报告可机器核验的身份依据，不做无证据归并。
        id_basis, id_caveats = [], []
        nam = label
        germ = run('SELECT DISTINCT "Accession" AS accnum, Dataset, "Maternal Parent" AS mp, "Paternal Parent" AS pp '
                   'FROM gdr_germplasm WHERE lower(Name)=lower(?) OR lower(Cultivar)=lower(?) LIMIT 8', (nam, nam))
        gens = run('SELECT INSTCODE, ACCENUMB FROM genesys_malus WHERE lower(ACCENAME)=lower(?) LIMIT 8', (nam,))
        ped = run('SELECT accession, maternal_parent, paternal_parent FROM pedigree WHERE lower(accession)=lower(?) LIMIT 1', (nam,))
        phn = run('SELECT COUNT(*) n FROM phenotype WHERE lower(accession)=lower(?)', (nam,))[0]['n']
        if gens and germ:
            id_basis.append('name_exact_match：genesys_malus ↔ gdr_germplasm 品种名精确一致（%d 个基因库持有记录 × %d 条 GDR 数据集记录）'
                            % (len(gens), len(germ)))
        elif gens:
            id_basis.append('name_exact_match：仅 genesys_malus 命中（GDR germplasm 无同名行）')
        elif germ:
            id_basis.append('name_exact_match：仅 gdr_germplasm 命中（genesys_malus 无同名行）')
        else:
            id_caveats.append('无护照名精确匹配；该 accession 可能为 stock 编号或别名，身份未核验')
        if ped and germ:
            p = ped[0]
            for gr in germ:
                gm = (gr['mp'] or '').strip().lower().replace(' ', '_')
                gp = (gr['pp'] or '').strip().lower().replace(' ', '_')
                pm = (p['maternal_parent'] or '').strip().lower()
                pp_ = (p['paternal_parent'] or '').strip().lower()
                if gm == pm and gp == pp_:
                    id_basis.append('parentage_consistent：pedigree（♀%s × ♂%s）与 gdr_germplasm 亲本字段一致'
                                    % (p['maternal_parent'], p['paternal_parent']))
                    break
                if gm == pp_ and gp == pm and pm and pp_:
                    id_caveats.append('parentage_conflict_swapped：pedigree（♀%s × ♂%s）与 gdr_germplasm（♀%s × ♂%s）亲本对一致但母/父登记互换；'
                                      '必须人工裁定原始记录，不得自动归并'
                                      % (p['maternal_parent'], p['paternal_parent'], gr['mp'], gr['pp']))
                    break
            else:
                id_caveats.append('pedigree 亲本与 gdr_germplasm 亲本字段不一致或未同时登记；系谱身份与护照身份可能不是同一材料')
        if phn:
            id_basis.append('phenotype_attached：phenotype 表有 %d 条观测挂在 accession=%s（表型身份=名字符串，未做基因型核验）' % (phn, nam))
        if len(gens) > 1:
            id_caveats.append('同名多持有：Genesys 有 %d 个研究所各持一名为 %s 的材料；不同持有不一定是同一克隆/基因型，需分子标记核验'
                              % (len(gens), nam))
        id_caveats.append('同名归并未经分子标记（SSR/SNP）核验；跨源连接基于品种名字符串与亲本一致性，置信度 medium')
        subject['identity_audit'] = {'identity_basis': id_basis, 'caveats': id_caveats,
                                     'confidence': 'medium' if id_basis else 'low',
                                     'confidence_basis': 'name+parentage string match, no genotypic verification (R2_02)'}
    elif etype == 'qtl':
        rows = run('SELECT * FROM gdr_qtl WHERE "QTL/GWAS Label"=? LIMIT 1', (eid,))
        if not rows: return {'ok': False, 'error': 'qtl not found: ' + eid, 'applied_filters': {'id': eid}}
        q = rows[0]
        subject = {'id': eid, 'type': 'QTL', 'label': eid}
        trait = q.get('Trait Name')
        if trait:
            emit(_rel_contract(eid, 'QTL', 'associated_with', 'trait:' + trait, 'Trait',
                               'gdr_qtl.Trait Name', 'v2.2.1', 'statistical_association', 'database_import',
                               'association_not_causation', qualifiers={'lod': q.get('LOD'), 'r2': q.get('R2'), 'p_value': q.get('P value'), 'statistic_scale': 'reported_scale_unverified'}))
        if q.get('Location'):
            emit(_rel_contract(eid, 'QTL', 'located_on', q['Location'], 'GenomicRegion',
                               'gdr_qtl.Location', 'GDDH13 v1.1', 'genomic_coordinate', 'database_import', 'asserted',
                               assembly=q.get('Genome') or 'GDDH13 v1.1'))
        if q.get('Citation'):
            emit(_rel_contract(eid, 'QTL', 'mentioned_in', 'pub:' + q['Citation'][:80], 'Publication',
                               'gdr_qtl.Citation', 'v2.2.1', 'literature_reference', 'database_import', 'asserted'))
        loc = _parse_loc(q.get('Location'))
        if loc:
            chr_, s, e = loc
            for gr in run('SELECT gene_id, name FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? LIMIT 60', (chr_, e, s)):
                emit(_rel_contract(eid, 'QTL', 'overlaps_interval', gr['gene_id'], 'Gene',
                                   'gdr_qtl.Location ∩ gddh13_gene', 'GDDH13 v1.1', 'positional_overlap', 'deterministic_interval_overlap',
                                   'candidate_interval_overlap_not_causal', taxon=APPLE_TAXON, assembly='GDDH13 v1.1'))
            # R2_03：邻近基因（2Mb 窗口，显式 distance_bp）
            for gr in _genes_near_interval(chr_, s, e, 2000000, 15):
                emit(_rel_contract(eid, 'QTL', 'near_interval', gr['gene_id'], 'Gene',
                                   'gdr_qtl.Location ~ gddh13_gene (window 2Mb)', 'GDDH13 v1.1', 'genomic_proximity', 'deterministic_window_scan',
                                   'proximity_not_overlap_not_evidence', taxon=APPLE_TAXON, assembly='GDDH13 v1.1',
                                   qualifiers={'distance_bp': gr['distance_bp']}))
    elif etype == 'trait':
        # WP5-R R03/R05：性状概念关系服务。id 可以是映射概念键（fruit_acidity）、
        # 中文别名对应概念、或 gdr_qtl 源术语原文。概念经 mappings.json 展开；
        # 拒绝术语始终排除；边界概念（distinct_from）显式返回，防语义混同。
        tid = eid
        alias_row = _alias_by_concept(tid)
        concept_rows = _concept_terms(tid)
        subject = {'id': tid, 'type': 'Trait', 'label': (alias_row or {}).get('alias') or tid}

        # R2_01：与 trait_overview/qtl/aggregate 共用 _concept_termset，口径唯一。
        if concept_rows is not None:
            _ts = _concept_termset(tid)
            included, _ex_rows, terms = _ts if _ts else ([], [], [])
            excluded = list(_ex_rows)
            ph = ','.join('?' * max(len(terms), 1))
            low = tuple(terms) if terms else ('',)
            if terms:
                agg = run('SELECT COUNT(*) n, COUNT(DISTINCT "QTL/GWAS Label") nlab, COUNT(DISTINCT Dataset) nds, '
                          'COUNT(DISTINCT "Trait Name") nterm FROM gdr_qtl WHERE lower("Trait Name") IN (' + ph + ')', low)[0]
                top = run('SELECT "QTL/GWAS Label" id, "Trait Name" trait, MAX(LOD) lod, COUNT(*) n FROM gdr_qtl '
                          'WHERE lower("Trait Name") IN (' + ph + ') GROUP BY "QTL/GWAS Label" '
                          'ORDER BY (CASE WHEN lod IS NULL OR lod="" THEN -1 ELSE CAST(lod AS REAL) END) DESC LIMIT 10', low)
            else:
                agg = {'n': 0, 'nlab': 0, 'nds': 0, 'nterm': 0}
                top = []
            for r in included:
                emit(_rel_contract(tid, 'Trait', 'has_source_term', 'term:' + r['raw_term'], 'SourceTerm',
                                   'mappings.json concept expansion', MAPPING_VERSION, 'semantic_mapping', 'config_mapping',
                                   'mapping_reviewed' if (r.get('review_status') == 'approved') else 'mapping_pending_review',
                                   qualifiers={'mapping_type': r.get('mapping_type'), 'review_status': r.get('review_status'),
                                               'restrictions': r.get('restrictions') or []}))
            for r in excluded:
                _rejected_row = (r.get('review_status') == 'rejected' or (r.get('mapping_type') or '').upper() == 'REJECTED'
                                 or (r.get('review_status') is None and (r.get('mapping_type') or '').upper() == 'REJECTED'))
                _reason = ('anatomical_scope:' + (r.get('anatomical_scope') or '')) if not _rejected_row else (r.get('restrictions') or [r.get('mapping_type')])[0]
                emit(_rel_contract(tid, 'Trait', 'excludes_term', 'term:' + r['raw_term'], 'SourceTerm',
                                   'mappings.json concept expansion', MAPPING_VERSION, 'semantic_mapping', 'config_mapping',
                                   'mapping_rejected_excluded_from_concept' if _rejected_row else 'mapping_tissue_scope_excluded',
                                   qualifiers={'reason': _reason}))
            if agg['n']:
                _cstats = _concept_stats(terms)
                emit(_rel_contract(tid, 'Trait', 'has_statistical_association', 'dataset:gdr_qtl', 'Dataset',
                                   'gdr_qtl', 'v2.2.1', 'statistical_association', 'concept_union_aggregate',
                                   'association_not_causation',
                                   qualifiers={'n_records': agg['n'], 'n_distinct_loci': agg['nlab'],
                                               'n_datasets': agg['nds'], 'n_source_terms_matched': agg['nterm'],
                                               'match_mode': 'exact_term_union',
                                               'n_like_extension_not_counted': _cstats['n_like_union'] - _cstats['n_exact_union'],
                                               'top_loci_by_LOD': [{'id': t['id'], 'trait': t['trait'], 'lod': t['lod'], 'n_records': t['n']} for t in top],
                                               'statistic_scale': 'reported_scale_unverified'}))
            else:
                absent.append({'relation': 'has_statistical_association',
                               'reason': '概念展开术语在 gdr_qtl 无匹配记录（数据缺口，非服务缺陷）'})
            if not edges:
                absent.append({'relation': '*', 'reason': '该性状概念无映射行'})
        else:
            # 源术语直查
            agg = run('SELECT COUNT(*) n, COUNT(DISTINCT "QTL/GWAS Label") nlab, COUNT(DISTINCT Dataset) nds '
                      'FROM gdr_qtl WHERE lower("Trait Name")=lower(?)', (tid,))[0]
            if not agg['n']:
                agg = run('SELECT COUNT(*) n, COUNT(DISTINCT "QTL/GWAS Label") nlab, COUNT(DISTINCT Dataset) nds '
                          'FROM gdr_qtl WHERE lower("Trait Name") LIKE lower(?)', ('%' + tid + '%',))[0]
            alias_hit = None
            for a in ALIASES:
                if (a.get('source_term') or '').lower() == tid.lower() and a.get('type') == 'trait_concept':
                    alias_hit = a
                    break
            if alias_hit:
                emit(_rel_contract(tid, 'Trait', 'narrower_concept_of', 'concept:' + alias_hit['concept_id'], 'Trait',
                                   'zh_aliases.json', 'wp5r-r02-r05-1', 'ontology_assertion', 'curated_mapping',
                                   'semantic_mapping_asserted',
                                   qualifiers={'note': alias_hit.get('boundary_note')}))
            if agg['n']:
                emit(_rel_contract(tid, 'Trait', 'has_statistical_association', 'dataset:gdr_qtl', 'Dataset',
                                   'gdr_qtl', 'v2.2.1', 'statistical_association', 'database_import',
                                   'association_not_causation',
                                   qualifiers={'n_records': agg['n'], 'n_distinct_loci': agg['nlab'], 'n_datasets': agg['nds'],
                                               'statistic_scale': 'reported_scale_unverified'}))
            else:
                absent.append({'relation': 'has_statistical_association',
                               'reason': 'gdr_qtl 无该术语记录；可用 /trait_overview?q= 或 resolve 先定位概念'})
        # CO_370 观测变量候选
        key_like = tid.replace('_', ' ')
        for ct in run('SELECT co_id, term, variable, unit, status FROM trait_term WHERE lower(term) LIKE lower(?) LIMIT 8', ('%' + key_like + '%',)):
            emit(_rel_contract(tid, 'Trait', 'has_observation_variable', ct['co_id'], 'ObservationVariable',
                               'trait_term (CO_370)', 'CO_370 candidate', 'standard_variable', 'database_import', 'asserted',
                               qualifiers={'term': ct['term'], 'variable': ct['variable'], 'unit': ct['unit'], 'status': ct['status']}))
        # R05：无论概念路径还是源术语路径，都显式返回语义边界（distinct_from）边
        alias_b = _alias_by_concept(tid)
        if alias_b:
            for df in (alias_b.get('distinct_from') or []):
                emit(_rel_contract(tid, 'Trait', 'distinct_from', 'concept:' + df, 'Trait',
                                   'zh_aliases.json semantic boundary', 'wp5r-r02-r05-1', 'ontology_assertion', 'curated_boundary',
                                   'semantic_boundary_asserted',
                                   qualifiers={'note': alias_b.get('boundary_note') or '概念边界声明，防混同'}))
            if not edges:
                absent.append({'relation': 'has_data_records',
                               'reason': (alias_b.get('boundary_note') or '该概念暂无数据记录；边界声明仍有效')[:120]})

    elif etype in ('breeding_method', 'method'):
        # WP5-R R03：育种方法关系服务。数据来自权威知识包 kb/methods.jsonl
        # （教材级方法知识：inputs/outputs/preconditions/subMethodOf），非数据库推断。
        pack_methods = os.path.join(os.environ.get('ONTBREED_REPO', os.path.dirname(os.path.abspath(__file__))),
                                    'pack_publish', 'kb', 'methods.jsonl')
        mid = eid
        if ':' not in mid:
            mid = 'method:' + mid
        mrow = None
        if os.path.exists(pack_methods):
            try:
                with open(pack_methods, encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        d = json.loads(line)
                        if d.get('id') == mid or d.get('id') == eid or \
                           (d.get('label_zh') or '') == eid or (d.get('label_en') or '').lower() == eid.lower():
                            mrow = d
                            mid = d.get('id')
                            break
            except Exception as e:
                return {'ok': False, 'error': 'methods pack unreadable: %s' % e, 'applied_filters': {'id': eid}}
        if not mrow:
            return {'ok': False, 'error': 'breeding method not found in pack: %s' % eid,
                    'applied_filters': {'type': etype, 'id': eid},
                    'hint': '可用 resolve?q=中文方法名（如 回交育种）获取规范 ID'}
        subject = {'id': mid, 'type': 'BreedingMethod', 'label': mrow.get('label_zh') or mid}
        alias_m = None
        for a in ALIASES:
            if a.get('concept_id') == mid and a.get('type') == 'breeding_method':
                alias_m = a
                break
        if mrow.get('subMethodOf'):
            emit(_rel_contract(mid, 'BreedingMethod', 'submethod_of', mrow['subMethodOf'], 'BreedingMethod',
                               'kb/methods.jsonl (ontbreed-core)', '0.7.0-v077', 'method_taxonomy', 'knowledge_pack_import',
                               'asserted'))
        for inp in (mrow.get('inputs') or [])[:8]:
            emit(_rel_contract(mid, 'BreedingMethod', 'requires_input', 'input:' + inp, 'MethodInput',
                               'kb/methods.jsonl', '0.7.0-v077', 'method_knowledge', 'knowledge_pack_import',
                               'asserted', qualifiers={'role': 'input'}))
        for out in (mrow.get('outputs') or [])[:8]:
            emit(_rel_contract(mid, 'BreedingMethod', 'produces', out, 'MethodOutput',
                               'kb/methods.jsonl', '0.7.0-v077', 'method_knowledge', 'knowledge_pack_import',
                               'asserted', qualifiers={'role': 'output'}))
        for pc in (mrow.get('preconditions') or [])[:8]:
            emit(_rel_contract(mid, 'BreedingMethod', 'applicable_when', 'condition:' + pc, 'MethodPrecondition',
                               'kb/methods.jsonl', '0.7.0-v077', 'method_knowledge', 'knowledge_pack_import',
                               'method_precondition_not_guarantee',
                               qualifiers={'note': '适用条件，非结果保证'}))
        if alias_m and alias_m.get('boundary_note'):
            emit(_rel_contract(mid, 'BreedingMethod', 'has_scope_note', 'note:scope', 'ScopeNote',
                               'zh_aliases.json', 'wp5r-r02-r05-1', 'ontology_assertion', 'curated_boundary',
                               'semantic_boundary_asserted',
                               qualifiers={'note': alias_m['boundary_note']}))
        absent.append({'relation': 'has_field_trial_data',
                       'reason': '方法知识来自教材层知识包；试验数据层（如回交世代表型）未接入，属数据缺口'})

    elif etype == 'marker':
        rows = run('SELECT * FROM gdr_marker WHERE "Marker Name"=? LIMIT 1', (eid,))
        if not rows: return {'ok': False, 'error': 'marker not found: ' + eid, 'applied_filters': {'id': eid}}
        m = rows[0]
        subject = {'id': eid, 'type': 'Marker', 'label': eid}
        if m.get('Landmark'):
            emit(_rel_contract(eid, 'Marker', 'located_on', 'chr:%s:%s' % (m['Landmark'], m.get('Genome Position (Start)')), 'GenomicRegion',
                               'gdr_marker', 'GDDH13 v1.1', 'genomic_coordinate', 'database_import', 'asserted',
                               assembly=m.get('Genome') or 'GDDH13 v1.1',
                               qualifiers={'marker_type': m.get('Marker Type')}))
    else:
        return {'ok': False, 'error': 'unsupported type: %s (supported: gene|accession|qtl|marker|trait|breeding_method)' % etype, 'applied_filters': {'type': etype, 'id': eid}}

    preds = sorted(set(e['predicate'] for e in edges))
    return {'ok': True, 'op': 'relations', 'status': 'OK', 'subject': subject, 'edges': edges,
            'total': len(edges), 'predicates_present': preds, 'absent_relations': absent,
            'contract_version': 'v3.0-relation-contract-1',
            'applied_filters': {'type': etype, 'id': eid, 'predicate': pred_filter or None},
            'warnings': ['relation_contract：每条边携带 source/source_version/evidence_type/generation_method/semantic_status/confidence；semantic_status 显式声明推断边界（overlap≠causal、orthology≠identity、cooccurrence≠claim、STRING=功能关联非物理互作）。']}


def op_graph_overview(req):
    """v3.0 全景总览：全部数字来自实时 COUNT / 聚合查询的宏观数据地图。
    节点=实体类别（带真实计数），边=类别间真实关系（聚合计数+语义状态）。
    不含任何固定占位；计数为 0 的类别如实标注缺口。点击类别可下钻到真实实体（samples）。
    WP5-R R09：版本化预计算——结果按 (db_stamp, code_stamp) 落 derived/graph_overview.json；
    _stamp 未变直接服务预计算版本（ETL 后生成，不必首访重算）；stamp 变化自动重算并覆盖。"""
    import time as _t
    stamps = '%s|%s' % (_db_stamp(), _code_stamp())
    pre_path = os.path.join(DERIVED_DIR, 'graph_overview.json')
    try:
        with open(pre_path, encoding='utf-8') as f:
            pre = json.load(f)
        if pre.get('stamps') == stamps:
            pre['served'] = 'precomputed_versioned'
            pre['stamps_note'] = 'ETL/代码未变化，服务版本化预计算；首访不再重算'
            return pre
    except Exception:
        pass
    t0 = _t.time()
    def cnt(sql, a=()):
        r = run(sql, a)
        return r[0]['n'] if r else 0
    nodes = []
    def node(nid, label, etype, n, note, sample_sql=None, sample_type=None):
        d = {'id': nid, 'label': label, 'type': etype, 'count': n, 'note': note}
        if sample_sql:
            samp = []
            for s in run(sample_sql, ())[:5]:
                vals = list(s.values()) if hasattr(s, 'values') else list(s)
                samp.append({'id': str(vals[0]), 'label': str(vals[1] if vals[1] else vals[0])})
            d['samples'] = samp
            d['sample_type'] = sample_type
        nodes.append(d)
        return nid

    g_n = cnt('SELECT COUNT(*) n FROM gddh13_gene')
    q_n = cnt('SELECT COUNT(*) n FROM gdr_qtl')
    m_n = cnt('SELECT COUNT(*) n FROM gdr_marker')
    a_n = cnt('SELECT COUNT(*) n FROM genesys_malus')
    p_n = cnt('SELECT COUNT(*) n FROM phenotype')
    ped_n = cnt('SELECT COUNT(*) n FROM pedigree')
    lit_e = cnt('SELECT COUNT(*) n FROM literature_edge')
    lit_p = cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT pmid FROM literature_edge)')
    orth_n = cnt('SELECT COUNT(*) n FROM ortholog')
    ppi_n = cnt('SELECT COUNT(*) n FROM protein_interaction')
    pw_n = cnt('SELECT COUNT(*) n FROM kegg_pathway')
    dom_n = cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT ipr FROM gene_domain)')
    go_n = cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT go_id FROM ipr_go)')
    inst_n = cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT INSTCODE FROM genesys_malus)')

    node('gene', '苹果基因（GDDH13 v1.1）', 'Gene', g_n, '结构与功能注释的挂载主体',
         'SELECT gene_id, name FROM gddh13_gene ORDER BY gene_id LIMIT 5', 'gene')
    node('qtl', 'QTL / GWAS 记录', 'QTL', q_n, '统计关联≠因果；约半数含 LOD/P/R²',
         'SELECT "QTL/GWAS Label", "Trait Name" FROM gdr_qtl ORDER BY CAST(LOD AS REAL) DESC LIMIT 5', 'qtl')
    node('marker', '遗传标记', 'Marker', m_n, '物理坐标挂 GDDH13 v1.1',
         'SELECT "Marker Name", "Marker Type" FROM gdr_marker LIMIT 5', 'marker')
    node('accession', '种质（Genesys 护照）', 'Accession', a_n, '苹果属保存材料；含来源国/机构',
         "SELECT ACCENUMB, ACCENAME FROM genesys_malus WHERE ACCENAME IS NOT NULL AND ACCENAME != '' LIMIT 5", 'accession')
    node('pheno', '表型观测', 'PhenotypicObservation', p_n, '观测≠遗传估计；跨数据集口径不可合并', None)
    node('pedigree', '系谱记录', 'Accession', ped_n, 'Howard 2021；182/502 已连接护照', None)
    node('literature', '科研文献（题录）', 'Publication', lit_p, 'L0 线索级；摘要已入库 ' + str(lit_p) + ' 篇', None)
    node('ortholog', '直系同源关系', 'Gene', orth_n, 'Ensembl Compara 经坐标桥；桥置信三级标注', None)
    node('ppi', 'STRING 功能关联', 'GeneProduct', ppi_n, '功能关联网络≠物理互作；转移边已标注', None)
    node('pathway', 'KEGG 通路', 'Pathway', pw_n, '通路归属非因果', None)
    node('domain', 'InterPro 结构域', 'Domain', dom_n, '注释≠功能验证', None)
    node('go', 'GO 术语', 'GOTerm', go_n, 'InterPro2GO 投影注释', None)
    node('institute', '保存机构', 'Institute', inst_n, 'Genesys 登录机构数', None)

    edges = []
    def edge(s, p, o, n, st):
        if n > 0: edges.append({'s': s, 'predicate': p, 'o': o, 'count': n, 'semantic_status': st})
    edge('gene', 'has_domain', 'domain', cnt('SELECT COUNT(*) n FROM gene_domain'), 'annotation_not_function')
    edge('gene', 'annotated_to', 'go', cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT gene_id, go_id FROM gene_domain d JOIN ipr_go g ON g.ipr=d.ipr)'), 'annotation_not_function')
    edge('gene', 'participates_in', 'pathway', cnt('SELECT COUNT(*) n FROM (SELECT DISTINCT gene_id, pathway_id FROM gene_kegg WHERE pathway_id IS NOT NULL)'), 'pathway_membership_not_causal')
    edge('gene', 'ortholog_of', 'ortholog', orth_n, 'orthology_not_identity')
    edge('gene', 'functionally_associated_with', 'ppi', ppi_n, 'functional_association_not_physical_interaction')
    edge('qtl', 'associated_with', 'pheno', q_n, 'association_not_causation')
    edge('accession', 'held_by', 'institute', a_n, 'asserted')
    edge('accession', 'has_parent', 'pedigree', ped_n * 2, 'asserted')
    edge('accession', 'has_observation', 'pheno', p_n, 'observation_not_genetic_estimate')
    edge('gene', 'mentioned_in', 'literature', lit_e, 'cooccurrence_not_claim')
    # 基因—QTL 区间重叠：Fenwick 离线扫描（WP5-R R09：替代逐 QTL 内层循环的 O(Q×G_chr) 暴力，
    # O((G+Q) log G) per chr；语义不变：仅 GDDH13 风格 ChrN 坐标）
    genes_by_chr = {}
    for g in run('SELECT gene_id, chr, start, end FROM gddh13_gene', ()):
        if not g.get('chr'): continue
        genes_by_chr.setdefault(g['chr'], []).append((int(g['start']), int(g['end'])))
    qtls_by_chr = {}
    for q in run('SELECT Location FROM gdr_qtl WHERE Location IS NOT NULL AND trim(Location) != ""', ()):
        loc = _parse_loc(q.get('Location'))
        if not loc: continue
        chr_, s, e = loc
        if chr_ not in genes_by_chr: continue
        qtls_by_chr.setdefault(chr_, []).append((s, e))

    class _Fenwick:
        def __init__(self, n):
            self.n = n
            self.bit = [0] * (n + 1)
        def add(self, i, v=1):
            i += 1
            while i <= self.n:
                self.bit[i] += v
                i += i & (-i)
        def sum_ge(self, i):
            # sum of counts at positions >= i
            return self.total - self._prefix(i - 1)
        def _prefix(self, i):
            s = 0
            i += 1
            while i > 0:
                s += self.bit[i]
                i -= i & (-i)
            return s

    n_ovl = 0
    for chr_, qtls_c in qtls_by_chr.items():
        genes_c = sorted(genes_by_chr[chr_])
        ends = sorted(set([g[1] for g in genes_c]))
        import bisect as _bs
        fw = _Fenwick(len(ends))
        fw.total = 0
        gi = 0
        for (s, e) in sorted(qtls_c, key=lambda x: x[1]):
            while gi < len(genes_c) and genes_c[gi][0] <= e:
                fw.add(_bs.bisect_left(ends, genes_c[gi][1]))
                fw.total += 1
                gi += 1
            n_ovl += fw.sum_ge(_bs.bisect_left(ends, s))
    edge('gene', 'overlaps_interval', 'qtl', n_ovl, 'candidate_interval_overlap_not_causal')
    body = {'ok': True, 'op': 'graph_overview', 'status': 'OK',
            'nodes': nodes, 'edges': edges, 'gen_ms': int((_t.time() - t0) * 1000),
            'note': '全部计数为实时聚合；overlaps_interval 仅统计 GDDH13（ChrN 风格）坐标的 QTL 区间；遗传图坐标（CxF 等）未计入，如实缺口。',
            'warnings': ['overview_counts：宏观计数用于导航与规模感知，不构成完成度证据；每条科学结论仍需回到单条关系契约核查。']}
    # R09 版本化预计算落盘（derived，不写权威库）
    body['stamps'] = stamps
    body['served'] = 'computed_fresh'
    try:
        os.makedirs(DERIVED_DIR, exist_ok=True)
        tmp = pre_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(body, f, ensure_ascii=False)
        os.replace(tmp, pre_path)
        body['stamps_note'] = '已写入版本化预计算；ETL/代码变化后首访自动重算'
    except Exception:
        pass
    return body


def _paths_for_gene(gene_id, keywords, limit=20):
    """WP5-R R04 多步语义路径：gene →(区间重叠)→ QTL/GWAS →(统计关联)→ 性状 →(文献)→ Publication；
    并挂功能注释尾（GO/结构域）形成候选基因解释链。每路径带 interpretation / supports /
    does_not_support / provenance——路径是证据链，不是因果证明。"""
    g = run('SELECT gene_id, name, chr, start, end FROM gddh13_gene WHERE gene_id=? LIMIT 1', (gene_id,))
    if not g:
        return None
    g = g[0]
    kws = [k.strip().lower() for k in (keywords or []) if k.strip()]
    qtls = _qtl_overlaps_gene(g['chr'], int(g['start']), int(g['end']), 30)
    # R2_03：邻近≠重叠——2Mb 窗口内的邻近 QTL 单独列出，显式 distance_bp，不进证据路径
    near = _qtl_near_gene(g['chr'], int(g['start']), int(g['end']), 2000000, 10)
    # 功能注释尾（每路径最多各挂 1 条，避免膨胀）
    go_tail = run('SELECT DISTINCT go.go_id FROM gene_domain d JOIN ipr_go go ON go.ipr=d.ipr WHERE d.gene_id=? ORDER BY go.go_id LIMIT 1', (gene_id,))
    dom_tail = run('SELECT ipr, MIN(name) name FROM gene_domain WHERE gene_id=? GROUP BY ipr ORDER BY ipr LIMIT 1', (gene_id,))
    paths = []
    seen = set()
    for r in qtls:
        trait = r.get('trait') or ''
        if kws and not any(k in trait.lower() for k in kws):
            continue
        key = (r['id'], trait)
        if key in seen:
            continue
        seen.add(key)
        nodes = [{'type': 'Gene', 'id': g['gene_id'], 'label': g['gene_id']},
                 {'type': 'GWAS' if 'GWAS' in (r['id'] or '') else 'QTL', 'id': r['id'], 'label': r['id']}]
        edges = [_edge(g['gene_id'], 'overlaps_qtl_interval', r['id'], 'gdr_qtl.Location ∩ gddh13_gene', 'GDDH13 v1.1',
                       assembly='GDDH13', semantic_status='candidate_interval_overlap_not_causal', note='Dataset=' + (r.get('ds') or ''))]
        if trait:
            tn = 'trait:' + trait
            nodes.append({'type': 'Trait', 'id': tn, 'label': trait})
            edges.append(_edge(r['id'], 'associates_trait', tn, 'gdr_qtl.Trait Name', 'v2.2.1', semantic_status='association_not_causation'))
        if (r.get('cit') or '').strip():
            pn = 'pub:' + (r['cit'][:80])
            nodes.append({'type': 'Publication', 'id': pn, 'label': (r['cit'] or '')[:80]})
            edges.append(_edge(r['id'], 'cites', pn, 'gdr_qtl.Citation', 'v2.2.1', semantic_status='asserted'))
        annotation = []
        if go_tail:
            nodes.append({'type': 'GOTerm', 'id': go_tail[0]['go_id'], 'label': go_tail[0]['go_id']})
            edges.append(_edge(g['gene_id'], 'annotated_to', go_tail[0]['go_id'], 'InterPro2GO projection', 'InterPro2GO',
                               semantic_status='annotation_not_function'))
            annotation.append('GO:' + go_tail[0]['go_id'])
        if dom_tail:
            nodes.append({'type': 'Domain', 'id': 'ipr:' + dom_tail[0]['ipr'], 'label': dom_tail[0]['ipr']})
            edges.append(_edge(g['gene_id'], 'has_domain', 'ipr:' + dom_tail[0]['ipr'], 'gene_domain (InterPro)', 'GDDH13 v1.1 / InterPro',
                               semantic_status='annotation_not_function'))
            annotation.append('domain:' + dom_tail[0]['ipr'])
        paths.append({
            'nodes': nodes, 'edges': edges,
            'provenance': {'overlap': 'deterministic_interval_overlap GDDH13 v1.1',
                           'association': 'gdr_qtl reported LOD/P (scale unverified)',
                           'annotation': 'InterPro2GO projection (not curated GO)' if go_tail else None},
            'interpretation': ('候选基因解释链：%s 与 %s 的 %s 区间重叠（定位候选），该 QTL 与性状「%s」统计关联；'
                               '基因带功能注释 %s。支持"值得进一步功能验证的候选"；不支持"该基因决定该性状"。'
                               % (g['gene_id'], (r.get('ds') or 'unknown dataset'), r['id'], trait or 'unknown',
                                  '、'.join(annotation) if annotation else '无')),
            'supports': ['作为 %s 性状的定位候选基因进入功能验证清单' % (trait or '目标')],
            'does_not_support': ['因果判定（需转基因/等位基因功能验证）', '该区间重叠在独立群体中可重复（需 replication 研究）'],
        })
        if len(paths) >= limit:
            break
    return {'gene': g, 'paths': paths,
            'near_intervals': [{'qtl': r['id'], 'trait': r.get('trait'), 'distance_bp': r.get('distance_bp'),
                              'semantic_status': 'proximity_not_overlap_not_evidence'} for r in near],
            'near_note': 'near_intervals 仅为基因组邻近（2Mb 窗口），不构成定位候选证据；证据路径仅来自区间重叠（R2_03）。'}


def op_genotype(req):
    """基因型查询：无 marker 时给基因型数据源概览；给 marker 时给该标记 dosage 分布与样本示例。"""
    marker = (req.get('marker') or req.get('marker_id') or '').strip()
    dataset = (req.get('dataset') or '').strip()
    out = {'warnings': [], 'status': 'OK'}
    if marker:
        mrows = run('SELECT marker_id, marker_name, landmark, pos_start, resolved FROM genotype_marker '
                    'WHERE marker_id=? OR marker_name=? ORDER BY marker_id LIMIT 5', (marker, marker))
        if not mrows:
            return {'status': 'UNRESOLVED', 'error': 'marker not found: ' + marker, 'warnings': []}
        mids = [r['marker_id'] for r in mrows]
        ph = ','.join('?' * len(mids))
        sql = 'SELECT dataset, sample, genotype, dosage FROM genotype_call WHERE marker_id IN (%s)' % ph
        args = list(mids)
        if dataset:
            sql += ' AND dataset=?'
            args.append(dataset)
        # Stable sample preview across physical and block representations.
        sql += ' ORDER BY dataset, marker_id, sample, genotype, dosage'
        calls = run(sql, tuple(args))
        dist = {}
        for c in calls:
            key = str(c['dosage']) if c['dosage'] is not None else 'NA'
            dist[key] = dist.get(key, 0) + 1
        out['markers'] = mrows
        out['n_calls'] = len(calls)
        out['dosage_distribution'] = dist
        out['sample'] = calls[:20]
        if dist.get('NA'):
            out['warnings'].append('部分样本为单等位坍缩编码（dosage=NULL，保留 genotype 原文），不参与剂量关联。')
    else:
        out['sources'] = run('SELECT * FROM genotype_source ORDER BY n_calls DESC', ())
        out['total_calls'] = run('SELECT COUNT(*) n FROM genotype_call', ())[0]['n']
        out['distinct_samples'] = run('SELECT COUNT(DISTINCT sample) n FROM genotype_call', ())[0]['n']
        out['distinct_markers'] = run('SELECT COUNT(DISTINCT marker_id) n FROM genotype_call', ())[0]['n']
    return out


def op_expression(req):
    """表达查询（gap2 payoff）：给定 gene_id/genes 返回 TPM 与样本；或给 overview。
    expression：value 口径依数据集——SRR=salmon TPM，gse345841_cpm=CPM(≠TPM)；跨流程不声明可比；观测≠结论。"""
    genes = req.get('genes') or []
    gene = (req.get('gene') or req.get('gene_id') or '').strip()
    sample = (req.get('sample') or '').strip()
    out = {'warnings': [], 'status': 'OK'}
    gl = []
    if gene:
        gl.append(gene)
    for g in genes:
        if g and str(g) not in gl:
            gl.append(str(g))
    if gl:
        rows = []
        for g in gl:
            q = run('SELECT gene_id, sample, value, dataset FROM expression WHERE gene_id=?', (g,))
            if sample:
                q = [r for r in q if r['sample'] == sample]
            q.sort(key=lambda r: (r['value'] or 0), reverse=True)
            rows.append({'gene_id': g, 'n_samples': len(q), 'top': q[:20]})
        out['genes'] = rows
        found = sum(1 for r in rows if r['n_samples'] > 0)
        out['n_found'] = found
        if found == 0:
            out['status'] = 'UNRESOLVED'
            out['error'] = 'no expression for given genes'
    else:
        out['datasets'] = run('SELECT dataset, COUNT(*) n, COUNT(DISTINCT sample) s, '
                              'COUNT(DISTINCT gene_id) g FROM expression GROUP BY dataset', ())
        out['total_rows'] = run('SELECT COUNT(*) n FROM expression', ())[0]['n']
        out['distinct_samples'] = run('SELECT COUNT(DISTINCT sample) n FROM expression', ())[0]['n']
        out['top_expressed'] = run('SELECT gene_id, sample, value FROM expression '
                                   'ORDER BY value DESC LIMIT 10', ())
    out['warnings'].append('expression：value 口径依数据集——SRR3384922=salmon TPM(归一化丰度，非原始 count)，'
                           'gse345841_cpm=GEO featureCounts 的 CPM(文库归一化，未做基因长度归一化≠TPM)；'
                           '两流程数值不声明可比；single-sample 观测≠表达结论；同数据集内样本可相对比较。')
    return out


def op_workspace(req):
    """用户工作区（gap7）：传自有基因列表 → 一次给出 表达汇总 + GO/KEGG 富集 + 可导出表。
    组合结果供人工研判：enrichment_not_cause；expression 为 TPM 观测；不产生因果/育种结论。"""
    genes = []
    for g in (req.get('genes') or []):
        if g and str(g) not in genes:
            genes.append(str(g))
    if not genes:
        return {'status': 'ERROR', 'error': 'genes required', 'warnings': []}
    out = {'warnings': [], 'status': 'OK', 'n_genes': len(genes)}
    try:
        out['enrichment'] = op_enrich({'genes': genes})
    except Exception as e:
        out['enrichment'] = {'status': 'ERROR', 'error': str(e)}
    expr = []
    for g in genes:
        rows = run('SELECT sample, value FROM expression WHERE gene_id=? ORDER BY value DESC', (g,))
        vals = [r['value'] for r in rows if r['value'] is not None]
        expr.append({'gene_id': g, 'n_samples': len(rows),
                     'max_tpm': (max(vals) if vals else None),
                     'mean_tpm': (round(sum(vals) / len(vals), 3) if vals else None),
                     'samples': rows})
    out['expression'] = expr
    out['n_with_expression'] = sum(1 for e in expr if e['n_samples'] > 0)
    out['export_rows'] = [{'gene_id': e['gene_id'], 'max_tpm': e['max_tpm'],
                           'mean_tpm': e['mean_tpm'], 'n_samples': e['n_samples']} for e in expr]
    out['warnings'].append('workspace：enrichment_not_cause(过表达=统计富集,非因果验证)；expression=TPM 观测；'
                           '组合结果供人工研判，非结论；列表为用户自有输入，未声称与参考群体同源。')
    return out


def op_assoc(req):
    """单标记 allelic-dosage ↔ 表型关联扫描（gap4）；association_not_causation。"""
    import math as _m
    from collections import defaultdict as _dd
    import numpy as _np
    dataset = req.get('dataset') or 'vanderzande_8k'
    trait_want = req.get('trait') or ''
    min_n = int(req.get('min_n') or 30)
    top = min(int(req.get('top') or 15), 100)
    out = {'warnings': [], 'status': 'OK', 'dataset': dataset}
    calls = run('SELECT marker_id, sample, dosage FROM genotype_call WHERE dataset=? AND dosage IS NOT NULL', (dataset,))
    if not calls:
        return {'status': 'UNRESOLVED', 'error': 'no dosage calls for dataset ' + dataset, 'warnings': []}
    bym = _dd(list)
    samples = set()
    for c in calls:
        bym[c['marker_id']].append((c['sample'], c['dosage']))
        samples.add(c['sample'])
    ph = _dd(lambda: _dd(list))
    for r in run('SELECT trait, accession, value FROM phenotype WHERE value IS NOT NULL', ()):
        ph[r['trait']][r['accession']].append(r['value'])
    best_t, best_n = None, 0
    for t, am in ph.items():
        n = len(set(am) & samples)
        if n > best_n:
            best_t, best_n = t, n
    trait = trait_want or best_t
    if not trait:
        return {'status': 'UNRESOLVED', 'error': 'no phenotype trait overlaps genotype samples', 'warnings': []}
    ymean = {a: float(_np.mean(v)) for a, v in ph[trait].items() if a in samples}
    res = []
    for mid, lst in bym.items():
        xs, ys = [], []
        for s, d in lst:
            if s in ymean:
                xs.append(d)
                ys.append(ymean[s])
        n = len(xs)
        if n < min_n:
            continue
        x = _np.asarray(xs, float)
        yv = _np.asarray(ys, float)
        if x.std() == 0 or yv.std() == 0:
            continue
        r = float(_np.corrcoef(x, yv)[0, 1])
        if abs(r) >= 1.0:
            continue
        z = _m.atanh(r) * _m.sqrt(n - 3)
        p = _m.erfc(abs(z) / _m.sqrt(2.0))
        res.append((mid, r, p, n))
    res.sort(key=lambda t: t[2])
    M = len(res)
    bonf = 0.05 / M if M else 1.0
    out['trait'] = trait
    out['n_accessions'] = len(ymean)
    out['n_markers_tested'] = M
    out['bonferroni_threshold'] = bonf
    out['n_significant'] = sum(1 for _, _, p, _ in res if p < bonf)
    rows = []
    for mid, r, p, n in res[:top]:
        m = run('SELECT marker_name, landmark, pos_start FROM genotype_marker WHERE marker_id=?', (mid,))
        m = m[0] if m else {}
        near = None
        if m.get('landmark') and m.get('pos_start') is not None:
            g = run('SELECT gene_id FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? ORDER BY abs(start-?) LIMIT 1',
                    (m['landmark'], m['pos_start'], m['pos_start'], m['pos_start']))
            near = g[0]['gene_id'] if g else None
        rows.append({'marker_id': mid, 'marker_name': m.get('marker_name'), 'landmark': m.get('landmark'),
                     'pos': m.get('pos_start'), 'r': round(r, 4), 'p': p, 'n': n, 'nearest_gene': near})
    out['results'] = rows
    out['warnings'].append('association_not_causation：单标记 allelic-dosage 关联，未建模群体结构/kinship、无 LMM；'
                           'Bonferroni 仅作参考，n_significant 含结构膨胀，非已验证位点。')
    return out


def op_enrich(req):
    """基因列表 -> GO/KEGG 超几何富集 + 候选基因打分（gap4/gap7）；enrichment_not_cause。"""
    from collections import defaultdict as _dd
    from math import lgamma as _lg, exp as _exp
    genes = req.get('genes')
    if isinstance(genes, str):
        genes = [g for g in genes.replace(',', ' ').split() if g]
    if not genes:
        return {'status': 'UNRESOLVED', 'error': 'provide genes list', 'warnings': []}
    genes = list(dict.fromkeys([str(g).strip() for g in genes if str(g).strip()]))

    def _lc(a, b):
        return _lg(a + 1) - _lg(b + 1) - _lg(a - b + 1)

    def _hpmf(k, N, K, n):
        lo = max(0, n + K - N)
        hi = min(K, n)
        if k < lo or k > hi:
            return 0.0
        return _exp(_lc(K, k) + _lc(N - K, n - k) - _lc(N, n))

    def _htail(k0, N, K, n):
        lo = max(0, n + K - N)
        hi = min(K, n)
        if k0 <= lo or k0 > hi:
            return 1.0
        return min(1.0, sum(_hpmf(k, N, K, n) for k in range(k0, hi + 1)))

    go = _dd(set)
    kegg = _dd(set)
    for r in run('SELECT DISTINCT gd.gene_id g, ig.go_id t FROM gene_domain gd JOIN ipr_go ig ON ig.ipr=gd.ipr', ()):
        go[r['t']].add(r['g'])
    # gap5 跨物种注释移植：可选并入 ortholog_transfer 推断的 GO（默认关闭，与原生注释分开）
    used_transferred = False
    if req.get('include_transferred'):
        try:
            for r in run('SELECT DISTINCT gene_id g, go_id t FROM gene_annot_transferred', ()):
                go[r['t']].add(r['g'])
            used_transferred = True
        except Exception:
            used_transferred = False
    for r in run("SELECT DISTINCT gene_id g, pathway_id t FROM gene_kegg WHERE pathway_id IS NOT NULL AND pathway_id!=''", ()):
        kegg[r['t']].add(r['g'])
    knames = {r['id']: r['name'] for r in run('SELECT id,name FROM kegg_pathway', ())}

    def _do(term_genes, axis):
        bg = set().union(*term_genes.values()) if term_genes else set()
        N = len(bg)
        lb = [g for g in genes if g in bg]
        n = len(lb)
        rows = []
        if n and N:
            for term, gs in term_genes.items():
                K = len(gs)
                k = sum(1 for g in lb if g in gs)
                if k == 0:
                    continue
                exp_ = n * K / N
                if k < exp_:
                    continue
                rows.append({'axis': axis, 'term': term, 'K': K, 'k': k, 'n': n, 'N': N,
                             'expected': round(exp_, 2), 'p': _htail(k, N, K, n)})
        return rows

    rows = _do(go, 'GO') + _do(kegg, 'KEGG')
    rows.sort(key=lambda x: x['p'])
    m = len(rows)
    prev = 1.0
    order = sorted(range(m), key=lambda i: rows[i]['p'])
    for rank in range(m - 1, -1, -1):
        i = order[rank]
        prev = min(prev, rows[i]['p'] * m / (rank + 1))
        rows[i]['fdr'] = min(1.0, prev)
    for r in rows:
        if r['axis'] == 'KEGG':
            r['name'] = knames.get(r['term'], '')
    cand = []
    for g in genes:
        ng = sum(1 for t, gs in go.items() if g in gs)
        nk = sum(1 for t, gs in kegg.items() if g in gs)
        cand.append({'gene': g, 'n_go_terms': ng, 'n_kegg_pathways': nk, 'annotation_score': ng + 2 * nk})
    cand.sort(key=lambda x: x['annotation_score'], reverse=True)
    warns = ['enrichment_not_cause：超几何过表达=统计富集，非因果/功能验证；背景限于有注释基因；'
             'GO 无术语名仅报 go_id；小列表统计力有限。']
    if used_transferred:
        warns.append('include_transferred=true：GO 背景含 ortholog_transfer 推断注释(基因型由 Arabidopsis 同源移植，'
                     'orthology_not_functional_identity)，非苹果实验证据；结果需分开解读。')
    return {'status': 'OK', 'input_genes': len(genes), 'include_transferred': used_transferred,
            'enriched': rows, 'candidates': cand, 'warnings': warns}


def handle(req):
    """单次请求处理（常驻 worker 与一次性 CLI 共用）。返回响应 dict。"""
    # Reject local-only cutover DBs before consulting any old disk cache.
    if Path(DB).is_file():
        from contextlib import closing
        from resource_manager.native_snapshot import is_clone
        try:
            with closing(sqlite3.connect(Path(DB).resolve().as_uri()+'?mode=ro',uri=True)) as probe:
                if is_clone(probe):return {'status':'BLOCKED','reason':'native clone local-test only; host transport not cleared'}
        except sqlite3.Error:return {'status':'BLOCKED','reason':'database cannot be checked read-only'}
    op = req.get('op')
    if op in CACHEABLE_OPS:
        cached = _qc_get(req)
        if cached is not None:
            return json.loads(cached)
    result = _dispatch_read_or_review(req)
    if op in CACHEABLE_OPS and result.get('status') == 'OK':
        _qc_put(req, json.dumps(result, ensure_ascii=False))
    return result


def _dispatch_read_or_review(req):
    """Existing operation dispatch. Host callers MUST enter through handle().
    Local acceptance harness uses only a fixed read-only subset, with injected
    registered-table connections; it never calls the review/write operation.
    """
    op = req.get('op')
    res = {'op': op, 'status': 'OK', 'limit': None, 'offset': None,
           'applied_filters': {}, 'dataset_versions': {}, 'warnings': []}
    try:
        limit, offset = _limits(req)
        res['limit'] = limit
        res['offset'] = offset

        if op == 'germplasm':
            q = req.get('q')
            where, args = '', []
            if q:
                where = 'WHERE Name LIKE ? OR Cultivar LIKE ? OR Alias LIKE ? OR "Institutional Name" LIKE ?'
                args = ['%' + q + '%'] * 4
            res['applied_filters'] = {'q': q}
            base = 'SELECT * FROM gdr_germplasm ' + where
            res['total'] = count(base, args)
            res['rows'] = run(base + ' ORDER BY rowid LIMIT ? OFFSET ?', tuple(args) + (limit, offset))

        elif op == 'qtl':
            trait = req.get('trait', '')
            org = req.get('organism', '')
            concept = req.get('concept', '')
            where, args = [], []
            if concept in CONCEPTS:
                # R2_01：与 trait_overview/relations/aggregate 共用术语集合与 exact 口径
                _ts = _concept_termset(concept)
                terms = _ts[2] if _ts else []
                excluded_rows = (_ts[1] if _ts else [])
                if terms:
                    where.append('lower("Trait Name") IN (' + ','.join('?' * len(terms)) + ')')
                    args.extend(terms)
                else:
                    where.append('lower("Trait Name") IN (\'\')')
                _rej_terms = [(r.get('raw_term') or '').strip().lower() for r in excluded_rows
                              if (r.get('review_status') == 'rejected' or (r.get('mapping_type') or '').upper() == 'REJECTED'
                                  or (r.get('review_status') is None and (r.get('mapping_type') or '').upper() == 'REJECTED')) and (r.get('raw_term') or '').strip()]
                if _rej_terms:
                    where.append('lower("Trait Name") NOT IN (' + ','.join('?' * len(_rej_terms)) + ')')
                    args.extend(_rej_terms)
                _cstats = _concept_stats(terms)
                res['expansion'] = {'concept': concept, 'terms': terms,
                                    'excluded': [r.get('raw_term') for r in excluded_rows],
                                    'match_mode': 'exact_term_union', 'mapping_version': MAPPING_VERSION,
                                    'n_exact_union': _cstats['n_exact_union'],
                                    'n_like_extension': _cstats['n_like_union'] - _cstats['n_exact_union']}
            elif trait:
                where.append('lower("Trait Name") LIKE ?')
                args.append('%' + trait.lower() + '%')
            tc, ta = _taxon_clause(org)
            if tc:
                where.append(tc)
                args.append(ta)
            res['applied_filters'] = {'trait': trait, 'concept': concept, 'organism': org}
            base = 'SELECT * FROM gdr_qtl' + (' WHERE ' + ' AND '.join(where) if where else '')
            res['total'] = count(base, args)
            rows = run(base + ' ORDER BY "QTL/GWAS Label" LIMIT ? OFFSET ?', tuple(args) + (limit, offset))
            for r in rows:
                r['statistic_scale'] = 'unknown'
            res['rows'] = rows
            if rows:
                res['warnings'].append('P value 字段尺度不明（多记录>1，疑为 -log10P），不得据此排序或解释显著性；已标注 statistic_scale=unknown。')
            res['dataset_versions'] = {'gdr_qtl': 'as_loaded'}

        elif op == 'gene':
            gid = req.get('id')
            name = req.get('name')
            rows = []
            match_type = None
            if gid:
                rows = run('SELECT * FROM gddh13_gene WHERE gene_id = ? LIMIT ? OFFSET ?', (gid.replace('gene:', ''), limit, offset))
                match_type = 'gene_id_exact'
            elif name:
                rows = run('SELECT * FROM gddh13_gene WHERE name = ? LIMIT ? OFFSET ?', (name, limit, offset))
                match_type = 'name_exact'
                if not rows:
                    rows = run('SELECT * FROM gddh13_gene WHERE name LIKE ? ORDER BY gene_id LIMIT ? OFFSET ?', ('%' + name + '%', limit, offset))
                    match_type = 'name_partial'
                if not rows:
                    core = _core_symbol(name)
                    alias = _expand_alias(name)
                    rows = run('SELECT g.gene_id,g.name,g.chr,g.start,g.end,g.strand,a.symbol,a.description,a.evalue '
                               'FROM gene_annot a JOIN gddh13_gene g ON g.gene_id=a.gene_id '
                               'WHERE lower(a.symbol) LIKE ? OR lower(a.description) LIKE ? '
                               'ORDER BY (lower(a.symbol) = ?) DESC, CAST(a.evalue AS REAL) ASC, g.gene_id LIMIT ? OFFSET ?',
                               ('%' + core + '%', '%' + alias.lower() + '%', core, limit, offset))
                    match_type = 'symbol_or_alias_best_homolog'
                    res['alias'] = alias
                    res['note'] = '按 swissprot 符号/功能描述别名匹配（最佳同源）；用 chr/坐标核验目标位点，勿把同源符号等同同一基因。'
            res['matched_by'] = match_type
            res['applied_filters'] = {'id': gid, 'name': name}
            res['total'] = len(rows)
            # FIX-06: attach each gene's own transcripts
            for r in rows:
                gid2 = r['gene_id']
                tx = run('SELECT * FROM gddh13_mrna WHERE gene_id = ? ORDER BY mrna_id LIMIT 50', (gid2,))
                r['transcripts'] = tx
                r['transcript_count'] = len(tx)
                r['match_type'] = match_type
            res['rows'] = rows
            res['warnings'].append('符号/描述匹配得到的是最佳序列同源（match_type=symbol_or_alias_best_homolog），不等于同一功能基因，请用坐标/组装核验。')

        elif op == 'marker':
            name = req.get('name')
            chr_ = req.get('chr')
            start = req.get('start')
            end = req.get('end')
            assembly = req.get('assembly') or 'GDDH13'
            if name:
                res['applied_filters'] = {'name': name}
                base = 'SELECT * FROM gdr_marker WHERE "Marker Name" = ? OR "Unique Name" = ?'
                res['total'] = count(base, [name, name])
                res['rows'] = run(base + ' ORDER BY "Marker Name" LIMIT ? OFFSET ?', (name, name, limit, offset))
            elif chr_:
                # FIX-03: reject non-numeric coordinates instead of casting to 0
                try:
                    lo = int(start)
                except Exception:
                    raise ValueError('start 必须为整数坐标（收到 %r）' % (start,))
                try:
                    hi = int(end)
                except Exception:
                    raise ValueError('end 必须为整数坐标（收到 %r）' % (end,))
                if lo > hi:
                    raise ValueError('start 不能大于 end')
                # FIX-04: assembly-safe interval; require numeric start column
                where = ('Landmark = ? AND Genome LIKE ? AND "Genome Position (Start)" GLOB \'[0-9]*\' '
                         'AND CAST("Genome Position (Start)" AS INTEGER) >= ? AND CAST("Genome Position (Start)" AS INTEGER) <= ?')
                args = [chr_, '%' + assembly + '%', lo, hi]
                res['applied_filters'] = {'chr': chr_, 'start': lo, 'end': hi, 'assembly': assembly}
                base = 'SELECT * FROM gdr_marker WHERE ' + where
                res['total'] = count(base, args)
                res['rows'] = run(base + ' ORDER BY CAST("Genome Position (Start)" AS INTEGER), "Marker Name" LIMIT ? OFFSET ?',
                                  tuple(args) + (limit, offset))
                res['dataset_versions'] = {'gdr_marker_assembly': assembly}
            else:
                raise ValueError('marker 查询需提供 name，或 chr+start+end(+assembly)')

        elif op == 'accession':
            src = req.get('source') or 'genesys_malus'
            # FIX-07: no silent fallback
            if src not in GENESYS:
                raise ValueError('未知数据源 %r；可用：%s' % (src, ', '.join(sorted(GENESYS))))
            q = req.get('q', '')
            res['applied_filters'] = {'source': src, 'q': q}
            base = 'SELECT * FROM "%s" WHERE INSTCODE LIKE ? OR ACCENUMB LIKE ? OR ACCENAME LIKE ?' % src
            args = [q, q, '%' + q + '%']
            res['total'] = count(base, args)
            res['rows'] = run(base + ' ORDER BY ACCENUMB LIMIT ? OFFSET ?', tuple(args) + (limit, offset))
            res['dataset_versions'] = {src: 'as_loaded'}

        elif op == 'nearby':
            chr_ = req.get('chr')
            assembly = req.get('assembly') or 'GDDH13'
            if not chr_:
                raise ValueError('nearby 需提供 chr')
            try:
                lo = int(req.get('start'))
            except Exception:
                raise ValueError('start 必须为整数坐标')
            try:
                hi = int(req.get('end'))
            except Exception:
                raise ValueError('end 必须为整数坐标')
            if lo > hi:
                raise ValueError('start 不能大于 end')
            org = req.get('organism', '')
            mwhere = ('Landmark = ? AND Genome LIKE ? AND "Genome Position (Start)" GLOB \'[0-9]*\' '
                      'AND CAST("Genome Position (Start)" AS INTEGER) BETWEEN ? AND ?')
            margs = [chr_, '%' + assembly + '%', lo, hi]
            markers = run('SELECT * FROM gdr_marker WHERE ' + mwhere + ' ORDER BY CAST("Genome Position (Start)" AS INTEGER) LIMIT ?',
                          tuple(margs) + (limit,))
            base_q = 'SELECT * FROM gdr_qtl WHERE Location LIKE ? AND Genome LIKE ?'
            qargs = [chr_ + ':%', '%' + assembly + '%']
            tc, ta = _taxon_clause(org)
            if tc:
                base_q += ' AND ' + tc
                qargs.append(ta)
            pool = run(base_q + ' LIMIT 4000', qargs)

            def _locpos(s):
                try:
                    tail = str(s).split(':', 1)[1].split('..')[0]
                    digits = ''.join([c for c in tail if c.isdigit()])
                    return int(digits) if digits else None
                except Exception:
                    return None

            qtls = []
            for r in pool:
                p = _locpos(r.get('Location') or '')
                if p is not None and lo <= p <= hi:
                    r['statistic_scale'] = 'unknown'
                    qtls.append(r)
                if len(qtls) >= limit:
                    break
            res['applied_filters'] = {'chr': chr_, 'start': lo, 'end': hi, 'assembly': assembly, 'organism': org}
            res['markers'] = markers
            res['qtls'] = qtls
            res['rows'] = markers
            res['total'] = len(markers) + len(qtls)
            res['dataset_versions'] = {'assembly': assembly}
            res['warnings'].append('区间重叠≠因果或同一基因；标记为位点，非按品种基因型。')

        elif op == 'aggregate':
            # real SQL aggregation (WP4/WP2): counts computed by DB, not by model
            ds = req.get('dataset', 'gdr_germplasm')
            field = req.get('group_by', 'Country')
            if ds not in AGG_ALLOW:
                raise ValueError('aggregate 不支持的 dataset %r' % ds)
            if field not in AGG_ALLOW[ds]:
                raise ValueError('aggregate 不支持 %s 的 group_by %r；可用：%s' % (ds, field, ', '.join(AGG_ALLOW[ds])))
            where, args = [], []
            if ds == 'gdr_qtl':
                concept = req.get('concept', '')
                trait = req.get('trait', '')
                org = req.get('organism', '')
                if concept in CONCEPTS:
                    # R2_01：与 trait_overview/relations/qtl 共用术语集合与 exact 口径；
                    # 另算分母 canonical 数用于分区不变式校验。
                    _ts = _concept_termset(concept)
                    terms = _ts[2] if _ts else []
                    if terms:
                        where.append('lower("Trait Name") IN (' + ','.join('?' * len(terms)) + ')')
                        args.extend(terms)
                    else:
                        where.append('lower("Trait Name") IN (\'\')')
                    _cstats = _concept_stats(terms)
                    res['query_scope'] = {'match_mode': 'exact_term_union',
                                          'denominator': 'gdr_qtl 记录行',
                                          'n_exact_union': _cstats['n_exact_union'],
                                          'n_like_extension': _cstats['n_like_union'] - _cstats['n_exact_union']}
                elif trait:
                    where.append('lower("Trait Name") LIKE ?')
                    args.append('%' + trait.lower() + '%')
                tc, ta = _taxon_clause(org)
                if tc:
                    where.append(tc)
                    args.append(ta)
            res['applied_filters'] = {'dataset': ds, 'group_by': field, 'concept': req.get('concept', ''),
                                      'trait': req.get('trait', ''), 'organism': req.get('organism', '')}
            if field == 'Chromosome' and ds == 'gdr_qtl':
                grp_expr = "substr(Location,1,instr(Location,':')-1)"
            else:
                grp_expr = '"%s"' % field
            sql = 'SELECT %s AS grp, COUNT(*) AS n FROM "%s"' % (grp_expr, ds)
            if where:
                sql += ' WHERE ' + ' AND '.join(where)
            sql += ' GROUP BY %s ORDER BY n DESC LIMIT 200' % grp_expr
            res['groups'] = run(sql, args)
            res['total'] = len(res['groups'])
            res['rows'] = res['groups']
            # R2_01 分区计数不变式：各分组之和 ≤ 过滤后分母（等号仅当分组键无空值）；
            # 若 sum > denominator 说明聚合逻辑有缺陷，必须显式警告而非静默。
            denom_sql = 'SELECT COUNT(*) n FROM "%s"' % ds + (' WHERE ' + ' AND '.join(where) if where else '')
            denom = run(denom_sql, args)[0]['n']
            res['denominator_n'] = denom
            if 'query_scope' in res:
                res['query_scope']['taxon'] = req.get('organism') or '全部物种（未过滤）'
                res['query_scope']['denominator_after_taxon_filter'] = denom
            part_sum = sum(g['n'] for g in res['groups'])
            if part_sum > denom:
                res['warnings'].append('partition_invariant_violation：分组计数和 %d > 分母 %d，聚合逻辑存在重复计数缺陷，结果不可用于科研结论。' % (part_sum, denom))
            elif part_sum < denom:
                res['warnings'].append('partition_note：分组计数和 %d < 分母 %d（差 %d 条的分组键为空值，未列入任何分组）；分母为过滤后记录总数。' % (part_sum, denom, denom - part_sum))
            res['warnings'].append('计数为记录数，不等于独立品种/材料数；护照去重需身份核验。')

        elif op == 'sequence':
            sid = req.get('id')
            kind = req.get('kind', 'mrna')
            if not sid:
                raise ValueError('sequence 需提供 id')
            if kind not in ('mrna', 'prot'):
                raise ValueError('kind 必须为 mrna 或 prot')
            path = os.path.join(BASE, 'gdr', 'GDDH13_v1.1_mrna.fasta.gz' if kind == 'mrna' else 'GDDH13_v1.1_prot.fasta.gz')
            s = seq(path, sid)
            res['rows'] = [{'id': sid, 'kind': kind, 'length': len(s), 'sequence': s}] if s else []
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'id': sid, 'kind': kind}

        elif op == 'resolve':
            res['rows'] = resolve_entity(req.get('q', ''), min(int(req.get('limit') or 8), 20))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': req.get('q', '')}

        elif op in ('entity', 'entity_graph'):
            kind = (req.get('type') or '').lower()
            eid = req.get('id') or ''
            fn = ENTITY_FUNCS.get(kind)
            if not fn:
                raise ValueError('entity 不支持的 type %r（可用 gene/qtl/marker/accession/cultivar/domain/pathway/trait_term）' % kind)
            if not eid:
                raise ValueError('entity 需提供 id')
            graph, row = fn(eid)
            if graph is None:
                res['status'] = 'UNRESOLVED'
                res['applied_filters'] = {'type': kind, 'id': eid}
                res['warnings'].append('未解析到该实体；不猜测、不生成占位节点。')
            else:
                res.update(graph)
                res['applied_filters'] = {'type': kind, 'id': eid}
                res['total'] = len(graph['edges'])
                if op == 'entity':
                    res['attributes'] = row
                for e in graph['edges']:
                    if e['semantic_status'] in ('homology_not_identity', 'association_not_causation', 'interval_overlap_not_causal'):
                        res['warnings'].append('语义限定：%s（%s）' % (e['semantic_status'], e['predicate']))

        elif op == 'trait_stats':
            raw = req.get('traits') or ''
            terms = raw if isinstance(raw, list) else [x for x in raw.split(',') if x.strip()]
            res['rows'] = _trait_stats(terms, min(int(req.get('limit') or 50), 200))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'traits': terms}
            res['warnings'].append('计数为记录数，不等于独立品种/材料数；性状术语为源字段原文。')

        elif op == 'associations':
            if (req.get('type') or 'gene').lower() != 'gene':
                raise ValueError('associations 目前仅支持 type=gene')
            eid = req.get('id') or ''
            graph, row = _gene_entity(eid)
            if graph is None:
                res['status'] = 'UNRESOLVED'
                res['applied_filters'] = {'type': 'gene', 'id': eid}
            else:
                res['center'] = graph['center']
                res['edges'] = [e for e in graph['edges'] if e['predicate'] in ('overlaps_qtl_interval', 'overlaps_marker_interval')]
                res['total'] = len(res['edges'])
                res['absent_relations'] = [a for a in graph['absent_relations'] if a['relation'] in ('overlaps_qtl_interval', 'overlaps_marker_interval')]
                res['applied_filters'] = {'type': 'gene', 'id': eid}
                res['warnings'].append('候选关联：同组装区间重叠，非因果、非同一基因；需功能证据方能升级。')

        elif op == 'region_candidates':
            chr_ = req.get('chr') or ''
            s = int(float(req.get('start'))); e = int(float(req.get('end')))
            if e < s:
                s, e = e, s
            kws = req.get('keywords') or []
            if isinstance(kws, str):
                kws = [x for x in kws.split(',') if x.strip()]
            res['rows'] = _region_candidates(chr_, s, e, kws, min(int(req.get('limit') or 50), 200))
            res['total'] = len(res['rows'])
            labs = set()
            for r in res['rows']:
                for t in r['traits']:
                    labs.add(t['label'])
            if res['total'] > 3 and len(labs) <= 2:
                res['warnings'].append('多数候选共享同一 QTL/GWAS 区间（共 ' + str(len(labs)) + ' 个标签），其"证据数"并非相互独立。')
            res['applied_filters'] = {'chr': chr_, 'start': s, 'end': e, 'keywords': kws}
            res['warnings'].append('排序为简化分项（证据数/注释/关键词/距离），非 KnetMiner SDR；分数只用于区内比较。')
            res['warnings'].append('候选≠因果：区间重叠与注释均非功能验证。')

        elif op == 'paths':
            eid = req.get('id') or ''
            kws = req.get('keywords') or []
            if isinstance(kws, str):
                kws = [x for x in kws.split(',') if x.strip()]
            pr = _paths_for_gene(eid, kws, min(int(req.get('limit') or 20), 100))
            if pr is None:
                res['status'] = 'UNRESOLVED'
                res['applied_filters'] = {'type': 'gene', 'id': eid}
            else:
                res['center'] = pr['gene']['gene_id']
                res['paths'] = pr['paths']
                res['total'] = len(pr['paths'])
                # R2_03：邻近区间单独呈现（显式 distance_bp），不混入证据路径
                res['near_intervals'] = pr.get('near_intervals', [])
                res['near_note'] = pr.get('near_note')
                res['applied_filters'] = {'type': 'gene', 'id': eid, 'keywords': kws}
                if not pr['paths']:
                    res['absent_relations'] = [{'relation': 'path_to_trait', 'reason': '该基因区间内无匹配性状的 QTL/GWAS 路径' + ('（关键词过滤后）' if kws else '')}]
                res['warnings'].append('每条路径为证据链，非因果断言；overlaps_qtl_interval 为候选区间重叠。')

        elif op == 'relations':
            rel = op_relations(req)
            res.update(rel)

        elif op == 'graph_overview':
            res.update(op_graph_overview(req))

        elif op == 'gene_network':
            eid = req.get('id') or ''
            kws = req.get('keywords') or []
            if isinstance(kws, str):
                kws = [x for x in kws.split(',') if x.strip()]
            net = _gene_network(eid, kws)
            if net is None:
                res['status'] = 'UNRESOLVED'
                res['applied_filters'] = {'type': 'gene', 'id': eid}
            else:
                res.update(net)
                res['total'] = len(net['edges'])
                res['applied_filters'] = {'type': 'gene', 'id': eid, 'keywords': kws}
                if net['truncated']:
                    res['warnings'].append('子图按上限截断（节点≤300/边≤500），未显示部分不丢失，可经 /entity 与 /paths 分查。')
                res['warnings'].append('合并子图=1跳实体图+2跳证据路径；证据链非因果断言，semantic_status 逐边标注。')

        elif op == 'mappings':
            concept = req.get('concept', '')
            items = MAPPINGS
            if concept:
                items = [m for m in MAPPINGS if m.get('concept') == concept]
            res['version'] = MAPPING_VERSION
            res['rows'] = items
            res['total'] = len(items)
            res['applied_filters'] = {'concept': concept}
            res['warnings'].append('映射为待审语义登记（review_status），非等同或因果；candidate/related 不等于 identity。')

        elif op == 'annotations':
            gid = req.get('id') or ''
            graph, row = _gene_entity(gid)
            if graph is None:
                res['status'] = 'UNRESOLVED'
                res['applied_filters'] = {'id': gid}
            else:
                preds = ('has_domain', 'annotated_by_go', 'has_ko', 'member_of_pathway')
                res['center'] = graph['center']
                res['rows'] = [e for e in graph['edges'] if e['predicate'] in preds]
                res['total'] = len(res['rows'])
                res['absent_relations'] = [a for a in graph['absent_relations'] if a['relation'] in preds]
                res['applied_filters'] = {'id': gid}
                res['warnings'].append('annotation_not_function / pathway_membership：注释与通路归属均非功能验证或因果。')

        elif op == 'pathways':
            q = (req.get('q') or '').strip()
            where, args = '', []
            if q:
                where = 'WHERE p.id LIKE ? OR lower(p.name) LIKE lower(?)'
                args = ['%' + q + '%', '%' + q + '%']
            base = ('SELECT p.id, p.name, COUNT(DISTINCT k.gene_id) AS n_genes, COUNT(DISTINCT k.ko) AS n_ko '
                    'FROM kegg_pathway p LEFT JOIN gene_kegg k ON k.pathway_id=p.id ' + where +
                    ' GROUP BY p.id ORDER BY n_genes DESC, p.id LIMIT ?')
            res['rows'] = run(base, tuple(args) + (min(limit, 200),))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': q}
            res['warnings'].append('pathway_membership：通路归属非因果；KEGG 学术许可（非商用）。')

        elif op == 'literature':
            q = (req.get('q') or '').strip()
            where, args = 'WHERE 1=1', []
            if q:
                where += ' AND (gene_id LIKE ? OR trait_term LIKE ? OR sentence LIKE ? OR pmid=?)'
                args = ['%' + q + '%', '%' + q + '%', '%' + q + '%', q]
            res['rows'] = run('SELECT * FROM literature_edge ' + where + ' ORDER BY score DESC LIMIT ?', tuple(args) + (limit,))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': q}
            res['warnings'].append('cooccurrence_not_claim：摘要/题录级共现弱证据，非全文断言。')

        elif op == 'orthologs':
            gid = req.get('id') or ''
            res['rows'] = run('SELECT * FROM ortholog WHERE gene_id=? OR ortholog_id=? ORDER BY score DESC LIMIT ?', (gid, gid, limit))
            for row in res['rows']:
                row['confidence_profile'] = _confidence_profile(gid if str(row.get('gene_id')) == str(gid) else row.get('gene_id'),
                                                                provider_score=row.get('score'), orthology_type=row.get('type'))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'id': gid}
            if res['rows']:
                res['warnings'].append('orthology_not_identity：同源≠相同功能；score=Ensembl Compara 原始置信（保留原值）；identity_mapping 为坐标桥独立评估；功能迁移默认未建立。')
            else:
                res['warnings'].append('该基因暂无同源记录（可能未过坐标桥或无 Compara 同源）；如实返回为空，不猜测。')

        elif op == 'ppi':
            gid = req.get('id') or ''
            res['rows'] = run('SELECT gene_a, gene_b, experimental, database_annot, textmining, coexpression, neighborhood, fusion, combined_score, source_version '
                              'FROM protein_interaction WHERE gene_a=? OR gene_b=? ORDER BY combined_score DESC LIMIT ?', (gid, gid, limit))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'id': gid}
            if res['rows']:
                direct = any('v12.0 direct' in (r.get('source_version') or '') for r in res['rows'])
                if direct:
                    res['warnings'].append('functionally_associated_with：STRING 对苹果的定义是蛋白功能关联网络（含直接物理互作、间接关联与知识转移），非全部为物理互作；直连边（v12.0, taxid 3750, 精确蛋白序列桥）仅有 combined_score、无渠道分解；combined_score≥700 为高置信子集。')
                else:
                    res['warnings'].append('interaction_transferred_by_orthology：本表经拟南芥直系同源（one2one）转移，非苹果实验证据；渠道分列见列名（experimental/database_annot/textmining/coexpression/neighborhood/fusion）。')
            else:
                res['warnings'].append('该基因暂无 STRING 功能关联记录；如实返回为空。')

        elif op == 'phenotype':
            q = (req.get('q') or '').strip()
            trait = (req.get('trait') or '').strip()
            where, args = 'WHERE 1=1', []
            if q:
                where += ' AND (accession LIKE ? OR species LIKE ?)'
                args += ['%' + q + '%', '%' + q + '%']
            if trait:
                where += ' AND trait LIKE ?'
                args.append('%' + trait + '%')
            res['rows'] = run('SELECT * FROM phenotype ' + where + ' ORDER BY accession, trait, year LIMIT ?', tuple(args) + (limit,))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': q, 'trait': trait}
            if res['rows']:
                res['warnings'].append('phenotype_observation：品种表型观测值；年份/处理见 year/treatment 列；不同数据集方法口径不可直接合并。')
            else:
                res['warnings'].append('本地 phenotype 表暂无匹配记录；如实返回为空。')

        elif op == 'pedigree':
            q = (req.get('q') or '').strip()
            where, args = 'WHERE 1=1', []
            if q:
                where += ' AND (accession LIKE ? OR maternal_parent LIKE ? OR paternal_parent LIKE ?)'
                args += ['%' + q + '%'] * 3
            res['rows'] = run('SELECT * FROM pedigree ' + where + ' ORDER BY accession LIMIT ?', tuple(args) + (limit,))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': q}
            if res['rows']:
                res['warnings'].append('pedigree_record：育种材料亲本记录（Howard 2021）；系谱为亲本名记录，非完整系谱图；部分材料缺一方亲本（如实留空）。')
            else:
                res['warnings'].append('本地 pedigree 表暂无匹配记录；如实返回为空。')

        elif op == 'trait_terms':
            q = (req.get('q') or '').strip()
            where, args = '', []
            if q:
                where = 'WHERE term LIKE ? OR variable LIKE ? OR co_id=?'
                args = ['%' + q + '%', '%' + q + '%', q]
            res['rows'] = run('SELECT * FROM trait_term ' + where + ' ORDER BY co_id LIMIT ?', tuple(args) + (limit,))
            res['total'] = len(res['rows'])
            res['applied_filters'] = {'q': q}
            res['warnings'].append('全部 candidate：须人工审后才可升 validated；不做同义强配。')

        elif op == 'trait_overview':
            # W01 性状遗传基础：一个 GDR 性状词 → CO_370 观测变量候选 + QTL/GWAS 研究清单；
            # 若 q/concept 命中 mappings.json 的概念键（如 fruit_acidity），按映射展开为多个源术语
            # 并集查询（REJECTED 术语始终排除；pending 映射在响应中如实标注）。
            tq = (req.get('q') or '').strip()
            concept_key = (req.get('concept') or '').strip()
            if not tq and not concept_key:
                res['status'] = 'UNRESOLVED'
                res['warnings'].append('缺少性状参数 q 或 concept')
            else:
                key = concept_key or re.sub(r'[^a-z0-9]+', '_', tq.lower()).strip('_')
                concept_rows = _concept_terms(key)
                if concept_rows is not None:
                    # R2_01：术语集合判定统一走 _concept_termset（拒绝/组织范围排除口径唯一）。
                    ts = _concept_termset(key)
                    included, _ex_rows, terms = ts
                    excluded = [{'term': r['raw_term'], 'reason': ('anatomical_scope:' + (r.get('anatomical_scope') or '')
                                 if (r.get('review_status') != 'rejected' and (r.get('mapping_type') or '').upper() != 'REJECTED')
                                 else (r.get('restrictions') or [r.get('mapping_type')])[0])} for r in _ex_rows]
                    ph = ','.join('?' * len(terms)) if terms else "''"
                    low = tuple(t for t in terms) if terms else ('',)
                    total = run('SELECT count(*) n FROM gdr_qtl WHERE lower("Trait Name") IN (' + ph + ')', low)[0]['n'] if terms else 0
                    by_term = {r['l']: r['n'] for r in run('SELECT "Trait Name" l, count(*) n FROM gdr_qtl WHERE lower("Trait Name") IN (' + ph + ') GROUP BY "Trait Name"', low)} if terms else {}
                    # R2_01 口径透明：exact IN 为头条口径；LIKE 扩展数仅作候选范围参考
                    cstats = _concept_stats(terms)
                    res['query_scope'] = {'match_mode': 'exact_term_union',
                                          'denominator': 'gdr_qtl 记录行（1 行 = 1 个 QTL/GWAS 记录）',
                                          'taxon': '全部物种（未过滤）',
                                          'n_exact_union': cstats['n_exact_union'],
                                          'n_like_extension': cstats['n_like_union'] - cstats['n_exact_union'],
                                          'like_extension_trait_names': cstats['like_extension_trait_names'],
                                          'scope_note': '头条计数=已审术语精确并集；n_like_extension 为模糊扩展多出的候选记录（未纳入头条，需逐术语审核）'}
                    if cstats['n_like_union'] > cstats['n_exact_union']:
                        res['warnings'].append('counting_semantics：exact 精确并集=' + str(cstats['n_exact_union']) +
                                               '；LIKE 模糊并集=' + str(cstats['n_like_union']) +
                                               '（多出的 ' + str(cstats['n_like_union'] - cstats['n_exact_union']) +
                                               ' 条来自未入映射的源术语写法，仅作候选范围，不计入头条）。')
                    res['concept'] = key
                    res['terms_included'] = [{'term': r['raw_term'], 'mapping_type': r.get('mapping_type'), 'restrictions': r.get('restrictions') or [], 'review_status': r.get('review_status')} for r in included]
                    res['terms_excluded'] = excluded
                    res['by_term'] = by_term
                    res['co_terms'] = run('SELECT co_id, term, variable, unit, status FROM trait_term WHERE lower(term) LIKE lower(?) LIMIT 12', ('%' + key.replace('_', ' ') + '%',))
                    res['studies'] = run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, Organism, Type, Dataset, "Linkage Group" AS lg, '
                                         '"P value" AS p, LOD, R2, "Population/GWAS panel" AS pop, Citation '
                                         'FROM gdr_qtl WHERE lower("Trait Name") IN (' + ph + ') '
                                         'ORDER BY (CASE WHEN LOD IS NULL OR LOD="" THEN -1 ELSE CAST(LOD AS REAL) END) DESC LIMIT 40', low) if terms else []
                    res['n_studies_total'] = total
                    res['total'] = len(res['studies'])
                    res['applied_filters'] = {'concept': key}
                    ab = _alias_by_concept(key)
                    if ab and (ab.get('distinct_from') or ab.get('boundary_note')):
                        res['semantic_boundary'] = {'distinct_from': ab.get('distinct_from') or [],
                                                    'note': ab.get('boundary_note') or ''}
                        res['warnings'].append('semantic_boundary：「' + (ab.get('alias') or key) + '」' +
                                               (('≠ ' + '、'.join(ab['distinct_from'])) if ab.get('distinct_from') else '') +
                                               '；边界为语义断言，不得混同（R05）。')
                    if key == 'chilling_requirement':
                        res['warnings'].append('coordinate_caveat：需冷量记录的连锁图谱坐标为遗传图 cM（CxF 等），不可直接对接 GDDH13 物理 bp；候选基因桥接暂不可用。')
                    res['warnings'].append('concept_expansion：概念「' + key + '」经映射展开为 ' + str(len(terms)) + ' 个源术语（' + str(len(excluded)) + ' 个已排除）；映射多为 pending 审核状态，结果为候选整合。association_not_causation。')
                else:
                    total = run('SELECT count(*) n FROM gdr_qtl WHERE lower("Trait Name")=lower(?)', (tq,))[0]['n']
                    like = False
                    if not total:
                        total = run('SELECT count(*) n FROM gdr_qtl WHERE lower("Trait Name") LIKE lower(?)', ('%' + tq + '%',))[0]['n']
                        like = True
                    res['trait'] = tq
                    res['matched_like'] = like
                    res['n_studies_total'] = total
                    res['co_terms'] = run('SELECT co_id, term, variable, unit, status FROM trait_term WHERE lower(term) LIKE lower(?) LIMIT 12', ('%' + tq + '%',))
                    match_sql = 'lower("Trait Name") LIKE lower(?)' if like else 'lower("Trait Name")=lower(?)'
                    res['studies'] = run('SELECT "QTL/GWAS Label" AS id, "Trait Name" AS trait, Organism, Type, Dataset, "Linkage Group" AS lg, '
                                         '"P value" AS p, LOD, R2, "Population/GWAS panel" AS pop, Citation '
                                         'FROM gdr_qtl WHERE ' + match_sql + ' '
                                         'ORDER BY (CASE WHEN LOD IS NULL OR LOD="" THEN -1 ELSE CAST(LOD AS REAL) END) DESC LIMIT 40', (('%' + tq + '%') if like else tq,))
                    res['total'] = len(res['studies'])
                    res['applied_filters'] = {'q': tq}
                    for a in ALIASES:
                        if a.get('type') == 'trait_concept' and (a.get('source_term') or '').lower() == tq.lower() and (a.get('distinct_from') or a.get('boundary_note')):
                            res['semantic_boundary'] = {'concept_id': a['concept_id'], 'distinct_from': a.get('distinct_from') or [], 'note': a.get('boundary_note') or ''}
                            res['warnings'].append('semantic_boundary：「' + a['alias'] + '」≠ ' + '、'.join(a.get('distinct_from') or []) + '（R05 语义边界，不得混同）')
                            if a['concept_id'] == 'chilling_requirement':
                                res['warnings'].append('coordinate_caveat：需冷量记录为遗传图 cM 坐标，不可对接 GDDH13 物理 bp。')
                            break
                    res['warnings'].append('association_not_causation：QTL/GWAS 为遗传关联，不等于因果或已克隆基因；LOD/P 来自原始记录，口径未必一致。')

        elif op == 'coverage':
            tables = ['gddh13_gene', 'gddh13_mrna', 'gene_annot', 'gdr_qtl', 'gdr_marker', 'gdr_germplasm',
                      'gene_domain', 'ipr_go', 'gene_kegg', 'kegg_pathway', 'gene_exon', 'transcript_structure',
                      'trait_term', 'literature_edge', 'ortholog', 'expression',
                      'ensembl_bridge', 'protein_interaction', 'phenotype', 'pedigree']
            cov = {}
            for t in tables:
                try:
                    cov[t] = run('SELECT COUNT(*) AS n FROM %s' % t, ())[0]['n']
                except Exception:
                    cov[t] = None
            res['coverage'] = cov
            res['etl_version'] = _db_stamp()
            res['rows'] = [{'table': k, 'rows': v} for k, v in cov.items()]
            res['total'] = len(res['rows'])

        elif op == 'genotype':
            res.update(op_genotype(req))

        elif op == 'expression':
            res.update(op_expression(req))

        elif op == 'assoc_scan':
            res.update(op_assoc(req))

        elif op == 'enrich':
            res.update(op_enrich(req))

        elif op == 'workspace':
            res.update(op_workspace(req))

        elif op == 'fulltext_search':
            res.update(op_fulltext_search(req))

        elif op == 'claims':
            res.update(op_claims(req))

        elif op == 'claim_review':
            res.update(op_claim_review(req))

        else:
            raise ValueError('unknown op: %s' % op)

    except Exception as e:
        res['status'] = 'ERROR'
        res['error'] = str(e)
    return res


def main():
    # R2_10 常驻查询进程：ONTBREED_WORKER=1 时进入 JSONL 请求循环（复用连接、免进程启动开销）；
    # 默认保持一次性 CLI 兼容（读单条 JSON → 输出单条 JSON）。
    if os.environ.get('ONTBREED_WORKER') == '1':
        sys.stdout.write(json.dumps({'ok': True, 'worker': 'ready'}) + '\n')
        sys.stdout.flush()
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                res = handle(req)
            except Exception as e:
                res = {'status': 'ERROR', 'error': str(e)}
            sys.stdout.write(json.dumps(res, ensure_ascii=False) + '\n')
            sys.stdout.flush()
        return
    req = json.load(sys.stdin)
    print(json.dumps(handle(req), ensure_ascii=False))


if __name__ == '__main__':
    main()
