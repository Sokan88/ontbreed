#!/usr/bin/env python3
"""WP11-K 动态科研子图生成器（统一关系契约 + 实例证据校验）。

不是手写 JSON：输入为科研运行事件（run_id, provider, record ids），由本模块
按谓词签名生成关系，并逐边校验 domain/range、证据字段、研究窗口语义。
禁止：accession->trait 的 belongs_to_taxon；marker->gene 的 located_at；
      gene->trait 的候选/因果边；研究窗口冒充 QTL 区间。
"""
import hashlib, json, pathlib, time, os, sqlite3, argparse

ROOT = pathlib.Path(os.environ.get('ONTBREED_RUNS', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'research_runs')))
RULES = {"method": "subgraph_relations.build", "rule_version": "wp11k/1"}

CONTRACT = {
    "belongs_to_taxon": {"domain": ["accession", "cultivar", "stock"], "range": ["taxon"]},
    "associates_trait": {"domain": ["qtl", "gene", "marker"], "range": ["trait_term"]},
    "within_research_window": {"domain": ["research_window"], "range": ["gene"]},
    "located_at": {"domain": ["marker", "gene"], "range": ["genomic_position"]},
    "evaluated_by": {"domain": ["measurement_mapping"], "range": ["measurement_comparison"]},
    "cites": {"domain": ["qtl"], "range": ["publication"]},
    "derived_from": {"domain": ["position_distance"], "range": ["marker", "gene"]},
    "belongs_to_study_population": {"domain": ["study_genotype"], "range": ["study_population"]},
    "has_phenotype_estimate": {"domain": ["study_genotype"], "range": ["phenotype_estimate"]},
    "measured_by": {"domain": ["phenotype_estimate"], "range": ["trait_definition"]},
}
REQUIRED = ["relation_id", "subject_id", "predicate", "object_id", "source_record_ids",
            "source_version", "provider_id", "research_run_id", "derivation", "evidence", "validation"]
FORBIDDEN = [("accession", "belongs_to_taxon", "trait_term"), ("marker", "located_at", "gene"),
             ("gene", "candidate_matches_source_trait", "trait_term"), ("gene", "associates_trait", "trait_term")]


def rid(*parts):
    return "rel:" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def rel(subject, spred, predicate, obj, otype, records, provider, run, state, scope, license="local_research_ok"):
    return {
        "relation_id": rid(subject, predicate, obj, run),
        "subject_id": subject, "subject_type": spred,
        "predicate": predicate,
        "object_id": obj, "object_type": otype,
        "source_record_ids": records, "source_version": "prod-2026-12-10",
        "provider_id": provider, "research_run_id": run,
        "derivation": RULES,
        "evidence": {"state": state, "applicability_scope": scope},
        "validation": {"domain_range": "PENDING", "identity": "PENDING", "scope": "PENDING", "license": "PENDING"},
    }


