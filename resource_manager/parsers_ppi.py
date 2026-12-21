"""Real STRING PPI cache parser.

The apple genome has no STRING taxon coverage. The production table was built
by transferring Arabidopsis STRING interactions through apple<->Arabidopsis
one-to-one orthologs. This parser replays that transformation entirely from
the local STRING response cache plus the same coordinate bridge used for the
ortholog table; it performs no network requests.

Input directory:
  string_cache/*.json
  GDDH13_v1.1_gene_models_20170612.gff3.gz
  ensembl_mdgolden_genes.tsv
  ensembl_mdgolden_homologs.tsv

Semantics: interaction_transferred_by_orthology; not apple experimental
evidence. Channel scores are retained separately.
"""
from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

from .parsers_ortholog import _find_one, _gene_rows, _nchrom

VER = ('STRING v12.5 via cn.string-db.org; transferred from Arabidopsis thaliana '
       '(taxid 3702) through Ensembl Compara one2one orthologs')
SPECIES_AT = 'Arabidopsis thaliana'


def _bridge(root):
    gff = _find_one(root, 'GDDH13_v1.1_gene_models_20170612.gff3.gz')
    genes = _find_one(root, 'ensembl_mdgolden_genes.tsv')
    hom = _find_one(root, 'ensembl_mdgolden_homologs.tsv')
    if not (gff and genes and hom):
        raise FileNotFoundError('PPI bundle needs GFF3, Ensembl genes and homologs')
    ens = {}
    with open(genes, encoding='utf-8') as fh:
        rd = csv.reader(fh, delimiter='\t')
        next(rd, None)
        for row in rd:
            if len(row) < 4 or not row[2].isdigit() or not row[3].isdigit():
                continue
            ens.setdefault(_nchrom(row[1]), []).append((int(row[2]), int(row[3]), str(row[0])))
    for v in ens.values():
        v.sort()
    local = _gene_rows(gff)
    bridge = {}
    for local_id, (chrom, start, end) in local.items():
        cands = []
        for a, b, gid in ens.get(_nchrom(chrom), []):
            if b < start:
                continue
            if a > end:
                break
            ov = min(b, end) - max(a, start)
            if ov > 0:
                cands.append((ov, gid))
        if cands:
            cands.sort(reverse=True)
            bridge[cands[0][1]] = local_id
    at2apple = {}
    seen = set()
    with open(hom, encoding='utf-8') as fh:
        rd = csv.reader(fh, delimiter='\t')
        header = next(rd, [])
        idx = {name: i for i, name in enumerate(header)}
        i_at = idx.get('Arabidopsis thaliana gene stable ID')
        i_type = idx.get('Arabidopsis thaliana homology type')
        if i_at is None:
            raise ValueError('homologs has no Arabidopsis gene column')
        for row in rd:
            if len(row) <= i_at:
                continue
            local_id = bridge.get(row[0])
            at = row[i_at].strip()
            typ = (row[i_type].strip() if i_type is not None and i_type < len(row) else '')
            if not local_id or not at or typ != 'ortholog_one2one':
                continue
            k = (local_id, at)
            if k in seen:
                continue
            seen.add(k)
            at2apple.setdefault(at, []).append(local_id)
    return at2apple


def _load_cache(root):
    cache = _find_one(root, 'string_cache')
    if not cache:
        raise FileNotFoundError('PPI bundle has no string_cache directory')
    at2string = {}
    networks = []
    for p in sorted(Path(cache).glob('*.json')):
        doc = json.loads(p.read_text(encoding='utf-8'))
        if not doc:
            continue
        first = doc[0] if isinstance(doc, list) else None
        if isinstance(first, dict) and 'queryItem' in first:
            for d in doc:
                q, sid = d.get('queryItem'), d.get('stringId')
                if q and sid:
                    at2string[q] = sid
        elif isinstance(first, dict) and 'stringId_A' in first:
            networks.extend(doc)
    return at2string, networks


def parse_ppi_bundle(conn, source, prefix, version):
    root = Path(source)
    at2apple = _bridge(root)
    at2string, networks = _load_cache(root)
    string2at = {v: k for k, v in at2string.items()}
    conn.execute('CREATE TABLE "%sprotein_interaction" '
                 '(gene_a TEXT NOT NULL, gene_b TEXT NOT NULL, experimental REAL, '
                 'database_annot REAL, textmining REAL, coexpression REAL, neighborhood REAL, '
                 'fusion REAL, combined_score REAL, source_version TEXT NOT NULL, '
                 'UNIQUE(gene_a,gene_b))' % prefix)
    seen = set()
    n = 0
    for e in networks:
        sa, sb = e.get('stringId_A'), e.get('stringId_B')
        ata, atb = string2at.get(sa), string2at.get(sb)
        if not ata or not atb or ata == atb:
            continue
        for ga in at2apple.get(ata, []):
            for gb in at2apple.get(atb, []):
                if ga == gb:
                    continue
                key = (ga, gb) if ga < gb else (gb, ga)
                if key in seen:
                    continue
                seen.add(key)
                vals = []
                for field in ('escore', 'dscore', 'tscore', 'ascore', 'nscore', 'fscore', 'score'):
                    raw = e.get(field)
                    try:
                        vals.append(float(raw) * 1000 if raw not in (None, '') and float(raw) else None)
                    except (TypeError, ValueError):
                        vals.append(None)
                conn.execute('INSERT OR IGNORE INTO "%sprotein_interaction" VALUES (?,?,?,?,?,?,?,?,?,?)' % prefix,
                             (key[0], key[1], vals[0], vals[1], vals[2], vals[3], vals[4], vals[5], vals[6], VER))
                n += 1
    return {
        'tables': ['protein_interaction'],
        'counts': {'protein_interaction': conn.execute(
            'SELECT COUNT(*) FROM "%sprotein_interaction"' % prefix).fetchone()[0]},
        'stats': {'at_one2one_genes': len(at2apple), 'resolved_string_ids': len(at2string),
                  'cached_network_rows': len(networks), 'inserted': n},
        'semantic_status': 'interaction_transferred_by_orthology_not_apple_experimental_evidence',
    }


