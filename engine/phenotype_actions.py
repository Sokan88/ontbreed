#!/usr/bin/env python3
"""WP11-K Round 24：REFPOP 表型科研 Action（真实 phenotype 表，只读）。

纪律：
- 记录语义 = PHENOTYPE_ESTIMATE_CANDIDATE（非原始单果观测；估计量待核）。
- 单位未由源文核验 → 禁止绝对酸度解释与跨数据集比较。
- 身份只声称“研究内来源范围”，不强制映射 GDR 护照。
- 查不到系谱 ≠ 无系谱（UNKNOWN）。
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from action_registry import required_for  # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

DB = os.environ.get('ONTBREED_DB', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'databases', 'ontbreed.sqlite'))
TRAIT = 'Acidity'
SPECIES = 'malus'
SOURCE_MATCH = 'REFPOP'
# 来源资料（REFPOP dataset card v1）中的单位声明；数据库 unit 列本身为 NULL
CARD_UNIT = 'g/L (titratable acidity, dataset card v1)'
CARD_INSTRUMENT = 'Pimprenelle (Setop, France)'
CARD_METHOD = 'genotype-level value computed inside CV folds; y column in P8_OOF_PREDICTIONS_v1.tsv'


def con():
    c = sqlite3.connect('file:%s?mode=ro' % DB.replace('\\', '/'), uri=True)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA query_only=1')
    return c


def rows(c, trait=TRAIT):
    q = """SELECT accession, trait, value, unit, year, treatment, replicate, method, source
           FROM phenotype WHERE lower(species) LIKE ? AND lower(trait)=lower(?) AND source LIKE ?"""
    return [dict(r) for r in c.execute(q, ('%' + SPECIES + '%', trait, '%' + SOURCE_MATCH + '%'))]


def stats(vals):
    vals = sorted(vals)
    n = len(vals)
    if not n:
        return {'n': 0}
    def q(p):
        k = (n - 1) * p
        f, ceil = math.floor(k), math.ceil(k)
        return vals[f] if f == ceil else vals[f] + (vals[ceil] - vals[f]) * (k - f)
    return {'n': n, 'min': vals[0], 'q1': round(q(.25), 4), 'median': round(q(.5), 4),
            'q3': round(q(.75), 4), 'max': vals[-1], 'mean': round(statistics.mean(vals), 4),
            'sd': round(statistics.pstdev(vals), 4) if n > 1 else None}


def base(action, op, data, condition_state, rule_decision, operation_status='ALLOWED'):
    return {
        'ok': True, 'action_id': action, 'op': op,
        'required_conditions': required_for(action),
        'caller_override': 'forbidden',
        'conditions': data.pop('conditions', {}),
        'record_semantics': {'type': 'PHENOTYPE_ESTIMATE_CANDIDATE',
                             'estimator_type': 'PENDING_SOURCE_CHECK',
                             'unit_status': 'UNVERIFIED',
                             'unit_declared_by_source_card': CARD_UNIT,
                             'not_single_fruit_observation': True},
        'operation_status': operation_status,
        'condition_state': condition_state,
        'rule_decision': rule_decision,
        'result': data,
        'allowed_operations': ['record_retrieval', 'distribution_summary', 'within_source_exploratory_sorting'],
        'blocked_operations': ['absolute_acidity_interpretation', 'cross_dataset_comparison',
                               'breeding_parent_recommendation'],
        'gaps': ['estimator_type 未经原始统计模型核实', 'unit 未经源文逐条核验',
                 'REFPOP 亲本/家系表未入库', 'REFPOP→GDR/Genesys 身份未解析'],
        'provenance': {'provider': 'local_sqlite:phenotype', 'db': DB, 'trait': TRAIT,
                       'source': 'apple REFPOP 480K panel P8_OOF_PREDICTIONS_v1.tsv',
                       'source_version': 'P8_OOF_PREDICTIONS_v1',
                       'unit_source': 'REFPOP_DATASET_CARD_v1.md', 'instrument': CARD_INSTRUMENT,
                       'method': CARD_METHOD},
    }


def op_retrieve(req):
    c = con(); rs = rows(c); c.close()
    limit = int(req.get('limit') or 20)
    vals = [r for r in rs if r['value'] is not None]
    vals.sort(key=lambda r: r['value'])
    sel = vals[:limit] if req.get('order') == 'low' else vals[-limit:] if req.get('order') == 'high' else vals[:limit]
    return base('retrieve_trait_estimates', 'retrieve', {
        'conditions': {'target_population': 'SUPPORTED', 'trait_definition': 'SUPPORTED', 'source_scope': 'SUPPORTED'},
        'records': sel, 'total': len(vals),
        'identity_scope': 'within REFPOP P8 source only'}, 'SUPPORTED', 'CONDITIONAL')


def op_summarize(req):
    c = con(); rs = rows(c); c.close()
    vals = [r['value'] for r in rs if r['value'] is not None]
    st = stats(vals)
    return base('summarize_trait_distribution', 'summarize', {
        'conditions': {'target_population': 'SUPPORTED', 'trait_definition': 'SUPPORTED',
                       'estimator_semantics': 'UNKNOWN', 'unit_status': 'UNKNOWN'},
        'distribution': st, 'missing': len(rs) - len(vals),
        'source': rs[0]['source'] if rs else None}, 'UNKNOWN', 'CONDITIONAL')


def op_resolve(req):
    c = con(); rs = rows(c)
    ped = set()
    if req.get('with_pedigree'):
        ped = {r[0] for r in c.execute('select accession from pedigree')}
    c.close()
    ids = sorted({r['accession'] for r in rs})
    return base('resolve_study_material', 'resolve', {
        'conditions': {'study_scope': 'SUPPORTED', 'identity_scope': 'SUPPORTED'},
        'study_material_count': len(ids), 'records': len(rs),
        'identity': {'within_study': 'RESOLVED_BY_SOURCE_TABLE', 'external_gdr': 'UNRESOLVED',
                     'external_genesys': 'UNRESOLVED'},
        'pedigree_rows_present': sum(1 for i in ids if i in ped),
        'material_types': {'n_with_numeric_prefix': sum(1 for i in ids if re.match(r'^\d+_', i)),
                           'n_other': sum(1 for i in ids if not re.match(r'^\d+_', i))},
        'note': '研究内 ID 稳定；未声称与公共护照同一材料'}, 'SUPPORTED', 'CONDITIONAL')


def op_compare(req):
    c = con(); rs = rows(c); c.close()
    vals = sorted([r for r in rs if r['value'] is not None], key=lambda r: r['value'])
    n = len(vals)
    if n < 8:
        return base('compare_study_materials', 'compare', {'error': 'insufficient records'},
                    'UNKNOWN', 'NEEDS_INFO')
    k = max(1, n // 4)
    low, high = vals[:k], vals[-k:]
    lm = statistics.mean([r['value'] for r in low]); hm = statistics.mean([r['value'] for r in high])
    return base('compare_study_materials', 'compare', {
        'conditions': {'trait_definition': 'SUPPORTED', 'estimator_semantics': 'UNKNOWN',
                       'unit_status': 'UNKNOWN', 'study_scope': 'SUPPORTED',
                       'phenotype_comparability': 'SUPPORTED'},
        'comparison_scope': 'within one source/method/variable only',
        'low_group': {'n': len(low), 'mean': round(lm, 4), 'members': [r['accession'] for r in low]},
        'high_group': {'n': len(high), 'mean': round(hm, 4), 'members': [r['accession'] for r in high]},
        'difference': round(hm - lm, 4),
        'interpretation': '探索性区间差；不是优良亲本排序；不可外推'}, 'SUPPORTED', 'CONDITIONAL')


def op_pedigree(req):
    c = con(); rs = rows(c)
    ids = sorted({r['accession'] for r in rs})
    found = []
    if req.get('accession'):
        ids = [req['accession']]
    q = 'select accession, maternal_parent, paternal_parent, source from pedigree where accession in (%s)' % ','.join('?' * len(ids))
    found = [dict(r) for r in c.execute(q, ids)] if ids else []
    c.close()
    return base('inspect_material_pedigree', 'pedigree', {
        'conditions': {'material_identity': 'SUPPORTED', 'pedigree_scope': 'UNKNOWN'},
        'requested': len(ids), 'found': len(found), 'rows': found,
        'state': 'UNKNOWN' if not found else 'PARTIAL',
        'note': '本地 pedigree 表无匹配 ≠ 该材料无系谱'}, 'UNKNOWN', 'NEEDS_INFO')


def op_assess(req):
    c = con(); rs = rows(c); c.close()
    vals = [r['value'] for r in rs if r['value'] is not None]
    return base('assess_breeding_evidence', 'assess', {
        'conditions': {'material_identity': 'UNKNOWN', 'trait_definition': 'SUPPORTED',
                       'phenotype_comparability': 'UNKNOWN', 'genetic_evidence': 'UNKNOWN'},
        'evidence': {'n_estimates': len(vals), 'distribution': stats(vals),
                     'pedigree_rows': 0, 'genotype_link': 'UNRESOLVED',
                     'qtl_records': 'available by locus, not linked to these materials'},
        'conclusion': '当前证据不足以为具体材料给出育种推荐；可作为研究候选线索。'}, 'UNKNOWN', 'NEEDS_INFO')


OPS = {'retrieve': op_retrieve, 'summarize': op_summarize, 'resolve': op_resolve,
       'compare': op_compare, 'pedigree': op_pedigree, 'assess': op_assess}


def main():
    req = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    op = req.get('op') or 'summarize'
    fn = OPS.get(op)
    if not fn:
        print(json.dumps({'ok': False, 'error': 'unknown op', 'ops': list(OPS)}, ensure_ascii=False))
        return
    print(json.dumps(fn(req), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
