"""WP11-D: instance-level scientific relations.

Every relation carries its own sources, scope, method and an explicit
"what this does NOT support". A computed coordinate overlap never becomes
a causal claim just because the arithmetic is certain.
"""
import hashlib
import json
import re
import sqlite3
import time

GDDH13 = 'Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation'
INTERPRETATIONS = {
    'overlaps_interval': {
        'supports': ['positional_candidate'],
        'does_not_support': ['causal_gene', 'functional_validation', 'validated_breeding_marker'],
        'scope': 'genomic_position_only',
    },
    'has_domain': {
        'supports': ['domain_annotation_record'],
        'does_not_support': ['native_experiment', 'functional_validation'],
        'scope': 'annotation_transfer',
    },
    'has_homology_annotation': {
        'supports': ['homology_hypothesis'],
        'does_not_support': ['functional_equivalence', 'functional_validation'],
        'scope': 'sequence_similarity',
    },
    'cooccurs_with': {
        'supports': ['retrieval_hint'],
        'does_not_support': ['functional_evidence', 'causal_gene'],
        'scope': 'abstract_cooccurrence',
    },
    'has_observation': {
        'supports': ['measurement_record'],
        'does_not_support': ['genetic_basis', 'causal_gene'],
        'scope': 'single_observation',
    },
    'annotated_by_go': {
        'supports': ['go_annotation_record'],
        'does_not_support': ['functional_validation', 'native_experiment'],
        'scope': 'annotation_transfer',
    },
    'member_of_pathway': {
        'supports': ['pathway_membership_record'],
        'does_not_support': ['causality', 'flux_evidence'],
        'scope': 'pathway_assignment',
    },
}

_LOC = re.compile(r'^(?P<chrom>[^:]+):(?P<start>\d+)(?:\.\.(?P<stop>\d+))?$')


def parse_location(text):
    """'Chr16:2288140..2288140' -> dict. Unknown shapes return None, never a guess."""
    if not text:
        return None
    m = _LOC.match(text.strip())
    if not m:
        return None
    start = int(m.group('start'))
    stop = int(m.group('stop') or start)
    if stop < start:
        start, stop = stop, start
    return {'chrom': m.group('chrom'), 'start': start, 'stop': stop}


def norm_chrom(c):
    if not c:
        return ''
    c = str(c).strip()
    m = re.match(r'^(?:chr)?0*(\d+)$', c, re.I)
    if m:
        return 'Chr%02d' % int(m.group(1))
    return c


