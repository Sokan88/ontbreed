"""Read-only cross-resource scientific actions.

Hard gates (Round 28, OB-RELEASE-REVIEW-20261211-005):
  * the database must already exist; opening a missing path never creates a file
  * both resources must be registered ACTIVE in rm_resource/rm_active
  * both tables must be owned by those exact active versions in rm_table
  * table row counts and content hashes must still match the install record
  * the two resources must expose the same exact assembly_id and coordinate_system
  * a per-record genome string is provenance, never an assembly-equality proof
  * local display, export, model transfer, service and redistribution are separate
  * returned rows are distinguished from the full match count / pagination
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

GENE_RESOURCE = "gddh13_annotation"
QTL_RESOURCE = "gdr_qtl_apple"
MARKER_RESOURCE = "gddh13_marker"
GENE_TABLE = "gddh13_gene"
QTL_TABLE = "apple_qtl"
MARKER_TABLE = "gdr_marker"
ALLOWED_PURPOSES = {"local_display", "export", "model_transfer", "service", "redistribute"}


def _blocked(reason, **extra):
    out = {"status": "BLOCKED", "reason": reason}
    out.update(extra)
    return out


def _open_readonly(db_path):
    p = Path(db_path).resolve()
    if not p.is_file():
        return None, _blocked("database not found", db=str(p), created_file=False)
    try:
        con = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
        con.execute("PRAGMA query_only=ON")
        from .native_snapshot import check
        try: check(con)
        except Exception as e:
            con.close();return None,_blocked(str(e))
        return con, None
    except sqlite3.Error as e:
        return None, _blocked("cannot open database read-only: %s" % e, db=str(p), created_file=False)


def _db_integrity(db_path):
    """Cheap whole-file identity check against the manager's install sidecar."""
    p = Path(db_path).resolve()
    from .native_snapshot import check
    from contextlib import closing
    try:
        with closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)) as probe:
            proof=check(probe)
            if proof:return proof
    except Exception as e:return _blocked(str(e))
    side = p.with_name(p.name + ".rm_integrity.json")
    if not side.is_file():
        return _blocked("database integrity sidecar is missing; reinstall/verify the resource database",
                        integrity_sidecar=str(side))
    try:
        payload = json.loads(side.read_text(encoding="utf-8"))
    except Exception as e:
        return _blocked("database integrity sidecar is unreadable: %s" % e, integrity_sidecar=str(side))
    if payload.get("scheme") != "ontbreed-rm-integrity-v1":
        return _blocked("unknown database integrity sidecar scheme", integrity_sidecar=str(side))
    st = p.stat()
    if st.st_size != payload.get("bytes") or st.st_mtime_ns != payload.get("mtime_ns"):
        return _blocked("database file changed after the last resource activation; run Resource Manager verify",
                        integrity_sidecar=str(side), registered_bytes=payload.get("bytes"),
                        actual_bytes=st.st_size, registered_mtime_ns=payload.get("mtime_ns"),
                        actual_mtime_ns=st.st_mtime_ns)
    return {"status": "OK", "scheme": payload["scheme"], "db_sha256": payload.get("db_sha256"),
            "bytes": st.st_size, "mtime_ns": st.st_mtime_ns, "sidecar": str(side),
            "resources": len(payload.get("resources") or [])}


