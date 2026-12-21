"""WP11-C: layered scientific identity.

Cultivar != Accession != Stock != Sample. Name equality is never identity:
a name match can only create candidate_identity with ambiguity recorded.

Link kinds (contract): same_cultivar, same_accession, same_stock,
sampled_from, candidate_identity, distinct_material.
"""
import hashlib
import json
import sqlite3
import time

KINDS = ('Cultivar', 'Accession', 'Stock', 'ExperimentalSample',
         'PhenotypeSample', 'GenotypeSample', 'PedigreeRecord')

LINK_KINDS = ('same_cultivar', 'same_accession', 'same_stock',
              'sampled_from', 'candidate_identity', 'distinct_material')

# which (source kind -> target kind) each link kind may connect
ALLOWED_PAIRS = {
    'same_cultivar': {('Cultivar', 'Cultivar'), ('Cultivar', 'Accession'), ('Accession', 'Accession')},
    'same_accession': {('Accession', 'Accession')},
    'same_stock': {('Stock', 'Stock'), ('Stock', 'Accession')},
    'sampled_from': {('PhenotypeSample', 'Accession'), ('PhenotypeSample', 'Cultivar'),
                     ('PhenotypeSample', 'Stock'), ('GenotypeSample', 'Accession'),
                     ('GenotypeSample', 'Cultivar'), ('GenotypeSample', 'Stock'),
                     ('ExperimentalSample', 'Accession'), ('ExperimentalSample', 'Cultivar'),
                     ('ExperimentalSample', 'Stock')},
    'candidate_identity': 'any',
    'distinct_material': 'any',
}

# links that may justify joining a measurement to a germplasm record
JOIN_LINKS = ('same_accession', 'same_stock', 'sampled_from')


def material_id(kind, source_type, source_id):
    raw = '%s|%s|%s' % (kind, source_type, source_id)
    return 'mat:' + hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]