class Relations:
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
        CREATE TABLE IF NOT EXISTS scientific_relation(
            relation_id TEXT PRIMARY KEY,
            subject_type TEXT, subject_id TEXT, subject_source_record TEXT,
            predicate TEXT,
            object_type TEXT, object_id TEXT, object_source_record TEXT,
            genomic_context TEXT, evidence TEXT, interpretation TEXT,
            applicability_scope TEXT, derivation_method TEXT,
            evidence_type TEXT, evidence_state TEXT, source_version TEXT,
            created_at TEXT);
        CREATE TABLE IF NOT EXISTS relation_refusal(
            refusal_id TEXT PRIMARY KEY, subject_type TEXT, subject_id TEXT,
            predicate TEXT, object_type TEXT, object_id TEXT,
            reason TEXT, detail TEXT, created_at TEXT);
        '''  # noqa: E501
        )
        c.commit()
        c.close()

    def _rid(self, *parts):
        return 'rel:' + hashlib.sha1('|'.join(str(p) for p in parts).encode()).hexdigest()[:16]

    def store(self, subject_type, subject_id, predicate, object_type, object_id,
              subject_source_record=None, object_source_record=None,
              genomic_context=None, evidence=None, evidence_type='derived_record',
              evidence_state='COMPUTED', derivation_method=None, source_version='wp11-v1',
              applicability_scope=None, interpretation=None):
        interp = interpretation or INTERPRETATIONS.get(predicate, {
            'supports': [], 'does_not_support': [], 'scope': 'unspecified'})
        rid = self._rid(subject_type, subject_id, predicate, object_type, object_id)
        c = self._con()
        c.execute('INSERT OR REPLACE INTO scientific_relation VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (rid, subject_type, str(subject_id), subject_source_record, predicate,
                   object_type, str(object_id), object_source_record,
                   json.dumps(genomic_context or {}, ensure_ascii=False),
                   json.dumps(evidence or {}, ensure_ascii=False),
                   json.dumps(interp, ensure_ascii=False),
                   applicability_scope or interp.get('scope'), derivation_method,
                   evidence_type, evidence_state, source_version,
                   time.strftime('%Y-%m-%dT%H:%M:%S%z')))
        c.commit()
        c.close()
        return rid

    def refuse(self, subject_type, subject_id, predicate, object_type, object_id,
               reason, detail=None):
        rid = 'ref:' + hashlib.sha1(
            ('%s|%s|%s|%s|%s|%s' % (subject_type, subject_id, predicate, object_type,
                                    object_id, reason)).encode()).hexdigest()[:16]
        c = self._con()
        c.execute('INSERT OR REPLACE INTO relation_refusal VALUES(?,?,?,?,?,?,?,?,?)',
                  (rid, subject_type, str(subject_id), predicate, object_type, str(object_id),
                   reason, json.dumps(detail or {}, ensure_ascii=False),
                   time.strftime('%Y-%m-%dT%H:%M:%S%z')))
        c.commit()
        c.close()
        return {'refused': True, 'refusal_id': rid, 'reason': reason, 'detail': detail}

    def list(self, subject_type=None, subject_id=None, limit=100):
        c = self._con()
        sql = 'SELECT * FROM scientific_relation WHERE 1=1'
        args = []
        if subject_type:
            sql += ' AND subject_type=?'
            args.append(subject_type)
        if subject_id:
            sql += ' AND subject_id=?'
            args.append(str(subject_id))
        sql += ' ORDER BY predicate LIMIT ?'
        args.append(limit)
        rows = [dict(r) for r in c.execute(sql, args)]
        c.close()
        for r in rows:
            for k in ('genomic_context', 'evidence', 'interpretation'):
                r[k] = json.loads(r[k] or '{}')
        return rows

    def refusals(self, limit=50):
        c = self._con()
        rows = [dict(r) for r in c.execute(
            'SELECT * FROM relation_refusal ORDER BY created_at DESC LIMIT ?', (limit,))]
        c.close()
        return rows

    # ------------------------------------------------------------ producers
    def gene_qtl_overlap(self, gene, qtl, assembly=GDDH13):
        """gene: gddh13_gene row; qtl: gdr_qtl row. Same assembly required."""
        loc = parse_location(qtl.get('Location'))
        qtl_id = qtl.get('_rowid') or qtl.get('QTL/GWAS Label')
        if not loc:
            return self.refuse('Gene', gene.get('gene_id'), 'overlaps_interval', 'QTL', qtl_id,
                              'unparsable_qtl_location',
                              {'Location': qtl.get('Location')})
        qtl_assembly = qtl.get('Genome') or ''
        if qtl_assembly and qtl_assembly != assembly:
            return self.refuse('Gene', gene.get('gene_id'), 'overlaps_interval', 'QTL', qtl_id,
                              'assembly_mismatch',
                              {'qtl_assembly': qtl_assembly, 'gene_assembly': assembly})
        if norm_chrom(loc['chrom']) != norm_chrom(gene.get('chr')):
            return {'overlaps': False, 'reason': 'different_chromosome'}
        lo = max(loc['start'], gene.get('start') or 0)
        hi = min(loc['stop'], gene.get('end') or 0)
        if hi < lo:
            return {'overlaps': False, 'reason': 'outside_interval'}
        overlap_bp = hi - lo + 1
        return {
            'overlaps': True,
            'overlap_bp': overlap_bp,
            'relation_id': self.store(
                'Gene', gene.get('gene_id'), 'overlaps_interval', 'QTL', qtl_id,
                subject_source_record='gddh13_gene:%s' % gene.get('gene_id'),
                object_source_record='gdr_qtl:%s' % qtl_id,
                genomic_context={'taxon': qtl.get('Organism') or 'Malus x domestica',
                                 'reference_assembly': assembly,
                                 'coordinate_system': 'GDDH13 1-based inclusive'},
                evidence={'qtl_location': qtl.get('Location'),
                          'gene_interval': '%s:%s-%s' % (gene.get('chr'), gene.get('start'), gene.get('end')),
                          'overlap_length_bp': overlap_bp,
                          'calculation_method': 'interval intersection (max(start),min(stop))'},
                evidence_type='computed_interval_overlap', evidence_state='COMPUTED',
                derivation_method='gene_qtl_overlap@wp11'),
        }

    def gene_domain(self, gene_id, domain_row, source_version='wp11-v1'):
        return self.store('Gene', gene_id, 'has_domain', 'Domain',
                          domain_row.get('ipr'),
                          subject_source_record='gddh13_gene:%s' % gene_id,
                          object_source_record='gene_domain:%s' % domain_row.get('ipr'),
                          evidence={'interpro': domain_row.get('ipr'),
                                    'domain_name': domain_row.get('name'),
                                    'source_table': 'gene_domain'},
                          evidence_type='annotation_record', evidence_state='IMPORTED',
                          derivation_method='gene_domain@wp11', source_version=source_version)

    def gene_homolog(self, gene_a, gene_b, row):
        return self.store('Gene', gene_a, 'has_homology_annotation', 'Gene', gene_b,
                          evidence={'species': (row or {}).get('species'),
                                    'score': (row or {}).get('score'),
                                    'ortholog_type': (row or {}).get('type'),
                                    'source_table': 'ortholog'},
                          evidence_type='similarity_record', evidence_state='IMPORTED',
                          derivation_method='ortholog@wp11')

    def literature_cooccurrence(self, gene_id, pmid, sentence, trait_term=None):
        return self.store('Gene', gene_id, 'cooccurs_with', 'Publication', pmid,
                          subject_source_record='gddh13_gene:%s' % gene_id,
                          object_source_record='literature_doc:%s' % pmid,
                          evidence={'sentence': (sentence or '')[:300], 'trait_term': trait_term,
                                    'source_table': 'literature_edge'},
                          evidence_type='abstract_cooccurrence', evidence_state='WEAK',
                          derivation_method='literature_edge@wp11')

    def observation(self, sample_mid, germplasm_mid, phenotype_row, identity_check):
        """Only a confirmed identity link authorises measurement->germplasm."""
        if not identity_check.get('ok'):
            return self.refuse('PhenotypeSample', sample_mid, 'has_observation', 'Accession',
                              germplasm_mid, 'identity_not_confirmed', identity_check)
        return self.store('PhenotypeSample', sample_mid, 'has_observation', 'Accession',
                          germplasm_mid,
                          evidence={'trait': phenotype_row.get('trait'),
                                    'value': phenotype_row.get('value'),
                                    'unit': phenotype_row.get('unit'),
                                    'year': phenotype_row.get('year'),
                                    'method': phenotype_row.get('method'),
                                    'source': phenotype_row.get('source')},
                          evidence_type='measurement_record', evidence_state='IMPORTED',
                          derivation_method='phenotype@wp11')


def positional_action_relations(result, kind, record_id):
    """Ephemeral evidence projection of a registered local interval Action.
    Not stored in the approved fact graph; never consumes a caller's claim.
    Only invoked internally by the local executable Action registry.
    """
    if result.get('status')!='OK' or not result.get('assembly_match') or not result.get('integrity_verified') or not result.get('positional_candidate_not_causal'):
        return []
    context={k:result.get(k) for k in ('assembly_id','coordinate_system','taxon','resource_versions')}
    return [{'subject_type':'Marker' if kind=='marker' else 'QTL','subject_id':record_id,
             'predicate':'overlaps_interval','object_type':'Gene','object_id':g['gene_id'],
             'genomic_context':context,'evidence':{'record':result[kind],'gene':g},
             'interpretation':INTERPRETATIONS['overlaps_interval'],
             'scientific_claim_approved':False,'status':'POSITIONAL_CANDIDATE'} for g in result.get('genes',[])]


def literal_evidence_relations(result, query):
    """Construct retrieval-only relations from verified paragraph locators.

    No persistent scientific relation is approved or inserted by this function.
    """
    if result.get('status') not in ('OK','PARTIAL_OR_BLOCKED'):return []
    out=[]
    for r in result.get('rows',[]):
        if r.get('semantic_status')!='literal_match_not_entailment' or not r.get('paragraph_sha256') or not r.get('source_sha256'):continue
        rid=hashlib.sha256(json.dumps([query,r['locator'],r['source_sha256'],r['paragraph_sha256']],ensure_ascii=False).encode()).hexdigest()
        out.append({'relation_id':'p7:retrieval:'+rid,'subject_type':'QueryLiteral','subject_id':query,'predicate':'literal_mention_in','object_type':'EvidenceLocator','object_id':r['locator'],'source_version':result['source_version'],'source_sha256':r['source_sha256'],'paragraph_sha256':r['paragraph_sha256'],'interpretation':{'supports':['literal_retrieval_hint'],'does_not_support':['entailment','causal_gene','functional_validation','scientific_identity']},'scope':'exact_registered_document_version','evidence_state':'LOCATOR_VERIFIED_NOT_SEMANTICALLY_ASSESSED','judgment':'UNKNOWN','scientific_claim_approved':False,'local_only':True})
    return out
