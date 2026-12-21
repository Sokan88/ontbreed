"""WP11-B: one data provider for every user.

Read-only over an existing SQLite (developer snapshot, user-built DB, or an
authorised import). No fabricated fallbacks: when something is absent the
answer is an explicit coverage/UNKNOWN result, never a plausible-looking zero.

Operations (contract WP11-B):
    inspect / authorize / acquire / import / normalize / query / neighbors /
    provenance / coverage
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from .resource_compat import install_compat_views

GDDH13_NAME = 'Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation'

ENTITY = {
    'Gene': {'table': 'gddh13_gene', 'pk': 'gene_id', 'label': 'name'},
    'Transcript': {'table': 'gddh13_mrna', 'pk': 'mrna_id', 'label': 'mrna_id'},
    'Marker': {'table': 'gdr_marker', 'pk': '"Unique Name"', 'label': '"Marker Name"'},
    'QTL': {'table': 'gdr_qtl', 'pk': 'rowid', 'label': '"QTL/GWAS Label"'},
    'Accession': {'table': 'gdr_germplasm', 'pk': '"Accession"', 'label': '"Name"'},
    'Cultivar': {'table': 'gdr_germplasm', 'pk': '"Cultivar"', 'label': '"Name"'},
    'TraitTerm': {'table': 'trait_term', 'pk': 'co_id', 'label': 'term'},
    'Domain': {'table': 'gene_domain', 'pk': 'ipr', 'label': 'ipr'},
    'Pathway': {'table': 'kegg_pathway', 'pk': 'id', 'label': 'name'},
}

DATASET_TABLES = {
    'genotype': 'genotype_source',
    'expression': 'expression',
    'phenotype': 'phenotype',
    'qtl': 'gdr_qtl',
    'marker': 'gdr_marker',
    'germplasm_gdr': 'gdr_germplasm',
    'germplasm_genesys': 'genesys_malus',
    'literature': 'literature_doc',
    'pedigree': 'pedigree',
    'interaction': 'protein_interaction',
}
LARGE_TABLES = {'genotype_call', 'protein_interaction', 'gene_domain', 'expression'}


class CoverageError(Exception):
    """Raised instead of inventing data."""


def sha256_file(path, limit=None):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 22)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


class Provider:
    def __init__(self, db_path, science_db=None, registry_dir=None):
        self.db_path = os.path.abspath(db_path)
        self.science_db = os.path.abspath(science_db) if science_db else None
        self.registry_dir = registry_dir
        if not os.path.exists(self.db_path):
            raise CoverageError('database not built at %s' % self.db_path)

    # ---------------------------------------------------------------- access
    def con(self):
        c = sqlite3.connect('file:%s?mode=ro' % self.db_path.replace('\\', '/'), uri=True)
        c.row_factory = sqlite3.Row
        from resource_manager.native_snapshot import check,is_clone
        try:
            if check(c):
                # The old generic Provider has no per-result purpose contract. Only allow
                # explicitly local clone validation, and require all active sources local-use.
                from resource_manager.actions import _permission
                if os.environ.get('ONTBREED_NATIVE_LOCAL_TEST')!='1':raise CoverageError('native clone generic Provider is local-test only')
                for (lic,) in c.execute("SELECT r.license_json FROM rm_resource r JOIN rm_active a USING(resource_id,version)"):
                    if _permission(lic,'local_display')['status']!='OK':raise CoverageError('active resource local display denied')
            install_compat_views(c)
        except Exception:
            c.close();raise
        c.execute('PRAGMA query_only=1')
        return c

    def recovery_query(self, kind, ident, limit=20, purpose='local_display', source=None):
        """Local-only staged recovery resource retrieval; never an approved claim."""
        from resource_manager.recovery_queries import recovery_query
        return recovery_query(self.db_path, kind, ident, limit, purpose, source)

    def native_query(self, kind, ident, limit=20, purpose='local_display', source=None):
        """Local-only native projection; original Provider contracts unchanged."""
        from resource_manager.native_queries import native_query
        return native_query(self.db_path, kind, ident, limit, purpose, source)

    def qtl_catalog_query(self, source_row, purpose='local_display'):
        """Lookup raw GDR record without using it in an apple interval Action."""
        from resource_manager.catalog_queries import qtl_catalog_query
        return qtl_catalog_query(self.db_path,source_row,purpose)

    def fulltext_local_search(self, query, pmcid=None, limit=20, purpose='local_display'):
        from resource_manager.p7_evidence import search
        return search(self.db_path,query,pmcid,limit,purpose)

    def route_source_coverage(self, route_id, purpose='local_display'):
        from pathlib import Path
        from resource_manager.p7_evidence import route_sources
        baseline=json.loads((Path(__file__).resolve().parents[1]/'baseline/research_routes_baseline.json').read_text(encoding='utf-8'))
        match=[r for r in baseline['routes'] if r['id']==route_id]
        if len(match)!=1:return {'status':'BLOCKED','reason':'unknown route'}
        return route_sources(self.db_path,match[0]['source_ids'],purpose)

    def sequence_slice(self, table, ident, start, stop, purpose='local_display'):
        from resource_manager.p7_runtime import sequence_query
        return sequence_query(self.db_path,table,ident,start,stop,purpose)

    def qtl_source_events(self, source_row=None, limit=25, purpose='local_display'):
        from resource_manager.p7_runtime import qtl_events
        return qtl_events(self.db_path,source_row,limit,purpose)

    def science(self, create=False):
        if not self.science_db:
            raise CoverageError('no science sidecar configured')
        if create:
            os.makedirs(os.path.dirname(self.science_db), exist_ok=True)
        c = sqlite3.connect(self.science_db)
        c.row_factory = sqlite3.Row
        return c

    def _tables(self, con, include_temp=False):
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')")]
        if include_temp:
            names += [r[0] for r in con.execute(
                "SELECT name FROM sqlite_temp_master WHERE type='view'")]
        return names

    # ------------------------------------------------------------- inspect
    def inspect(self, exact_counts=True):
        con = self.con()
        tables = self._tables(con)
        ddl = [r[0] or '' for r in con.execute(
            "SELECT sql FROM sqlite_master WHERE type IN ('table','index') ORDER BY name")]
        schema_sha = sha256_text('\n'.join(ddl))
        counts = {}
        for t in tables:
            if t == 'sqlite_stat1':
                continue
            if not exact_counts and t in LARGE_TABLES:
                counts[t] = None
                continue
            try:
                counts[t] = con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
            except Exception:
                counts[t] = None
        stamp = None
        if 'etl_stamp' in tables:
            row = con.execute('SELECT MAX(version) FROM etl_stamp').fetchone()
            stamp = row[0] if row else None
        datasets = {}
        for k, t in DATASET_TABLES.items():
            datasets[k] = {'table': t, 'present': t in tables, 'rows': counts.get(t)}
        gen = []
        if 'genotype_source' in tables:
            for r in con.execute('SELECT * FROM genotype_source'):
                gen.append({k: r[k] for k in r.keys()})
        info = {
            'ok': True,
            'db_path': self.db_path,
            'db_bytes': os.path.getsize(self.db_path),
            'schema_sha256': schema_sha,
            'etl_stamp_max': stamp,
            'tables': len([t for t in tables if t != 'sqlite_stat1']),
            'row_counts': counts,
            'datasets': datasets,
            'genotype_datasets': gen,
            'inspected_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        }
        con.close()
        return info

    # ------------------------------------------------------------ coverage
    def coverage(self, entity):
        spec = ENTITY.get(entity)
        if not spec:
            raise CoverageError('unknown entity type %r' % entity)
        con = self.con()
        tables = self._tables(con, include_temp=True)
        if spec['table'] not in tables:
            return {'ok': False, 'entity': entity, 'state': 'ABSENT',
                    'reason': 'table %s not in this database' % spec['table']}
        n = con.execute('SELECT COUNT(*) FROM "%s"' % spec['table']).fetchone()[0]
        out = {'ok': True, 'entity': entity, 'state': 'PRESENT' if n else 'EMPTY',
               'records': n, 'source_table': spec['table']}
        if entity in ('Gene', 'Marker'):
            if 'assembly' not in out:
                col = 'Genome' if entity == 'Marker' else None
                if col:
                    rows = con.execute('SELECT "%s", COUNT(*) FROM "%s" GROUP BY 1' % (col, spec['table'])).fetchall()
                    out['assemblies'] = {r[0] or '(none)': r[1] for r in rows}
        con.close()
        return out

    # --------------------------------------------------------------- query
    def query(self, entity, ident):
        spec = ENTITY.get(entity)
        if not spec:
            raise CoverageError('unknown entity type %r' % entity)
        con = self.con()
        if spec['table'] not in self._tables(con, include_temp=True):
            con.close()
            return {'ok': False, 'state': 'UNRESOLVED', 'reason': 'table absent'}
        if spec['pk'] == 'rowid':
            if isinstance(ident, str) and ident.startswith('GDR:'):
                row = con.execute('SELECT rowid AS _rowid, * FROM "%s" WHERE rowid=?' % spec['table'],
                                  (ident,)).fetchone()
            else:
                row = con.execute('SELECT rowid AS _rowid, * FROM "%s" WHERE rowid=?' % spec['table'],
                                  (int(ident),)).fetchone()
        else:
            cur = con.execute('SELECT * FROM "%s" WHERE "%s"=?' % (spec['table'], spec['pk'].strip('"')),
                              (ident,))
            if entity=='Marker':
                matches=cur.fetchmany(2)
                if len(matches)>1:
                    con.close()
                    return {'ok':False,'state':'AMBIGUOUS','entity':entity,'id':ident,'reason':'nonunique marker key; no first-match identity'}
                row=matches[0] if matches else None
            else:row=cur.fetchone()
        con.close()
        if not row:
            return {'ok': False, 'state': 'UNRESOLVED', 'entity': entity, 'id': ident}
        return {'ok': True, 'state': 'RESOLVED', 'entity': entity, 'id': ident,
                'record': {k: row[k] for k in row.keys()}}

    def find(self, entity, text, limit=10):
        spec = ENTITY.get(entity)
        if not spec:
            raise CoverageError('unknown entity type %r' % entity)
        con = self.con()
        col = spec['label'].strip('"')
        rows = con.execute('SELECT * FROM "%s" WHERE "%s" LIKE ? LIMIT ?' % (spec['table'], col),
                           ('%' + text + '%', limit)).fetchall()
        con.close()
        out = []
        for r in rows:
            d = {k: r[k] for k in r.keys()}
            if spec['pk'] == 'rowid':
                d['_id'] = r['_rowid'] if '_rowid' in r.keys() else None
            out.append(d)
        return {'ok': True, 'entity': entity, 'matches': out, 'count': len(out)}

    # ------------------------------------------------------------ neighbors
    def neighbors(self, entity, ident, limit=50):
        """One-hop neighbours, each edge carrying its semantic status.

        Not a causal claim: positional overlap stays positional.
        """
        from .relations import Relations, parse_location, norm_chrom
        rel = Relations(self.science_db) if self.science_db else None
        con = self.con()
        edges = []
        if entity == 'Gene':
            row = con.execute('SELECT * FROM gddh13_gene WHERE gene_id=?', (ident,)).fetchone()
            if not row:
                con.close()
                return {'ok': False, 'state': 'UNRESOLVED'}
            g = {k: row[k] for k in row.keys()}
            for r in con.execute('SELECT ipr, name FROM gene_domain WHERE gene_id=? LIMIT ?',
                                 (ident, limit)).fetchall():
                edges.append({'predicate': 'has_domain', 'target': r['ipr'],
                              'label': r['name'],
                              'semantic_status': 'annotation_record_not_function'})
            for r in con.execute('SELECT ko, pathway_id FROM gene_kegg WHERE gene_id=? LIMIT ?',
                                 (ident, limit)).fetchall():
                edges.append({'predicate': 'has_ko', 'target': r['ko'],
                              'pathway': r['pathway_id'],
                              'semantic_status': 'assignment_not_causality'})
            for r in con.execute('SELECT ortholog_id, species FROM ortholog WHERE gene_id=? LIMIT ?',
                                 (ident, limit)).fetchall():
                edges.append({'predicate': 'has_homology_annotation', 'target': r['ortholog_id'],
                              'species': r['species'],
                              'semantic_status': 'homology_not_functional_equivalence'})
            chrom = norm_chrom(g.get('chr'))
            if chrom:
                qs = con.execute(
                    'SELECT rowid AS _rowid, "QTL/GWAS Label","Trait Name",Genome,Location '
                    'FROM gdr_qtl WHERE Location LIKE ? LIMIT ?',
                    (chrom + ':%', limit)).fetchall()
                for q in qs:
                    loc = parse_location(q['Location'])
                    if not loc:
                        continue
                    if (q['Genome'] or '') != '' and 'GDDH13' not in q['Genome']:
                        if rel:
                            rel.refuse('Gene', ident, 'overlaps_interval', 'QTL', q['_rowid'],
                                       'assembly_mismatch',
                                       {'qtl_assembly': q['Genome']})
                        continue
                    lo = max(loc['start'], g['start'])
                    hi = min(loc['stop'], g['end'])
                    if hi >= lo:
                        edges.append({'predicate': 'overlaps_interval', 'target': q['QTL/GWAS Label'],
                                      'target_rowid': q['_rowid'], 'trait': q['Trait Name'],
                                      'overlap_bp': hi - lo + 1,
                                      'semantic_status': 'positional_candidate_not_causal_gene'})
        elif entity == 'QTL':
            row = con.execute('SELECT rowid AS _rowid, * FROM gdr_qtl WHERE rowid=?',
                              (int(ident),)).fetchone()
            if not row:
                con.close()
                return {'ok': False, 'state': 'UNRESOLVED'}
            loc = parse_location(row['Location'])
            if not loc:
                con.close()
                return {'ok': False, 'state': 'UNRESOLVED',
                        'reason': 'qtl location not parsable'}
            if row['Genome'] and 'GDDH13' not in row['Genome']:
                con.close()
                return {'ok': False, 'state': 'BLOCKED', 'reason': 'assembly_mismatch',
                        'detail': {'qtl_assembly': row['Genome'],
                                   'engine_assembly': GDDH13_NAME}}
            genes = con.execute(
                'SELECT gene_id, name, chr, start, end FROM gddh13_gene '
                'WHERE chr=? AND end>=? AND start<=? LIMIT ?',
                (norm_chrom(loc['chrom']), loc['start'], loc['stop'], limit)).fetchall()
            for g in genes:
                edges.append({'predicate': 'overlaps_interval', 'target': g['gene_id'],
                              'label': g['name'], 'semantic_status':
                              'positional_candidate_not_causal_gene'})
        elif entity == 'Marker':
            row = con.execute('SELECT * FROM gdr_marker WHERE "Unique Name"=?', (ident,)).fetchone()
            if not row:
                con.close()
                return {'ok': False, 'state': 'UNRESOLVED'}
            for r in con.execute('SELECT * FROM genotype_marker WHERE gdr_name=? LIMIT ?',
                                 (ident, limit)).fetchall():
                edges.append({'predicate': 'resolved_in_dataset', 'target': r['marker_name'],
                              'dataset': r['dataset'], 'landmark': r['landmark'],
                              'semantic_status': 'genotyping_assay_not_selection_utility'})
        elif entity == 'Accession':
            n = con.execute('SELECT COUNT(*) FROM phenotype WHERE accession=?', (ident,)).fetchone()[0]
            edges.append({'predicate': 'has_observation', 'target': 'phenotype',
                          'rows': n,
                          'semantic_status': 'identity_unresolved_name_match_not_join' if n else 'no_rows'})
            for r in con.execute('SELECT accession, maternal_parent, paternal_parent FROM pedigree '
                                 'WHERE accession=? LIMIT ?', (ident, limit)).fetchall():
                edges.append({'predicate': 'has_parent', 'target': r['maternal_parent'],
                              'semantic_status': 'pedigree_record'})
        con.close()
        return {'ok': True, 'entity': entity, 'id': ident, 'edges': edges,
                'count': len(edges),
                'note': 'one hop only; every edge states what it does not support'}

    # ---------------------------------------------------------- provenance
    def provenance(self, entity, ident):
        spec = ENTITY.get(entity)
        if not spec:
            raise CoverageError('unknown entity type %r' % entity)
        con = self.con()
        info = {'entity': entity, 'id': ident, 'source_table': spec['table'],
                'source_db': os.path.basename(self.db_path)}
        if 'etl_stamp' in self._tables(con):
            info['etl_stamp_max'] = con.execute('SELECT MAX(version) FROM etl_stamp').fetchone()[0]
        info['identity_fields'] = [c.strip('"') for c in spec['pk'].split(',') if c != 'rowid']
        con.close()
        return {'ok': True, 'provenance': info}

    # ----------------------------------------------------------- authorize
    def permissions(self):
        if not self.registry_dir:
            raise CoverageError('no registry dir configured')
        p = os.path.join(self.registry_dir, 'permissions.json')
        with open(p, encoding='utf-8') as f:
            return json.load(f)

    def authorize(self, dataset):
        """ALLOWED / DENIED / UNKNOWN. Unknown redistribution is DENIED."""
        reg = self.permissions()
        rec = reg.get('datasets', {}).get(dataset)
        if not rec:
            return {'dataset': dataset, 'decision': 'DENIED', 'reason': 'not registered: unknown permission == DENY'}
        state = rec.get('redistribution')
        if state in ('ALLOW', 'ALLOW_NONCOMMERCIAL'):
            return {'dataset': dataset, 'decision': 'ALLOWED', 'license': rec.get('license'),
                    'constraints': rec.get('constraints', []), 'source': rec.get('source')}
        if state == 'ALLOW_WITH_PER_RECORD_LICENSE':
            return {'dataset': dataset, 'decision': 'CONDITIONAL', 'license': rec.get('license'),
                    'constraints': rec.get('constraints', [])}
        return {'dataset': dataset, 'decision': 'DENIED', 'license': rec.get('license'),
                'reason': 'redistribution=%s' % state}

    def acquire_plan(self):
        reg = self.permissions()
        out = []
        for name, rec in sorted(reg.get('datasets', {}).items()):
            out.append({
                'dataset': name,
                'decision': self.authorize(name)['decision'],
                'acquisition': rec.get('acquisition'),
                'notes': rec.get('notes', ''),
            })
        return {'ok': True, 'datasets': out}

    # -------------------------------------------------------------- import
    def import_records(self, dataset, rows, kind_hint=None):
        """Authorised, deterministic import into the science sidecar.

        rows: list of dicts already normalised by the caller (or ETL).
        Refuses when the dataset is not licensed for import.
        """
        auth = self.authorize(dataset)
        if auth['decision'] == 'DENIED':
            return {'ok': False, 'state': 'REFUSED', 'reason': auth.get('reason'), 'dataset': dataset}
        rows = [dict(sorted(r.items())) for r in rows]
        digest = sha256_text(json.dumps(rows, sort_keys=True, ensure_ascii=False))
        con = self.science(create=True)
        con.execute('''CREATE TABLE IF NOT EXISTS import_dataset(
            dataset TEXT, digest TEXT, rows INTEGER, license TEXT, imported_at TEXT,
            source_version TEXT, PRIMARY KEY(dataset, digest))''')
        con.execute('INSERT OR REPLACE INTO import_dataset VALUES(?,?,?,?,?,?)',
                    (dataset, digest, len(rows), auth.get('license') or '',
                     time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'wp11-import'))
        con.commit()
        con.close()
        return {'ok': True, 'state': 'IMPORTED', 'dataset': dataset, 'rows': len(rows), 'digest': digest}

    def sidecar_stats(self):
        if not self.science_db or not os.path.exists(self.science_db):
            return {'ok': True, 'state': 'ABSENT'}
        c = sqlite3.connect(self.science_db)
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        out = {'ok': True, 'state': 'PRESENT', 'path': self.science_db, 'tables': {}}
        for t in tables:
            out['tables'][t] = c.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
        c.close()
        return out


def default_paths(plugin_dir=None):
    """Same precedence the plugin uses: env -> user data directory (outside the plugin)."""
    here = os.path.abspath(plugin_dir or os.path.join(os.path.dirname(__file__), '..'))
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    else:
        base = os.path.join(os.path.expanduser('~'), '.local', 'share')
    user_data = os.path.join(base, 'OntBreeding')
    db = os.environ.get('ONTBREED_DB') or os.environ.get('ONTBREED_DATA_DB')
    if not db:
        db = os.path.join(user_data, 'ontbreed.sqlite')
        # No developer-machine fallback. A user without an initialized DB gets a
        # clear NEED_DATA/BLOCKED response from the caller, never another host's data.
    science = os.environ.get('ONTBREED_SCIENCE_DB') or os.path.join(user_data, 'science.sqlite')
    registry = os.environ.get('ONTBREED_REGISTRY') or os.path.join(here, 'registry')
    return db, science, registry
