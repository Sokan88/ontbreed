<#
OntBreeding v3.0 - environment doctor / diagnostics.
Read-only. Prints PASS / WARN / FAIL for each check and an overall verdict.
Never modifies your DSH config, databases or data rights.

Usage: powershell -ExecutionPolicy Bypass -File doctor.ps1 [-Profile desktop]
#>
[CmdletBinding()]
param([string]$Profile = 'desktop', [string]$Repo = '')
# Resolve the repository in the script body, not in a parameter default.
if ([string]::IsNullOrWhiteSpace($Repo)) { $Repo = $PSScriptRoot }
if ([string]::IsNullOrWhiteSpace($Repo)) {
  $scriptFile = $MyInvocation.MyCommand.Path
  if (-not [string]::IsNullOrWhiteSpace($scriptFile)) { $Repo = Split-Path -Parent $scriptFile }
}
if ([string]::IsNullOrWhiteSpace($Repo)) { throw 'Cannot resolve script directory; specify -Repo with the extracted repository path.' }
$Repo = (Resolve-Path -LiteralPath $Repo -ErrorAction Stop).ProviderPath
if (-not (Test-Path -LiteralPath (Join-Path $Repo 'package.json') -PathType Leaf)) { throw 'Invalid OntBreeding repository: package.json missing.' }
$script:results = @()
function Res($name,$status,$detail){ $script:results += [pscustomobject]@{Check=$name;Status=$status;Detail=$detail} }

# Windows / arch
try {
  if ($IsWindows -or $env:OS -eq 'Windows_NT') { Res 'Windows' 'PASS' ("{0} {1}" -f [System.Environment]::OSVersion.Version, $env:PROCESSOR_ARCHITECTURE) }
  else { Res 'Windows' 'WARN' 'not Windows' }
} catch { Res 'Windows' 'WARN' $_.Exception.Message }

# DSH presence + profile
$userHome = $env:USERPROFILE
if ([string]::IsNullOrWhiteSpace($userHome)) { $userHome = [Environment]::GetFolderPath('UserProfile') }
if ([string]::IsNullOrWhiteSpace($env:DSH_HOME)) {
  if ([string]::IsNullOrWhiteSpace($userHome)) { throw 'Cannot resolve Windows user profile; set DSH_HOME or USERPROFILE.' }
  $dshHome = Join-Path $userHome '.dsh'
} else { $dshHome = $env:DSH_HOME }
$profDir = Join-Path (Join-Path $dshHome 'profiles') $Profile
if (Test-Path $profDir) { Res 'DSH profile' 'PASS' $profDir } else { Res 'DSH profile' 'WARN' "not found: $profDir (run DSH once or -Profile <name>)" }

# Python
$py=$null
foreach($c in @('py','python','python3')){ $g=Get-Command $c -ErrorAction SilentlyContinue; if($g){ try{ $v=& $c --version 2>&1; if($LASTEXITCODE -eq 0){$py=$c;break} }catch{} } }
if($py){ $pv=(& $py -c "import sys;print('%d.%d'%sys.version_info[:2])"); if([version]$pv -ge [version]'3.9'){ Res 'Python' 'PASS' "$py $pv" } else { Res 'Python' 'FAIL' "$py $pv less than 3.9" } }
else { Res 'Python' 'FAIL' 'not found on PATH' }

# venv + openpyxl
$vpy=Join-Path $Repo '.venv\Scripts\python.exe'
if(Test-Path $vpy){ Res 'venv' 'PASS' $vpy; & $vpy -c "import openpyxl" 2>$null; if($LASTEXITCODE -eq 0){ Res 'openpyxl' 'PASS' 'installed' } else { Res 'openpyxl' 'WARN' 'run install.ps1 (pip -r requirements.txt)' } }
else { Res 'venv' 'WARN' 'not created; run install.ps1' }

# Disk
try { $d=(Get-Item $Repo).PSDrive; $f=[math]::Round($d.Free/1GB,1); if($f -ge 2){Res 'Disk' 'PASS' "$f GB free"} else {Res 'Disk' 'WARN' "$f GB free (less than 2)"} } catch { Res 'Disk' 'WARN' 'unknown' }

# Network (informational)
try { $null=Invoke-WebRequest -UseBasicParsing -Method Head -Uri 'https://stringdb-downloads.org/' -TimeoutSec 8; Res 'Network' 'PASS' 'stringdb reachable' } catch { Res 'Network' 'WARN' 'stringdb unreachable (auto-fetch may fail; place files manually)' }

# Database + verify
$base = $env:LOCALAPPDATA
if ([string]::IsNullOrWhiteSpace($base)) { $base = [Environment]::GetFolderPath('LocalApplicationData') }
if ([string]::IsNullOrWhiteSpace($base)) { $base = $userHome }
if ([string]::IsNullOrWhiteSpace($base)) { throw 'Cannot resolve Windows data directory.' }
$db = if ($env:ONTBREED_DB) { $env:ONTBREED_DB } else { Join-Path (Join-Path $base 'OntBreeding') 'ontbreed.sqlite' }
if(Test-Path $db){
  $mb=[math]::Round((Get-Item $db).Length/1MB,1); Res 'Database' 'PASS' "$db ($mb MB)"
  $vv=Join-Path $Repo 'scripts\verify_db.py'
  if((Test-Path $vv) -and (Test-Path $vpy)){ & $vpy $vv *> $null; if($LASTEXITCODE -eq 0){Res 'DB verify' 'PASS' 'reference counts OK'} else {Res 'DB verify' 'WARN' 'counts differ / partial build (see bootstrap check)'} }
}
else { Res 'Database' 'WARN' "none at $db - run install.ps1 or install lawful resources (resource_manager)" }

# Default real-research readiness is independent of the legacy full DB.
$dc = Join-Path $Repo 'scripts\data_complete.py'
if ((Test-Path $vpy) -and (Test-Path $dc)) {
  try {
    $out = & $vpy -B $dc status
    $dcCode = $LASTEXITCODE
    $d = $out | ConvertFrom-Json
    if ($dcCode -eq 0 -and $d.status -eq 'DEFAULT_DATA_READY') { Res 'Default REFPOP' 'PASS' ("verified source + registry: " + $d.rows + ' rows; use accept for computation gate') }
    else { Res 'Default REFPOP' 'WARN' 'not ready; run normal install (not -SkipData)' }
  } catch { Res 'Default REFPOP' 'WARN' 'status unavailable; inspect install log' }
}

# Plugin linked into profile
$link = Join-Path (Join-Path $profDir 'node_modules') 'dsh-ontbreed-v2'
if(Test-Path $link){ Res 'Plugin link' 'PASS' $link } else { Res 'Plugin link' 'WARN' 'not linked; run install.ps1 or plugin_manager install_bundle' }

$script:results | Format-Table -AutoSize
$fail = @($script:results | Where-Object Status -eq 'FAIL').Count
$warn = @($script:results | Where-Object Status -eq 'WARN').Count
Write-Host ""
if($fail -gt 0){ Write-Host "VERDICT: FAIL ($fail failures, $warn warnings) - fix FAILs above."; exit 1 }
elseif($warn -gt 0){ Write-Host "VERDICT: OK with $warn warning(s) - optional data/network gaps are normal and reported honestly."; exit 0 }
else { Write-Host "VERDICT: PASS - all checks green."; exit 0 }