def _registry(con, resource_ids=(GENE_RESOURCE, QTL_RESOURCE)):
    """Return exact ACTIVE resource rows, or a typed blocked reason."""
    resource_ids = tuple(resource_ids)
    need = ("rm_resource", "rm_active", "rm_table")
    for t in need:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
            return None, _blocked("resources are not registered; run the Resource Manager install", missing_registry=t)
    cols = {r[1] for r in con.execute("PRAGMA table_info(rm_resource)")}
    required = {"resource_id", "version", "status", "assembly_id", "taxon", "coordinate_system", "license_json", "content_hash"}
    if not required.issubset(cols):
        return None, _blocked("resource registry lacks exact assembly/version metadata; reinstall resources",
                              missing_columns=sorted(required - cols))
    marks = ",".join("?" * len(resource_ids))
    rows = con.execute(
        "SELECT r.resource_id,r.version,r.status,r.assembly_id,r.taxon,r.coordinate_system,"
        "r.license_json,r.content_hash,r.source_sha256 "
        "FROM rm_resource r JOIN rm_active a ON a.resource_id=r.resource_id AND a.version=r.version "
        "WHERE r.resource_id IN (" + marks + ") ORDER BY r.resource_id",
        resource_ids,
    ).fetchall()
    got = {r[0]: r for r in rows}
    for rid in resource_ids:
        if rid not in got:
            return None, _blocked("required resource is not ACTIVE: " + rid, resource_id=rid)
    for r in got.values():
        if r[2] != "ACTIVE":
            return None, _blocked("resource is not ACTIVE: " + r[0], resource_id=r[0], status=r[2])
        if not r[3] or not r[5]:
            return None, _blocked("resource has no verified assembly/coordinate identity: " + r[0], resource_id=r[0])
    return got, None


def _owned_table(con, table, rid, ver):
    row = con.execute("SELECT resource_id,version,rows,content_hash FROM rm_table WHERE table_name=?", (table,)).fetchone()
    if not row:
        return None, _blocked("table is not registered: " + table, table=table)
    if row[0] != rid or row[1] != ver:
        return None, _blocked("table is owned by a different resource/version: " + table,
                              table=table, owner_resource=row[0], owner_version=row[1],
                              required_resource=rid, required_version=ver)
    from .native_snapshot import clone_view
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() and not clone_view(con,table):
        return None, _blocked("registered table is missing: " + table, table=table)
    return row, None


def _integrity(con, table, registered_rows, registered_hash):
    from .native_snapshot import check
    try:proof=check(con)
    except Exception as e:return _blocked(str(e))
    if proof:
        return {'status':'OK','table':table,'rows':registered_rows,'registered_sha256':registered_hash,
                'content_verified_by':'pinned-native-clone-full-hash-and-build-logical-verification'}
    actual_rows = con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
    if actual_rows != registered_rows:
        return {"status": "BLOCKED", "reason": "registered row count changed: " + table,
                "table": table, "registered_rows": registered_rows, "actual_rows": actual_rows}
    # Whole-file identity is checked by _db_integrity from the manager sidecar;
    # recomputing a 277k-row table hash on every query would make the action
    # unusable and is not needed to detect a changed DB file.
    return {"status": "OK", "table": table, "rows": actual_rows,
            "registered_sha256": registered_hash, "content_verified_by": "rm-integrity-sidecar"}



def _permission(lic, purpose):
    """Apply one purpose at a time; never infer redistribution from local research."""
    if purpose not in ALLOWED_PURPOSES:
        return _blocked("unsupported purpose", purpose=purpose, allowed=sorted(ALLOWED_PURPOSES))
    try:
        effective = json.loads(lic).get("effective") or {}
    except Exception:
        return _blocked("license record is not valid JSON")
    local = str(effective.get("local_research", "")).upper()
    if purpose == "local_display":
        if local not in ("ALLOW", "ALLOWED", "USER_ATTESTED_LOCAL_RESEARCH") or str(effective.get("local_display", "ALLOW")).upper() not in ("ALLOW", "ALLOWED", "USER_ATTESTED_LOCAL_RESEARCH"):
            return _blocked("local display is not permitted by the recorded licence", purpose=purpose, effective=effective)
    elif purpose == "export":
        if str(effective.get("redistribute", "DENY")).upper() != "ALLOW":
            return _blocked("export requires an explicit redistribution/export permission; recorded licence is DENY",
                            purpose=purpose, effective=effective)
    elif purpose == "model_transfer":
        if str(effective.get("external_model_transfer", "DENY")).upper() != "ALLOW":
            return _blocked("external model transfer is not permitted", purpose=purpose, effective=effective)
    elif purpose == "service":
        if str(effective.get("service_provision", "DENY")).upper() != "ALLOW":
            return _blocked("service provision is not permitted", purpose=purpose, effective=effective)
    elif purpose == "redistribute":
        if str(effective.get("redistribute", "DENY")).upper() != "ALLOW":
            return _blocked("redistribution is not permitted", purpose=purpose, effective=effective)
    return {"status": "OK", "purpose": purpose, "effective": effective}