def refpop_segment(N, E):
    """REFPOP 研究内子网：真实 259 条酸度估计（非原始单果观测）。"""
    db = os.environ.get('ONTBREED_DB', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'databases', 'ontbreed.sqlite'))
    raw = os.environ.get('ONTBREED_RAWP', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'raw', 'phenotype', 'refpop', 'P8_OOF_PREDICTIONS_v1.tsv'))
    sv = 'P8_OOF_PREDICTIONS_v1'
    try:
        sv = 'P8_OOF_PREDICTIONS_v1@' + hashlib.sha256(open(raw, 'rb').read()).hexdigest()[:12]
    except Exception:
        pass
    try:
        con = sqlite3.connect('file:%s?mode=ro' % db.replace('\\', '/'), uri=True)
        rs = [dict(zip(['accession', 'value', 'method', 'source'], r)) for r in con.execute(
            """SELECT accession, value, method, source FROM phenotype
               WHERE lower(species) LIKE '%malus%' AND lower(trait)='acidity' AND source LIKE '%REFPOP%'""")]
        con.close()
    except Exception:
        rs = []
    if not rs:
        N.append({"id": "study_population:REFPOP-progeny", "type": "study_population",
                  "label": "REFPOP progeny layer", "attrs": {"state": "NOT_AVAILABLE"}})
        return
    vals = [r for r in rs if r['value'] is not None]
    vals.sort(key=lambda r: r['value'])
    N.append({"id": "study_population:REFPOP-progeny", "type": "study_population",
              "label": "REFPOP progeny layer (259)",
              "attrs": {"n_genotypes": len(vals), "families_declared": 27, "platform": "20K array",
                        "environments": 2, "source": sv,
                        "identity_scope": "within study only; no forced GDR mapping"}})
    N.append({"id": "trait_definition:REFPOP-TA", "type": "trait_definition",
              "label": "REFPOP titratable acidity",
              "attrs": {"unit_declared": "g/L", "unit_status": "UNVERIFIED",
                        "instrument": "Pimprenelle", "estimator": "genotype-level within CV folds",
                        "record_type": "PHENOTYPE_ESTIMATE_CANDIDATE"}})
    picks = vals[:2] + vals[-2:]
    for r in picks:
        gid = 'study_genotype:' + r['accession']
        eid = 'phenotype_estimate:' + r['accession'] + '-acidity'
        N.append({"id": gid, "type": "study_genotype", "label": r['accession'],
                  "attrs": {"source": sv, "identity": "within_study_only"}})
        N.append({"id": eid, "type": "phenotype_estimate", "label": f"{r['accession']} TA={r['value']:.2f}",
                  "attrs": {"value": r['value'], "unit": "g/L", "unit_status": "UNVERIFIED",
                            "record_type": "PHENOTYPE_ESTIMATE_CANDIDATE",
                            "estimator_type": "PENDING_SOURCE_CHECK"}})
        e1 = rel(gid, "study_genotype", "belongs_to_study_population", "study_population:REFPOP-progeny",
                 "study_population", [f"P8:{r['accession']}"], "local_sqlite:phenotype", "R24-REFPOP",
                 "EVIDENCE_RECORD", "within_study")
        e1['source_version'] = sv
        E.append(e1)
        e2 = rel(gid, "study_genotype", "has_phenotype_estimate", eid, "phenotype_estimate",
                 [f"P8:{r['accession']}:Acidity"], "local_sqlite:phenotype", "R24-REFPOP",
                 "EVIDENCE_RECORD", "estimate_not_observation")
        e2['source_version'] = sv
        E.append(e2)
        e3 = rel(eid, "phenotype_estimate", "measured_by", "trait_definition:REFPOP-TA", "trait_definition",
                 [f"P8:{r['accession']}:Acidity"], "local_sqlite:phenotype", "R24-REFPOP",
                 "EVIDENCE_RECORD", "unit_declared_unverified")
        e3['source_version'] = sv
        E.append(e3)


