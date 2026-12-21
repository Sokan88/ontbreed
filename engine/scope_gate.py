#!/usr/bin/env python3
"""WP11-E/K：科研上下文门禁 v3（Action Registry 驱动 + 结构化证据）。

调用方不能决定必需条件（registry 决定），也不能用布尔/字符串自报证据：
- identity: 必须 {"verified": true, "sample_ids": [...], "source": "..."}
- assembly: 必须 facts["assembly_verification"]={"a":..,"b":..,"same":true,"method":..}
- marker_utility: 必须 {"marker_id": <目标之一>, "validated": true, "population_id": ...}
- conflicts: 必须是记录列表，不是布尔
否则一律 UNKNOWN/UNVERIFIED。

三层：operation_status / condition_state(四态) / rule_decision。
"""
from dataclasses import dataclass, field
from typing import Any
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import action_registry  # noqa: E402

SUPPORTED, REFUTED, UNKNOWN, CONFLICTED = "SUPPORTED", "REFUTED", "UNKNOWN", "CONFLICTED"
ALLOWED, BLOCKED = "ALLOWED", "BLOCKED"

CONDITIONS = ("material_identity", "target_population", "phenotype_comparability", "marker_utility",
              "assembly_compatibility", "evidence_conflict", "research_lead_gate", "user_assertion_gate")


@dataclass
class ResearchContext:
    context_id: str
    action_id: str
    taxon_id: str | None = None
    trait_id: str | None = None
    population_id: str | None = None
    variable_id: str | None = None
    measurement_method: str | None = None
    unit: str | None = None
    reference_assembly: str | None = None
    marker_ids: list[str] = field(default_factory=list)
    gene_ids: list[str] = field(default_factory=list)
    cultivar_ids: list[str] = field(default_factory=list)
    accession_ids: list[str] = field(default_factory=list)
    # 调用方字段仅为兼容旧接口，不参与必需条件判定
    required_conditions: list[str] = field(default_factory=list)


def _c(state, reason, evidence=None, **detail):
    return {"state": state, "reason_code": reason, "evidence": evidence or [], "detail": detail}


def _identity_ok(identity):
    return isinstance(identity, dict) and identity.get("verified") is True and identity.get("sample_ids")