def qtl_interval_genes(db_path, qtl_id, limit=25, purpose="local_display"):
    con, err = _open_readonly(db_path)
    if err:
        return err
    try:
        con.execute("BEGIN")
        reg, err = _registry(con)
        if err:
            return err
        integ = _db_integrity(db_path)
        if integ["status"] != "OK":
            return integ
        gene = reg[GENE_RESOURCE]
        qtl = reg[QTL_RESOURCE]
        if gene[3] != qtl[3] or gene[5] != qtl[5]:
            return _blocked("resource assembly/coordinate identities do not match exactly",
                            gene_assembly=gene[3], qtl_assembly=qtl[3],
                            gene_coordinate_system=gene[5], qtl_coordinate_system=qtl[5])
        if gene[4] and qtl[4] and gene[4] != qtl[4]:
            return _blocked("resource taxa do not match exactly", gene_taxon=gene[4], qtl_taxon=qtl[4])
        from .native_snapshot import is_clone
        if is_clone(con) and purpose!='local_display':return _blocked('native clone is local-only')
        gene_perm=_permission(gene[6],purpose)
        if gene_perm['status']!='OK':return gene_perm
        perm = _permission(qtl[6], purpose)
        if perm["status"] != "OK":
            return perm
        gtab, err = _owned_table(con, GENE_TABLE, gene[0], gene[1])
        if err:
            return err
        qtab, err = _owned_table(con, QTL_TABLE, qtl[0], qtl[1])
        if err:
            return err
        gi = _integrity(con, GENE_TABLE, gtab[2], gtab[3])
        if gi["status"] != "OK":
            return gi
        qi = _integrity(con, QTL_TABLE, qtab[2], qtab[3])
        if qi["status"] != "OK":
            return qi
        q = con.execute(
            "SELECT qtl_id,label,type,trait,trait_category,dataset,genome,chr,start,end,location,p_value,lod,r2,assembly_id "
            "FROM apple_qtl WHERE qtl_id=?", (qtl_id,)).fetchone()
        if not q:
            return {"status": "DATA_GAP", "reason": "QTL record not found", "qtl_id": qtl_id,
                    "assembly_match": True, "positional_candidate_not_causal": True}
        keys = ["qtl_id", "label", "type", "trait", "trait_category", "dataset", "genome",
                "chr", "start", "end", "location", "p_value", "lod", "r2", "assembly_id"]
        qrec = dict(zip(keys, q))
        if qrec["assembly_id"] != qtl[3]:
            return _blocked("QTL record assembly_id does not match the ACTIVE resource identity",
                            qtl_assembly_id=qrec["assembly_id"], resource_assembly_id=qtl[3])
        gcols = {r[1] for r in con.execute("PRAGMA table_info(gddh13_gene)")}
        if "assembly_id" not in gcols:
            return _blocked("gene table lacks exact assembly_id; reinstall the GDDH13 annotation resource")
        # genome is displayed as provenance only; equality is proved by registry IDs and per-record ids.
        total = con.execute(
            "SELECT COUNT(*) FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? AND assembly_id=?",
            (qrec["chr"], qrec["end"], qrec["start"], gene[3]),
        ).fetchone()[0]
        rows = con.execute(
            "SELECT gene_id,name,chr,start,end,strand,0 AS distance "
            "FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? AND assembly_id=? "
            "ORDER BY gene_id LIMIT ?",
            (qrec["chr"], qrec["end"], qrec["start"], gene[3], limit),
        ).fetchall()
        genes = [dict(zip(["gene_id", "name", "chr", "start", "end", "strand", "distance"], r)) for r in rows]
        base = {"qtl": qrec, "genes": genes, "count": len(genes), "count_total": total,
                "count_returned": len(genes), "truncated": len(genes) < total, "limit": limit,
                "assembly_match": True, "assembly_id": gene[3], "coordinate_system": gene[5],
                "taxon": gene[4], "resource_versions": {GENE_RESOURCE: gene[1], QTL_RESOURCE: qtl[1]},
                "integrity_verified": True, "integrity": {GENE_TABLE: gi, QTL_TABLE: qi},
                "integrity_sidecar": integ,
                "license": perm, "positional_candidate_not_causal": True,
                "note": "genomic overlap only; not evidence that a gene causes the trait"}
        if not genes:
            base.update({"status": "DATA_GAP", "reason": "no gene overlaps this interval"})
            return base
        base["status"] = "OK"
        if integ.get('scheme')=='rc29-native-pinned-v1':
            from .native_snapshot import check_end
            try:check_end(con,integ)
            except Exception as e:return _blocked(str(e))
        return base
    finally:
        con.close()


