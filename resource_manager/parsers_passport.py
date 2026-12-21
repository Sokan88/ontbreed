"""Parsers for real passport/germplasm exports (GDR and Genesys).

These parsers stage only the named table. They do not merge accessions across
institutes or species, and passport metadata is not phenotype or breeding
evidence. Empty cells stay NULL/empty; no synthetic values are invented.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

GENESYS_COLUMNS = [
    "INSTCODE", "ACCENUMB", "DOI", "HISTORIC", "CURATION", "GENUS", "SPECIES",
    "SPAUTHOR", "SUBTAXA", "CROPNAME", "SAMPSTAT", "ACQDATE", "ACCENAME",
    "ORIGCTY", "COLLSITE", "DECLATITUDE", "DECLONGITUDE", "COORDUNCERT",
    "ELEVATION", "COLLDATE", "COLLSRC", "COLLNUMB", "DONORCODE", "DONORNAME",
    "DONORNUMB", "OTHERNUMB", "ANCEST", "DUPLSITE", "STORAGE", "MLSSTAT",
    "ACCEURL", "DATAPROVIDERID", "PDCI", "UUID", "LASTMODIFIED",
]

GENESYS_TABLE_BY_STEM = {
    "genesys_passport_apple": "genesys_apple",
    "genesys_passport_fruit_trees": "genesys_fruit_trees",
    "genesys_passport_genus_citrus": "genesys_citrus",
    "genesys_passport_genus_fragaria": "genesys_fragaria",
    "genesys_passport_genus_malus": "genesys_malus",
    "genesys_passport_genus_musa": "genesys_musa",
    "genesys_passport_genus_prunus": "genesys_prunus",
    "genesys_passport_genus_pyrus": "genesys_pyrus",
    "genesys_passport_genus_rubus": "genesys_rubus",
    "genesys_passport_genus_vitis": "genesys_vitis",
}

GDR_COLUMNS = [
    "Name", "Unique Name", "Type", "Organism", "Accession",
    "Institutional Name", "Alias", "Cultivar", "Sample Name",
    "Maternal Parent", "Paternal Parent", "Pedigree", "Country",
    "Dataset", "Image Name", "Legend", "Citation",
]


def _quote(col):
    return '"' + col.replace('"', '""') + '"'


def _table_for_genesys(source):
    stem = Path(source).stem
    table = GENESYS_TABLE_BY_STEM.get(stem)
    if table is None:
        raise ValueError(
            "cannot infer Genesys target table from filename %r; expected one of %s"
            % (stem, ", ".join(sorted(GENESYS_TABLE_BY_STEM)))
        )
    return table


def parse_genesys_passport(conn, source, prefix, version):
    """Parse one Genesys passport TSV into its exact target staging table.

    Row identity is (INSTCODE, ACCENUMB); UUID is recorded but not treated as a
    cross-institute merge key. Duplicate rows are rejected rather than merged.
    """
    table = _table_for_genesys(source)
    rows = []
    seen = set()
    stats = defaultdict(int)
    with open(source, encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        header = reader.fieldnames or []
        missing = [c for c in GENESYS_COLUMNS if c not in header]
        extra = [c for c in header if c not in GENESYS_COLUMNS]
        if missing:
            raise ValueError("Genesys source missing columns: %s" % ", ".join(missing))
        if extra:
            stats["ignored_extra_columns"] = len(extra)
        for i, r in enumerate(reader, 2):
            vals = [(r.get(c) or "").strip() for c in GENESYS_COLUMNS]
            inst, acc = vals[0], vals[1]
            if not inst or not acc:
                stats["rows_without_instcode_or_accenumb"] += 1
                continue
            key = (inst, acc)
            if key in seen:
                stats["duplicate_instcode_accenumb"] += 1
                continue
            seen.add(key)
            rows.append(tuple(vals))
    if not rows:
        raise ValueError("no Genesys rows with INSTCODE and ACCENUMB")
    cols = ", ".join("%s TEXT" % _quote(c) for c in GENESYS_COLUMNS)
    conn.execute('CREATE TABLE "%s%s" (%s)' % (prefix, table, cols))
    conn.execute('CREATE INDEX "%s%s_inst_acc" ON "%s%s"(INSTCODE, ACCENUMB)' % (
        prefix, table, prefix, table))
    conn.executemany(
        'INSERT INTO "%s%s" VALUES (%s)' % (prefix, table, ",".join("?" * len(GENESYS_COLUMNS))),
        rows,
    )
    return {
        "tables": [table],
        "counts": {table: len(rows)},
        "stats": dict(stats),
        "semantic_status": "accession_passport_not_phenotype",
        "taxon": table.replace("genesys_", "", 1),
        "identity_policy": "unique within (INSTCODE, ACCENUMB); no cross-institute merge",
    }


def validate_genesys_passport(conn, prefix, recipe):
    file_name = (recipe.get("source") or {}).get("file_name") or ""
    table = _table_for_genesys(Path(file_name)) if file_name else (recipe.get("tables") or [None])[0]
    if table not in GENESYS_TABLE_BY_STEM.values():
        raise ValueError("recipe needs a Genesys source file_name or target table")
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute('SELECT COUNT(*) FROM "%s%s"' % (prefix, table)).fetchone()[0]
    checks = [{"check": table + ".count", "value": n, "expected": expected.get(table),
               "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty " + table)
    if expected.get(table) is not None and n != expected[table]:
        raise ValueError("%s count %d != expected %d" % (table, n, expected[table]))
    blank = conn.execute(
        'SELECT COUNT(*) FROM "%s%s" WHERE TRIM(COALESCE(INSTCODE,""))="" '
        'OR TRIM(COALESCE(ACCENUMB,""))=""' % (prefix, table)
    ).fetchone()[0]
    checks.append({"check": table + ".blank_identity", "value": blank,
                   "status": "OK" if blank == 0 else "FAIL"})
    if blank:
        raise ValueError("%s rows without INSTCODE/ACCENUMB: %d" % (table, blank))
    dup = conn.execute(
        'SELECT COUNT(*) FROM (SELECT INSTCODE,ACCENUMB FROM "%s%s" '
        'GROUP BY INSTCODE,ACCENUMB HAVING COUNT(*)>1)' % (prefix, table)
    ).fetchone()[0]
    checks.append({"check": table + ".duplicate_instcode_accenumb", "value": dup,
                   "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("%s duplicate INSTCODE/ACCENUMB: %d" % (table, dup))
    return {"status": "OK", "checks": checks,
            "semantic_status": "accession_passport_not_phenotype"}


def parse_gdr_germplasm(conn, source, prefix, version):
    """Parse the real GDR Malus germplasm passport TSV.

    The source has a leading row-number column whose header is '#'. It is not a
    germplasm identity and is dropped. Name is the source row identifier; it is
    not assumed to be globally unique without checking.
    """
    rows = []
    stats = defaultdict(int)
    with open(source, encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        header = next(reader, None)
        if not header:
            raise ValueError("empty GDR germplasm source")
        if header and header[0].strip() == "#":
            header = header[1:]
            drop_first = True
        else:
            drop_first = False
        header = [h.strip() for h in header]
        if header != GDR_COLUMNS:
            raise ValueError("GDR germplasm header mismatch: %r" % header)
        for i, raw in enumerate(reader, 2):
            if drop_first:
                raw = raw[1:]
            if len(raw) < len(GDR_COLUMNS):
                raw = raw + [""] * (len(GDR_COLUMNS) - len(raw))
            vals = [(v or "").strip() for v in raw[:len(GDR_COLUMNS)]]
            if not vals[0]:
                stats["rows_without_name"] += 1
            rows.append(tuple(vals))
    if not rows:
        raise ValueError("no GDR germplasm rows")
    stats["duplicate_name_rows"] = len(rows) - len({r[0] for r in rows})
    cols = ", ".join("%s TEXT" % _quote(c) for c in GDR_COLUMNS)
    conn.execute('CREATE TABLE "%sgdr_germplasm" (%s)' % (prefix, cols))
    conn.execute('CREATE INDEX "%sgdr_germplasm_name" ON "%sgdr_germplasm"(Name)' % (prefix, prefix))
    conn.executemany(
        'INSERT INTO "%sgdr_germplasm" VALUES (%s)' % (prefix, ",".join("?" * len(GDR_COLUMNS))),
        rows,
    )
    return {
        "tables": ["gdr_germplasm"],
        "counts": {"gdr_germplasm": len(rows)},
        "stats": dict(stats),
        "semantic_status": "passport_metadata_not_phenotype",
    }


def validate_gdr_germplasm(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute('SELECT COUNT(*) FROM "%sgdr_germplasm"' % prefix).fetchone()[0]
    checks = [{"check": "gdr_germplasm.count", "value": n,
               "expected": expected.get("gdr_germplasm"),
               "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty gdr_germplasm")
    if expected.get("gdr_germplasm") is not None and n != expected["gdr_germplasm"]:
        raise ValueError("gdr_germplasm count %d != expected %d" % (n, expected["gdr_germplasm"]))
    blank = conn.execute(
        'SELECT COUNT(*) FROM "%sgdr_germplasm" WHERE TRIM(COALESCE(Name,""))=""' % prefix
    ).fetchone()[0]
    checks.append({"check": "gdr_germplasm.blank_name", "value": blank,
                   "status": "WARN" if blank else "OK",
                   "note": "blank Name rows are preserved; source row identity may be in other columns"})
    dup = conn.execute(
        'SELECT COUNT(*) FROM (SELECT Name FROM "%sgdr_germplasm" GROUP BY Name HAVING COUNT(*)>1)' % prefix
    ).fetchone()[0]
    checks.append({"check": "gdr_germplasm.duplicate_name_groups", "value": dup,
                   "status": "WARN" if dup else "OK",
                   "note": "same Name across datasets is preserved; no de-duplication without a source row key"})
    return {"status": "OK", "checks": checks,
            "semantic_status": "passport_metadata_not_phenotype"}