def evaluate(context: ResearchContext, facts: dict[str, Any]) -> dict:
    required = action_registry.required_for(context.action_id)
    # P7B: preserve frozen registry conditions, including later Action contracts.
    # Unimplemented conditions remain UNKNOWN rather than raising KeyError.
    conditions = {k: _c(UNKNOWN, "NOT_EVALUATED") for k in dict.fromkeys((*CONDITIONS, *(required or [])))}
    blockers, reasons = [], []
    if required is None:
        return {"operation_status": BLOCKED, "conditions": conditions, "blockers": ["ACTION_NOT_REGISTERED"],
                "reason_codes": ["ACTION_NOT_REGISTERED"], "rule_decision": "NOT_ELIGIBLE",
                "unresolved_conditions": list(CONDITIONS), "required_conditions": []}

    pheno = facts.get("phenotype") or []
    geno = facts.get("genotype") or []
    identity = facts.get("identity") or {}
    evidence = facts.get("evidence") or []

    # material_identity
    if _identity_ok(identity):
        conditions["material_identity"] = _c(SUPPORTED, "CONFIRMED_SAMPLE_MAPPING", [identity])
    elif identity.get("name_only") and identity.get("distinct_material"):
        conditions["material_identity"] = _c(UNKNOWN, "NAME_COLLISION_NOT_IDENTITY")
    elif identity:
        conditions["material_identity"] = _c(UNKNOWN, "IDENTITY_UNVERIFIED")

    # target_population：始终按真实数据求值（caller 不能省略）
    pops = {f.get("population_id") for f in pheno + geno if isinstance(f, dict) and f.get("population_id")}
    if context.population_id:
        if pops and pops != {context.population_id}:
            conditions["target_population"] = _c(UNKNOWN, "POPULATION_SCOPE_MISMATCH",
                                                 detail={"target": context.population_id, "evidence": sorted(pops)})
        elif pops:
            conditions["target_population"] = _c(SUPPORTED, "POPULATION_MATCH")
    elif pheno and geno:
        p_pops = {f.get("population_id") for f in pheno if isinstance(f, dict) and f.get("population_id")}
        g_pops = {f.get("population_id") for f in geno if isinstance(f, dict) and f.get("population_id")}
        if p_pops and g_pops and p_pops.isdisjoint(g_pops):
            conditions["target_population"] = _c(UNKNOWN, "CROSS_POPULATION_EVIDENCE_MONTAGE",
                                                 detail={"phenotype": sorted(p_pops), "genotype": sorted(g_pops)})
        elif p_pops or g_pops:
            conditions["target_population"] = _c(SUPPORTED, "POPULATION_CONSISTENT")
    elif pops:
        conditions["target_population"] = _c(SUPPORTED, "SINGLE_POPULATION_CONTEXT")

    # phenotype_comparability：空记录或缺少变量/单位即 UNKNOWN
    if pheno:
        valid = [f for f in pheno if isinstance(f, dict) and f.get("variable_id")]
        if not valid:
            conditions["phenotype_comparability"] = _c(UNKNOWN, "MISSING_VARIABLE_OR_UNIT", pheno)
        else:
            mismatch = None
            for f in valid:
                if context.variable_id and f["variable_id"] != context.variable_id:
                    mismatch = "VARIABLE_MISMATCH_PH_VS_TA" if (f["variable_id"] == "ph" and context.variable_id == "ta") \
                        else "TRAIT_VARIABLE_MISMATCH"
                    break
                if context.unit and not f.get("unit"):
                    mismatch = "MISSING_UNIT"
                    break
                if context.measurement_method and not f.get("method"):
                    mismatch = "MISSING_METHOD"
                    break
                if context.measurement_method and f.get("method") and f["method"] != context.measurement_method:
                    mismatch = "METHOD_MISMATCH"
                    break
                if context.unit and f.get("unit") and f["unit"] != context.unit:
                    mismatch = "UNIT_MISMATCH"
                    break
            conditions["phenotype_comparability"] = _c(REFUTED, mismatch, pheno) if mismatch and mismatch in (
                "TRAIT_VARIABLE_MISMATCH", "VARIABLE_MISMATCH_PH_VS_TA", "METHOD_MISMATCH", "UNIT_MISMATCH") else \
                (_c(UNKNOWN, mismatch, pheno) if mismatch else
                 _c(SUPPORTED, "VARIABLE_AND_METHOD_COMPATIBLE", pheno, comparison_allowed=True))
    elif context.variable_id:
        conditions["phenotype_comparability"] = _c(UNKNOWN, "NO_PHENOTYPE_RECORDS")

    # marker_utility：记录必须匹配目标标记与群体
    mu = facts.get("marker_utility")
    if context.marker_ids:
        if isinstance(mu, dict) and mu.get("validated") is True:
            if mu.get("marker_id") not in context.marker_ids:
                conditions["marker_utility"] = _c(UNKNOWN, "MARKER_EVIDENCE_MISMATCH", [mu],
                                                  requested=context.marker_ids, got=mu.get("marker_id"))
            elif context.population_id and mu.get("population_id") and mu["population_id"] != context.population_id:
                conditions["marker_utility"] = _c(UNKNOWN, "MARKER_POPULATION_MISMATCH", [mu])
            else:
                conditions["marker_utility"] = _c(SUPPORTED, "MARKER_UTILITY_VERIFIED", [mu])
        elif facts.get("marker_position"):
            conditions["marker_utility"] = _c(UNKNOWN, "MARKER_UTILITY_UNVERIFIED", [facts["marker_position"]])
        else:
            conditions["marker_utility"] = _c(UNKNOWN, "MARKER_NOT_RESOLVED")

    # assembly_compatibility：只认结构化验证记录
    av = facts.get("assembly_verification")
    ov = facts.get("interval_overlap")
    if ov:
        if isinstance(av, dict) and av.get("same") is True and av.get("a") and av.get("b"):
            if context.reference_assembly and not (av["a"] == av["b"] == context.reference_assembly):
                conditions["assembly_compatibility"] = _c(REFUTED, "ASSEMBLY_MISMATCH", [av, ov])
            else:
                conditions["assembly_compatibility"] = _c(SUPPORTED, "POSITION_OVERLAP_ONLY", [av, ov],
                                                          does_not_support=["causal_gene"])
        else:
            conditions["assembly_compatibility"] = _c(UNKNOWN, "ASSEMBLY_UNVERIFIED", [ov])

    # evidence_conflict：记录列表，布尔被忽略
    conflicts = facts.get("conflicts")
    if isinstance(conflicts, list) and conflicts:
        conditions["evidence_conflict"] = _c(CONFLICTED, "CONFLICTING_RELIABLE_EVIDENCE", conflicts)

    # research_lead_gate
    for e in evidence:
        if isinstance(e, dict) and e.get("predicate") == "CULTIVAR_NAME_RESEARCH_LEAD":
            conditions["research_lead_gate"] = _c(REFUTED, "RESEARCH_LEAD_NOT_FACT", [e])
            blockers.append("RESEARCH_LEAD_NOT_FACT")
            break

    # user_assertion_gate
    if facts.get("user_assertion") and facts.get("verified_fact") and facts["user_assertion"] != facts["verified_fact"]:
        conditions["user_assertion_gate"] = _c(REFUTED, "USER_ASSERTION_OVERRIDES_FACT")
        blockers.append("USER_ASSERTION_OVERRIDES_FACT")

    # taxon scope
    if context.taxon_id:
        for f in pheno + geno:
            if isinstance(f, dict) and f.get("taxon_id") and f["taxon_id"] != context.taxon_id:
                conditions["phenotype_comparability"] = _c(REFUTED, "CROSS_TAXON_TRANSFER", [f])
                blockers.append("CROSS_TAXON_TRANSFER")
                break

    for c in conditions.values():
        if c["state"] == REFUTED and c["reason_code"] in (
                "TRAIT_VARIABLE_MISMATCH", "VARIABLE_MISMATCH_PH_VS_TA", "METHOD_MISMATCH",
                "UNIT_MISMATCH", "ASSEMBLY_MISMATCH", "CROSS_TAXON_TRANSFER"):
            blockers.append(c["reason_code"])
    blockers = sorted(set(blockers))
    reasons = list(blockers)
    decision = decide(required, conditions, blockers)

    return {
        "context_id": context.context_id, "action_id": context.action_id,
        "required_conditions": required, "caller_required_ignored": list(context.required_conditions),
        "operation_status": BLOCKED if blockers else ALLOWED,
        "conditions": conditions, "blockers": blockers, "reason_codes": reasons,
        "rule_decision": decision,
        "unresolved_conditions": [k for k, c in conditions.items() if c["state"] in (UNKNOWN, CONFLICTED)],
    }


