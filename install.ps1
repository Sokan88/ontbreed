<#
OntBreeding v3.0.0-rc.1 - Windows one-click installer (DeepSeek Harness plugin).
Idempotent, resumable, logged. Every critical sub-process exit code is checked.
Never prints success if a critical step failed. Never writes a fake licence or bypasses
data rights. Does not touch your other DSH plugins/profiles. No developer path hardcoded.

Final status is printed as:  INSTALL_STATUS=<one of>
  INSTALL_PASS            environment + plugin registered + DB built + verified
  INSTALLED_NEED_DATA     plugin ok, DB built but some manual resources still missing
  HOST_NOT_REGISTERED     code/env ok but DSH profile registration failed
  DATA_BUILD_FAILED       database build or verify failed
  RESEARCH_NOT_READY      DB exists but core research tables incomplete
  FAIL                    a critical environment step failed (venv/pip/python)

Usage:
  powershell -ExecutionPolicy Bypass -File install.ps1
  powershell -ExecutionPolicy Bypass -File install.ps1 -Profile desktop -SkipData
  powershell -ExecutionPolicy Bypass -File install.ps1 -Minimal
#>
[CmdletBinding()]
param(
  [string]$Profile = 'desktop',
  [string]$Repo    = '',
  [string]$DataDir = '',
  [switch]$SkipData,
  [switch]$Minimal,
  [switch]$LegacyFullData
)
$ErrorActionPreference = 'Stop'
$log = $null
# Always emit a truthful machine-readable failure, including the actual source line.
trap {
  $failure = $_
  Write-Output ('INSTALL_STATUS=FAIL  (' + $failure.Exception.Message + ')')
  Write-Output ('INSTALL_ERROR_LOCATION=' + $failure.InvocationInfo.PositionMessage)
  if ($log -and (Test-Path -LiteralPath (Split-Path -Parent $log))) {
    try { Add-Content -LiteralPath $log -Value ('FAIL: ' + $failure.ToString() + ' ' + $failure.InvocationInfo.PositionMessage) -Encoding UTF8 } catch {}
  }
  exit 1
}
# Resolve the repository in the script body, not in a parameter default.
if ([string]::IsNullOrWhiteSpace($Repo)) { $Repo = $PSScriptRoot }
if ([string]::IsNullOrWhiteSpace($Repo)) {
  $scriptFile = $MyInvocation.MyCommand.Path
  if (-not [string]::IsNullOrWhiteSpace($scriptFile)) { $Repo = Split-Path -Parent $scriptFile }
}
if ([string]::IsNullOrWhiteSpace($Repo)) { throw 'Cannot resolve script directory; specify -Repo with the extracted repository path.' }
$Repo = (Resolve-Path -LiteralPath $Repo -ErrorAction Stop).ProviderPath
if (-not (Test-Path -LiteralPath (Join-Path $Repo 'package.json') -PathType Leaf)) { throw 'Invalid OntBreeding repository: package.json missing.' }
$log = Join-Path $Repo 'install.log'
function Log($m){ $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; Write-Host $line; Add-Content -Path $log -Value $line -Encoding UTF8 }
function Finish($status,$msg){ Log ("INSTALL_STATUS=$status  ($msg)"); Log "See install.log. DSH config and other plugins were NOT forcibly modified."; exit ($(if($status -eq 'INSTALL_PASS'){0}elseif($status -in @('INSTALLED_NEED_DATA','HOST_NOT_REGISTERED')){2}else{1})) }

Log "OntBreeding installer starting (repo=$Repo, profile=$Profile)"