class Identity:
    def __init__(self, science_db):
        self.path = science_db
        self._ensure()

    def _con(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def _ensure(self):
        import os
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        c = self._con()
        c.executescript('''
        CREATE TABLE IF NOT EXISTS identity_material(
            material_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            label TEXT,
            taxon TEXT,
            evidence TEXT,
            ambiguity TEXT,
            created_at TEXT,
            UNIQUE(kind, source_type, source_id));
        CREATE TABLE IF NOT EXISTS identity_link(
            link_id TEXT PRIMARY KEY,
            src TEXT NOT NULL,
            dst TEXT NOT NULL,
            kind TEXT NOT NULL,
            state TEXT NOT NULL,
            evidence TEXT,
            method TEXT,
            created_at TEXT,
            UNIQUE(src, dst, kind));
        ''')
        c.commit()
        c.close()

    # --------------------------------------------------------------- write
    def register(self, kind, source_type, source_id, label=None, taxon=None,
                 evidence=None, ambiguity=None):
        if kind not in KINDS:
            raise ValueError('unknown material kind %r' % kind)
        mid = material_id(kind, source_type, str(source_id))
        c = self._con()
        c.execute('INSERT OR IGNORE INTO identity_material VALUES(?,?,?,?,?,?,?,?,?)',
                  (mid, kind, source_type, str(source_id), label, taxon,
                   json.dumps(evidence or {}, ensure_ascii=False), ambiguity,
                   time.strftime('%Y-%m-%dT%H:%M:%S%z')))
        c.commit()
        c.close()
        return mid

    def link(self, src, dst, kind, evidence=None, method=None, state='CANDIDATE'):
        if kind not in LINK_KINDS:
            raise ValueError('link kind %r not in %s' % (kind, LINK_KINDS))
        if kind == 'same_accession' and state != 'CONFIRMED':
            pass  # candidate same_accession is allowed but never used for joins
        c = self._con()
        a = c.execute('SELECT kind FROM identity_material WHERE material_id=?', (src,)).fetchone()
        b = c.execute('SELECT kind FROM identity_material WHERE material_id=?', (dst,)).fetchone()
        if not a or not b:
            c.close()
            raise ValueError('unknown material in link %s -> %s' % (src, dst))
        allowed = ALLOWED_PAIRS[kind]
        if allowed != 'any' and (a['kind'], b['kind']) not in allowed:
            c.close()
            raise ValueError('link kind %s cannot connect %s -> %s' % (kind, a['kind'], b['kind']))
        if kind == 'candidate_identity':
            state = 'CANDIDATE'
        lid = 'lnk:' + hashlib.sha1(('%s|%s|%s' % (src, dst, kind)).encode()).hexdigest()[:16]
        c.execute('INSERT OR REPLACE INTO identity_link VALUES(?,?,?,?,?,?,?,?)',
                  (lid, src, dst, kind, state,
                   json.dumps(evidence or {}, ensure_ascii=False), method,
                   time.strftime('%Y-%m-%dT%H:%M:%S%z')))
        c.commit()
        c.close()
        return lid

    def confirm(self, link_id, evidence=None):
        c = self._con()
        row = c.execute('SELECT * FROM identity_link WHERE link_id=?', (link_id,)).fetchone()
        if not row:
            c.close()
            raise ValueError('no such link ' + link_id)
        c.execute('UPDATE identity_link SET state=?, evidence=? WHERE link_id=?',
                  ('CONFIRMED', json.dumps(evidence or {}, ensure_ascii=False), link_id))
        c.commit()
        c.close()
        return link_id

    # ---------------------------------------------------------------- read
    def get(self, mid):
        c = self._con()
        row = c.execute('SELECT * FROM identity_material WHERE material_id=?', (mid,)).fetchone()
        c.close()
        if not row:
            return {'state': 'UNRESOLVED', 'material_id': mid}
        d = dict(row)
        d['state'] = 'RESOLVED'
        return d

    def links(self, mid, kind=None):
        c = self._con()
        sql = 'SELECT * FROM identity_link WHERE src=? OR dst=?'
        args = [mid, mid]
        if kind:
            sql += ' AND kind=?'
            args.append(kind)
        rows = [dict(r) for r in c.execute(sql, args)]
        c.close()
        return rows

    def can_join_observation(self, sample_mid, germplasm_mid):
        """True only for a CONFIRMED same_accession/same_stock/sampled_from link."""
        for r in self.links(sample_mid):
            other = r['dst'] if r['src'] == sample_mid else r['src']
            if other == germplasm_mid and r['kind'] in JOIN_LINKS and r['state'] == 'CONFIRMED':
                return {'ok': True, 'kind': r['kind'], 'link_id': r['link_id']}
        return {'ok': False, 'reason': 'no confirmed material-identity link; '
                                       'name similarity alone does not authorise a join'}

    def name_candidate(self, src_mid, dst_mid, name, method='exact_name_match'):
        """Name equality -> candidate_identity, ambiguity recorded. Never confirmed here."""
        lid = self.link(src_mid, dst_mid, 'candidate_identity',
                        evidence={'compared_name': name}, method=method)
        return {'link_id': lid, 'state': 'CANDIDATE',
                'ambiguity': 'name match only; material may differ (cultivar vs accession vs stock)'}

    def stats(self):
        c = self._con()
        mats = c.execute('SELECT kind, COUNT(*) FROM identity_material GROUP BY 1').fetchall()
        lnk = c.execute('SELECT kind, state, COUNT(*) FROM identity_link GROUP BY 1,2').fetchall()
        c.close()
        return {'materials': {r[0]: r[1] for r in mats},
                'links': {'%s/%s' % (r[0], r[1]): r[2] for r in lnk}}


# --------------------------------------------------------------------------
# seeders: turn real source rows into typed materials, without inventing links
# --------------------------------------------------------------------------
def material_from_germplasm_row(ident, row):
    """GDR passport row -> Accession material with a stable composite source id."""
    acc = row.get('Accession') or ''
    inst = row.get('Institutional Name') or ''
    name = row.get('Name') or ''
    src_id = '%s|%s' % (inst, acc) if acc else '%s|%s' % (inst, name)
    taxon = row.get('Organism') or ''
    return ident.register('Accession', 'gdr_passport', src_id, label=name, taxon=taxon,
                          evidence={'passport_fields': ['Accession', 'Institutional Name', 'Name'],
                                    'cultivar_field': row.get('Cultivar') or ''})


def material_from_genesys_row(ident, row):
    src_id = '%s|%s' % (row.get('INSTCODE') or '', row.get('ACCENUMB') or '')
    return ident.register('Accession', 'genesys_passport', src_id,
                          label=row.get('ACCENAME') or '', taxon='Malus',
                          evidence={'genesys_uuid': row.get('UUID') or ''})


def material_from_phenotype_row(ident, row):
    """A phenotype row is a measurement on a sample, not on a cultivar record."""
    src = row.get('source') or ''
    acc = row.get('accession') or ''
    sid = '%s|%s|%s' % (src, acc, row.get('trait') or '')
    return ident.register('PhenotypeSample', 'phenotype_row', sid, label=acc,
                          taxon=row.get('species') or '',
                          evidence={'trait': row.get('trait'), 'year': row.get('year'),
                                    'method': row.get('method')})


def material_from_genotype_sample(ident, dataset, sample):
    return ident.register('GenotypeSample', 'genotype_dataset', '%s|%s' % (dataset, sample),
                          label=str(sample), evidence={'dataset': dataset})