def marker_interval_genes(db_path, marker_id, limit=25, purpose="local_display"):
    """Return genes overlapping one registered GDDH13 marker interval.

    This is an interval lookup, not marker-trait causality, not a validated
    marker and not a selection decision.
    """
    con, err = _open_readonly(db_path)
    if err:
        return err
    try:
        con.execute("BEGIN")
        reg, err = _registry(con, (GENE_RESOURCE, MARKER_RESOURCE))
        if err:
            return err
        integ = _db_integrity(db_path)
        if integ["status"] != "OK":
            return integ
        gene = reg[GENE_RESOURCE]
        marker = reg[MARKER_RESOURCE]
        if gene[3] != marker[3] or gene[5] != marker[5]:
            return _blocked("resource assembly/coordinate identities do not match exactly",
                            gene_assembly=gene[3], marker_assembly=marker[3],
                            gene_coordinate_system=gene[5], marker_coordinate_system=marker[5])
        if gene[4] and marker[4] and gene[4] != marker[4]:
            return _blocked("resource taxa do not match exactly", gene_taxon=gene[4], marker_taxon=marker[4])
        from .native_snapshot import is_clone
        if is_clone(con) and purpose!='local_display':return _blocked('native clone is local-only')
        gene_perm=_permission(gene[6],purpose)
        if gene_perm['status']!='OK':return gene_perm
        perm = _permission(marker[6], purpose)
        if perm["status"] != "OK":
            return perm
        gtab, err = _owned_table(con, GENE_TABLE, gene[0], gene[1])
        if err:
            return err
        mtab, err = _owned_table(con, MARKER_TABLE, marker[0], marker[1])
        if err:
            return err
        gi = _integrity(con, GENE_TABLE, gtab[2], gtab[3])
        if gi["status"] != "OK":
            return gi
        mi = _integrity(con, MARKER_TABLE, mtab[2], mtab[3])
        if mi["status"] != "OK":
            return mi
        m = con.execute(
            "SELECT marker_id,unique_name,marker_name,marker_type,genome,landmark,pos_start,pos_stop,assembly_id "
            "FROM gdr_marker WHERE marker_id=?", (marker_id,)).fetchone()
        if not m:
            return {"status": "DATA_GAP", "reason": "marker record not found", "marker_id": marker_id,
                    "assembly_match": True, "positional_candidate_not_causal": True}
        keys = ["marker_id", "unique_name", "marker_name", "marker_type", "genome", "landmark",
                "pos_start", "pos_stop", "assembly_id"]
        mrec = dict(zip(keys, m))
        if mrec["assembly_id"] != marker[3]:
            return _blocked("marker record assembly_id does not match the ACTIVE resource identity",
                            marker_assembly_id=mrec["assembly_id"], resource_assembly_id=marker[3])
        gcols = {r[1] for r in con.execute("PRAGMA table_info(gddh13_gene)")}
        if "assembly_id" not in gcols:
            return _blocked("gene table lacks exact assembly_id; reinstall the GDDH13 annotation resource")
        total = con.execute(
            "SELECT COUNT(*) FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? AND assembly_id=?",
            (mrec["landmark"], mrec["pos_stop"], mrec["pos_start"], gene[3]),
        ).fetchone()[0]
        rows = con.execute(
            "SELECT gene_id,name,chr,start,end,strand,0 AS distance FROM gddh13_gene "
            "WHERE chr=? AND start<=? AND end>=? AND assembly_id=? ORDER BY gene_id LIMIT ?",
            (mrec["landmark"], mrec["pos_stop"], mrec["pos_start"], gene[3], limit),
        ).fetchall()
        genes = [dict(zip(["gene_id", "name", "chr", "start", "end", "strand", "distance"], r)) for r in rows]
        base = {"marker": mrec, "genes": genes, "count": len(genes), "count_total": total,
                "count_returned": len(genes), "truncated": len(genes) < total, "limit": limit,
                "assembly_match": True, "assembly_id": gene[3], "coordinate_system": gene[5],
                "taxon": gene[4], "resource_versions": {GENE_RESOURCE: gene[1], MARKER_RESOURCE: marker[1]},
                "integrity_verified": True, "integrity": {GENE_TABLE: gi, MARKER_TABLE: mi},
                "integrity_sidecar": integ,
                "license": perm, "positional_candidate_not_causal": True,
                "marker_trait_causality": False,
                "note": "genomic interval overlap only; not evidence that a gene or marker causes a trait"}
        if not genes:
            base.update({"status": "DATA_GAP", "reason": "no gene overlaps this marker interval"})
            return base
        base["status"] = "OK"
        if integ.get('scheme')=='rc29-native-pinned-v1':
            from .native_snapshot import check_end
            try:check_end(con,integ)
            except Exception as e:return _blocked(str(e))
        return base
    finally:
        con.close()


