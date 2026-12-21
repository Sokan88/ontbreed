# Full Asset Integration — RC4 successor (FA1)

This additive candidate keeps the six exact REFPOP publisher files and RC4 offline default task. It does **not** assert full historical data, publication clearance, GUI or model parity. Historical sources and authorization records are never added to the software repository. The original P7 frozen snapshot and S8 are unchanged. No automatic push.

## Parallel tracks

A. Install unmodified RC4 with normal install.ps1 in an isolated DSH profile and separate Windows test account/data directory. Verify the REFPOP task, actual graph interaction, real provider plan and restart. Do not edit the RC4 branch while testing the FA branch.

B. On the separate FA candidate, perform the commands below from the extracted software directory with the installed venv Python. Use absolute paths outside the software tree. The source files are read-only inputs; the private inventory, plans, kits, workspace and display records stay outside Git. Use a writable SQLite temp directory (TMP/TEMP/SQLITE_TMPDIR). Do not point the broad DSH Agent data DB at the historical workspace. The existing T01 grant, display grant and provider preset remain separate.

## Discover and review

```powershell
python -B scripts/full_asset.py inventory --root <authorized-raw-root> --root <another-authorized-root> --out <private-inventory.json>
python -B scripts/full_asset.py graph-probe --archive <original-graph-zip>
```

Inventory covers 29 existing parser-backed recipe IDs (not every historical native derived resource); exact file/dir name and hash, auxiliary pins, not fuzzy matching. It does not mint permission. Directly inspect the inventory for missing resources. A renamed exact directory can be specified in a plan explicitly. Do not treat a public source URL or a legacy registry ALLOW field as clearance. Each existing recipe keeps its original source/version/purpose gates. No transfer or publication permission inferred from local research. Resource discovery is not semantic object equivalence.

Build a plan only for explicitly selected resources with already reviewed license records. The `--licenses` folder should contain exactly one reviewed JSON record per selected resource. Example only (select additional resources by repeating --resource):

```powershell
python -B scripts/full_asset.py make-plan --inventory <private-inventory.json> --licenses <reviewed-license-directory> --resource gddh13_annotation --resource gddh13_marker --resource gdr_qtl_apple --resource gdr_qtl_catalog --out <new-private-plan.json>
```

Optional graph arguments `--graph-source <original-graph-zip> --graph-authorization <existing-reviewed-7r-display-record>` recover all 3 pinned assets, local display only. If any required source/record is missing, the command fails. `make-plan` does not automatically select unapproved resources. You may also construct a plan using `templates` below. `gddh13_annotation` is the resource ID; its recipe is `gddh13_genome.json`. Recipe dependencies are enforced and ordered. The manager also checks resource-specific file bundles, assembly, license and counts.

## Build a private same-operator kit and workspace

```powershell
python -B scripts/full_asset.py pack-local --plan <private-plan.json> --out <new-private-kit-dir> --confirm-same-operator
python -B scripts/full_asset.py install-kit --kit <private-kit-dir> --kit-sha256 <printed-kit-manifest-sha256> --out <new-private-workspace> --confirm-same-operator
python -B scripts/full_asset.py status --workspace <private-workspace>
```

Or directly use `build --plan <private-plan.json> --out <new-private-workspace>`. A private kit is **not** a teacher distributable or a public release. No grant of redistribution or third-party access. Only use it within the same authorized operator's scope and if source terms permit local copies. Each copied source and license is verified before registration. The new workspace owns source copies, a database and a seal; JATS paths are created at the final location, not renamed after build. A failed build never has a valid receipt. Do not move a built workspace or edit its database; rebuild a new workspace from the original authorized source kit. Existing installations are never overwritten. Rollback is choosing the previous reviewed launch config, not changing old data. A local kit may be used to rebuild a new workspace on the same authorized operator's machine. The installer does not distribute historical assets and does not bypass third-party acquisition rights.

## Actual local UI

Create the separate display record using `manifests/full_asset_display.template.json`, fill values from actual review, use the exact workspace receipt SHA256, and save it outside the code tree. Template placeholders do not confer authority. Set a real expiry and choose permitted operations. The runtime validates the grant, the DB pin and recorded license pins before reading; it never uses the historical database as the broad Agent DB. It checks article bytes when retrieving evidence. Prepare the existing launch configuration:

```powershell
python -B scripts/product_live_setup.py prepare --python <venv-python> --host-db <separate-empty-or-model-authorized-general-db> --raw <private-raw-dir> --full-asset-display <reviewed-display-record.json> --out <new-launch.json>
python -B scripts/product_live_setup.py launch --config <new-launch.json> -- <absolute-real-host-executable> <actual-isolated-profile-args>
```

Keep the DSH_HOME/profile isolated. The existing `--grant`, `--display`, `--session` are optional independently reviewed T01/provider settings. Historical assets page exposes six actual read-only operations (QTL/marker interval genes, sequence, region, annotations, exact PMCID passage search). It uses the original resource-manager methods and original local permission/assembly gates, not a new inference system. Calls can be BLOCKED or DATA_GAP. No model tool exposes this API; real DSH signed auth required. Status lists declared dependencies (not proof of complete runtime coverage). The existing graph endpoints are enabled only after the graph rights and exact bytes pass. GUI acceptance is separate; raw structured result display is basic, not a replacement for the original research views.

## Real functional parity (not software inventory parity)

Use reviewed existing exact database paths with valid seals (frozen native P7 or registered local build), and actual scientific IDs chosen from the source database. `manifests/full_asset_probes.template.json` is a placeholder example; replace IDs, coordinates and queries with actual known source IDs. Save private probes outside code. Run:

```powershell
python -B scripts/full_asset.py compare --old <sealed-original-db> --new <workspace/historical.sqlite> --probes <reviewed-probes.json> --routes --out <new-private-parity.json>
```

Compares version/source/recipe/table hashes, recorded effective permissions, actual original read-only operation outputs, and optionally all 19 P7 route calls and all 14 decision gate calls. Matching blocked/gate-only outcomes are not execution PASS. The original P7 native route catalogue requires its native storage proof; a mutable build may be blocked, and this is a real migration gap. Physical path/time differences in old JATS metadata may cause strict resource hash differences; do not claim equal without separate verified semantic projection. The comparison omits only top-level physical integrity/DB fields from six direct query outputs. It is **not** a 151-feature full acceptance, nor a guarantee of scientific conclusions. Real GUI, original endpoints, procedure execution and real model tests remain necessary. No report from this command is automatically public.

## Release gate

No historical dataset in the public package. All original 151 feature IDs, 19 routes, 14 action declarations remain frozen. New adapter capabilities are separate and cannot be counted toward old acceptance. The included default REFPOP still must pass real data computation in the final package. Complete historical edition requires source-by-source actual redistribution clearance or independently lawful automated acquisition, reviewed graph rights, 1:1 runtime parity and a fresh Windows teacher install. Neither a local-only kit nor the FA software candidate meets that goal yet.