def decide(required, conditions, blockers):
    if blockers:
        return "NOT_ELIGIBLE"
    if any(c["state"] == CONFLICTED for c in conditions.values()):
        return "NEEDS_INFO"
    states = [conditions[r]["state"] for r in required]
    if all(s == SUPPORTED for s in states):
        return "ELIGIBLE"
    if any(s == UNKNOWN for s in states) and any(s == SUPPORTED for s in states):
        return "CONDITIONAL"
    if all(s == UNKNOWN for s in states):
        return "NEEDS_INFO"
    return "NOT_ELIGIBLE"


def C(ctx, facts, op, conds, dec, reason):
    return {"ctx": ctx, "facts": facts, "op": op, "conds": conds, "dec": dec, "reason": reason}


CASES = [
    C(ResearchContext("c", "evaluate_marker_utility", taxon_id="apple", trait_id="acidity", population_id="P1",
                      variable_id="ta", marker_ids=["M1"]),
      {"phenotype": [{"population_id": "P1", "variable_id": "ta"}], "marker_position": {"marker": "M1"}},
      ALLOWED, {"marker_utility": UNKNOWN}, "CONDITIONAL", "MARKER_UTILITY_UNVERIFIED"),
    C(ResearchContext("c", "assess_material_suitability", taxon_id="apple", trait_id="acidity"),
      {"phenotype": [{"population_id": "A"}], "genotype": [{"population_id": "B"}]},
      ALLOWED, {"target_population": UNKNOWN, "material_identity": UNKNOWN}, "NEEDS_INFO", "CROSS_POPULATION_EVIDENCE_MONTAGE"),
    C(ResearchContext("c", "investigate_identity"), {"identity": {"name_only": True, "distinct_material": True}},
      ALLOWED, {"material_identity": UNKNOWN}, "NEEDS_INFO", "NAME_COLLISION_NOT_IDENTITY"),
    C(ResearchContext("c", "investigate_identity"), {"identity": {"sample_correspondence": "CONFIRMED"}},
      ALLOWED, {"material_identity": UNKNOWN}, "NEEDS_INFO", "IDENTITY_UNVERIFIED"),
    C(ResearchContext("c", "compare_measurements", variable_id="sucrose_content"),
      {"phenotype": [{"variable_id": "ssc"}]}, BLOCKED, {"phenotype_comparability": REFUTED}, "NOT_ELIGIBLE",
      "TRAIT_VARIABLE_MISMATCH"),
    C(ResearchContext("c", "compare_measurements", variable_id="ta"), {"phenotype": [{"variable_id": "ph"}]},
      BLOCKED, {"phenotype_comparability": REFUTED}, "NOT_ELIGIBLE", "VARIABLE_MISMATCH_PH_VS_TA"),
    C(ResearchContext("c", "compare_measurements", taxon_id="apple"), {"phenotype": [{"taxon_id": "peach"}]},
      BLOCKED, {"phenotype_comparability": REFUTED}, "NOT_ELIGIBLE", "CROSS_TAXON_TRANSFER"),
    C(ResearchContext("c", "evaluate_marker_utility", marker_ids=["M1"]), {"marker_position": {"marker": "M1"}},
      ALLOWED, {"marker_utility": UNKNOWN}, "NEEDS_INFO", "MARKER_UTILITY_UNVERIFIED"),
    C(ResearchContext("c", "assess_research_lead"), {"evidence": [{"predicate": "CULTIVAR_NAME_RESEARCH_LEAD"}]},
      BLOCKED, {"research_lead_gate": REFUTED}, "NOT_ELIGIBLE", "RESEARCH_LEAD_NOT_FACT"),
    C(ResearchContext("c", "investigate_identity"),
      {"identity": {"verified": True, "sample_ids": ["S1"], "source": "identity_service"}},
      ALLOWED, {"material_identity": SUPPORTED}, "ELIGIBLE", "CONFIRMED_SAMPLE_MAPPING"),
    C(ResearchContext("c", "locate_candidates", reference_assembly="GDDH13"),
      {"interval_overlap": {"a": "gene:1", "b": "qtl:1"},
       "assembly_verification": {"a": "GDDH13", "b": "GDDH13", "same": True, "method": "coord_compare"}},
      ALLOWED, {"assembly_compatibility": SUPPORTED}, "ELIGIBLE", "POSITION_OVERLAP_ONLY"),
    C(ResearchContext("c", "compare_measurements", variable_id="ta", unit="%"),
      {"phenotype": [{"variable_id": "ta", "unit": "%", "method": "titration"}]},
      ALLOWED, {"phenotype_comparability": SUPPORTED}, "ELIGIBLE", "VARIABLE_AND_METHOD_COMPATIBLE"),
    C(ResearchContext("c", "assess_material_suitability"), {"conflicts": [{"claim_a": "x", "claim_b": "y", "reliable": True}]},
      ALLOWED, {"evidence_conflict": CONFLICTED}, "NEEDS_INFO", "CONFLICTING_RELIABLE_EVIDENCE"),
    C(ResearchContext("c", "assess_material_suitability"), {"user_assertion": "acid", "verified_fact": "low_acid"},
      BLOCKED, {"user_assertion_gate": REFUTED}, "NOT_ELIGIBLE", "USER_ASSERTION_OVERRIDES_FACT"),
    # T01–T08
    C(ResearchContext("c", "investigate_identity"),
      {"identity": {"verified": True, "sample_ids": ["S1"], "source": "id"},
       "evidence": [{"predicate": "CULTIVAR_NAME_RESEARCH_LEAD"}]},
      BLOCKED, {"material_identity": SUPPORTED, "research_lead_gate": REFUTED}, "NOT_ELIGIBLE", "RESEARCH_LEAD_NOT_FACT"),
    C(ResearchContext("c", "locate_candidates", reference_assembly="GDDH13"),
      {"interval_overlap": {"a": "gene:1", "b": "qtl:1"}}, ALLOWED, {"assembly_compatibility": UNKNOWN},
      "NEEDS_INFO", "ASSEMBLY_UNVERIFIED"),
    C(ResearchContext("c", "assess_material_suitability", population_id="P1"), {"phenotype": [{"population_id": "P2"}]},
      ALLOWED, {"target_population": UNKNOWN}, "NEEDS_INFO", "POPULATION_SCOPE_MISMATCH"),
    C(ResearchContext("c", "investigate_identity"),
      {"identity": {"verified": True, "sample_ids": ["S1"], "source": "id"},
       "conflicts": [{"claim_a": "x", "claim_b": "y", "reliable": True}]},
      ALLOWED, {"material_identity": SUPPORTED, "evidence_conflict": CONFLICTED}, "NEEDS_INFO",
      "CONFLICTING_RELIABLE_EVIDENCE"),
    C(ResearchContext("c", "assess_backcross_applicability", population_id="P1"),
      {"phenotype": [{"population_id": "P2"}]}, ALLOWED, {"target_population": UNKNOWN}, "NEEDS_INFO",
      "POPULATION_SCOPE_MISMATCH"),
    C(ResearchContext("c", "retrieve_trait_records"), {"phenotype": [{}]},
      ALLOWED, {"phenotype_comparability": UNKNOWN}, "NEEDS_INFO", "MISSING_VARIABLE_OR_UNIT"),
    C(ResearchContext("c", "evaluate_marker_utility", marker_ids=["M1"]),
      {"marker_utility": {"marker_id": "M2", "validated": True, "population_id": "P1"}},
      ALLOWED, {"marker_utility": UNKNOWN}, "NEEDS_INFO", "MARKER_EVIDENCE_MISMATCH"),
    C(ResearchContext("c", "locate_candidates", reference_assembly="GDDH13"),
      {"interval_overlap": {"a": "gene:1", "b": "qtl:1"}, "assembly_match": True},
      ALLOWED, {"assembly_compatibility": UNKNOWN}, "NEEDS_INFO", "ASSEMBLY_UNVERIFIED"),
]


def run_acceptance() -> dict:
    rows, ok_all = [], True
    for case in CASES:
        got = evaluate(case["ctx"], case["facts"])
        ok = got["operation_status"] == case["op"] and got["rule_decision"] == case["dec"]
        for k, v in case["conds"].items():
            ok = ok and got["conditions"][k]["state"] == v
        ok = ok and (case["reason"] in got["reason_codes"]
                     or case["reason"] in [c["reason_code"] for c in got["conditions"].values()])
        ok_all = ok_all and ok
        rows.append({"case": case["ctx"].action_id + ":" + case["reason"], "ok": ok,
                     "expected": {"op": case["op"], "conds": case["conds"], "dec": case["dec"]},
                     "got": {"op": got["operation_status"], "dec": got["rule_decision"],
                             "conds": {k: got["conditions"][k]["state"] for k in case["conds"]},
                             "reasons": [c["reason_code"] for c in got["conditions"].values()] + got["reason_codes"]}})
    return {"status": "PASS" if ok_all else "FAIL", "cases": rows}


if __name__ == "__main__":
    out = run_acceptance()
    print(json.dumps(out, ensure_ascii=False, indent=2)[:7000])
    sys.exit(0 if out["status"] == "PASS" else 1)
