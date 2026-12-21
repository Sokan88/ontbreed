> Data-Complete candidate: normal install now targets the independent REFPOP default task. See [DATA_COMPLETE.md](DATA_COMPLETE.md). The legacy/manual research asset setup below remains optional and does not establish default product readiness.

# Product-LIVE — local installation and research operation

**Software integration candidate, not a scientific release.** Base: RC1-R2 Git commit `09f8fba1641e273cac63ae34440d8f50d606dd62`. No new model, no production profile change, no embedded third-party data. The existing 19 research routes, 14 Actions, 3 Procedures, permissions, historical assets and frozen scientific evaluation are unchanged. The historical audit panel is labeled as such.

## 1. Isolate installation

Create an independently registered DSH profile and keep its actual host launcher. Use the real installed host's documented/forked profile mechanism; do not guess API or copy old tokens. On the new candidate source, run `install.ps1 -SkipData -Profile <existing-isolated-profile> -Repo <candidate-dir>`; `INSTALLED_NEED_DATA` (exit 2) is expected if registered but no data; `HOST_NOT_REGISTERED` is **not** a live pass. Use the venv interpreter (`.venv/Scripts/python.exe`) in the commands below, from the candidate directory. Never select the formal workbench. `doctor.ps1` checks setup, not scientific readiness.

## 2. Recover original graphs, not a replacement

Original archive identity verified from the owner's prior complete graph archive: `OntBreeding_育种目标驱动多尺度科学图谱_完整包.zip` contains `OntBreeding/legacy/graph.json`, `OntBreeding/breeding_graph.json`, `OntBreeding/legacy/passages.json`. Tree 733 nodes / 1522 edges, mechanism 280 / 378 / 19 routes, passages 13094. Their exact SHA256 values are in `product-live/graph_display.template.json`. This patch does NOT ship these bytes. Use an independently lawful copy; teacher-specific rights are not inherited from developer rights. Missing rights/bytes remain BLOCKED, never generated.

Copy the disabled graph template to a private path **outside the repo**. Only after source-specific review, set approval fields and enable exactly the authorized assets; remove entries not approved. Run:

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py import-graphs --source <authorized-archive-or-folder> --authorization <reviewed-graph-display-record> --out <new-private-graph-dir>
.\.venv\Scripts\python.exe scripts/product_live_setup.py graph-status --root <new-private-graph-dir>
```

The import copies only hash-matched selected assets, never extracts arbitrary ZIP paths. The existing 7R runtime still checks display rights, bytes and schema on every load. It remains local-only. Missing passages do not become fabricated articles. Do not put these archives in GitHub or in a shared model workspace.

## 3. Actual scientific resources

Use existing bootstrap for the limited public auto-fetch sources, into an external data root:

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py fetch-public --raw <external-raw-dir>
```

This command invokes real `bootstrap.py fetch` and `check`. It does not grant licensing or initialize all data. GDR, Genesys, expression and publication workbooks may require the official portal, login or review; the existing bootstrap prints official acquisition instructions. Read the actual pinned data recipes. Do not substitute newer files without an independent scientific recipe migration.

If legally obtained files are scattered in Downloads, assemble the exact frozen phenotype, expression or genotype directory:

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py collect-bundle --resource phenotype_apple_bundle --search <authorized-download-dir> --out <new-phenotype-source-dir>
```

Duplicate names, altered/missing files, or a nonmatching directory hash fail closed. This is not license approval. When an original tree has non-flat paths, use the original exact directory instead. For database installation, prepare a private plan from `product-live/resource_plan.template.json`. List actual recipe resource IDs in dependency order, exact source paths, individually reviewed license record paths and their SHA256. Include `gdr_publication_genotype_bundle` only when its actual 6B permissions and five workbook identities are satisfied. `build-db` calls the original Resource Manager's real parser, validations, license/6B gate, registry integrity check and existing LOCAL_BUILD seal validator. It does not treat legacy ETL tables as approved resources.

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py build-db --plan <reviewed-private-plan> --out <new-private-db-dir>
```

A successful build seals only the selected registered resources. A partial failure leaves an unsealed staging directory. Do not overwrite an existing DB or repin it. The T01 worker still checks its exact phenotype source plus authorization and, if genotype lookup was approved, the distinct local genotype DB. For optional full public/general host query DB, include only resources whose recorded local display **and model transfer** permissions are ALLOW. This is deliberately conservative: the ordinary Agent's generic tools are not a permission sandbox. Do not mount the restricted local task DB as the general host DB.

## 4. Prepare actual local runtime environment

Copy disabled templates into a private directory. Never set true by automation merely to pass a test.