# 1) Environment detection --------------------------------------------------
if (-not ($IsWindows -or $env:OS -eq 'Windows_NT')) { Log 'Not Windows'; Finish 'FAIL' 'non-Windows' }
Log ("Windows={0} arch={1} PS={2}" -f [System.Environment]::OSVersion.Version, $env:PROCESSOR_ARCHITECTURE, $PSVersionTable.PSVersion)
$userHome = $env:USERPROFILE
if ([string]::IsNullOrWhiteSpace($userHome)) { $userHome = [Environment]::GetFolderPath('UserProfile') }
if ([string]::IsNullOrWhiteSpace($env:DSH_HOME)) {
  if ([string]::IsNullOrWhiteSpace($userHome)) { throw 'Cannot resolve Windows user profile; set DSH_HOME or USERPROFILE.' }
  $dshHome = Join-Path $userHome '.dsh'
} else { $dshHome = $env:DSH_HOME }
$profDir = Join-Path (Join-Path $dshHome 'profiles') $Profile
$hostOk = Test-Path $profDir
if ($hostOk) { Log "DSH profile found: $profDir" } else { Log "WARN: DSH profile '$Profile' not found. Run DSH once or pass -Profile <name>; code install continues." }
$py = $null
foreach ($cand in @('py','python','python3')) { $c = Get-Command $cand -ErrorAction SilentlyContinue; if ($c) { $v = & $cand --version 2>&1; if ($LASTEXITCODE -eq 0) { $py = $cand; Log "Python: $cand -> $v"; break } } }
if (-not $py) { Finish 'FAIL' 'python not found (need 3.9+)' }
$pyver = (& $py -c "import sys;print('%d.%d'%sys.version_info[:2])")
if ([version]$pyver -lt [version]'3.10') { Finish 'FAIL' "python $pyver too old (need 3.10+, 3.12 recommended)" }
$drive = (Get-Item $Repo).PSDrive; $freeGB = [math]::Round($drive.Free / 1GB, 1)
Log "Free space on $($drive.Name) = $freeGB GB"
if ($freeGB -lt 2) { Log 'WARN: < 2 GB free; full DB build needs ~1.3 GB + DB. Use -Minimal.' }
try { $null = Invoke-WebRequest -UseBasicParsing -Method Head -Uri 'https://stringdb-downloads.org/' -TimeoutSec 8; Log 'Network: reachable (stringdb)' } catch { Log 'WARN: network check failed; auto-fetch may be blocked. You can place files manually.' }

# 2) Virtual environment + dependencies (exit codes checked) ----------------
$venv = Join-Path $Repo '.venv'; $vpy = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $vpy)) { Log "Creating venv at $venv"; & $py -m venv $venv; if ($LASTEXITCODE -ne 0 -or -not (Test-Path $vpy)) { Finish 'FAIL' 'venv creation failed' } }
Log 'Installing Python deps (openpyxl) ...'
& $vpy -m pip install --disable-pip-version-check --upgrade pip *> (Join-Path $Repo 'pip.log')
if ($LASTEXITCODE -ne 0) { Finish 'FAIL' 'pip upgrade failed (see pip.log)' }
& $vpy -m pip install --disable-pip-version-check -r (Join-Path $Repo 'requirements.txt') *>> (Join-Path $Repo 'pip.log')
if ($LASTEXITCODE -ne 0) { Finish 'FAIL' 'pip install failed (see pip.log)' }