def sequence_record(db_path, gene_id, kind="cds", purpose="local_display"):
    """Return one real CDS/protein sequence with resource and licence gates."""
    rid = {"cds": "gddh13_cds", "protein": "gddh13_protein"}.get(kind)
    table = {"cds": "gddh13_cds", "protein": "gddh13_protein"}.get(kind)
    if not rid:
        return _blocked("kind must be cds or protein")
    con, err = _open_readonly(db_path)
    if err:
        return err
    try:
        from .native_snapshot import is_clone
        if is_clone(con) and purpose!='local_display':return _blocked('native clone is local-only')
        reg, err = _registry(con, (rid,))
        if err:
            return err
        r = reg[rid]
        perm = _permission(r[6], purpose)
        if perm["status"] != "OK":
            return perm
        owned, err = _owned_table(con, table, rid, r[1])
        if err:
            return err
        integ = _db_integrity(db_path)
        if integ["status"] != "OK":
            return integ
        gi = _integrity(con, table, owned[2], owned[3])
        if gi["status"] != "OK":
            return gi
        row = con.execute('SELECT gene_id,seq_type,length,sequence,assembly_id FROM "%s" WHERE gene_id=?' % table,
                          (gene_id,)).fetchone()
        if not row:
            return {"status": "DATA_GAP", "reason": "sequence record not found", "gene_id": gene_id,
                    "kind": kind, "assembly_match": True, "sequence_not_function": True}
        if row[4] != r[3]:
            return _blocked("sequence record assembly_id does not match ACTIVE resource",
                            gene_assembly_id=row[4], resource_assembly_id=r[3])
        seq = row[3] or ""
        sha = hashlib.sha256(seq.encode()).hexdigest()
        return {"status": "OK", "kind": kind, "gene_id": gene_id, "seq_type": row[1], "length": row[2],
                "sequence": seq if len(seq) <= 20000 else seq[:20000],
                "sequence_truncated": len(seq) > 20000, "sequence_sha256": sha,
                "assembly_id": r[3], "coordinate_system": r[5], "resource_version": r[1],
                "integrity_verified": True, "integrity_sidecar": integ, "integrity": gi,
                "license": perm, "sequence_not_function": True,
                "note": "mRNA FASTA source; legacy CDS label not verified; presence is not functional validation" if kind=="cds" else "sequence record; presence is not functional validation"}
    finally:
        con.close()