def validate_ppi_bundle(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    n = conn.execute('SELECT COUNT(*) FROM "%sprotein_interaction"' % prefix).fetchone()[0]
    exp = expected.get('protein_interaction')
    checks = [{'check': 'protein_interaction.count', 'value': n, 'expected': exp,
               'status': 'OK' if n > 0 and (exp is None or n == exp) else 'FAIL'}]
    if n <= 0 or (exp is not None and n != exp):
        raise ValueError('protein_interaction count %s != expected %s' % (n, exp))
    bad = conn.execute('SELECT COUNT(*) FROM "%sprotein_interaction" '
                       'WHERE TRIM(COALESCE(gene_a,""))="" OR TRIM(COALESCE(gene_b,""))=""' % prefix).fetchone()[0]
    checks.append({'check': 'protein_interaction.blank_key', 'value': bad,
                   'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('protein_interaction blank key: %d' % bad)
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'interaction_transferred_by_orthology_not_apple_experimental_evidence'}


# RC29 integration: preserve the legacy table contract while retaining both
# provenance classes in a separate evidence table. No network access.
DIRECT_VER = 'STRING v12.0 direct Malus domestica (taxid 3750); unique exact protein sequence bridge; functional association'
DIRECT_FILES = ('3750.protein.links.v12.0.txt.gz', '3750.protein.sequences.v12.0.fa.gz',
                '3750.protein.aliases.v12.0.txt.gz', 'GDDH13_v1.1_prot.fasta.gz')


def _unique_file(root, name):
    paths = [p for p in Path(root).rglob(name) if p.is_file()]
    if len(paths) != 1:
        raise ValueError(f'expected exactly one {name}, found {len(paths)}')
    return paths[0]


def _fasta_records(path):
    identifier, chunks = None, []
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith('>'):
                if identifier is not None:
                    if not chunks: raise ValueError('empty FASTA sequence: ' + identifier)
                    yield identifier, ''.join(chunks).upper()
                identifier, chunks = line[1:].split()[0], []
            else:
                if identifier is None: raise ValueError('sequence before FASTA header')
                chunks.append(line)
    if identifier is not None:
        if not chunks: raise ValueError('empty FASTA sequence: ' + identifier)
        yield identifier, ''.join(chunks).upper()


def _gff_identity(path):
    from collections import defaultdict
    genes, parents = set(), defaultdict(set)
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'): continue
            cols = line.rstrip('\n').split('\t')
            if len(cols) != 9: continue
            attrs = dict(x.split('=', 1) for x in cols[8].split(';') if '=' in x)
            ident = attrs.get('ID', '').removeprefix('gene:').removeprefix('mRNA:').removeprefix('transcript:')
            if cols[2] == 'gene' and ident: genes.add(ident)
            elif cols[2] in ('mRNA', 'transcript') and ident:
                parents[ident].update(x.removeprefix('gene:') for x in attrs.get('Parent', '').split(',') if x)
    if not genes: raise ValueError('no GDDH13 genes found')
    return genes, parents


def _direct_bridge(root):
    from collections import defaultdict, Counter
    genes, parents = _gff_identity(_unique_file(root, 'GDDH13_v1.1_gene_models_20170612.gff3.gz'))
    seq_genes, unresolved_seq = defaultdict(set), set()
    for ident, seq in _fasta_records(_unique_file(root, DIRECT_FILES[3])):
        ident = ident.removeprefix('gene:').removeprefix('mRNA:').removeprefix('transcript:')
        candidates = ({ident} if ident in genes else set()) | parents.get(ident, set())
        if not candidates or not candidates <= genes:
            unresolved_seq.add(seq)
        seq_genes[seq].update(candidates & genes)
    protein_sequences = defaultdict(set)
    for ident, seq in _fasta_records(_unique_file(root, DIRECT_FILES[1])):
        if not ident.startswith('3750.'): raise ValueError('unexpected STRING taxon: ' + ident)
        protein_sequences[ident].add(seq)
    mapping, counts = {}, Counter()
    for ident, seqs in protein_sequences.items():
        if len(seqs) != 1:
            counts['conflicting_protein_id'] += 1; continue
        seq = next(iter(seqs)); candidates = seq_genes.get(seq, set())
        if len(candidates) == 1 and seq not in unresolved_seq:
            mapping[ident] = next(iter(candidates)); counts['resolved'] += 1
        elif candidates or seq in unresolved_seq: counts['ambiguous_or_unresolved_reference'] += 1
        else: counts['no_exact_sequence_match'] += 1
    return mapping, dict(counts)


def parse_ppi_combined(conn, source, prefix, version):
    """Same resource ID as prior transfer bundle; update, not second owner.

    Transfer rows are the existing legacy replay, not independently validated
    orthology. Direct records are exact sequence candidates at gene level.
    The projection prefers direct evidence, never averages different sources.
    """
    root = Path(source)
    for name in DIRECT_FILES: _unique_file(root, name)
    old = parse_ppi_bundle(conn, source, prefix, version)
    p, e = prefix + 'protein_interaction', prefix + 'protein_association_evidence'
    conn.execute(f'CREATE TABLE "{e}" (gene_a TEXT NOT NULL, gene_b TEXT NOT NULL, source_version TEXT NOT NULL, protein_a TEXT NOT NULL, protein_b TEXT NOT NULL, combined_score REAL, semantic_status TEXT NOT NULL, experimental REAL, database_annot REAL, textmining REAL, coexpression REAL, neighborhood REAL, fusion REAL, PRIMARY KEY(gene_a,gene_b,source_version,protein_a,protein_b))')
    conn.execute(f'''INSERT INTO "{e}" SELECT gene_a,gene_b,source_version,'','',combined_score,'legacy_orthology_transfer_candidate',experimental,database_annot,textmining,coexpression,neighborhood,fusion FROM "{p}"''')
    mapping, stats = _direct_bridge(root)
    rows, mapped, skipped = [], 0, 0
    def flush():
        conn.executemany(f'''INSERT INTO "{e}" (gene_a,gene_b,source_version,protein_a,protein_b,combined_score,semantic_status) VALUES (?,?,?,?,?,?,?) ON CONFLICT(gene_a,gene_b,source_version,protein_a,protein_b) DO UPDATE SET combined_score=MAX(combined_score,excluded.combined_score)''', rows)
        rows.clear()
    with gzip.open(_unique_file(root, DIRECT_FILES[0]), 'rt', encoding='utf-8') as f:
        if f.readline().split() != ['protein1','protein2','combined_score']:
            raise ValueError('unexpected STRING links header')
        for line in f:
            a,b,score = line.split(); score = int(score)
            if not 0 <= score <= 1000: raise ValueError('STRING score out of range')
            if not a.startswith('3750.') or not b.startswith('3750.'): raise ValueError('unexpected STRING link taxon')
            ga,gb = mapping.get(a),mapping.get(b)
            if not ga or not gb or ga == gb: skipped += 1; continue
            if ga > gb: ga,gb,a,b = gb,ga,b,a
            rows.append((ga,gb,DIRECT_VER,a,b,score,'functional_association_not_physical_interaction'))
            mapped += 1
            if len(rows) >= 10000: flush()
    flush()
    conn.execute(f'''INSERT INTO "{p}" SELECT gene_a,gene_b,NULL,NULL,NULL,NULL,NULL,NULL,MAX(combined_score),source_version FROM "{e}" WHERE source_version=? GROUP BY gene_a,gene_b,source_version ON CONFLICT(gene_a,gene_b) DO UPDATE SET experimental=NULL,database_annot=NULL,textmining=NULL,coexpression=NULL,neighborhood=NULL,fusion=NULL,combined_score=excluded.combined_score,source_version=excluded.source_version''',(DIRECT_VER,))
    stats.update(mapped_link_rows=mapped, skipped_link_rows=skipped, legacy_transfer_pairs=old['counts']['protein_interaction'])
    if not mapped: raise ValueError('no uniquely mapped direct STRING associations')
    return {'tables':['protein_interaction','protein_association_evidence'], 'stats':stats,
            'counts':{t:conn.execute(f'SELECT COUNT(*) FROM "{prefix+t}"').fetchone()[0] for t in ('protein_interaction','protein_association_evidence')}}


def validate_ppi_combined(conn, prefix, recipe):
    result = validate_ppi_bundle(conn, prefix, recipe)
    p,e = prefix+'protein_interaction',prefix+'protein_association_evidence'
    bad = conn.execute(f'''SELECT COUNT(*) FROM "{e}" WHERE gene_a>=gene_b OR combined_score<0 OR combined_score>1000 OR combined_score IS NULL''').fetchone()[0]
    if bad: raise ValueError(f'invalid association evidence rows: {bad}')
    direct = conn.execute(f'SELECT COUNT(*) FROM "{p}" WHERE source_version=?',(DIRECT_VER,)).fetchone()[0]
    if not direct: raise ValueError('no direct association projection')
    result.update(semantic_status='functional_association_not_physical_interaction; legacy_transfer_candidate', direct_pairs=direct,
                  evidence_rows=conn.execute(f'SELECT COUNT(*) FROM "{e}"').fetchone()[0])
    return result