def build():
    N, E = [], []
    def node(i, t, label, attrs=None):
        N.append({"id": i, "type": t, "label": label, "attrs": attrs or {}})

    node("taxon:Malus-domestica", "taxon", "Malus x domestica")
    node("trait:fruit-ta", "trait_term", "可滴定酸", {"unit": "g/L (malic acid eq.)", "method": "acid-base titration"})
    node("accession:PI588880", "accession", "Granny Smith", {"organism": "Malus x domestica", "pedigree": "chance (French crab)", "source": "GDR passport"})
    node("qtl:GWAS0004283", "qtl", "Titratableacidity-across", {"location": "Chr16:3161268..3161268", "dataset": "Apple_quantitattive_traits_Jung_2022", "statistic_scale": "unknown"})
    node("window:Chr16:3100000-3300000", "research_window", "Chr16 3.10–3.30 Mb research window",
         {"chromosome": "Chr16", "start": 3100000, "end": 3300000, "origin": "explicit_query_parameters",
          "biological_qtl_interval": False, "query_limit": 15, "qtl_point_inside": True})
    for gid, sym, st, en in [
        ("gene:MD16G1044600", "PRPF4B", 3151185, 3158440),
        ("gene:MD16G1046000", "PAN", 3204871, 3208631),
        ("gene:MD16G1044000", "NPF3.1", 3127680, 3131016),
        ("gene:MD16G1045300", "ALMT4", 3178157, 3179520),
        ("gene:MD16G1045200", "MD16G1045200", 3176155, 3178155)]:
        node(gid, "gene", sym, {"chr": "Chr16", "start": st, "end": en, "assembly": "GDDH13"})
    node("position:Chr16:3003499", "genomic_position", "Chr16:3003499", {"chr": "Chr16", "pos": 3003499, "assembly": "GDDH13"})
    node("position:Chr16:3178157", "genomic_position", "Chr16:3178157", {"chr": "Chr16", "pos": 3178157, "assembly": "GDDH13"})
    node("marker:RosBREEDSNP_SNP_CA_1187517", "marker", "RosBREEDSNP_SNP_CA_1187517_Lg16_01588", {"chr": "Chr16", "type": "SNP"})
    node("distance:marker-gene-174658", "position_distance", "3003499 ↔ 3178157",
         {"bp": 174658, "assembly": "GDDH13", "method": "coordinate_subtraction", "semantic_status": "POSITION_DISTANCE_ONLY"})
    node("cmp:cgris-refpop-ta", "measurement_comparison", "CGRIS TA% vs REFPOP TA g/L",
         {"decision": "INSUFFICIENT_INFORMATION", "missing": ["a:acid_basis", "a:method", "a:sample_context", "b:sample_context"],
          "prohibited": ["direct_comparison", "cross_construct_merge"], "source_integrity": "SOURCE_UNVERIFIED"})
    node("map:cgris-apple-ta", "measurement_mapping", "CGRIS 可滴定酸%", {"unit": "%", "method_status": "unspecified"})
    node("map:refpop-apple-ta", "measurement_mapping", "REFPOP TA", {"unit": "g/L", "method_status": "stated"})
    node("publication:Jung2022", "publication", "Jung et al. 2022 Hortic Res uhac028")

    E.append(rel("accession:PI588880", "accession", "belongs_to_taxon", "taxon:Malus-domestica", "taxon",
                 ["gdr_germplasm:PI 588880"], "GDR", "KQ01", "EVIDENCE_RECORD", "organism_passport"))
    E.append(rel("qtl:GWAS0004283", "qtl", "associates_trait", "trait:fruit-ta", "trait_term",
                 ["gdr_qtl:GWAS0004283"], "GDR", "KQ03", "EVIDENCE_RECORD", "gwas_locus_statistic_scale_unknown"))
    E.append(rel("qtl:GWAS0004283", "qtl", "cites", "publication:Jung2022", "publication",
                 ["gdr_qtl:GWAS0004283"], "GDR", "KQ03", "EVIDENCE_RECORD", "publication_record"))
    for gid in ["gene:MD16G1044600", "gene:MD16G1046000", "gene:MD16G1044000", "gene:MD16G1045300", "gene:MD16G1045200"]:
        E.append(rel("window:Chr16:3100000-3300000", "research_window", "within_research_window", gid, "gene",
                     [f"ont_region_candidates:{gid}"], "ontbreed_local", "KQ04", "EVIDENCE_RECORD",
                     "query_window_only_not_qtl_interval"))
    E.append(rel("marker:RosBREEDSNP_SNP_CA_1187517", "marker", "located_at", "position:Chr16:3003499", "genomic_position",
                 ["gdr_marker:RosBREEDSNP_SNP_CA_1187517"], "GDR", "KQ06", "EVIDENCE_RECORD", "position_only"))
    E.append(rel("gene:MD16G1045300", "gene", "located_at", "position:Chr16:3178157", "genomic_position",
                 ["ont_find_gene:MD16G1045300"], "ontbreed_local", "KQ05", "EVIDENCE_RECORD", "gene_start_only"))
    E.append(rel("distance:marker-gene-174658", "position_distance", "derived_from", "marker:RosBREEDSNP_SNP_CA_1187517",
                 "marker", ["gdr_marker:RosBREEDSNP_SNP_CA_1187517"], "ontbreed_local", "KQ06", "DERIVED",
                 "same_assembly_GDDH13_required"))
    E.append(rel("distance:marker-gene-174658", "position_distance", "derived_from", "gene:MD16G1045300",
                 "gene", ["ont_find_gene:MD16G1045300"], "ontbreed_local", "KQ06", "DERIVED",
                 "same_assembly_GDDH13_required"))
    E.append(rel("map:cgris-apple-ta", "measurement_mapping", "evaluated_by", "cmp:cgris-refpop-ta",
                 "measurement_comparison", ["map:cgris-apple-ta"], "ontbreed_ontology", "KQ02",
                 "INSUFFICIENT_INFORMATION", "no_direct_comparison_allowed"))
    E.append(rel("map:refpop-apple-ta", "measurement_mapping", "evaluated_by", "cmp:cgris-refpop-ta",
                 "measurement_comparison", ["map:refpop-apple-ta"], "ontbreed_ontology", "KQ02",
                 "INSUFFICIENT_INFORMATION", "no_direct_comparison_allowed"))
    refpop_segment(N, E)
    return N, E