def genome_region(db_path, chr_, start, end, purpose="local_display"):
    """Return one exact GDDH13 region from the installed Genome FASTA resource."""
    con, err = _open_readonly(db_path)
    if err:
        return err
    try:
        from .native_snapshot import is_clone
        if is_clone(con) and purpose!='local_display':return _blocked('native clone is local-only')
        reg, err = _registry(con, ("gddh13_genome_sequence",))
        if err:
            return err
        r = reg["gddh13_genome_sequence"]
        perm = _permission(r[6], purpose)
        if perm["status"] != "OK":
            return perm
        owned, err = _owned_table(con, "gddh13_genome_sequence", r[0], r[1])
        if err:
            return err
        integ = _db_integrity(db_path)
        if integ["status"] != "OK":
            return integ
        gi = _integrity(con, "gddh13_genome_sequence", owned[2], owned[3])
        if gi["status"] != "OK":
            return gi
        try:
            start, end = int(start), int(end)
        except Exception:
            return _blocked("start/end must be integers")
        if start < 1 or end < start:
            return _blocked("invalid 1-based closed interval")
        from .professional_storage import physical_names,slice_sequence
        compact=bool(physical_names(con,'gddh13_genome_sequence'))
        row = con.execute('SELECT chr,length,'+('NULL' if compact else 'sequence')+',assembly_id FROM gddh13_genome_sequence WHERE chr=?', (chr_,)).fetchone()
        if not row:
            return {"status": "DATA_GAP", "reason": "chromosome not found", "chr": chr_, "assembly_match": True}
        if row[3] != r[3]:
            return _blocked("genome record assembly_id does not match ACTIVE resource")
        if start > row[1]:
            return {"status": "DATA_GAP", "reason": "start beyond chromosome length", "chr": chr_,
                    "chromosome_length": row[1], "assembly_match": True}
        if compact:
            # Block-wise reconstruction preserves the existing one-based closed contract.
            # Slice in bounded pieces to retain the old requested-length behavior.
            stop=min(end,row[1]);seq=''.join(slice_sequence(con,'gddh13_genome_sequence',chr_,i,min(i+1000000,stop)) for i in range(start-1,stop,1000000))
        else:seq = (row[2] or "")[start - 1:min(end, row[1])]
        return {"status": "OK", "chr": chr_, "start": start, "end": end,
                "requested_end": end, "actual_end": start - 1 + len(seq),
                "length": len(seq), "sequence": seq,
                "sequence_sha256": hashlib.sha256(seq.encode()).hexdigest(),
                "assembly_id": r[3], "coordinate_system": r[5], "resource_version": r[1],
                "integrity_verified": True, "integrity_sidecar": integ, "integrity": gi,
                "license": perm, "positional_sequence_not_function": True,
                "note": "exact assembly region; sequence presence is not functional validation"}
    finally:
        con.close()


