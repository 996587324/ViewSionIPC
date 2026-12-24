param([Parameter(Mandatory)][int]$ApiProcessId, [switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot '../backend'
$python = Join-Path $PSScriptRoot '../.venv/Scripts/python.exe'
$probe = @'
import pathlib, sqlite3, sys, psutil
root = pathlib.Path(sys.argv[1]).resolve()
pid = int(sys.argv[2])
if not psutil.pid_exists(pid):
    print('changed')
    sys.exit()
api = psutil.Process(pid)
if pathlib.Path(api.cwd()).resolve() != root or not any(pathlib.Path(a).name == 'start_api.py' for a in api.cmdline()):
    print('changed')
    sys.exit()
with sqlite3.connect((root / 'state/platform.db').as_uri()+'?mode=ro',uri=True,timeout=15) as db:
    busy = db.execute("SELECT 1 FROM tasks WHERE status IN ('pending','running','pausing','cancelling') LIMIT 1").fetchone()
    sending = db.execute("SELECT 1 FROM inspection_uploads WHERE state='sending' LIMIT 1").fetchone()
    print('busy' if busy or sending else 'idle')
'@
function Get-VisionActivity {
    $state = $probe | & $python - $backend $ApiProcessId
    if ($LASTEXITCODE -ne 0) { throw 'Unable to check task status' }
    return $state
}
if ($CheckOnly) { Get-VisionActivity; return }
Write-Output "$(Get-Date -Format s) Waiting for tasks to finish"
$idleChecks = 0
while ($idleChecks -lt 2) {
    $state = Get-VisionActivity
    if ($state -eq 'changed') { Write-Output 'Original API exited. Skipping restart.'; return }
    if ($state -eq 'idle') { $idleChecks++ } else { $idleChecks = 0 }
    if ($idleChecks -lt 2) { Start-Sleep -Seconds 30 }
}
Write-Output "$(Get-Date -Format s) Restarting idle services"
& (Join-Path $PSScriptRoot 'start_backend.ps1') -Action restart
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Seconds 2
    try {
        $schema = Invoke-RestMethod http://127.0.0.1:8000/openapi.json -TimeoutSec 5
        $health = Invoke-RestMethod http://127.0.0.1:8000/health -TimeoutSec 5
        if ($schema.components.schemas.PSObject.Properties.Value.properties.scanner.enum -contains 'photo' -and $health.status -eq 'healthy') {
            Write-Output "$(Get-Date -Format s) API healthy. Photo scanning configuration loaded."
            return
        }
    } catch { continue }
}
throw 'Failed to verify updated API'
