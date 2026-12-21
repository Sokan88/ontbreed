# OntBreeding Resource Manager

A small, non-destructive multi-resource installer for OntBreeding user databases. It
never deletes an existing database and never overwrites a table it does not own.

## Contract

- **Staging first.** A parser writes `stage_<resource>_<nonce>_<table>` tables.
- **Validate.** Resource-specific checks (counts, unique IDs, Parent integrity,
  coordinates/strand, assembly labels) must pass before activation.
- **One transaction.** Table rename + registry + license + event rows commit together.
- **Never destructive.** A previous table set is renamed to `__prev_*`; rollback
  renames it back and keeps the newer tables as `__rolled_*` for audit. `--force`
  and `--accept-license` booleans are rejected.
- **Unowned tables are protected.** An existing table with no `rm_table` owner is
  `BLOCKED` unless the operator explicitly passes `--adopt-existing`.
- **Typed permission record.** `--license-record` is mandatory. A user attestation
  grants only `USER_ATTESTED_LOCAL_RESEARCH`; it never grants redistribution,
  service provision or external model transfer. Legal review is a separate act.
- **Exact identity.** `rm_resource` records `assembly_id`, `taxon` and
  `coordinate_system`. An Action requires exact equality (not substring matching)
  for every joined resource.
- **Runtime integrity.** After activation the manager writes
  `<db>.rm_integrity.json` (DB bytes, mtime_ns, SHA-256, active resources and table
  hashes). An Action refuses a changed file; a duplicate install recomputes active
  table hashes and refuses an externally modified table. The Action itself never
  writes the DB and never creates a missing DB file.
- **Separate purposes.** `local_display`, `export`, `model_transfer`, `service` and
  `redistribute` are checked independently. A typed local-research record does not
  imply any of the other four.

## Commands

```bash
python -m resource_manager list
python -m resource_manager plan --capability qtl_interval_gene_query
python -m resource_manager install \
  --recipe data_recipes/gddh13_genome.json \
  --source /path/GDDH13_v1.1_gene_models_20170612.gff3.gz \
  --db <user>/databases/ontbreed.sqlite \
  --license-record /path/typed-record.json
python -m resource_manager status --db <user>/databases/ontbreed.sqlite
python -m resource_manager verify --db <user>/databases/ontbreed.sqlite
python -m resource_manager action --db <user>/databases/ontbreed.sqlite --qtl-id GDR:7372 --limit 5
python -m resource_manager marker --db <user>/databases/ontbreed.sqlite --marker-id GDRM:1 --limit 5
python -m resource_manager sequence --db <user>/databases/ontbreed.sqlite --gene-id MD15G1000200 --kind cds
python -m resource_manager region --db <user>/databases/ontbreed.sqlite --chr Chr16 --start 1 --end 60
python -m resource_manager annotations --db <user>/databases/ontbreed.sqlite --gene-id MD00G1000100
python -m resource_manager rollback --db <user>/databases/ontbreed.sqlite \
  --resource gdr_qtl_apple --target-version <version>
```

`installers/install_resource.py` is a backward-compatible wrapper. It computes
`<data-dir>/databases/ontbreed.sqlite` when `--db` is omitted.

## Recipe fields

```json
{
  "resource_id": "safe_identifier",
  "version": "immutable_version",
  "provides": ["gene", "genomic_interval"],
  "requires": ["gddh13_annotation"],
  "source": {"expected_sha256": "...", "bytes": 0},
  "license": {"mode": "user_attestation", "record_required": true,
              "permission": {"local_research": "UNVERIFIED", "redistribute": "DENY"}},
  "parser": "gddh13_gff3",
  "tables": ["gddh13_gene", "gddh13_mrna", "gene_exon", "transcript_structure"],
  "indexes": [{"name": "idx_gene_chr", "table": "gddh13_gene", "columns": ["chr", "start", "end"]}],
  "validation": {"expected_counts": {"gddh13_gene": 52741}}
}
```

`source.expected_sha256` pins the exact file; it does not grant redistribution.
`requires` records dependency direction only. It is not proof that a complete
scientific Action is executable. Use `verify` and `action` for that.

## Registry tables

| table | purpose |
|---|---|
| `rm_resource` | resource/version, source/recipe hashes, per-table hashes, license JSON |
| `rm_active` | one active version per resource |
| `rm_table` | table ownership, row count, content hash |
| `rm_prev` | previous table set for explicit rollback |
| `rm_event` | install/rollback audit events |
| `rm_license` | typed record + record hash + mode |

## Built-in parsers

- `gddh13_gff3` — GDDH13 gene/transcript/exon structure: unique IDs, Parent
  integrity, multi-Parent exons, coordinate/strand checks, raw and normalized IDs,
  `exon_no` = transcript order (reverse on minus strand), `genomic_rank` = ascending
  genomic order.
- `gdr_qtl_tsv` — GDR QTL/GWAS rows restricted to `Malus x domestica`, a Genome
  field naming `GDDH13 v1.1`, and `ChrNN:start..end` locations. Other assemblies are
  skipped, never coerced. The current recipe installs **9,035 apple rows of 32,656
  all-Rosaceae rows**, so it is `PARTIAL_SUBSET`, not the full table.
- `gdr_marker_tsv` — GDR marker table with row-index `marker_id`; 277,626 strict
  `Malus x domestica` GDDH13-matching rows. Ten rows carry the exact genome label
  but a non-Malus organism and are excluded rather than coerced.
- `gddh13_interpro` / `gddh13_kegg` — annotation and pathway membership. These are
  `annotation_not_function` / `pathway_membership_not_causal`.
- `gddh13_cds_fasta` / `gddh13_protein_fasta` / `gddh13_genome_fasta` — real
  sequence records with exact `assembly_id`; sequence presence is not function.
- `literature_jats_dir` — only verified JATS document metadata and file hashes.
  Passage text is read on demand by the dynamic network; no claim extraction and no
  article-level licence clearance.

A positional QTL→gene overlap is a candidate list, not causality or functional
validation. Public release/redistribution remains blocked until written terms and a
clean-host review are recorded.