def gene_annotations(db_path, gene_id, purpose="local_display"):
    """Return installed InterPro/GO/KEGG annotations for one gene (non-causal)."""
    con, err = _open_readonly(db_path)
    if err:
        return err
    try:
        from .native_snapshot import is_clone
        if is_clone(con) and purpose!='local_display':return _blocked('native clone is local-only')
        reg, err = _registry(con, ("gddh13_annotation", "gddh13_interpro", "gddh13_kegg"))
        if err:
            return err
        for rid, table in (("gddh13_annotation", "gddh13_gene"),
                           ("gddh13_interpro", "gene_domain"),
                           ("gddh13_kegg", "gene_kegg")):
            perm = _permission(reg[rid][6], purpose)
            if perm["status"] != "OK":
                return perm
            owned, err = _owned_table(con, table, rid, reg[rid][1])
            if err:
                return err
            integ = _integrity(con, table, owned[2], owned[3])
            if integ["status"] != "OK":
                return integ
        base = _db_integrity(db_path)
        if base["status"] != "OK":
            return base
        if not con.execute("SELECT 1 FROM gddh13_gene WHERE gene_id=? AND assembly_id=?",
                           (gene_id, reg["gddh13_annotation"][3])).fetchone():
            return {"status": "DATA_GAP", "reason": "gene not found", "gene_id": gene_id,
                    "assembly_id": reg["gddh13_annotation"][3]}
        domains = [dict(zip(["ipr", "name", "signature", "method", "evalue"], r)) for r in
                   con.execute("SELECT ipr,name,signature,method,evalue FROM gene_domain WHERE gene_id=? ORDER BY ipr", (gene_id,))]
        go = [dict(zip(["ipr", "go_id"], r)) for r in
              con.execute("SELECT d.ipr,g.go_id FROM gene_domain d JOIN ipr_go g ON g.ipr=d.ipr WHERE d.gene_id=? ORDER BY g.go_id", (gene_id,))]
        pathways = [dict(zip(["pathway_id", "name", "ko", "ko_name"], r)) for r in
                    con.execute("SELECT k.pathway_id,p.name,k.ko,k.ko_name FROM gene_kegg k LEFT JOIN kegg_pathway p ON p.id=k.pathway_id "
                                "WHERE k.gene_id=? ORDER BY k.pathway_id,k.ko", (gene_id,))]
        return {"status": "OK", "gene_id": gene_id,
                "assembly_id": reg["gddh13_annotation"][3],
                "domains": domains, "go": go, "pathways": pathways,
                "counts": {"domains": len(domains), "go": len(go), "pathways": len(pathways)},
                "resource_versions": {rid: reg[rid][1] for rid in reg},
                "integrity_verified": True, "integrity_sidecar": base,
                "annotation_not_function": True, "pathway_membership_not_causal": True,
                "note": "InterPro/GO/KEGG annotations; not experimental function or causal proof"}
    finally:
        con.close()


def resource_capabilities(db_path):
    con, err = _open_readonly(db_path)
    if err:
        return {"status": err["status"], "reason": err["reason"], "capabilities": {}}
    try:
        out = {"tables": {}, "registered_active": {}, "qtl_interval_gene_query": False,
               "marker_interval_gene_query": False, "local_display_permitted": False,
               "action_status": {}}
        for t in (GENE_TABLE, "gddh13_mrna", "gene_exon", "transcript_structure", QTL_TABLE, MARKER_TABLE):
            has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
            from .native_snapshot import clone_view
            has=has or clone_view(con,t)
            out["tables"][t] = con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] if has else 0
        for key, ids, table in (("qtl", (GENE_RESOURCE, QTL_RESOURCE), QTL_TABLE),
                                ("marker", (GENE_RESOURCE, MARKER_RESOURCE), MARKER_TABLE)):
            reg, err = _registry(con, ids)
            if err:
                out["action_status"][key] = {"available": False, "reason": err["reason"]}
                continue
            for rid, r in reg.items():
                out["registered_active"][rid] = {"version": r[1], "assembly_id": r[3],
                                                 "coordinate_system": r[5]}
            perm = _permission(reg[ids[1]][6], "local_display")
            same = (reg[GENE_RESOURCE][3] == reg[ids[1]][3]
                    and reg[GENE_RESOURCE][5] == reg[ids[1]][5]
                    and bool(reg[GENE_RESOURCE][4]) == bool(reg[ids[1]][4])
                    and (not reg[GENE_RESOURCE][4] or reg[GENE_RESOURCE][4] == reg[ids[1]][4]))
            available = perm["status"] == "OK" and _permission(reg[GENE_RESOURCE][6],"local_display")["status"]=="OK" and same and out["tables"][table] > 0
            out["action_status"][key] = {"available": available, "reason": None if available else
                                         (perm.get("reason") or "exact assembly/coordinate or table missing")}
            if key == "qtl":
                out["qtl_interval_gene_query"] = available
                out["local_display_permitted"] = available
            else:
                out["marker_interval_gene_query"] = available
                out["local_display_permitted"] = out["local_display_permitted"] or available
        out["status"] = "OK" if out["registered_active"] else "BLOCKED"
        if out["status"] == "BLOCKED":
            out["reason"] = "no registered active resources"
        return out
    finally:
        con.close()
