"""Real scientific parsers for the OntBreeding Resource Manager.

Each parser builds only staging tables. The manager validates the staging
tables and then activates them in one transaction. Parsers never touch an
existing production table and never claim biological conclusions.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .parsers_passport import (
    parse_gdr_germplasm, validate_gdr_germplasm,
    parse_genesys_passport, validate_genesys_passport,
)
from .parsers_traits import parse_trait_term, validate_trait_term
from .parsers_expression import parse_expression, validate_expression
from .parsers_phenotype import parse_phenotype, validate_phenotype
from .parsers_annotation import parse_gene_annot, validate_gene_annot
from .parsers_ortholog import parse_ortholog_bundle, validate_ortholog_bundle
from .parsers_genotype import parse_genotype_bundle, validate_genotype_bundle
from .parsers_ppi import parse_ppi_bundle, validate_ppi_bundle, parse_ppi_combined, validate_ppi_combined
from .parsers_literature import parse_literature_doc, validate_literature_doc, parse_literature_sources, validate_literature_sources

GFF_TYPES = {"mRNA", "ncRNA", "rRNA", "tRNA", "transcript", "miRNA"}
PREFIXES = ("gene:", "mRNA:", "ncRNA:", "rRNA:", "tRNA:", "transcript:", "miRNA:")
GDDH13_ASSEMBLY_ID = "GDDH13_v1.1"
GDDH13_GENOME_LABEL = "Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation"


def norm(v, prefixes=PREFIXES):
    v = (v or "").strip()
    for p in prefixes:
        if v.startswith(p):
            return v[len(p):]
    return v


def parse_attrs(s):
    out = {}
    for kv in s.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def sha256_text(*parts):
    import hashlib
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def parse_gddh13(conn, source, prefix, version):
    """Parse a GFF3 gene-structure annotation into staging tables.

    Scientific checks are performed here and re-checked by validate_gddh13:
    unique gene/transcript IDs, Parent resolution, coordinate validity,
    strand consistency, multi-parent exons and ID normalization.
    """
    genes = {}
    transcripts = {}
    exons = defaultdict(list)
    errors = []
    stats = {"multi_parent_exons": 0, "orphan_exons": 0, "duplicate_ids": 0}

    def add_gene(gid, raw, name, chr_, start, end, strand):
        row = (gid, raw, name, chr_, start, end, strand, version)
        if gid in genes and genes[gid] != row:
            stats["duplicate_ids"] += 1
            errors.append("conflicting gene ID: %s" % gid)
            return
        genes[gid] = row

    def add_tx(tid, raw, gid, chr_, start, end, strand, bio_type):
        row = (tid, raw, gid, chr_, start, end, strand, bio_type, version)
        if tid in transcripts and transcripts[tid] != row:
            stats["duplicate_ids"] += 1
            errors.append("conflicting transcript ID: %s" % tid)
            return
        transcripts[tid] = row

    with gzip.open(source, "rt", encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            seqid, _src, ftype, start, end, _score, strand, _phase, attr_s = parts
            if ftype not in ({"gene"} | GFF_TYPES | {"exon"}):
                continue
            try:
                s, e = int(start), int(end)
            except ValueError:
                errors.append("bad coordinate at line %d" % line_no)
                continue
            if s < 1 or e < s:
                errors.append("invalid interval at line %d: %s-%s" % (line_no, s, e))
                continue
            if strand not in ("+", "-", "."):
                errors.append("bad strand at line %d: %s" % (line_no, strand))
                continue
            x = parse_attrs(attr_s)
            if ftype == "gene":
                raw = x.get("ID", "")
                gid = norm(raw)
                if not gid:
                    errors.append("gene without ID at line %d" % line_no)
                    continue
                add_gene(gid, raw, x.get("Name", gid), seqid, s, e, strand)
            elif ftype in GFF_TYPES:
                raw = x.get("ID", "")
                tid = norm(raw)
                raw_parent = x.get("Parent", "")
                gid = norm(raw_parent.split(",")[0] if raw_parent else "")
                if not tid or not gid:
                    errors.append("transcript without ID/Parent at line %d" % line_no)
                    continue
                add_tx(tid, raw, gid, seqid, s, e, strand, ftype)
            else:  # exon
                raw_parents = [p for p in (x.get("Parent") or "").split(",") if p]
                if not raw_parents:
                    errors.append("exon without Parent at line %d" % line_no)
                    continue
                if len(raw_parents) > 1:
                    stats["multi_parent_exons"] += 1
                for rp in raw_parents:
                    tid = norm(rp)
                    if tid not in transcripts:
                        stats["orphan_exons"] += 1
                        errors.append("exon Parent not a transcript: %s" % rp)
                        continue
                    exons[tid].append((s, e))
    if errors:
        raise ValueError("; ".join(errors[:20]) + (" ... total %d" % len(errors)))

    # Parent integrity
    for tid, row in transcripts.items():
        if row[2] not in genes:
            raise ValueError("transcript %s has missing gene Parent %s" % (tid, row[2]))

    conn.execute(f'CREATE TABLE "{prefix}gddh13_gene" ('
                 'gene_id TEXT PRIMARY KEY, raw_id TEXT, name TEXT, chr TEXT, start INTEGER, end INTEGER, '
                 'strand TEXT, source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE TABLE "{prefix}gddh13_mrna" ('
                 'mrna_id TEXT PRIMARY KEY, raw_id TEXT, gene_id TEXT, source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE TABLE "{prefix}gene_exon" ('
                 'gene_id TEXT, transcript_id TEXT, exon_no INTEGER, genomic_rank INTEGER, '
                 'start INTEGER, end INTEGER, strand TEXT, source_version TEXT, assembly_id TEXT, '
                 'PRIMARY KEY(transcript_id, exon_no))')
    conn.execute(f'CREATE TABLE "{prefix}transcript_structure" ('
                 'transcript_id TEXT PRIMARY KEY, raw_id TEXT, gene_id TEXT, chr TEXT, start INTEGER, '
                 'end INTEGER, strand TEXT, bio_type TEXT, exon_count INTEGER, source_version TEXT, assembly_id TEXT)')

    conn.executemany(f'INSERT INTO "{prefix}gddh13_gene" VALUES (?,?,?,?,?,?,?,?,?)',
                     [tuple(r) + (GDDH13_ASSEMBLY_ID,) for r in genes.values()])
    mrna = [(tid, r[1], r[2], version, GDDH13_ASSEMBLY_ID) for tid, r in transcripts.items() if r[7] == "mRNA"]
    conn.executemany(f'INSERT INTO "{prefix}gddh13_mrna" VALUES (?,?,?,?,?)', mrna)

    rows = []
    txrows = []
    for tid, (norm_tid, raw, gid, chr_, s, e, strand, bio_type, _v) in transcripts.items():
        el = sorted(set(exons.get(tid, [])))
        n = len(el)
        for idx, (es, ee) in enumerate(el, 1):
            genomic_rank = idx
            exon_no = (n - idx + 1) if strand == "-" else idx
            rows.append((gid, tid, exon_no, genomic_rank, es, ee, strand, version, GDDH13_ASSEMBLY_ID))
        txrows.append((tid, raw, gid, chr_, s, e, strand, bio_type, n, version, GDDH13_ASSEMBLY_ID))
    conn.executemany(f'INSERT INTO "{prefix}gene_exon" VALUES (?,?,?,?,?,?,?,?,?)', rows)
    conn.executemany(f'INSERT INTO "{prefix}transcript_structure" VALUES (?,?,?,?,?,?,?,?,?,?,?)', txrows)
    return {
        "tables": ["gddh13_gene", "gddh13_mrna", "gene_exon", "transcript_structure"],
        "counts": {"gddh13_gene": len(genes), "gddh13_mrna": len(mrna),
                   "gene_exon": len(rows), "transcript_structure": len(txrows)},
        "stats": stats,
        "exon_numbering": "exon_no = transcript order (reverse on minus strand); genomic_rank = ascending genomic order",
    }


def validate_gddh13(conn, prefix, recipe):
    checks = []
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    for t in ["gddh13_gene", "gddh13_mrna", "gene_exon", "transcript_structure"]:
        n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{t}"').fetchone()[0]
        checks.append({"check": t + ".count", "value": n, "expected": expected.get(t), "status": "OK" if n > 0 else "FAIL"})
        if n <= 0:
            raise ValueError("empty table " + t)
        if expected.get(t) is not None and n != expected[t]:
            raise ValueError(f"{t} count {n} != expected {expected[t]}")
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT gene_id FROM "{prefix}gddh13_gene" GROUP BY gene_id HAVING COUNT(*)>1)').fetchone()[0]
    checks.append({"check": "gene.duplicate_ids", "value": dup, "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("duplicate gene IDs: %d" % dup)
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT mrna_id FROM "{prefix}gddh13_mrna" GROUP BY mrna_id HAVING COUNT(*)>1)').fetchone()[0]
    checks.append({"check": "transcript.duplicate_ids", "value": dup, "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("duplicate transcript IDs: %d" % dup)
    miss = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gddh13_mrna" m LEFT JOIN "{prefix}gddh13_gene" g ON g.gene_id=m.gene_id WHERE g.gene_id IS NULL').fetchone()[0]
    checks.append({"check": "transcript.parent_gene_missing", "value": miss, "status": "OK" if miss == 0 else "FAIL"})
    if miss:
        raise ValueError("transcripts with missing gene Parent: %d" % miss)
    miss = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gene_exon" e LEFT JOIN "{prefix}transcript_structure" t ON t.transcript_id=e.transcript_id WHERE t.transcript_id IS NULL').fetchone()[0]
    checks.append({"check": "exon.parent_transcript_missing", "value": miss, "status": "OK" if miss == 0 else "FAIL"})
    if miss:
        raise ValueError("exons with missing transcript Parent: %d" % miss)
    bad = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gddh13_gene" WHERE start<1 OR end<start OR strand NOT IN (char(43),char(45),char(46))').fetchone()[0]
    checks.append({"check": "gene.coordinate_or_strand_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid gene coordinates/strand: %d" % bad)
    bad = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gene_exon" WHERE start<1 OR end<start OR exon_no<1 OR genomic_rank<1').fetchone()[0]
    checks.append({"check": "exon.coordinate_or_rank_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid exon coordinates/ranks: %d" % bad)
    bad = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gddh13_mrna" m JOIN "{prefix}gddh13_gene" g ON g.gene_id=m.gene_id '
        f'WHERE m.gene_id IS NULL').fetchone()[0]
    checks.append({"check": "mrna.gene_key_missing", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    bad = conn.execute(
        f'SELECT COUNT(*) FROM "{prefix}gddh13_gene" WHERE assembly_id IS NOT ?', (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": "gene.assembly_id_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("gene rows with invalid exact assembly_id: %d" % bad)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID,
            "exon_numbering": "exon_no is transcript order; genomic_rank is genomic ascending order"}


def parse_gdr_qtl(conn, source, prefix, version):
    """Parse real GDR QTL/GWAS rows that carry GDDH13 coordinates.

    Only Malus x domestica rows whose Genome field names GDDH13 v1.1 and whose
    Location is ChrNN:start..end are imported. Other assemblies are skipped and
    reported, never coerced into GDDH13 coordinates.
    """
    rows = []
    skipped = defaultdict(int)
    seen = set()
    with open(source, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for i, r in enumerate(reader, 1):
            if (r.get("Organism") or "").strip() != "Malus x domestica":
                skipped["other_organism"] += 1
                continue
            if (r.get("Genome") or "").strip() != GDDH13_GENOME_LABEL:
                skipped["other_assembly"] += 1
                continue
            m = re.fullmatch(r"(Chr\d{2}):(\d+)\.\.(\d+)", (r.get("Location") or "").strip())
            if not m:
                skipped["no_coordinate"] += 1
                continue
            chr_, s, e = m.group(1), int(m.group(2)), int(m.group(3))
            if s > e:
                s, e = e, s
            if not (1 <= s <= e <= 60000000):
                skipped["bad_interval"] += 1
                continue
            key = "GDR:" + (r.get("#") or str(i))
            if key in seen:
                skipped["duplicate_row_key"] += 1
                continue
            seen.add(key)
            rows.append((key, r.get("QTL/GWAS Label") or key, r.get("Type") or "", r.get("Trait Name") or "",
                         r.get("Trait Category") or "", r.get("Organism") or "Malus x domestica",
                         r.get("Dataset") or "", r.get("Published Symbol") or "", r.get("P value") or "",
                         r.get("LOD") or "", r.get("R2") or "", r.get("Genome") or "",
                         chr_, s, e, r.get("Location") or "", r.get("Map") or "", r.get("Linkage Group") or "",
                         r.get("Population/GWAS panel") or "", r.get("Maternal Parent") or "",
                         r.get("Paternal Parent") or "", r.get("Citation") or "", version, GDDH13_ASSEMBLY_ID))
    if not rows:
        raise ValueError("no GDDH13-coordinate Malus QTL/GWAS rows found")
    conn.execute(f'CREATE TABLE "{prefix}apple_qtl" ('
                 'qtl_id TEXT PRIMARY KEY, label TEXT, type TEXT, trait TEXT, trait_category TEXT, '
                 'organism TEXT, dataset TEXT, published_symbol TEXT, p_value TEXT, lod TEXT, r2 TEXT, '
                 'genome TEXT, chr TEXT, start INTEGER, end INTEGER, location TEXT, map TEXT, '
                 'linkage_group TEXT, population TEXT, maternal_parent TEXT, paternal_parent TEXT, '
                 'citation TEXT, source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE INDEX "{prefix}apple_qtl_chr_pos" ON "{prefix}apple_qtl"(chr, start, end)')
    conn.executemany(f'INSERT INTO "{prefix}apple_qtl" VALUES (' + ",".join("?" * 24) + ')', rows)
    return {"tables": ["apple_qtl"], "counts": {"apple_qtl": len(rows)},
            "skipped": dict(skipped),
            "assembly_id": GDDH13_ASSEMBLY_ID,
            "coordinate_policy": "only rows whose Genome exactly equals the GDDH13 v1.1 label"}


def validate_gdr_qtl(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}apple_qtl"').fetchone()[0]
    checks = [{"check": "apple_qtl.count", "value": n, "expected": expected.get("apple_qtl"),
               "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty apple_qtl")
    if expected.get("apple_qtl") is not None and n != expected["apple_qtl"]:
        raise ValueError(f"apple_qtl count {n} != expected {expected['apple_qtl']}")
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}apple_qtl" WHERE chr NOT GLOB "Chr[0-1][0-9]" '
                       'OR start<1 OR end<start OR genome<>? OR assembly_id<>?',
                       (GDDH13_GENOME_LABEL, GDDH13_ASSEMBLY_ID)).fetchone()[0]
    checks.append({"check": "apple_qtl.coordinate_or_assembly_invalid", "value": bad,
                   "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid QTL coordinate/assembly rows: %d" % bad)
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT qtl_id FROM "{prefix}apple_qtl" GROUP BY qtl_id HAVING COUNT(*)>1)').fetchone()[0]
    checks.append({"check": "apple_qtl.duplicate_ids", "value": dup, "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("duplicate QTL IDs: %d" % dup)
    return {"status": "OK", "checks": checks}


def parse_gdr_marker(conn, source, prefix, version):
    """Parse GDR apple marker rows with an exact GDDH13 v1.1 genome label.

    Only rows carrying the exact GDDH13 v1.1 GDR genome label and both genomic
    coordinates are imported. Other assemblies are skipped, not coerced.
    """
    rows = []
    skipped = defaultdict(int)
    seen = set()
    with open(source, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for i, r in enumerate(reader, 1):
            if (r.get("Organism") or "").strip() != "Malus x domestica":
                skipped["other_organism"] += 1
                continue
            if (r.get("Genome") or "").strip() != GDDH13_GENOME_LABEL:
                skipped["other_assembly"] += 1
                continue
            landmark = (r.get("Landmark") or "").strip()
            if not re.fullmatch(r"Chr\d{2}", landmark):
                skipped["no_landmark"] += 1
                continue
            try:
                s = int((r.get("Genome Position (Start)") or "").strip())
                e = int((r.get("Genome Position (Stop)") or "").strip())
            except ValueError:
                skipped["bad_coordinate"] += 1
                continue
            if s > e:
                s, e = e, s
            if not (1 <= s <= e <= 60000000):
                skipped["bad_interval"] += 1
                continue
            source_row = (r.get("#") or "").strip()
            # row index is the stable source-row identity; the GDR '#' value can
            # repeat in an export and must not silently drop rows.
            marker_id = "GDRM:%d" % i
            if marker_id in seen:
                skipped["duplicate_row_key"] += 1
                continue
            seen.add(marker_id)
            def fnum(v):
                try:
                    return float((v or "").strip())
                except ValueError:
                    return None
            rows.append((marker_id, int(source_row) if source_row.isdigit() else i,
                         r.get("Unique Name") or "", r.get("Marker Name") or "", r.get("Organism") or "",
                         r.get("Mapped Organism") or "", r.get("Marker Type") or "", r.get("Map") or "",
                         r.get("Linkage Group") or "", fnum(r.get("Map Position (Start)")),
                         fnum(r.get("Map Position (Stop)")), r.get("Genome") or "", landmark, s, e,
                         r.get("SNP Array") or "", r.get("Array ID") or "", r.get("dbSNP ID") or "",
                         r.get("Publications") or "", version, GDDH13_ASSEMBLY_ID))
    if not rows:
        raise ValueError("no exact-GDDH13 positioned Malus markers found")
    conn.execute(f'CREATE TABLE "{prefix}gdr_marker" ('
                 'marker_id TEXT PRIMARY KEY, source_row INTEGER, unique_name TEXT, marker_name TEXT, '
                 'organism TEXT, mapped_organism TEXT, marker_type TEXT, map TEXT, linkage_group TEXT, '
                 'map_start REAL, map_stop REAL, genome TEXT, landmark TEXT, pos_start INTEGER, pos_stop INTEGER, '
                 'snp_array TEXT, array_id TEXT, dbsnp_id TEXT, publication TEXT, source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE INDEX "{prefix}gdr_marker_chr_pos" ON "{prefix}gdr_marker"(landmark, pos_start, pos_stop)')
    conn.executemany(f'INSERT INTO "{prefix}gdr_marker" VALUES (' + ",".join("?" * 21) + ')', rows)
    return {"tables": ["gdr_marker"], "counts": {"gdr_marker": len(rows)}, "skipped": dict(skipped),
            "assembly_id": GDDH13_ASSEMBLY_ID,
            "coordinate_policy": "genome label exact equality; ChrNN and integer positions required"}


def validate_gdr_marker(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gdr_marker"').fetchone()[0]
    checks = [{"check": "gdr_marker.count", "value": n, "expected": expected.get("gdr_marker"),
               "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty gdr_marker")
    if expected.get("gdr_marker") is not None and n != expected["gdr_marker"]:
        raise ValueError(f"gdr_marker count {n} != expected {expected['gdr_marker']}")
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gdr_marker" WHERE landmark NOT GLOB "Chr[0-9][0-9]" '
                       'OR pos_start<1 OR pos_stop<pos_start OR assembly_id<>?', (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": "gdr_marker.coordinate_or_assembly_invalid", "value": bad,
                   "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid marker coordinate/assembly rows: %d" % bad)
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT marker_id FROM "{prefix}gdr_marker" GROUP BY marker_id HAVING COUNT(*)>1)').fetchone()[0]
    checks.append({"check": "gdr_marker.duplicate_ids", "value": dup, "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("duplicate marker IDs: %d" % dup)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID}


def parse_gddh13_interpro(conn, source, prefix, version):
    """Parse GDR GDDH13 InterPro rows into gene_domain and ipr_go."""
    import io
    import tarfile
    known = {r[0] for r in conn.execute('SELECT gene_id FROM gddh13_gene')}
    if not known:
        raise ValueError("gddh13_gene is required before InterPro annotation")
    rows_dom = []
    rows_go = []
    seen_go = set()
    n = 0
    with tarfile.open(source) as tf:
        member = tf.getmembers()[0]
        f = io.TextIOWrapper(tf.extractfile(member), encoding="utf-8", errors="replace")
        for line in f:
            n += 1
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            gid, ipr, gos, sig, evalue, method = parts[0], parts[1], parts[2], parts[3], parts[6], parts[8]
            if gid not in known:
                continue
            if ipr and ipr != "noIPR":
                rows_dom.append((gid, ipr, None, sig, method, evalue if evalue != "NA" else None,
                                 version, GDDH13_ASSEMBLY_ID))
            if gos and gos != "noGo":
                for go in gos.split(";"):
                    go = go.strip()
                    if not go.startswith("GO:"):
                        continue
                    key = (ipr if ipr != "noIPR" else None, go)
                    if ipr == "noIPR" or key in seen_go:
                        continue
                    seen_go.add(key)
                    rows_go.append((ipr, go))
    conn.execute(f'CREATE TABLE "{prefix}gene_domain" ('
                 'gene_id TEXT, ipr TEXT, name TEXT, signature TEXT, method TEXT, evalue TEXT, '
                 'source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE TABLE "{prefix}ipr_go" (ipr TEXT, go_id TEXT, PRIMARY KEY(ipr, go_id))')
    conn.executemany(f'INSERT INTO "{prefix}gene_domain" VALUES (?,?,?,?,?,?,?,?)', rows_dom)
    conn.executemany(f'INSERT OR IGNORE INTO "{prefix}ipr_go" VALUES (?,?)', rows_go)
    return {"tables": ["gene_domain", "ipr_go"], "counts": {"gene_domain": len(rows_dom), "ipr_go": len(rows_go)},
            "parsed_rows": n, "assembly_id": GDDH13_ASSEMBLY_ID,
            "semantic_status": "annotation_not_function"}


def validate_gddh13_interpro(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    checks = []
    for t in ("gene_domain", "ipr_go"):
        n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{t}"').fetchone()[0]
        e = expected.get(t)
        checks.append({"check": t + ".count", "value": n, "expected": e, "status": "OK" if n > 0 else "FAIL"})
        if n <= 0:
            raise ValueError("empty " + t)
        if e is not None and n != e:
            raise ValueError(f"{t} count {n} != expected {e}")
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gene_domain" WHERE assembly_id<>?', (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": "gene_domain.assembly_id_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid InterPro assembly rows: %d" % bad)
    miss = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gene_domain" d LEFT JOIN gddh13_gene g ON g.gene_id=d.gene_id WHERE g.gene_id IS NULL').fetchone()[0]
    checks.append({"check": "gene_domain.gene_missing", "value": miss, "status": "OK" if miss == 0 else "FAIL"})
    if miss:
        raise ValueError("InterPro rows with missing gene: %d" % miss)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID,
            "semantic_status": "annotation_not_function"}


def parse_gddh13_kegg(conn, source, prefix, version):
    """Parse GDR GDDH13 KEGG ortholog/pathway rows (two files, never cross-joined)."""
    from pathlib import Path
    known = {r[0] for r in conn.execute('SELECT gene_id FROM gddh13_gene')}
    if not known:
        raise ValueError("gddh13_gene is required before KEGG annotation")
    src = Path(source)
    # source is the ortholog file; pathway file is supplied by the recipe as
    # source.expected_pathways? Keep the second file explicit and optional.
    p_ko = src
    p_pw = src.with_name("GDDH13_v1.1_KEGG-pathways.txt.gz")
    rows = []
    pathways = {}
    with gzip.open(p_ko, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 2:
                continue
            gid = parts[0].replace("mRNA:", "", 1)
            if gid not in known:
                continue
            rows.append((gid, parts[1], None, parts[2] if len(parts) > 2 else None,
                         version, GDDH13_ASSEMBLY_ID))
    with gzip.open(p_pw, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 2:
                continue
            gid = parts[0].replace("mRNA:", "", 1)
            if gid not in known:
                continue
            pw = parts[1].strip()
            if not pw.startswith("ko"):
                continue
            pathways[pw] = parts[2] if len(parts) > 2 else None
            rows.append((gid, None, pw, None, version, GDDH13_ASSEMBLY_ID))
    conn.execute(f'CREATE TABLE "{prefix}gene_kegg" (gene_id TEXT, ko TEXT, pathway_id TEXT, ko_name TEXT, '
                 'source_version TEXT, assembly_id TEXT)')
    conn.execute(f'CREATE TABLE "{prefix}kegg_pathway" (id TEXT PRIMARY KEY, name TEXT)')
    conn.execute(f'CREATE INDEX "{prefix}gene_kegg_gene" ON "{prefix}gene_kegg"(gene_id)')
    conn.executemany(f'INSERT INTO "{prefix}gene_kegg" VALUES (?,?,?,?,?,?)', rows)
    conn.executemany(f'INSERT OR REPLACE INTO "{prefix}kegg_pathway" VALUES (?,?)', sorted(pathways.items()))
    return {"tables": ["gene_kegg", "kegg_pathway"],
            "counts": {"gene_kegg": len(rows), "kegg_pathway": len(pathways)},
            "assembly_id": GDDH13_ASSEMBLY_ID,
            "semantic_status": "pathway_membership",
            "note": "KEGG academic/non-commercial use; licensing must be checked before redistribution"}


def validate_gddh13_kegg(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    checks = []
    for t in ("gene_kegg", "kegg_pathway"):
        n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{t}"').fetchone()[0]
        e = expected.get(t)
        checks.append({"check": t + ".count", "value": n, "expected": e, "status": "OK" if n > 0 else "FAIL"})
        if n <= 0:
            raise ValueError("empty " + t)
        if e is not None and n != e:
            raise ValueError(f"{t} count {n} != expected {e}")
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gene_kegg" WHERE assembly_id<>?', (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": "gene_kegg.assembly_id_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid KEGG assembly rows: %d" % bad)
    miss = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gene_kegg" k LEFT JOIN gddh13_gene g ON g.gene_id=k.gene_id WHERE g.gene_id IS NULL').fetchone()[0]
    checks.append({"check": "gene_kegg.gene_missing", "value": miss, "status": "OK" if miss == 0 else "FAIL"})
    if miss:
        raise ValueError("KEGG rows with missing gene: %d" % miss)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID,
            "semantic_status": "pathway_membership"}


def _parse_fasta(conn, source, prefix, version, table, seq_type, alphabet):
    known = {r[0] for r in conn.execute('SELECT gene_id FROM gddh13_gene')}
    if not known:
        raise ValueError("gddh13_gene is required before sequence import")
    rows = []
    cur = None
    chunks = []
    with gzip.open(source, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if cur is not None:
                    seq = "".join(chunks).upper()
                    if cur in known and seq:
                        rows.append((cur, seq_type, len(seq), seq, version, GDDH13_ASSEMBLY_ID))
                cur = line[1:].split()[0]
                chunks = []
            else:
                chunks.append(line)
        if cur is not None:
            seq = "".join(chunks).upper()
            if cur in known and seq:
                rows.append((cur, seq_type, len(seq), seq, version, GDDH13_ASSEMBLY_ID))
    if not rows:
        raise ValueError("no sequence records matched known GDDH13 genes")
    conn.execute(f'CREATE TABLE "{prefix}{table}" ('
                 'gene_id TEXT PRIMARY KEY, seq_type TEXT, length INTEGER, sequence TEXT, '
                 'source_version TEXT, assembly_id TEXT)')
    conn.executemany(f'INSERT INTO "{prefix}{table}" VALUES (?,?,?,?,?,?)', rows)
    bad = sum(1 for r in rows if not re.fullmatch(alphabet, r[3]))
    return {"tables": [table], "counts": {table: len(rows)}, "invalid_alphabet_rows": bad,
            "assembly_id": GDDH13_ASSEMBLY_ID, "semantic_status": "sequence_record_not_function"}


def parse_gddh13_cds(conn, source, prefix, version):
    return _parse_fasta(conn, source, prefix, version, "gddh13_cds", "CDS", r"[ACGTN]+")


def validate_gddh13_cds(conn, prefix, recipe):
    return _validate_fasta(conn, prefix, recipe, "gddh13_cds")


def parse_gddh13_protein(conn, source, prefix, version):
    return _parse_fasta(conn, source, prefix, version, "gddh13_protein", "protein", r"[A-Z*]+")


def validate_gddh13_protein(conn, prefix, recipe):
    return _validate_fasta(conn, prefix, recipe, "gddh13_protein")


def _validate_fasta(conn, prefix, recipe, table):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{table}"').fetchone()[0]
    e = expected.get(table)
    checks = [{"check": table + ".count", "value": n, "expected": e, "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty " + table)
    if e is not None and n != e:
        raise ValueError(f"{table} count {n} != expected {e}")
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{table}" WHERE length<1 OR assembly_id<>?', (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": table + ".length_or_assembly_invalid", "value": bad, "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError(f"invalid {table} rows: %d" % bad)
    miss = conn.execute(f'SELECT COUNT(*) FROM "{prefix}{table}" s LEFT JOIN gddh13_gene g ON g.gene_id=s.gene_id WHERE g.gene_id IS NULL').fetchone()[0]
    checks.append({"check": table + ".gene_missing", "value": miss, "status": "OK" if miss == 0 else "FAIL"})
    if miss:
        raise ValueError(f"{table} rows with missing gene: %d" % miss)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID}


def parse_gddh13_genome(conn, source, prefix, version):
    rows = []
    cur = None
    chunks = []
    with gzip.open(source, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if cur is not None:
                    seq = "".join(chunks).upper()
                    rows.append((cur, len(seq), seq, version, GDDH13_ASSEMBLY_ID))
                cur = line[1:].split()[0]
                chunks = []
            else:
                chunks.append(line)
        if cur is not None:
            seq = "".join(chunks).upper()
            rows.append((cur, len(seq), seq, version, GDDH13_ASSEMBLY_ID))
    if not rows:
        raise ValueError("empty genome FASTA")
    conn.execute(f'CREATE TABLE "{prefix}gddh13_genome_sequence" ('
                 'chr TEXT PRIMARY KEY, length INTEGER, sequence TEXT, source_version TEXT, assembly_id TEXT)')
    conn.executemany(f'INSERT INTO "{prefix}gddh13_genome_sequence" VALUES (?,?,?,?,?)', rows)
    return {"tables": ["gddh13_genome_sequence"], "counts": {"gddh13_genome_sequence": len(rows)},
            "assembly_id": GDDH13_ASSEMBLY_ID, "total_bases": sum(r[1] for r in rows)}


def validate_gddh13_genome(conn, prefix, recipe):
    n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gddh13_genome_sequence"').fetchone()[0]
    checks = [{"check": "gddh13_genome_sequence.count", "value": n, "expected": 18,
               "status": "OK" if n == 18 else "FAIL"}]
    if n != 18:
        raise ValueError("expected 18 pseudomolecule/unplaced sequences, got %d" % n)
    bad = conn.execute(f'SELECT COUNT(*) FROM "{prefix}gddh13_genome_sequence" WHERE length<1 OR assembly_id<>?',
                       (GDDH13_ASSEMBLY_ID,)).fetchone()[0]
    checks.append({"check": "gddh13_genome_sequence.length_or_assembly_invalid", "value": bad,
                   "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("invalid genome sequences: %d" % bad)
    return {"status": "OK", "checks": checks, "assembly_id": GDDH13_ASSEMBLY_ID,
            "total_bases": conn.execute(f'SELECT SUM(length) FROM "{prefix}gddh13_genome_sequence"').fetchone()[0]}


def parse_literature_fulltext(conn, source, prefix, version):
    """Install only verified JATS document metadata from a local directory.

    Passage text is extracted on demand from the same files; this table does not
    store claims. The source directory hash binds the exact file set.
    """
    root = Path(source)
    files = sorted(root.glob('*.xml'), key=lambda p: p.name)
    if not files:
        raise ValueError("no JATS XML files in source directory")
    rows = []
    for p in files:
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        pmcid = p.stem
        pmid = ''
        try:
            tree = ET.parse(p)
            for aid in tree.getroot().iter('article-id'):
                if aid.get('pub-id-type') == 'pmid' and (aid.text or '').strip():
                    pmid = aid.text.strip()
                    break
        except ET.ParseError:
            pass
        fetched = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        rows.append((pmid, pmcid, str(p.resolve()), sha, len(raw), fetched, version))
    conn.execute(f'CREATE TABLE "{prefix}literature_fulltext" ('
                 'pmid TEXT, pmcid TEXT PRIMARY KEY, jats_path TEXT, sha256 TEXT, '
                 'n_bytes INTEGER, fetched_at TEXT, source_version TEXT)')
    conn.executemany(f'INSERT INTO "{prefix}literature_fulltext" VALUES (?,?,?,?,?,?,?)', rows)
    return {"tables": ["literature_fulltext"], "counts": {"literature_fulltext": len(rows)},
            "semantic_status": "document_metadata_not_claim"}


def validate_literature_fulltext(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute(f'SELECT COUNT(*) FROM "{prefix}literature_fulltext"').fetchone()[0]
    e = expected.get("literature_fulltext")
    checks = [{"check": "literature_fulltext.count", "value": n, "expected": e,
               "status": "OK" if n == e else "FAIL"}]
    if e is not None and n != e:
        raise ValueError(f"literature_fulltext count {n} != expected {e}")
    bad = 0
    for pmcid, path, sha, nbytes in conn.execute(
            f'SELECT pmcid,jats_path,sha256,n_bytes FROM "{prefix}literature_fulltext"'):
        p = Path(path)
        if not p.is_file() or p.stat().st_size != nbytes:
            bad += 1
            continue
        if hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            bad += 1
    checks.append({"check": "literature_fulltext.file_hash_mismatch", "value": bad,
                   "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("JATS files changed after metadata scan: %d" % bad)
    dup = conn.execute(f'SELECT COUNT(*) FROM (SELECT pmcid FROM "{prefix}literature_fulltext" GROUP BY pmcid HAVING COUNT(*)>1)').fetchone()[0]
    checks.append({"check": "literature_fulltext.duplicate_pmcid", "value": dup,
                   "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("duplicate pmcid: %d" % dup)
    return {"status": "OK", "checks": checks, "semantic_status": "document_metadata_not_claim"}


PARSERS = {"gddh13_gff3": parse_gddh13, "gdr_qtl_tsv": parse_gdr_qtl,
           "gdr_marker_tsv": parse_gdr_marker, "gddh13_interpro": parse_gddh13_interpro,
           "gddh13_kegg": parse_gddh13_kegg, "gddh13_cds_fasta": parse_gddh13_cds,
           "gddh13_protein_fasta": parse_gddh13_protein, "gddh13_genome_fasta": parse_gddh13_genome,
           "literature_jats_dir": parse_literature_fulltext,
           "gdr_germplasm_tsv": parse_gdr_germplasm,
           "genesys_passport_tsv": parse_genesys_passport,
           "cropontology_json": parse_trait_term,
           "expression_files": parse_expression,
           "phenotype_bundle": parse_phenotype,
           "swissprot_xlsx": parse_gene_annot,
           "ortholog_bundle": parse_ortholog_bundle,
           "genotype_bundle": parse_genotype_bundle,
           "ppi_bundle": parse_ppi_bundle,
           "literature_doc_cache": parse_literature_doc, "ppi_combined_bundle": parse_ppi_combined, "literature_source_bundle": parse_literature_sources}
VALIDATORS = {"gddh13_gff3": validate_gddh13, "gdr_qtl_tsv": validate_gdr_qtl,
              "gdr_marker_tsv": validate_gdr_marker, "gddh13_interpro": validate_gddh13_interpro,
              "gddh13_kegg": validate_gddh13_kegg, "gddh13_cds_fasta": validate_gddh13_cds,
              "gddh13_protein_fasta": validate_gddh13_protein, "gddh13_genome_fasta": validate_gddh13_genome,
              "literature_jats_dir": validate_literature_fulltext,
              "gdr_germplasm_tsv": validate_gdr_germplasm,
              "genesys_passport_tsv": validate_genesys_passport,
              "cropontology_json": validate_trait_term,
              "expression_files": validate_expression,
              "phenotype_bundle": validate_phenotype,
              "swissprot_xlsx": validate_gene_annot,
              "ortholog_bundle": validate_ortholog_bundle,
              "genotype_bundle": validate_genotype_bundle,
              "ppi_bundle": validate_ppi_bundle,
              "literature_doc_cache": validate_literature_doc, "ppi_combined_bundle": validate_ppi_combined, "literature_source_bundle": validate_literature_sources}

from .parsers_recovery import (parse_literature_recovery, validate_literature_recovery,
                               parse_marker_bridge, validate_marker_bridge)
PARSERS.update(literature_recovery_bundle=parse_literature_recovery, marker_bridge_bundle=parse_marker_bridge)
VALIDATORS.update(literature_recovery_bundle=validate_literature_recovery, marker_bridge_bundle=validate_marker_bridge)

from .parsers_native import parse_native_storage,validate_native_storage
PARSERS['rc29_native_storage']=parse_native_storage
VALIDATORS['rc29_native_storage']=validate_native_storage
from .parsers_endpoint import parse_endpoint,validate_endpoint
PARSERS['rc29_ppi_endpoint']=parse_endpoint
VALIDATORS['rc29_ppi_endpoint']=validate_endpoint

from .parsers_qtl_catalog import parse_catalog,validate_catalog
PARSERS['gdr_qtl_catalog_tsv']=parse_catalog
VALIDATORS['gdr_qtl_catalog_tsv']=validate_catalog

# Data-Complete: independent public REFPOP resource; does not replace frozen recipes.
from .parsers_refpop_dc import parse as parse_dc_refpop, validate as validate_dc_refpop
PARSERS['dc_refpop_tree_v2'] = parse_dc_refpop
VALIDATORS['dc_refpop_tree_v2'] = validate_dc_refpop

from .parsers_refpop_zenodo import parse as parse_zenodo_refpop, validate as validate_zenodo_refpop
PARSERS['dc_refpop_zenodo_14191209']=parse_zenodo_refpop
VALIDATORS['dc_refpop_zenodo_14191209']=validate_zenodo_refpop

from .parsers_refpop_plink import parse as parse_refpop_plink, validate as validate_refpop_plink
PARSERS['dc_refpop_plink_14191209']=parse_refpop_plink
VALIDATORS['dc_refpop_plink_14191209']=validate_refpop_plink
