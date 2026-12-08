$ErrorActionPreference = "Stop"
$previousSettingsFile = $env:APP_SETTINGS_FILE
$settingsVariableNames = @(
    "APP_ENV",
    "APP_NAME",
    "DATABASE_URL",
    "DATABASE_MIGRATION_ROLE",
    "DB_POOL_SIZE",
    "DB_MAX_OVERFLOW",
    "DB_POOL_TIMEOUT_SECONDS",
    "LOG_LEVEL",
    "AUTH_JWT_SECRET",
    "AUTH_JWT_ISSUER",
    "AUTH_JWT_AUDIENCE",
    "AUTH_ACCESS_TOKEN_TTL_MINUTES",
    "AUTH_REFRESH_TOKEN_TTL_DAYS",
    "AUTH_COOKIE_SECURE",
    "FILE_STORAGE_LOCAL_ROOT",
    "FILE_DELETED_RETENTION_DAYS",
    "AI_SECRET_ENCRYPTION_KEY",
    "AI_SECRET_ENCRYPTION_KEYRING",
    "AI_SECRET_ENCRYPTION_KEY_VERSION",
    "AI_WORKER_ID",
    "AI_WORKER_POLL_INTERVAL_SECONDS",
    "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
    "AI_WORKER_LEASE_SECONDS",
    "AI_WORKER_MAX_ATTEMPTS",
    "AI_OUTBOX_POLL_INTERVAL_SECONDS",
    "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS",
    "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS",
    "AI_METRICS_TOKEN"
)
$previousSettingsVariables = @{}
foreach ($name in $settingsVariableNames) {
    $previousSettingsVariables[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $settingsPath = Join-Path $PSScriptRoot ".env.dev"
    if (-not (Test-Path -LiteralPath $settingsPath -PathType Leaf)) {
        throw "Missing backend/.env.dev. Copy .env.dev.example and fill local Dev secrets first."
    }
    if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe" -PathType Leaf)) {
        throw "Missing backend virtual environment at .venv\Scripts\python.exe."
    }

    # Pydantic gives process environment variables precedence over the selected
    # file. Remove inherited backend settings for this child process so a stale
    # PowerShell variable cannot silently redirect Dev to Test or E2E.
    foreach ($name in $settingsVariableNames) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }

    $env:APP_SETTINGS_FILE = $settingsPath
    & ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    if ($LASTEXITCODE -ne 0) {
        throw "Dev API exited with code $LASTEXITCODE."
    }
}
finally {
    foreach ($name in $settingsVariableNames) {
        [Environment]::SetEnvironmentVariable($name, $previousSettingsVariables[$name], "Process")
    }
    if ($null -eq $previousSettingsFile) {
        Remove-Item Env:APP_SETTINGS_FILE -ErrorAction SilentlyContinue
    }
    else {
        $env:APP_SETTINGS_FILE = $previousSettingsFile
    }
    Pop-Location
}
