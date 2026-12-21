# Changelog

## 3.0.0-rc.7 (2026-12-21) — science candidate, not a formal complete release

### Fixed
- **R1-03 literature evidence is now permanent and offline.** The 1,734 Europe PMC
  gene×trait co-occurrence edges (897 genes, 491 PMIDs) ship as a hash-pinned file
  `data/literature_edges_v2.jsonl` (sha256 `c62bd8b6…2bea38`) and are loaded into
  `literature_edge` by `build_engine.py`; no network re-mining and no 66-row
  degraded rebuild. Loader: `etl/load_literature_edges.py` (rejects hash drift,
  inserts 7 columns, records genes/PMIDs). Tests: `tests/test_literature_edges.py`.
- **R1-01 resource dependency compatibility merged.** `scripts/full_asset.py`
  resolves `gdr_qtl`/`gdr_marker` through `COMPAT_ALIASES`; the 29-resource
  ledger goes from 12 dependency gaps to 0.
- **Agent can execute the REFPOP screen directly.** New local-only tool
  `ont_refpop_screen` runs the fixed worker on the installed real pack and returns
  counts, candidate genotypes and a deterministic `result_sha256` receipt;
  `management: M1 | 1 | 2` is normalised. Single-flight queue replaces the
  `DEFAULT_TASK_BUSY` 409 for repeated clicks (data_complete and psas).

### Changed
- Sidebar reduced from 8 to 4 destinations: 默认真实科研 / 科研数据 / 列表分析 /
  育种机制知识网络 (+ settings). Historical assets status is folded into 科研数据;
  the static audit page, the 4 workflow cards and the separate classification tree
  were removed as duplicates.
- `package.json` now ships `data/` and `etl/`.

### Known limits (unchanged)
- `scientific_acceptance = 0`: imputed genotype calls are not assays, SSC/acidity
  are field observations, candidate counts are not independent loci or effects.
- Full GitHub Actions has not been executed; local suite is the evidence here.
- Clean-install acceptance on a machine without our local caches has not been run.
- The 29-resource verification re-hashes ~5.5 GB and can take minutes; a cached
  fast path is not implemented yet.
