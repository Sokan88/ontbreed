# RC29 data integration — preliminary local-review patch

Base: supplied 653366b worktree ZIP, SHA256 9da5496fefdf1ed15b44b8d9a881d5dac7d63d1afc567ef37720e9a4652cd6d6. This is a source patch, not a release, and must not be applied to the active production database. Copy changed paths into a separate checkout of the exact base. No original data, permission records, or production database is included. Review changes before merging. Do not regenerate release baselines until validation is complete.

## Implemented
- Registered combined PPI parser and literature_source parser in the actual Resource Manager dispatch. Existing protein_interaction schema retained; new protein_association_evidence retains direct protein IDs and legacy transferred scores/channels. A direct record takes precedence in the compatibility table when gene pairs overlap; direct scores use maximum across mapped protein pairs, not an experimental confidence estimate. Legacy transferred replay retains its existing mapping method, NOT independently validated. Exact sequence bridge rejects ambiguous reference gene matches and conflicting STRING sequence IDs. Alias file is pinned but not used to establish identity. GFF identity is verified against supplied reference annotations; no inferred gene IDs. No hardcoded target count.
- Literature_source retains production schema and stores source + external ID and original cache locators separately. Explicit priority core > missing > expand, fills blanks only; conflicting IDs/DOIs block. All expand result records are considered, so count may differ from 491 and requires comparison. fetched_at remains NULL because actual retrieval timestamps are not provided per record. Does not alter literature_doc or literature_edge. No claims extracted.
- Existing graph PPI label adjusted to functional association; broader UI/host compatibility and runtime permissions still require audit. No new host tools; no permission grant.

## Local testing only (do not use production DB)
From checkout root: `python -m unittest discover -s tests -p test_rc29_integration.py -v` (two synthetic tests; transfer branch mocked, no real corpus). `python -m compileall -q resource_manager scripts/prepare_rc29_integration.py data-query.py`.

Prepare a dedicated PPI bundle directory containing the four newly obtained files, the GDDH13 GFF3, Ensembl genes/homologs TSVs and original string_cache directory. The generator checks the four reported file hashes and three previously recorded bridge file hashes. Literature bundle must contain exactly named subdirectories europepmc_abstract_all, europepmc_missing_16, europepmc_cache_expand (seed/proof caches may be retained separately). Generate recipes OUTSIDE source directories:

```
python scripts/prepare_rc29_integration.py ppi --source <ppi_bundle> --out <local_ppi_recipe.json>
python scripts/prepare_rc29_integration.py literature --source <literature_bundle> --out <local_lit_recipe.json>
python -m resource_manager install --recipe <local_ppi_recipe.json> --source <ppi_bundle> --db <new_absolute_test_db> --license-record <actual_local_permission_record.json>
python -m resource_manager install --recipe <local_lit_recipe.json> --source <literature_bundle> --db <new_absolute_test_db> --license-record <actual_local_permission_record.json>
```
Use existing permission template, resource IDs arabidopsis_string_ppi_bundle and europepmc_literature_sources respectively; fill truthfully only if authorized. No export/model transfer/service/redistribution approval. Source directory hash pins input bytes, does not establish historical provenance. Use an empty DB for this initial test; do not use --adopt-existing. New auxiliary evidence table changes the version's table set; update/rollback from prior installed resource version must be tested before production migration. Existing manager runtime permissions are not extended by this patch; legacy direct SQL consumers require permission review before enabling host/Agent use. Full integration is NOT complete.

## Next required data
2A: CSV or SQLite exports of literature_source and literature_edge with original column names, NULL preservation, SHA256 and snapshot identifier, only if permitted to upload. 2C: original cache dirs including 424 core, 114 expand, 16 missing, 18 seed and 5 proof if available, DOWNLOAD_MANIFEST, actual query/ETL versions. If not permitted, keep locally and run tests there. 2B: actual STRING/protein files only if upload permitted; otherwise run on local host and send aggregate result/error diagnostics. Marker bridge awaits 2D and exact TSV/GFF3 headers/representative rows, source provenance and chip ID metadata; no large raw file upload required initially.

## Remaining
Real source installs, exact set comparison, legacy edge import and rebuild, marker identity bridge, runtime Provider/Action permissions, host UI, migration/rollback, full function parity, release and license validation. This patch does not claim 245128/491/1734 or A48 PASS. No modifications to the original files or repository; no GitHub push.
