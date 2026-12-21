"""Parser for the Crop Ontology CO_370 variable catalogue.

The catalogue is classification metadata, not phenotype measurements. It is
imported as candidate trait terms with an explicit co_id and variable name;
no measurement value or comparability is inferred.
"""
from __future__ import annotations

import json
from pathlib import Path


def _term_description(entry):
    return (entry.get("desc") or entry.get("name") or "").strip()


def parse_trait_term(conn, source, prefix, version):
    doc = json.loads(Path(source).read_text(encoding="utf-8"))
    data = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(data, dict):
        raise ValueError("CO_370 source must contain a data object")
    rows = []
    seen = set()
    stats = {"variables": 0, "missing_trait": 0, "missing_scale": 0}
    for co_id, entry in data.items():
        if not isinstance(entry, dict) or entry.get("type") != "variable":
            continue
        stats["variables"] += 1
        variable = _term_description(entry)
        term = ""
        unit = ""
        for dep in entry.get("depends") or []:
            dep_name = dep.get("name")
            dep_entry = data.get(dep_name) or {}
            if dep_entry.get("type") == "trait" and not term:
                term = _term_description(dep_entry)
            if dep_entry.get("type") == "scale" and not unit:
                unit = _term_description(dep_entry)
        if not term:
            stats["missing_trait"] += 1
        if not unit:
            stats["missing_scale"] += 1
        if co_id in seen:
            raise ValueError("duplicate CO_370 variable id: %s" % co_id)
        seen.add(co_id)
        rows.append((term, co_id, variable, unit, "CO_370", "candidate"))
    if not rows:
        raise ValueError("no CO_370 variables found")
    conn.execute(
        'CREATE TABLE "%strait_term" '
        '(term TEXT, co_id TEXT PRIMARY KEY, variable TEXT, unit TEXT, ontology TEXT, status TEXT)'
        % prefix
    )
    conn.executemany(
        'INSERT INTO "%strait_term" VALUES (?,?,?,?,?,?)' % prefix, rows
    )
    return {
        "tables": ["trait_term"],
        "counts": {"trait_term": len(rows)},
        "stats": stats,
        "semantic_status": "classification_not_measurement",
    }


def validate_trait_term(conn, prefix, recipe):
    expected = (recipe.get("validation") or {}).get("expected_counts") or {}
    n = conn.execute('SELECT COUNT(*) FROM "%strait_term"' % prefix).fetchone()[0]
    checks = [{"check": "trait_term.count", "value": n,
               "expected": expected.get("trait_term"),
               "status": "OK" if n > 0 else "FAIL"}]
    if n <= 0:
        raise ValueError("empty trait_term")
    if expected.get("trait_term") is not None and n != expected["trait_term"]:
        raise ValueError("trait_term count %d != expected %d" % (n, expected["trait_term"]))
    bad = conn.execute(
        'SELECT COUNT(*) FROM "%strait_term" WHERE TRIM(COALESCE(co_id,""))="" '
        'OR TRIM(COALESCE(term,""))="" OR TRIM(COALESCE(variable,""))=""' % prefix
    ).fetchone()[0]
    checks.append({"check": "trait_term.blank_identity_or_term", "value": bad,
                   "status": "OK" if bad == 0 else "FAIL"})
    if bad:
        raise ValueError("trait_term blank co_id/term/variable: %d" % bad)
    dup = conn.execute(
        'SELECT COUNT(*) FROM (SELECT co_id FROM "%strait_term" GROUP BY co_id HAVING COUNT(*)>1)' % prefix
    ).fetchone()[0]
    checks.append({"check": "trait_term.duplicate_co_id", "value": dup,
                   "status": "OK" if dup == 0 else "FAIL"})
    if dup:
        raise ValueError("trait_term duplicate co_id: %d" % dup)
    return {"status": "OK", "checks": checks,
            "semantic_status": "classification_not_measurement"}