# Default supported research pack: no private paths or manual dataset setup.
# Existing legacy ETL is retained below as explicit opt-in, never overwritten.
if (-not $SkipData -and -not $LegacyFullData -and -not $Minimal) {
  if (-not $hostOk) { Finish 'HOST_NOT_REGISTERED' 'Run DSH once, then rerun installer.' }
  if (-not [string]::IsNullOrWhiteSpace($DataDir)) { Finish 'FAIL' 'Default DataComplete uses its own versioned user directory; -DataDir is for -LegacyFullData/-Minimal only.' }
  Log 'Installing versioned public REFPOP default research data ...'
  $dcScript = Join-Path $Repo 'scripts\data_complete.py'
  $dc = Start-Process -FilePath $vpy -ArgumentList @('-B',('"' + $dcScript + '"'),'install') -WorkingDirectory $Repo -Wait -PassThru -NoNewWindow
  if ($dc.ExitCode -ne 0) { Finish 'DATA_BUILD_FAILED' 'Default pack not ready; see source/validation error. No fake data installed.' }
  # Do not relink an existing plugin to another tree without an explicit migration.
  $link = Join-Path (Join-Path $profDir 'node_modules') 'dsh-ontbreed-v2'
  $profPkg = Join-Path $profDir 'package.json'
  if (Test-Path $profPkg) {
    $pj = Get-Content -LiteralPath $profPkg -Raw | ConvertFrom-Json
    $prior = $pj.dependencies.'dsh-ontbreed-v2'
    $wanted = 'link:' + $Repo.Replace('\','/')
    if ($prior -and $prior -ne $wanted) { Finish 'HOST_NOT_REGISTERED' 'Existing plugin registration differs; select an isolated profile or migrate explicitly.' }
    if ((Test-Path -LiteralPath $link) -and -not $prior) { Finish 'HOST_NOT_REGISTERED' 'Existing plugin directory has no matching registration; use isolated profile.' }
  }
  & $vpy -B (Join-Path $Repo 'scripts\link_plugin.py') --repo $Repo --profile $Profile --with-cordis-patch
  if ($LASTEXITCODE -ne 0) { Finish 'HOST_NOT_REGISTERED' 'Profile registration failed.' }
  # One-click ready means at least one verified dataset AND a real deterministic task probe.
  $psasScript = Join-Path $Repo 'scripts\psas.py'
  $gate = Start-Process -FilePath $vpy -ArgumentList @('-B',('"' + $psasScript + '"'),'record-default') -WorkingDirectory $Repo -Wait -PassThru -NoNewWindow
  if ($gate.ExitCode -ne 0) { Finish 'RESEARCH_NOT_READY' 'Default research execution or persistent asset registration failed.' }
  Finish 'INSTALL_PASS' 'REFPOP_PHENO_GENOTYPE_ENVIRONMENT_TASK_READY; restart DSH and open Default Research. Host GUI/provider still require acceptance; other data optional.'
}

# 3) Data: fetch auto sources, report manual gaps, build DB (resumable) -----
if ([string]::IsNullOrWhiteSpace($DataDir)) {
  $base = $env:LOCALAPPDATA
  if ([string]::IsNullOrWhiteSpace($base)) { $base = [Environment]::GetFolderPath('LocalApplicationData') }
  if ([string]::IsNullOrWhiteSpace($base)) { $base = $userHome }
  if ([string]::IsNullOrWhiteSpace($base)) { throw 'Cannot resolve data directory; specify -DataDir.' }
  $DataDir = Join-Path $base 'OntBreeding'
}
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$env:ONTBREED_DB  = Join-Path $DataDir 'ontbreed.sqlite'
$env:ONTBREED_RAW = Join-Path $Repo 'assets\raw'
$db = $env:ONTBREED_DB; $seal = "$db.rc29_local_only.json"
Log "ONTBREED_DB=$db"

$needBuild = (-not (Test-Path $db)) -or ((Get-Item $db -ErrorAction SilentlyContinue).Length -lt 1MB) -or (-not (Test-Path $seal))
if ($SkipData) { Log 'SkipData: database not built. Use doctor.ps1 / resource_manager for lawful resources.' }
else {
  Log 'bootstrap: fetching auto sources ...'; & $vpy (Join-Path $Repo 'scripts\bootstrap.py') fetch; $rcFetch = $LASTEXITCODE
  if ($rcFetch -ne 0) { Log 'WARN: bootstrap fetch returned non-zero (network/source). Continuing; place files manually if needed.' }
  & $vpy (Join-Path $Repo 'scripts\bootstrap.py') check | Out-Host
  if ($needBuild) {
    Log 'Building database (this can take 20-40 min) ...'
    & $vpy (Join-Path $Repo 'build_engine.py'); if ($LASTEXITCODE -ne 0) { Finish 'DATA_BUILD_FAILED' 'build_engine.py failed' }
    & $vpy (Join-Path $Repo 'build_gene_annot.py'); if ($LASTEXITCODE -ne 0) { Finish 'DATA_BUILD_FAILED' 'build_gene_annot.py failed' }
    $loaders = if ($Minimal) { @('load_interpro','load_co370','load_orthologs','load_phenotype','load_niab_pheno_pedigree','load_literature') } else { @('load_interpro','load_kegg','load_co370','load_orthologs','load_ortholog_annotation_transfer','load_ppi','load_phenotype','load_genotype','load_niab_pheno_pedigree','load_expression','load_expression_gse','load_literature','load_literature_expand','load_literature_abstract','load_literature_fulltext') }
    $loaderFail = 0
    foreach ($s in $loaders) { & $vpy (Join-Path $Repo "etl\$s.py"); if ($LASTEXITCODE -ne 0) { $loaderFail++; Log "WARN: loader $s skipped (missing manual source; bootstrap check lists it). No fabricated data." } }
    if (Test-Path (Join-Path $Repo 'scripts\verify_db.py')) { & $vpy (Join-Path $Repo 'scripts\verify_db.py'); if ($LASTEXITCODE -ne 0) { Finish 'DATA_BUILD_FAILED' 'verify_db.py failed (DB built but reference counts differ; may need manual sources)' } }
    # write the local build seal (proof this DB was built here; research tasks accept it)
    $h = (Get-FileHash $db -Algorithm SHA256).Hash.ToLower()
    $sealObj = [ordered]@{ status='LOCAL_BUILD_LOCAL_ONLY'; sha256=$h; size=(Get-Item $db).Length; built_by='ontbreed-installer'; host_cutover_approved=$false; loader_failures=$loaderFail; created_at=(Get-Date -Format o) }
    [IO.File]::WriteAllText($seal, ($sealObj | ConvertTo-Json), (New-Object System.Text.UTF8Encoding($false)))
    Log "Wrote local build seal: $seal ($loaderFail loader(s) skipped)"
    if ($loaderFail -gt 0) { $needData = $true }
  } else {
    try { $sealInfo = Get-Content $seal -Raw | ConvertFrom-Json; $actualHash = (Get-FileHash $db -Algorithm SHA256).Hash.ToLower() }
    catch { Finish 'DATA_BUILD_FAILED' 'existing DB/seal unreadable' }
    if ($sealInfo.sha256 -ne $actualHash -or $sealInfo.host_cutover_approved -ne $false) { Finish 'DATA_BUILD_FAILED' 'existing database seal mismatch; do not re-pin' }
    if ($sealInfo.loader_failures -gt 0) { Finish 'INSTALLED_NEED_DATA' 'existing database has missing loaders; use resource manager or new staging DataDir' }
    Log 'Database existing seal matches bytes; self-check still required.'
  }
}

# 4) Register the plugin into the DSH profile (exit code checked) -----------
if ($hostOk) {
  Log "Registering plugin into profile '$Profile' ..."
  & $vpy (Join-Path $Repo 'scripts\link_plugin.py') --repo $Repo --profile $Profile
  if ($LASTEXITCODE -ne 0) { Finish 'HOST_NOT_REGISTERED' 'link_plugin.py failed' }
} else { Log 'No DSH profile; plugin code installed but not registered.' }

# 5) Self-check -------------------------------------------------------------
$check = Join-Path $Repo 'scripts\clean_install_check.py'
if (-not (Test-Path $check)) { Finish 'FAIL' 'required clean-install check missing' }
$checkProc = Start-Process -FilePath $vpy -ArgumentList @(('"' + $check + '"')) -WorkingDirectory $Repo -Wait -PassThru -NoNewWindow
$rcCheck = $checkProc.ExitCode
Log "clean_install_check exit=$rcCheck"
if ($rcCheck -notin @(0,2)) { Finish 'FAIL' "clean-install check failed: $rcCheck" }
if (-not $hostOk) { Finish 'HOST_NOT_REGISTERED' 'DSH profile not found; code/venv only' }

# Resolve final honest status
if ($SkipData -or $rcCheck -eq 2) { Finish 'INSTALLED_NEED_DATA' 'plugin installed; data not verified/initialized' }
if ($needBuild) {
  if ($loaderFail -gt 0) { Finish 'INSTALLED_NEED_DATA' "$loaderFail manual resource(s) not loaded; run bootstrap place + re-run install" }
  else { Finish 'INSTALL_PASS' 'plugin + DB built + verified' }
} else { Finish 'INSTALL_PASS' 'plugin ready (DB already present)' }
