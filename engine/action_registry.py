#!/usr/bin/env python3
"""WP11-K1：系统内部 Action Registry。

调用方只能提交科研目标与参数；必需条件由注册表决定，caller_override=forbidden。
证据必须由服务产生（结构化记录），布尔/字符串自报一律视为 UNVERIFIED。
"""
ACTIONS = {
    "assess_backcross_applicability": {
        "required_conditions": ["material_identity", "target_population", "phenotype_comparability",
                                "marker_utility", "assembly_compatibility"],
        "optional_conditions": ["genetic_evidence"],
        "caller_override": "forbidden",
        "description": "回交适用性：需身份、群体、表型可比、标记效用、组装一致；缺一即 UNKNOWN/NEEDS_INFO",
    },
    "assess_material_suitability": {
        "required_conditions": ["material_identity", "target_population", "phenotype_comparability"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "具体材料的研究适用性",
    },
    "retrieve_trait_records": {
        "required_conditions": ["target_population", "phenotype_comparability"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "按性状/群体检索真实记录",
    },
    "compare_measurements": {
        "required_conditions": ["phenotype_comparability"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "跨来源数值可比性",
    },
    "locate_candidates": {
        "required_conditions": ["assembly_compatibility"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "同组装区间→候选",
    },
    "evaluate_marker_utility": {
        "required_conditions": ["marker_utility", "target_population"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "标记选择效用（定位≠效用）",
    },
    "investigate_identity": {
        "required_conditions": ["material_identity"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "实体身份调查（允许 UNRESOLVED）",
    },
    "assess_research_lead": {
        "required_conditions": ["research_lead_gate"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "科研线索可用性（不得用于规则）",
    },
    "retrieve_trait_estimates": {
        "required_conditions": ["target_population", "trait_definition", "source_scope"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "检索指定研究群体/来源的表型估计记录（区分观测与估计）",
    },
    "resolve_study_material": {
        "required_conditions": ["study_scope", "identity_scope"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "研究内材料身份（不强制跨库护照映射）",
    },
    "summarize_trait_distribution": {
        "required_conditions": ["target_population", "trait_definition", "estimator_semantics", "unit_status"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "分布/缺失/分位数；单位未证实时只做相对描述",
    },
    "compare_study_materials": {
        "required_conditions": ["trait_definition", "estimator_semantics", "unit_status", "study_scope",
                                "phenotype_comparability"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "同一研究范围内材料比较；不得跨来源合并",
    },
    "inspect_material_pedigree": {
        "required_conditions": ["material_identity", "pedigree_scope"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "系谱/亲本查询；查不到≠不存在",
    },
    "assess_breeding_evidence": {
        "required_conditions": ["material_identity", "trait_definition", "phenotype_comparability",
                                "genetic_evidence"],
        "optional_conditions": [],
        "caller_override": "forbidden",
        "description": "综合材料/表型/遗传/文献的育种适用性；候选≠优良亲本",
    },
}


def required_for(action_id: str) -> list[str] | None:
    a = ACTIONS.get(action_id)
    return None if a is None else list(a["required_conditions"])


def contracts():
    return ACTIONS

# Local executable registry uses the existing Resource Manager actions. It is
# separate from the frozen 14 scientific decision contracts above (no new
# decision rules and no caller-supplied evidence).
LOCAL_NATIVE_ACTIONS = {
    'marker_interval_genes': 'marker',
    'qtl_interval_genes': 'qtl',
}

def execute_local_native(action_id, db_path, record_id, limit=25, purpose='local_display'):
    from resource_manager.actions import marker_interval_genes, qtl_interval_genes
    if action_id not in LOCAL_NATIVE_ACTIONS or purpose != 'local_display':
        return {'status':'BLOCKED','reason':'unsupported local action or purpose'}
    if not isinstance(record_id,str) or not record_id or not isinstance(limit,int) or not 1<=limit<=100:
        return {'status':'BLOCKED','reason':'invalid record_id/limit'}
    kind=LOCAL_NATIVE_ACTIONS[action_id]
    result=(marker_interval_genes if kind=='marker' else qtl_interval_genes)(db_path,record_id,limit,purpose)
    from .relations import positional_action_relations
    return {'status':result['status'],'action_id':action_id,'result':result,
            'relations':positional_action_relations(result,kind,record_id),
            'scientific_claim_approved':False,'local_only':True}


# Additional local execution adapter, separate from the frozen 14 decision contracts.
# The host registry is deliberately NOT extended or enabled for restricted clones.
LOCAL_EVIDENCE_ACTIONS = {'search_registered_fulltext': 'literal_retrieval', 'inspect_route_sources': 'source_coverage'}

def execute_local_evidence(action_id, db_path, parameters, purpose='local_display'):
    if action_id not in LOCAL_EVIDENCE_ACTIONS or purpose!='local_display' or not isinstance(parameters,dict):
        return {'status':'BLOCKED','reason':'unsupported local evidence action or purpose'}
    from .provider import Provider
    from .relations import literal_evidence_relations
    try:
        p=Provider(db_path)
        if action_id=='search_registered_fulltext':
            if set(parameters)-{'query','pmcid','limit'}:return {'status':'BLOCKED','reason':'unknown parameter'}
            result=p.fulltext_local_search(parameters.get('query'),parameters.get('pmcid'),parameters.get('limit',20),purpose)
            relations=literal_evidence_relations(result,parameters.get('query'))
        else:
            if set(parameters)!={'route_id'}:return {'status':'BLOCKED','reason':'route_id required'}
            result=p.route_source_coverage(parameters['route_id'],purpose);relations=[]
        return {'status':result['status'],'action_id':action_id,'result':result,'relations':relations,'judgment':'UNKNOWN','scientific_claim_approved':False,'local_only':True}
    except Exception as e:return {'status':'BLOCKED','reason':str(e)}