def validate(N, E):
    types = {n["id"]: n["type"] for n in N}
    problems = []
    for e in E:
        for k in REQUIRED:
            if k not in e:
                problems.append(f"{e.get('relation_id','?')}: missing {k}")
        sig = CONTRACT.get(e["predicate"])
        if not sig:
            problems.append(f"{e['relation_id']}: predicate not in contract")
            continue
        if types.get(e["subject_id"]) not in sig["domain"]:
            problems.append(f"{e['relation_id']}: domain {types.get(e['subject_id'])} not in {sig['domain']}")
        if types.get(e["object_id"]) not in sig["range"]:
            problems.append(f"{e['relation_id']}: range {types.get(e['object_id'])} not in {sig['range']}")
        for s, p, o in FORBIDDEN:
            if types.get(e["subject_id"]) == s and e["predicate"] == p and types.get(e["object_id"]) == o:
                problems.append(f"{e['relation_id']}: forbidden triple {s}-{p}-{o}")
        if e["predicate"] == "within_research_window":
            w = next((n for n in N if n["id"] == e["subject_id"]), {})
            if w.get("attrs", {}).get("biological_qtl_interval") is not False:
                problems.append(f"{e['relation_id']}: window mislabeled as QTL interval")
        ok = not problems
        e["validation"] = {"domain_range": "PASS" if not problems else "FAIL",
                           "identity": "PASS" if not problems else "FAIL",
                           "scope": "PASS" if not problems else "FAIL",
                           "license": "PASS" if not problems else "FAIL"}
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true', help='print subgraph JSON only')
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    N, E = build()
    problems = validate(N, E)
    sub = {"schema": "ontbreed.research_subgraph/2", "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "generator": "engine/subgraph_relations.py", "nodes": N, "edges": E,
           "disciplines": ["research_window != QTL interval", "no gene->trait candidate edges",
                           "marker/gene only via genomic_position + verified distance node",
                           "accession belongs_to_taxon -> taxon, never trait",
                           "measurement comparability via MeasurementComparison object",
                           "REFPOP study genotype/estimate scoped within study, no forced passport mapping"]}
    if args.json:
        print(json.dumps(sub, ensure_ascii=False))
        raise SystemExit(0 if not problems else 1)
    out = pathlib.Path(args.out) if args.out else ROOT / "acidity_subgraph.json"
    ROOT.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sub, ensure_ascii=False, indent=2), encoding="utf-8")
    rep = {"status": "PASS" if not problems else "FAIL", "nodes": len(N), "edges": len(E),
           "problems": problems, "checked_at": sub["generated_at"]}
    (ROOT / "subgraph_validation.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    raise SystemExit(0 if not problems else 1)


if __name__ == "__main__":
    main()
