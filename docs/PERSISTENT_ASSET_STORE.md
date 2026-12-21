# RC6 · Persistent Scientific Asset Store (PSAS)

RC6 is an additive RC5-FA1 release. It does not replace the existing REFPOP data, historic recipes, engine, ontology, rules or evidence gates. It makes existing resource installation and selection persistent for the **same operator**. An asset recorded in the store is not thereby cleared for redistribution, external model transfer, or scientific publication.

## What is automatic

Normal `install.ps1` (not `-SkipData`, `-LegacyFullData` or `-Minimal`) installs/verifies the existing offline REFPOP data and actually runs the original integrated acceptance. It now records the accepted default dataset versions, source hashes, receipts and task digest under the asset store. On a subsequent release using the same data manifests and user data directory, existing packs are verified and reused. No default data is silently rebuilt or re-pinned. The original RC5 data location is unchanged:

- Windows default: `%LOCALAPPDATA%\OntBreeding\DataComplete`
- Asset-store default: `%LOCALAPPDATA%\OntBreeding\AssetStore`
- POSIX: `$HOME/OntBreeding/…` when `LOCALAPPDATA` is unset.

Choose a separate permanent store with `--store <absolute directory>` before the subcommand, or set `ONTBREED_PSAS_ROOT` for the installer/launcher. This changes the store, not the existing REFPOP data directory. Keep `LOCALAPPDATA` consistent if reusing existing REFPOP. Do not point the store at a repository or its ancestor. No credentials are stored by PSAS.

## Layout and lifecycle

`workspaces/<content-id>/` contains a complete historical resource build, its source copies, source/recipe/review records, local SQLite and the original FA workspace receipt. `graphs/<content-id>/` contains exact authorized graph files and its display record. `active.json` selects one history and one independent graph snapshot; selection is explicit and atomic. `profiles/` stores validated local launch references; `defaults/` stores immutable default-data acceptance records; `audit/` holds private discovery reports; `projects/` holds user research directories. A lock prevents concurrent store mutation. Failed builds are never activated and may leave a diagnostic directory; inspect and quarantine it manually before retrying. If a writer was interrupted, verify no writer is running before removing only `.writer-lock`. No command automatically deletes old snapshots or user files.

A snapshot is logically immutable: hashes and authorization are revalidated on reuse. It is not an OS-level write protection or a backup system. Keep a protected backup of the store and REFPOP data. Historical JATS records can contain absolute locators: do not move a built historical DB between paths. Use original inputs or `migrate-workspace` to rebuild in a new location. Moving a bare old SQLite file is not a supported migration.

## Operator commands (PowerShell)

From the extracted RC6 tree, after normal install, use its interpreter. In examples `$store` is an absolute, durable external directory selected by the operator. `$plan`, `$review`, `$archive`, `$display` and `$oldWorkspace` are **real existing reviewed records and paths**, not fabricated examples.

```powershell
$py = Join-Path $PWD '.venv\Scripts\python.exe'
$store = Join-Path $env:LOCALAPPDATA 'OntBreeding\AssetStore'
& $py -B scripts/psas.py --store $store init
& $py -B scripts/psas.py --store $store status
& $py -B scripts/psas.py --store $store discover --root $authorizedRoot1 --root $authorizedRoot2
```

`discover` calls the real FA resource scan and also locates database, FA workspace and review-record candidates. The private report is written to `audit/`. A found filename or DB table is not a validated resource. A named source that was not found in the selected roots may still exist elsewhere; use more authorized roots or the original explicit plan workflow. Do not scan unauthorized directories or upload discovery reports containing private paths.

For an already sealed old database, `verify-legacy --db <path>` checks the existing seal/registry without modifying or importing it. An old DB without a valid seal is only a discovery candidate. It cannot be made valid by writing a new hash. For already verified FA1 workspaces use `migrate-workspace --workspace $oldWorkspace` (source-based rebuild and verification; original retained).

To install history, first use existing `full_asset.py make-plan` or a real `ontbreed.full-asset.plan/1` built from the exact recipe and reviewed records. See FULL_ASSET_INTEGRATION.md. Then:

```powershell
& $py -B scripts/psas.py --store $store build --plan $plan
# Save returned full id. Only activate verified snapshots.
& $py -B scripts/psas.py --store $store activate --kind history --id $historyId
& $py -B scripts/psas.py --store $store snapshots
```

`build` on the same validated input identity returns `VERIFIED_HISTORY_REUSED`. Source copies live in the workspace; it can be revalidated after the original download directory disappears. `build --extend --plan $newPlan` adds selected resources to the existing active workspace in a **new** verified snapshot. It refuses conflicting recipe/license changes for the same resource; an explicit complete new plan is needed for replacements. Existing resources are rebuilt only when creating a different history snapshot, not on ordinary application upgrades. Roll back by activating a prior verified ID; `deactivate --kind history` clears selection without deletion. Stop the isolated host before switching. Do not edit or delete a selected receipt.

Graph-only restore (even if history data is missing):

```powershell
& $py -B scripts/psas.py --store $store import-graph --source $archive --authorization $review
& $py -B scripts/psas.py --store $store activate --kind graph --id $graphId
```

The existing display review must cover all three exact historical graph assets. Import copies that record into the permanent store, where it becomes the operator's local display record. Revoke the local copy and stop any running host when rights change. If the selected historical workspace already contains the reviewed graph, do not simultaneously select a standalone graph; use `deactivate --kind graph` and its workspace graph. All graph contents remain outside the package.

## Persistent host startup

Install the RC6 tree in a new isolated DSH profile. Do not overwrite an existing junction or production instance. `prepare` calls the original Product-LIVE validators. For a history snapshot, supply an actual FA local display grant that names the new workspace and its receipt hash. Existing grants tied to other directories are not rewritten or invented. Keep the reviewed grant and any optional T01 grant/display/session files and referenced data in durable operator-controlled paths (not temporary directories). A graph-only setup does not require a history grant. General Agent query DB remains separate and needs its original model/display authorization. Default REFPOP and history continue to have separate data execution surfaces.

```powershell
# With historical workspace selected (omit --full-asset-display for graph-only/default-only):
& $py -B scripts/psas.py --store $store prepare --profile rc6 --full-asset-display $display
# DSH_HOME must already point to your isolated DSH home. Use actual executable and arguments.
& $py -B scripts/psas.py --store $store launch --profile rc6 -- $env:ComSpec /d /c dsh --profile rc6 --no-open --port 55736
```

Subsequent starts reuse the saved profile configuration, but revalidate actual records and selected assets. When selection changes, rerun prepare. Run using the current release's interpreter after upgrade. Optional `--grant`, `--display`, `--session`, `--host-db` use original Product-LIVE validation; no provider tokens are copied. Direct launching DSH without the PSAS launcher does **not** automatically mount private history or graph assets. This distinction is intentional; ordinary RC6 installation still enables default REFPOP. Use the actual DSH profile and host launcher appropriate to your machine. This module has not been tested against Windows Electron in the authoring container.

The original historical asset page now has a concise asset-status panel via authenticated `/psas_status`, with diagnostics collapsed. It only verifies the store and selected resources, not whether all scientific operations are executable. Its HTTP interface cannot create or activate resources, accept paths or expose authorization files. Original history query and REFPOP interfaces remain unchanged. Actual missing inputs or limitations remain visible.

## User projects and remaining scope

`project --name <safe-name>` creates separate raw/knowledge/results directories. It does **not** automatically turn arbitrary datasets into valid scientific objects or implement a custom ontology builder. Use existing parser/recipe/review mechanisms until that extension is implemented. PSAS does not yet unify every old and new engine call into a single typed object API, restore missing historical raw files, publish private data, or establish full parity. Use `full_asset.py compare` with real IDs and inputs to verify old versus new execution. A matching blocked query is not a pass.

## Release acceptance

Run `python -B -m unittest discover -s tests -p test_psas.py -v`, `node --test tests/test_psas_host.mjs`, the original workflows and `data-complete-real`. Actual Windows normal install, graphical interaction, authorized historic resource integration, real provider and a clean teacher PC remain separate gates. Do not claim full replication from file counts or the status panel. PSAS stores historical assets only locally; the release contains the existing six public REFPOP originals, not the private store. For new users the full historical pack still requires actual source and redistribution/acquisition conditions. Back up any prior source tree and preserve immutable resource versions during future updates.
