param([ValidateSet("dev", "e2e")][string]$Environment = "dev")
$ErrorActionPreference = "Stop"
$backendRoot = $PSScriptRoot
$previousSettingsFile = $env:APP_SETTINGS_FILE
$repoRoot = Split-Path -Parent $backendRoot
$names = @("APP_ENV","APP_NAME","DATABASE_URL","DATABASE_MIGRATION_ROLE","DB_POOL_SIZE","DB_MAX_OVERFLOW","DB_POOL_TIMEOUT_SECONDS","LOG_LEVEL","AUTH_JWT_SECRET","AUTH_JWT_ISSUER","AUTH_JWT_AUDIENCE","AUTH_ACCESS_TOKEN_TTL_MINUTES","AUTH_REFRESH_TOKEN_TTL_DAYS","AUTH_COOKIE_SECURE","FILE_STORAGE_LOCAL_ROOT","FILE_DELETED_RETENTION_DAYS","AI_SECRET_ENCRYPTION_KEY","AI_SECRET_ENCRYPTION_KEYRING","AI_SECRET_ENCRYPTION_KEY_VERSION","AI_WORKER_ID","AI_WORKER_POLL_INTERVAL_SECONDS","AI_WORKER_HEARTBEAT_INTERVAL_SECONDS","AI_WORKER_LEASE_SECONDS","AI_WORKER_MAX_ATTEMPTS","AI_OUTBOX_POLL_INTERVAL_SECONDS","AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS","AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS","AI_METRICS_TOKEN","LOCAL_E2E_ADMIN_PASSWORD","LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD","LOCAL_E2E_MIGRATOR_PASSWORD","DEEPSEEK_API_KEY","E2E_EMAIL","E2E_PASSWORD")
$previous = @{}
$locationPushed = $false
foreach ($name in $names) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
function Read-EnvFile([string]$Path) {
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $s = $line.Trim()
        if (-not $s -or $s.StartsWith("#") -or -not $s.Contains("=")) { continue }
        $p = $s.Split("=", 2)
        $values[$p[0].Trim()] = $p[1].Trim().Trim('"').Trim("'")
    }
    return $values
}
try {
    if ($Environment -eq "dev") {
        $settingsPath = Join-Path $backendRoot ".env.dev"
        if (-not (Test-Path -LiteralPath $settingsPath -PathType Leaf)) { throw "Missing backend/.env.dev." }
        $v = Read-EnvFile $settingsPath
        if (-not $v["DATABASE_URL"] -or $v["DATABASE_URL"] -notmatch "^postgresql\+asyncpg://gametest_dev:.+@[^/]+/gametest_ai(?:\?|$)") {
            throw "Dev DATABASE_URL must use gametest_dev against gametest_ai."
        }
    } else {
        $settingsPath = Join-Path $repoRoot ".env.local-e2e"
        if (-not (Test-Path -LiteralPath $settingsPath -PathType Leaf)) { throw "Missing root .env.local-e2e." }
        $v = Read-EnvFile $settingsPath
        foreach ($key in @("LOCAL_E2E_POSTGRES_DB","LOCAL_E2E_POSTGRES_USER","LOCAL_E2E_POSTGRES_PASSWORD")) { if (-not $v[$key]) { throw "Missing $key in .env.local-e2e." } }
        if ($v["LOCAL_E2E_POSTGRES_DB"] -ne "gametest_ai_e2e" -or $v["LOCAL_E2E_POSTGRES_USER"] -ne "gametest_e2e") {
            throw "E2E runtime must connect only as gametest_e2e to gametest_ai_e2e."
        }
        $port = if ($v["LOCAL_E2E_POSTGRES_PORT"]) { $v["LOCAL_E2E_POSTGRES_PORT"] } else { "55432" }
        $u = [Uri]::EscapeDataString($v["LOCAL_E2E_POSTGRES_USER"])
        $p = [Uri]::EscapeDataString($v["LOCAL_E2E_POSTGRES_PASSWORD"])
        $env:DATABASE_URL = "postgresql+asyncpg://" + $u + ":" + $p + "@127.0.0.1:" + $port + "/" + $v["LOCAL_E2E_POSTGRES_DB"]
        $env:FILE_STORAGE_LOCAL_ROOT = Join-Path $backendRoot "var/files/local-e2e"
    }
    $python = Join-Path $backendRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing backend virtualenv: $python" }
    foreach ($name in $names) { if ($Environment -eq "dev" -or ($name -ne "DATABASE_URL" -and $name -ne "FILE_STORAGE_LOCAL_ROOT")) { [Environment]::SetEnvironmentVariable($name, $null, "Process") } }
    # Uvicorn imports app.* relative to the backend project root.
    # The launcher may be invoked from the repository root or any other directory.
    Push-Location -LiteralPath $backendRoot
    $locationPushed = $true
    $env:APP_SETTINGS_FILE = $settingsPath
    if ($Environment -eq "e2e") { $env:DATABASE_URL = "postgresql+asyncpg://" + $u + ":" + $p + "@127.0.0.1:" + $port + "/" + $v["LOCAL_E2E_POSTGRES_DB"]; New-Item -ItemType Directory -Force -Path $env:FILE_STORAGE_LOCAL_ROOT | Out-Null }
    $logDir = Join-Path $backendRoot "var/logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $logFile = Join-Path $logDir "$Environment-api.log"
    Write-Host "Starting $Environment api; API endpoint is fixed at http://127.0.0.1:8000; log: $logFile"
    # Windows PowerShell 5.1 can promote native stderr records to terminating
    # PowerShell errors when ErrorActionPreference is Stop. Keep the native
    # process output flowing through Tee-Object so the complete traceback is logged.
    $previousPipelineErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 2>&1 | Tee-Object -FilePath $logFile
        $processExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousPipelineErrorActionPreference
    }
    if ($processExitCode -ne 0) { throw "$Environment api exited with code $processExitCode." }
} finally {
    if ($locationPushed) { Pop-Location }
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $previous[$name], "Process") }
    if ($null -eq $previousSettingsFile) { Remove-Item Env:APP_SETTINGS_FILE -ErrorAction SilentlyContinue } else { $env:APP_SETTINGS_FILE = $previousSettingsFile }
}