- `local_dispatch.template.json`: original grant, exact phenotype source, license file+SHA256, separate output directory, optional genotype DB and authorization. A reviewed user-local invocation decision is required. Preserve `OPERATOR_PRIVATE_FILE_ONLY`, service/redistribution/model transfer DENY.
- `local_display.template.json`: **additional** review explicitly allowing the authenticated local operator to view candidate names/values, scopes and results through the original local UI. It binds the exact invocation grant hash and expiry; it does not permit external model transfer, service or redistribution. If source terms don't allow this local UI destination, leave disabled and use original private-file workflow. This is not automatically approved by the original invocation grant. The separate display policy applies to both phenotype and optional genotype projections. Review actual terms for both before enabling.
- `public_session.template.json`: existing session policy; complete only after real scoped preset, provider, actual schema digest and context isolation review. Set `allowed_tools` exactly `["ont_public_literature_search"]`. No shell, workspace, memory, filesystem, other MCP, private data or derivative release. The existing R1 public component already installs native restrict/guard. Mount only inside the actual agent preset (not globally); actual `createSession{agentPreset}` / scope registration depends on installed DSH. Use the existing signed `hybrid-session-inspect-v2` request to inspect the live schema; schema list alone does not prove guard or prompt-context isolation. Validate a harmless forbidden canary using actual runtime dispatch, not a mock. Do not claim guard pass until executed.

Prepare a private launch config, choosing a fresh nonexistent general DB path if no approved general DB yet:

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py prepare --python <absolute-venv-python.exe> --host-db <separate-general-db-path> --raw <external-raw-dir> --graphs <approved-graph-dir> --grant <reviewed-local-grant> --display <reviewed-local-display> --session <reviewed-live-session-policy> --out <new-private-launch.json>
```

All optional flags may be omitted when blocked; status records their absence. No model or host execution is claimed. An existing general DB is accepted only if the actual registry and all model/display permissions verify. Launch the **actual isolated DSH process** with that environment, not an arbitrary old process (single-instance forwarding may silently select old host). The command after `--` is supplied by the local operator based on their actual working DSH launch mechanism, with an absolute executable and its real profile arguments:

```powershell
.\.venv\Scripts\python.exe scripts/product_live_setup.py launch --config <private-launch.json> -- <actual-host-executable> <actual-profile-arguments>
```

The wrapper removes inherited ONTBREED_* settings, applies explicit reviewed local settings, rechecks configuration hashes, uses no shell and does not create a new Agent. If starting an already-running host, the new environment may not propagate; verify a new isolated process/port and `/health` before testing. Never share config bodies, keys, session IDs or capability tokens. The generic host is trusted only as the user's local operator surface; do not enable private result display in a profile with unreviewed computer/browser/filesystem access or private context ingestion.

## 5. Real research UI

Open the actual plugin -> 科学研究 -> 本地科研任务 T01 (or 混合科研：公开方法优先). Click `读取真实表型范围`; backend runs the original gated parser and `run_local(scope=None)`. Select actual scope, direction, literal threshold (no default scientific cutoff), and optional authorized genotype check, adopt and review task, execute. The original worker computes real results. On completion, `打开本次实际结果` reads the exact successful current-host job. No arbitrary file path or historic job ID is accepted. The result endpoint requires signed local authentication, exact request, loopback, same-origin/custom headers, separate pinned local display approval, current source and grant revalidation, report checksum, and genotype DB validity when applicable. Only the bounded projection is returned; no generic export or Agent tool is registered. The checksum detects accidental changes, not a malicious OS owner able to alter both private files. The UI displays persisted execution output, not a new calculation; to recalculate, change input and execute again. Old pre-patch reports remain private files; after restart, current-host job list is intentionally empty. No data fallback or random values. Unreviewed source identity, biological meaning, effect and parent suitability remain UNKNOWN. Public citations are metadata matches, not semantic scientific evidence.

## 6. Product-LIVE acceptance (real Windows/DSH/provider)

1. Fresh profile from GitHub base + patch, full restart, actual registered plugin and venv. Record whether host mounted; `HOST_NOT_REGISTERED` never counts.
2. Exact graph import and actual page loads; report tree/graph counts, source rights, missing assets. No screenshots alone.
3. Actual source download/registration/build with real data, record verified resources and missing dependencies. T01 source and genotype gates exercised on the actual teacher/new-user environment.
4. T01 choose a real new source scope and threshold, compute twice with changed conditions. Compare actual UI with private file receipt, candidate labels and counts; revoke display config/hash and confirm fresh reads fail; unauthorized HTTP denied. Confirm no report body reached the provider. Do not export private labels, values or full reports in handoff.
5. Real dedicated public preset, live forbidden canary (exec=0), real provider calls Europe PMC, citation matches, legitimate local computation and decision. For peach SSC 14.5/23.2 only when exact prior scope exists; these are reproduction cases, not universal biological cutoffs. Do not force model to select a particular action; report actual behavior. No simulated proposal in live acceptance. Real model, actual native preset isolation and broad scientific tasks remain NOT_TESTED until this gate.
6. Preserve the 5 existing CI checks and new software regression. Actual DSH launch, source rights, data completeness, scientific semantic evidence and frozen S8 are separately assessed. If an operation is blocked, report the blocker, not a mock substitute. Do not auto-push or overwrite formal release.
