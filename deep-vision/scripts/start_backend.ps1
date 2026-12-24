param(
    [string]$Python,
    [string]$PlatformSqlSettings,
    [ValidateSet('start', 'stop', 'restart')]
    [string]$Action = 'start'
)

$ErrorActionPreference = 'Stop'
$backendDirectory = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../backend'))
$stateDirectory = Join-Path $backendDirectory 'state'
New-Item -ItemType Directory -Path $stateDirectory -Force | Out-Null
if (!$Python) {
    $virtualPython = Join-Path $PSScriptRoot '../.venv/Scripts/python.exe'
    $Python = if (Test-Path -LiteralPath $virtualPython) { (Resolve-Path -LiteralPath $virtualPython).Path } else { 'python' }
}
$pythonExecutable = (Get-Command $Python).Source

# 视觉平台使用自己的账号数据库，不加载 calmadmin SQL/JWT 凭据。
if ($PlatformSqlSettings) {
    Write-Warning 'PlatformSqlSettings 已停用：视觉平台现在使用独立登录。'
}

# Scope process discovery to this project's working directory.
$probe = @'
import json, pathlib, psutil, sqlite3, sys
root = pathlib.Path(sys.argv[1]).resolve()
found = {'api': [], 'worker': [], 'children': [], 'active_tasks': 0}
for process in psutil.process_iter(['pid', 'name', 'cmdline']):
    try:
        if 'python' not in (process.info['name'] or '').lower() or pathlib.Path(process.cwd()).resolve() != root:
            continue
        arguments = [pathlib.Path(arg).name for arg in process.info['cmdline'] or []]
        if 'start_api.py' in arguments:
            found['api'].append(process.pid)
            found['children'].extend(child.pid for child in process.children(recursive=True))
        if 'compute_worker.py' in arguments or 'start_training_worker.py' in arguments:
            found['worker'].append(process.pid)
            found['children'].extend(child.pid for child in process.children(recursive=True))
    except (psutil.Error, OSError):
        continue
database = root / 'state/platform.db'
if database.is_file():
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='tasks'").fetchone():
            found['active_tasks'] = db.execute(
                "SELECT COUNT(*) FROM tasks WHERE status IN ('running','pausing','cancelling')").fetchone()[0]
print(json.dumps(found))
'@
$running = $probe | & $pythonExecutable - $backendDirectory | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw '无法检查已有服务，请确认已安装后端依赖。' }

if ($Action -ne 'start') {
    if ($running.active_tasks -gt 0) {
        throw '存在正在运行或取消中的任务。请先在网页停止任务，再执行停止或重启。'
    }
    $targetIds = @(@($running.children) + @($running.api) + @($running.worker) |
        Where-Object { $_ -gt 0 } | Select-Object -Unique)
    $targets = @(foreach ($processId in $targetIds) {
        Get-Process -Id $processId -ErrorAction SilentlyContinue
    })
    try {
        foreach ($process in $targets) {
            if (!$process.HasExited) {
                try {
                    Stop-Process -InputObject $process -Force -ErrorAction Stop
                } catch {
                    if (!$process.HasExited) { throw }
                }
            }
        }
        foreach ($process in $targets) {
            # Windows can retain a terminated PID while another process holds its handle.
            # Check the original process handle instead of querying that PID again.
            if (!$process.WaitForExit(15000)) {
                throw "视觉服务进程 $($process.Id) 仍在退出，停止失败。请检查该进程的设备或驱动占用。"
            }
        }
    } finally {
        foreach ($process in $targets) { $process.Dispose() }
    }
    Write-Host '视觉 API 与计算进程已停止。'
    if ($Action -eq 'stop') { return }
    $running.api = @()
    $running.worker = @()
}

$env:PYTHONUTF8 = '1'
$env:YOLO_AUTOINSTALL = 'false'
$env:DATABASE_PATH = Join-Path $stateDirectory 'platform.db'
foreach ($service in @(
    @{ Key = 'worker'; Script = 'compute_worker.py'; Log = 'compute-worker' },
    @{ Key = 'api'; Script = 'start_api.py'; Log = 'api' }
)) {
    $existing = @($running.($service.Key))
    if ($existing.Count -gt 0) {
        Write-Host "$($service.Key) 已运行，进程：$($existing -join ', ')"
        continue
    }
    $arguments = '"{0}"' -f (Join-Path $backendDirectory $service.Script)
    $identitySecrets = @{}
    if ($service.Key -eq 'worker') {
        foreach ($name in @('VISION_PLATFORM_SQL_PASSWORD','VISION_PLATFORM_JWT_KEY')) {
            $identitySecrets[$name] = [Environment]::GetEnvironmentVariable($name)
            [Environment]::SetEnvironmentVariable($name, $null)
        }
    }
    try {
        $process = Start-Process -FilePath $pythonExecutable -ArgumentList $arguments `
            -WorkingDirectory $backendDirectory -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $stateDirectory ($service.Log + '.stdout.log')) `
            -RedirectStandardError (Join-Path $stateDirectory ($service.Log + '.stderr.log'))
    } finally {
        foreach ($name in $identitySecrets.Keys) {
            [Environment]::SetEnvironmentVariable($name, $identitySecrets[$name])
        }
    }
    Write-Host "$($service.Key) 已启动，进程：$($process.Id)"
}
Write-Host 'Swagger: http://localhost:8000/docs'
Write-Host 'Web 代理入口: http://localhost:3009/vision-api/docs'
Write-Host "日志目录: $stateDirectory"
