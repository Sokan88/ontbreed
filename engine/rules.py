"""WP11-E: data-driven condition evaluation.

Rules are not generated from data. Rules stay scientific knowledge; data is
used to evaluate their *preconditions*. Four states only:
SUPPORTED / REFUTED / UNKNOWN / CONFLICTED. Missing data is UNKNOWN, never
REFUTED. A user assertion is never upgraded to a verified fact.
"""
import re

SUPPORTED = 'SUPPORTED'
REFUTED = 'REFUTED'
UNKNOWN = 'UNKNOWN'
CONFLICTED = 'CONFLICTED'

VERIFIED_SOURCES = ('verified_database_record', 'reviewed_scientific_evidence')


def cond(state, source, scope, evidence=None, note=''):
    return {'state': state, 'source': source, 'scope': scope,
            'evidence': evidence or {}, 'note': note,
            'verified': source in VERIFIED_SOURCES}


class Rules:
    def __init__(self, provider):
        self.p = provider

    # ---------------------------------------------------------- evaluators
    def phenotype_availability(self, taxon_pattern, trait_pattern):
        con = self.p.con()
        try:
            n = con.execute(
                'SELECT COUNT(*), COUNT(DISTINCT accession) FROM phenotype '
                'WHERE species LIKE ? AND lower(trait) LIKE ?',
                ('%' + taxon_pattern + '%', '%' + trait_pattern.lower() + '%')).fetchone()
        except Exception as e:
            con.close()
            return cond(UNKNOWN, 'verified_database_record', 'phenotype_table',
                        note='query failed: %s' % e)
        con.close()
        rows, accs = n[0], n[1]
        if rows == 0:
            return cond(UNKNOWN, 'verified_database_record', 'phenotype_table',
                        note='no records for this taxon/trait in the local database; '
                             'absence of records is not evidence of absence')
        return cond(SUPPORTED, 'verified_database_record', 'measurable_in_available_data',
                    {'rows': rows, 'accessions': accs, 'taxon_filter': taxon_pattern,
                     'trait_filter': trait_pattern},
                    'measurements exist; they speak for the measured samples only')

    def phenotype_comparability(self, taxon_pattern, trait_pattern):
        con = self.p.con()
        rows = con.execute(
            'SELECT unit, method, COUNT(*) FROM phenotype '
            'WHERE species LIKE ? AND lower(trait) LIKE ? GROUP BY 1,2',
            ('%' + taxon_pattern + '%', '%' + trait_pattern.lower() + '%')).fetchall()
        con.close()
        if not rows:
            return cond(UNKNOWN, 'verified_database_record', 'comparability',
                        note='no records to compare')
        units = {r[0] for r in rows}
        methods = {r[1] for r in rows}
        if len(units) > 1:
            return cond(CONFLICTED, 'verified_database_record', 'comparability',
                        {'units': sorted(str(u) for u in units),
                         'methods': sorted(str(m)[:80] for m in methods)},
                        'heterogeneous units: cross-source numeric comparison is not authorised '
                        'without a comparability decision')
        if len(methods) > 1:
            return cond(UNKNOWN, 'verified_database_record', 'comparability',
                        {'methods': sorted(str(m)[:80] for m in methods)},
                        'same unit but different measurement methods: method compatibility '
                        'must be reviewed before comparing values')
        return cond(SUPPORTED, 'verified_database_record', 'comparability',
                    {'unit': next(iter(units)) if units else None, 'methods': list(methods)},
                    'single unit and single method in the returned slice')

    def genetic_evidence(self, trait_pattern, taxon_pattern, assembly=None):
        con = self.p.con()
        sql = ('SELECT COUNT(*) FROM gdr_qtl WHERE lower("Trait Name") LIKE ? '
               'AND Organism LIKE ?')
        args = ['%' + trait_pattern.lower() + '%', '%' + taxon_pattern + '%']
        if assembly:
            sql += ' AND Genome LIKE ?'
            args.append('%' + assembly + '%')
        try:
            n = con.execute(sql, args).fetchone()[0]
        except Exception as e:
            con.close()
            return cond(UNKNOWN, 'verified_database_record', 'qtl_table', note=str(e))
        con.close()
        if n == 0:
            return cond(UNKNOWN, 'verified_database_record', 'qtl_table',
                        note='no mapping records found; this is not evidence that no locus exists')
        return cond(SUPPORTED, 'verified_database_record', 'positional_evidence_only',
                    {'qtl_records': n, 'assembly_filter': assembly},
                    'mapping records exist; positional association only — '
                    'not a validated causal variant')

    def genotype_availability(self, taxon_pattern):
        con = self.p.con()
        rows = con.execute(
            'SELECT dataset, n_samples, n_markers, n_markers_with_pos FROM genotype_source '
            'WHERE species LIKE ?', ('%' + taxon_pattern + '%',)).fetchall()
        con.close()
        if not rows:
            return cond(UNKNOWN, 'verified_database_record', 'genotype_table',
                        note='no genotype dataset for this taxon in the local database')
        total_markers = sum(r[2] or 0 for r in rows)
        return cond(SUPPORTED, 'verified_database_record', 'available_population_data',
                    {'datasets': [{'dataset': r[0], 'samples': r[1], 'markers': r[2],
                                   'markers_with_position': r[3]} for r in rows],
                     'markers_total': total_markers},
                    'genotypes exist for named populations only')

    def marker_positional_status(self, marker_name):
        con = self.p.con()
        row = con.execute(
            'SELECT "Unique Name", Genome, Landmark, "Genome Position (Start)" '
            'FROM gdr_marker WHERE "Marker Name"=? OR "Unique Name"=? LIMIT 1',
            (marker_name, marker_name)).fetchone()
        if not row:
            con.close()
            return cond(UNKNOWN, 'verified_database_record', 'marker_table',
                        note='marker not found in local marker table')
        resolved = con.execute(
            'SELECT COUNT(*) FROM genotype_marker WHERE gdr_name=? AND resolved=1',
            (row['Unique Name'],)).fetchone()[0]
        con.close()
        return cond(SUPPORTED, 'verified_database_record', 'positional_mapping_record',
                    {'marker': row['Unique Name'], 'assembly': row['Genome'],
                     'landmark': row['Landmark'], 'resolved_in_datasets': resolved},
                    'position is recorded; this says nothing about selection utility')

    def marker_selection_utility(self, marker_name):
        """No source in this database validates field selection value."""
        con = self.p.con()
        exists = con.execute('SELECT 1 FROM gdr_marker WHERE "Marker Name"=? OR "Unique Name"=? LIMIT 1',
                             (marker_name, marker_name)).fetchone()
        con.close()
        if not exists:
            return cond(UNKNOWN, 'verified_database_record', 'marker_table',
                        note='marker not found')
        return cond(UNKNOWN, 'verified_database_record', 'selection_utility',
                    note='no validated marker-phenotype association evidence table exists; '
                         'positional record cannot be reported as breeding value')

    def population_availability(self, hint):
        con = self.p.con()
        rows = con.execute(
            'SELECT dataset FROM genotype_source WHERE dataset LIKE ? OR species LIKE ?',
            ('%' + hint + '%', '%' + hint + '%')).fetchall()
        con.close()
        if not rows:
            return cond(UNKNOWN, 'verified_database_record', 'population_registry',
                        note='no population matching %r; a planned cross is not a population' % hint)
        return cond(SUPPORTED, 'verified_database_record', 'population_registry',
                    {'datasets': [r[0] for r in rows]})

    def user_assertion(self, name, value):
        return {'state': UNKNOWN, 'source': 'explicit_user_assertion', 'scope': 'user_declared',
                'evidence': {'assertion': name, 'value': value}, 'verified': False,
                'note': 'declared by the caller; not verified against records'}

    # ------------------------------------------------------------- verdicts
    def backcross_applicability(self, taxon, trait_text, recurrent_parent=None,
                                donor=None, assembly=None, user_assertions=None):
        c_pheno = self.phenotype_availability(taxon, trait_text)
        c_comp = self.phenotype_comparability(taxon, trait_text)
        c_gen = self.genetic_evidence(trait_text, taxon, assembly)
        c_geno = self.genotype_availability(taxon)
        c_marker = self.marker_selection_utility('*')
        c_pop = self.population_availability(recurrent_parent) if recurrent_parent else \
            cond(UNKNOWN, 'verified_database_record', 'population_registry',
                 note='no recurrent parent given')

        conds = {'phenotype_availability': c_pheno,
                 'phenotype_comparability': c_comp,
                 'genetic_evidence': c_gen,
                 'genotype_availability': c_geno,
                 'marker_selection_utility': c_marker,
                 'population_availability': c_pop}
        for k, v in (user_assertions or {}).items():
            conds['user:' + k] = self.user_assertion(k, v)

        gaps = [k for k, v in conds.items() if v['state'] in (UNKNOWN, CONFLICTED)]
        blocking = [k for k, v in conds.items() if v['state'] == CONFLICTED]

        if blocking:
            verdict = 'INSUFFICIENT'
            reason = 'conflicting evidence must be resolved first: ' + ', '.join(blocking)
        elif c_pheno['state'] == SUPPORTED and c_gen['state'] == SUPPORTED:
            verdict = 'CONDITIONAL'
            reason = ('phenotype records and positional mapping evidence exist; '
                      'absence of validated marker utility and of a target population '
                      'means marker-assisted backcross cannot be recommended yet')
        else:
            verdict = 'INSUFFICIENT'
            reason = 'core preconditions are unverified (see gaps)'

        return {
            'ok': True,
            'verdict': verdict,
            'scope': 'precondition_evaluation',
            'reason': reason,
            'conditions': conds,
            'gaps': gaps,
            'allowed_statements': [
                'what is measured in the local data, and on which samples',
                'which mapping records exist and on which assembly',
                'which preconditions remain unverified',
            ],
            'forbidden_statements': [
                'a specific causal gene',
                'a validated selection marker',
                'a recommended backcross scheme as a scientific conclusion',
            ],
        }
