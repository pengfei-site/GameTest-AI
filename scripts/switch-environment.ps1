[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("dev", "e2e")]
    [string]$Environment,
    [switch]$StopOnly
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot "backend"
$composeFile = Join-Path $repoRoot "docker-compose.local-e2e.yml"
$e2eEnvFile = Join-Path $repoRoot ".env.local-e2e"
$devEnvFile = Join-Path $backendRoot ".env.dev"
$composeArguments = @()
$legacyComposeArguments = @()
$composeProjectName = "gametest-ai-local"
$legacyComposeProjectName = "gametest-ai-local-e2e"
$runtimeTransitionStarted = $false

$composeVariableNames = @(
    "APP_ENV", "APP_NAME", "DATABASE_URL", "DATABASE_MIGRATION_ROLE",
    "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT_SECONDS", "LOG_LEVEL",
    "AUTH_JWT_SECRET", "AUTH_JWT_ISSUER", "AUTH_JWT_AUDIENCE",
    "AUTH_ACCESS_TOKEN_TTL_MINUTES", "AUTH_REFRESH_TOKEN_TTL_DAYS", "AUTH_COOKIE_SECURE",
    "FILE_STORAGE_LOCAL_ROOT", "FILE_DELETED_RETENTION_DAYS",
    "AI_SECRET_ENCRYPTION_KEY", "AI_SECRET_ENCRYPTION_KEYRING",
    "AI_SECRET_ENCRYPTION_KEY_VERSION", "AI_WORKER_ID",
    "AI_WORKER_POLL_INTERVAL_SECONDS", "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
    "AI_WORKER_LEASE_SECONDS", "AI_WORKER_MAX_ATTEMPTS", "AI_OUTBOX_POLL_INTERVAL_SECONDS",
    "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS", "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS",
    "AI_METRICS_TOKEN", "LOCAL_E2E_POSTGRES_DB", "LOCAL_E2E_POSTGRES_USER",
    "LOCAL_E2E_POSTGRES_PASSWORD", "LOCAL_E2E_POSTGRES_BOOTSTRAP_USER",
    "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD", "LOCAL_E2E_POSTGRES_PORT",
    "LOCAL_E2E_ADMIN_PASSWORD", "LOCAL_E2E_MIGRATOR_USER", "LOCAL_E2E_MIGRATOR_PASSWORD",
    "DEEPSEEK_API_KEY", "E2E_EMAIL", "E2E_PASSWORD"
)
$derivedNames = @(
    "APP_RUNTIME_DATABASE_URL", "APP_MIGRATION_DATABASE_URL", "APP_MIGRATION_ROLE",
    "APP_DB_ADMIN_PASSWORD", "APP_DB_ADMIN_USER", "APP_DB_NAME", "APP_DB_OWNER",
    "APP_MIGRATOR_USER", "APP_MIGRATOR_PASSWORD", "APP_RUNTIME_USER",
    "APP_RUNTIME_PASSWORD", "APP_FILE_STORAGE_HOST_PATH"
)
$previousEnvironment = @{}
foreach ($name in ($composeVariableNames + $derivedNames)) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    [Environment]::SetEnvironmentVariable($name, $null, "Process")
}

function Read-EnvFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required private environment file is missing: $Path"
    }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $value = $line.Trim()
        if (-not $value -or $value.StartsWith("#") -or -not $value.Contains("=")) { continue }
        $parts = $value.Split("=", 2)
        $values[$parts[0].Trim()] = $parts[1].Trim().Trim('"').Trim("'")
    }
    return $values
}

function Require-Value([hashtable]$Values, [string]$Key, [string]$Source) {
    if (-not $Values.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace($Values[$Key])) {
        throw "Missing $Key in $Source."
    }
    return [string]$Values[$Key]
}

function Invoke-Compose([string[]]$Arguments, [string]$FailureMessage) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
}
function Invoke-ComposeOutput([string[]]$Arguments, [string]$FailureMessage) {
    $output = @(& docker @Arguments 2>&1)
    $exitCode = $LASTEXITCODE
    $output | ForEach-Object { Write-Host $_ }
    if ($exitCode -ne 0) { throw $FailureMessage }
    return ($output -join "`n")
}

function Get-PostgresUriParts([string]$ConnectionString) {
    $match = [regex]::Match(
        $ConnectionString,
        '^postgresql\+asyncpg://(?<user>[^:/@]+):(?<password>[^@]+)@(?<host>[^/:]+):(?<port>\d+)/(?<database>[^?]+)(?:\?.*)?$'
    )
    if (-not $match.Success) {
        throw "Dev DATABASE_URL must be a URL-encoded postgresql+asyncpg URL with an explicit host and port."
    }
    return @{
        User = [Uri]::UnescapeDataString($match.Groups["user"].Value)
        PasswordEncoded = $match.Groups["password"].Value
        Password = [Uri]::UnescapeDataString($match.Groups["password"].Value)
        Host = $match.Groups["host"].Value
        Port = $match.Groups["port"].Value
        Database = $match.Groups["database"].Value
    }
}

try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI is not available in PATH."
    }
    if (-not (Test-Path -LiteralPath $composeFile -PathType Leaf)) {
        throw "Compose file is missing: $composeFile"
    }

    $e2e = Read-EnvFile $e2eEnvFile
    $composeArguments = @("compose", "--project-name", $composeProjectName, "--env-file", $e2eEnvFile)
    $legacyComposeArguments = @("compose", "--project-name", $legacyComposeProjectName, "--env-file", $e2eEnvFile)
    if ($Environment -eq "dev") {
        $dev = Read-EnvFile $devEnvFile
        $composeArguments += @("--env-file", $devEnvFile)
        $db = Get-PostgresUriParts (Require-Value $dev "DATABASE_URL" "backend/.env.dev")
        if ($db.User -ne "gametest_dev" -or $db.Database -ne "gametest_ai" -or $db.Host -ne "127.0.0.1" -or $db.Port -ne "55432") {
            throw "Dev DATABASE_URL must target gametest_dev@gametest_ai through 127.0.0.1:55432."
        }
        if ((Require-Value $dev "APP_ENV" "backend/.env.dev") -ne "development") {
            throw "backend/.env.dev must declare APP_ENV=development."
        }
        $runtimeUser = "gametest_dev"
        $runtimePassword = $db.Password
        $migratorUser = "gametest_dev_migrator"
        $migratorPassword = Require-Value $dev "DEV_POSTGRES_MIGRATOR_PASSWORD" "backend/.env.dev"
        $database = "gametest_ai"
        $owner = "gametest_dev_owner"
        $appEnvironment = "development"
        $fileStoragePath = "./backend/var/files"
        $runtimeUrl = "postgresql+asyncpg://gametest_dev:$($db.PasswordEncoded)@postgres:5432/gametest_ai"
        $migrationPassword = [Uri]::EscapeDataString($migratorPassword)
        $migrationUrl = "postgresql+asyncpg://gametest_dev_migrator:$migrationPassword@postgres:5432/gametest_ai"
        $workerId = Require-Value $dev "AI_WORKER_ID" "backend/.env.dev"
    }
    else {
        $database = Require-Value $e2e "LOCAL_E2E_POSTGRES_DB" ".env.local-e2e"
        $runtimeUser = Require-Value $e2e "LOCAL_E2E_POSTGRES_USER" ".env.local-e2e"
        $runtimePassword = Require-Value $e2e "LOCAL_E2E_POSTGRES_PASSWORD" ".env.local-e2e"
        $migratorUser = Require-Value $e2e "LOCAL_E2E_MIGRATOR_USER" ".env.local-e2e"
        $migratorPassword = Require-Value $e2e "LOCAL_E2E_MIGRATOR_PASSWORD" ".env.local-e2e"
        if ($database -ne "gametest_ai_e2e" -or $runtimeUser -ne "gametest_e2e" -or $migratorUser -ne "gametest_e2e_migrator") {
            throw "E2E must target gametest_ai_e2e with gametest_e2e Runtime and gametest_e2e_migrator."
        }
        if ((Require-Value $e2e "APP_ENV" ".env.local-e2e") -ne "test") {
            throw ".env.local-e2e must declare APP_ENV=test."
        }
        $owner = "gametest_e2e_owner"
        $appEnvironment = "test"
        $fileStoragePath = "./backend/var/files/local-e2e"
        $runtimePasswordEncoded = [Uri]::EscapeDataString($runtimePassword)
        $migrationPassword = [Uri]::EscapeDataString($migratorPassword)
        $runtimeUrl = "postgresql+asyncpg://gametest_e2e:$runtimePasswordEncoded@postgres:5432/gametest_ai_e2e"
        $migrationUrl = "postgresql+asyncpg://gametest_e2e_migrator:$migrationPassword@postgres:5432/gametest_ai_e2e"
        $workerId = Require-Value $e2e "AI_WORKER_ID" ".env.local-e2e"
    }

    if ($workerId -notmatch '^[A-Za-z0-9_.:-]{1,120}$') {
        throw "AI_WORKER_ID contains unsupported characters."
    }
    $adminPassword = Require-Value $e2e "LOCAL_E2E_ADMIN_PASSWORD" ".env.local-e2e"

    $env:APP_ENV = $appEnvironment
    $env:APP_RUNTIME_DATABASE_URL = $runtimeUrl
    $env:APP_MIGRATION_DATABASE_URL = $migrationUrl
    $env:APP_MIGRATION_ROLE = $owner
    $env:APP_DB_ADMIN_PASSWORD = $adminPassword
    $env:APP_DB_ADMIN_USER = "gametest_admin"
    $env:APP_DB_NAME = $database
    $env:APP_DB_OWNER = $owner
    $env:APP_MIGRATOR_USER = $migratorUser
    $env:APP_MIGRATOR_PASSWORD = $migratorPassword
    $env:APP_RUNTIME_USER = $runtimeUser
    $env:APP_RUNTIME_PASSWORD = $runtimePassword
    $env:APP_FILE_STORAGE_HOST_PATH = $fileStoragePath

    $composeArguments += @("-f", $composeFile)
    $legacyComposeArguments += @("-f", $composeFile)

    if ($StopOnly) {
        Invoke-Compose ($composeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop API/Worker containers."
        Invoke-Compose ($legacyComposeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop legacy API/Worker containers."
        Write-Host "API and Worker containers stopped. PostgreSQL and its named volume were left untouched."
        return
    }

    # Never kill a host-side Python process implicitly. Require old launcher windows to stop first.
    $hostRuntimeProcesses = Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and (
            $_.CommandLine -match 'uvicorn\s+app\.main:app' -or
            $_.CommandLine -match 'app\.ai_platform\.worker_process'
        )
    }
    if ($hostRuntimeProcesses) {
        $descriptions = $hostRuntimeProcesses | ForEach-Object { "PID $($_.ProcessId): $($_.Name)" }
        throw ("Stop existing host API/Worker processes with Ctrl+C before switching: " + ($descriptions -join "; "))
    }

    # One-time Compose project rename: stop the legacy stack, including its PostgreSQL
    # container, before the new project attaches the exact same explicitly named volume.
    # Containers are stopped, never removed; the named volume is never recreated or deleted.
    # From this point onward, a failure may leave the old runtime partially stopped;
    # cleanup is appropriate only after the transition has actually begun.
    $runtimeTransitionStarted = $true
    Invoke-Compose ($legacyComposeArguments + @("--profile", "runtime", "stop", "api", "worker", "postgres")) "Could not stop legacy Compose containers."
    Invoke-Compose ($composeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop existing API/Worker containers."

    $listeners = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($listeners) {
        $owners = $listeners | Select-Object -ExpandProperty OwningProcess -Unique
        throw "Port 8000 is still occupied by process ID(s): $($owners -join ', '). Refusing to start a second API."
    }

    Invoke-Compose ($composeArguments + @("up", "-d", "postgres")) "PostgreSQL failed to start."
    $postgresArgs = $composeArguments + @("ps", "-q", "postgres")
    $postgresId = (& docker @postgresArgs).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $postgresId) { throw "Could not locate the PostgreSQL container." }

    $healthy = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        $health = (& docker inspect --format "{{.State.Health.Status}}" $postgresId 2>$null).Trim()
        if ($health -eq "healthy") { $healthy = $true; break }
        if ($health -eq "unhealthy") { throw "PostgreSQL healthcheck reported unhealthy." }
        Start-Sleep -Seconds 2
    }
    if (-not $healthy) { throw "Timed out waiting for PostgreSQL healthcheck." }

    Invoke-Compose ($composeArguments + @("--profile", "migration", "run", "--rm", "db-preflight")) "Database preflight failed; API/Worker remain stopped."

    # Build the migration image before inspecting its revision graph. "docker compose run"
    # does not build by default, so without --build it can silently run a stale Alembic image.
    $headsOutput = Invoke-ComposeOutput \
        ($composeArguments + @("--profile", "migration", "run", "--build", "--rm", "migrate", "alembic", "heads")) \
        "Could not build the migration image or inspect its Alembic heads; API/Worker remain stopped."
    $headMatches = [regex]::Matches($headsOutput, '(?m)^\s*(?<revision>[A-Za-z0-9_]+)\s+\(head\)\s*[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("dev", "e2e")]
    [string]$Environment,
    [switch]$StopOnly
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot "backend"
$composeFile = Join-Path $repoRoot "docker-compose.local-e2e.yml"
$e2eEnvFile = Join-Path $repoRoot ".env.local-e2e"
$devEnvFile = Join-Path $backendRoot ".env.dev"
$composeArguments = @()
$legacyComposeArguments = @()
$composeProjectName = "gametest-ai-local"
$legacyComposeProjectName = "gametest-ai-local-e2e"
$runtimeTransitionStarted = $false

$composeVariableNames = @(
    "APP_ENV", "APP_NAME", "DATABASE_URL", "DATABASE_MIGRATION_ROLE",
    "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT_SECONDS", "LOG_LEVEL",
    "AUTH_JWT_SECRET", "AUTH_JWT_ISSUER", "AUTH_JWT_AUDIENCE",
    "AUTH_ACCESS_TOKEN_TTL_MINUTES", "AUTH_REFRESH_TOKEN_TTL_DAYS", "AUTH_COOKIE_SECURE",
    "FILE_STORAGE_LOCAL_ROOT", "FILE_DELETED_RETENTION_DAYS",
    "AI_SECRET_ENCRYPTION_KEY", "AI_SECRET_ENCRYPTION_KEYRING",
    "AI_SECRET_ENCRYPTION_KEY_VERSION", "AI_WORKER_ID",
    "AI_WORKER_POLL_INTERVAL_SECONDS", "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
    "AI_WORKER_LEASE_SECONDS", "AI_WORKER_MAX_ATTEMPTS", "AI_OUTBOX_POLL_INTERVAL_SECONDS",
    "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS", "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS",
    "AI_METRICS_TOKEN", "LOCAL_E2E_POSTGRES_DB", "LOCAL_E2E_POSTGRES_USER",
    "LOCAL_E2E_POSTGRES_PASSWORD", "LOCAL_E2E_POSTGRES_BOOTSTRAP_USER",
    "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD", "LOCAL_E2E_POSTGRES_PORT",
    "LOCAL_E2E_ADMIN_PASSWORD", "LOCAL_E2E_MIGRATOR_USER", "LOCAL_E2E_MIGRATOR_PASSWORD",
    "DEEPSEEK_API_KEY", "E2E_EMAIL", "E2E_PASSWORD"
)
$derivedNames = @(
    "APP_RUNTIME_DATABASE_URL", "APP_MIGRATION_DATABASE_URL", "APP_MIGRATION_ROLE",
    "APP_DB_ADMIN_PASSWORD", "APP_DB_ADMIN_USER", "APP_DB_NAME", "APP_DB_OWNER",
    "APP_MIGRATOR_USER", "APP_MIGRATOR_PASSWORD", "APP_RUNTIME_USER",
    "APP_RUNTIME_PASSWORD", "APP_FILE_STORAGE_HOST_PATH"
)
$previousEnvironment = @{}
foreach ($name in ($composeVariableNames + $derivedNames)) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    [Environment]::SetEnvironmentVariable($name, $null, "Process")
}

function Read-EnvFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required private environment file is missing: $Path"
    }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $value = $line.Trim()
        if (-not $value -or $value.StartsWith("#") -or -not $value.Contains("=")) { continue }
        $parts = $value.Split("=", 2)
        $values[$parts[0].Trim()] = $parts[1].Trim().Trim('"').Trim("'")
    }
    return $values
}

function Require-Value([hashtable]$Values, [string]$Key, [string]$Source) {
    if (-not $Values.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace($Values[$Key])) {
        throw "Missing $Key in $Source."
    }
    return [string]$Values[$Key]
}

function Invoke-Compose([string[]]$Arguments, [string]$FailureMessage) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
}
function Invoke-ComposeOutput([string[]]$Arguments, [string]$FailureMessage) {
    $output = @(& docker @Arguments 2>&1)
    $exitCode = $LASTEXITCODE
    $output | ForEach-Object { Write-Host $_ }
    if ($exitCode -ne 0) { throw $FailureMessage }
    return ($output -join "`n")
}

function Get-PostgresUriParts([string]$ConnectionString) {
    $match = [regex]::Match(
        $ConnectionString,
        '^postgresql\+asyncpg://(?<user>[^:/@]+):(?<password>[^@]+)@(?<host>[^/:]+):(?<port>\d+)/(?<database>[^?]+)(?:\?.*)?$'
    )
    if (-not $match.Success) {
        throw "Dev DATABASE_URL must be a URL-encoded postgresql+asyncpg URL with an explicit host and port."
    }
    return @{
        User = [Uri]::UnescapeDataString($match.Groups["user"].Value)
        PasswordEncoded = $match.Groups["password"].Value
        Password = [Uri]::UnescapeDataString($match.Groups["password"].Value)
        Host = $match.Groups["host"].Value
        Port = $match.Groups["port"].Value
        Database = $match.Groups["database"].Value
    }
}

try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI is not available in PATH."
    }
    if (-not (Test-Path -LiteralPath $composeFile -PathType Leaf)) {
        throw "Compose file is missing: $composeFile"
    }

    $e2e = Read-EnvFile $e2eEnvFile
    $composeArguments = @("compose", "--project-name", $composeProjectName, "--env-file", $e2eEnvFile)
    $legacyComposeArguments = @("compose", "--project-name", $legacyComposeProjectName, "--env-file", $e2eEnvFile)
    if ($Environment -eq "dev") {
        $dev = Read-EnvFile $devEnvFile
        $composeArguments += @("--env-file", $devEnvFile)
        $db = Get-PostgresUriParts (Require-Value $dev "DATABASE_URL" "backend/.env.dev")
        if ($db.User -ne "gametest_dev" -or $db.Database -ne "gametest_ai" -or $db.Host -ne "127.0.0.1" -or $db.Port -ne "55432") {
            throw "Dev DATABASE_URL must target gametest_dev@gametest_ai through 127.0.0.1:55432."
        }
        if ((Require-Value $dev "APP_ENV" "backend/.env.dev") -ne "development") {
            throw "backend/.env.dev must declare APP_ENV=development."
        }
        $runtimeUser = "gametest_dev"
        $runtimePassword = $db.Password
        $migratorUser = "gametest_dev_migrator"
        $migratorPassword = Require-Value $dev "DEV_POSTGRES_MIGRATOR_PASSWORD" "backend/.env.dev"
        $database = "gametest_ai"
        $owner = "gametest_dev_owner"
        $appEnvironment = "development"
        $fileStoragePath = "./backend/var/files"
        $runtimeUrl = "postgresql+asyncpg://gametest_dev:$($db.PasswordEncoded)@postgres:5432/gametest_ai"
        $migrationPassword = [Uri]::EscapeDataString($migratorPassword)
        $migrationUrl = "postgresql+asyncpg://gametest_dev_migrator:$migrationPassword@postgres:5432/gametest_ai"
        $workerId = Require-Value $dev "AI_WORKER_ID" "backend/.env.dev"
    }
    else {
        $database = Require-Value $e2e "LOCAL_E2E_POSTGRES_DB" ".env.local-e2e"
        $runtimeUser = Require-Value $e2e "LOCAL_E2E_POSTGRES_USER" ".env.local-e2e"
        $runtimePassword = Require-Value $e2e "LOCAL_E2E_POSTGRES_PASSWORD" ".env.local-e2e"
        $migratorUser = Require-Value $e2e "LOCAL_E2E_MIGRATOR_USER" ".env.local-e2e"
        $migratorPassword = Require-Value $e2e "LOCAL_E2E_MIGRATOR_PASSWORD" ".env.local-e2e"
        if ($database -ne "gametest_ai_e2e" -or $runtimeUser -ne "gametest_e2e" -or $migratorUser -ne "gametest_e2e_migrator") {
            throw "E2E must target gametest_ai_e2e with gametest_e2e Runtime and gametest_e2e_migrator."
        }
        if ((Require-Value $e2e "APP_ENV" ".env.local-e2e") -ne "test") {
            throw ".env.local-e2e must declare APP_ENV=test."
        }
        $owner = "gametest_e2e_owner"
        $appEnvironment = "test"
        $fileStoragePath = "./backend/var/files/local-e2e"
        $runtimePasswordEncoded = [Uri]::EscapeDataString($runtimePassword)
        $migrationPassword = [Uri]::EscapeDataString($migratorPassword)
        $runtimeUrl = "postgresql+asyncpg://gametest_e2e:$runtimePasswordEncoded@postgres:5432/gametest_ai_e2e"
        $migrationUrl = "postgresql+asyncpg://gametest_e2e_migrator:$migrationPassword@postgres:5432/gametest_ai_e2e"
        $workerId = Require-Value $e2e "AI_WORKER_ID" ".env.local-e2e"
    }

    if ($workerId -notmatch '^[A-Za-z0-9_.:-]{1,120}$') {
        throw "AI_WORKER_ID contains unsupported characters."
    }
    $adminPassword = Require-Value $e2e "LOCAL_E2E_ADMIN_PASSWORD" ".env.local-e2e"

    $env:APP_ENV = $appEnvironment
    $env:APP_RUNTIME_DATABASE_URL = $runtimeUrl
    $env:APP_MIGRATION_DATABASE_URL = $migrationUrl
    $env:APP_MIGRATION_ROLE = $owner
    $env:APP_DB_ADMIN_PASSWORD = $adminPassword
    $env:APP_DB_ADMIN_USER = "gametest_admin"
    $env:APP_DB_NAME = $database
    $env:APP_DB_OWNER = $owner
    $env:APP_MIGRATOR_USER = $migratorUser
    $env:APP_MIGRATOR_PASSWORD = $migratorPassword
    $env:APP_RUNTIME_USER = $runtimeUser
    $env:APP_RUNTIME_PASSWORD = $runtimePassword
    $env:APP_FILE_STORAGE_HOST_PATH = $fileStoragePath

    $composeArguments += @("-f", $composeFile)
    $legacyComposeArguments += @("-f", $composeFile)

    if ($StopOnly) {
        Invoke-Compose ($composeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop API/Worker containers."
        Invoke-Compose ($legacyComposeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop legacy API/Worker containers."
        Write-Host "API and Worker containers stopped. PostgreSQL and its named volume were left untouched."
        return
    }

    # Never kill a host-side Python process implicitly. Require old launcher windows to stop first.
    $hostRuntimeProcesses = Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and (
            $_.CommandLine -match 'uvicorn\s+app\.main:app' -or
            $_.CommandLine -match 'app\.ai_platform\.worker_process'
        )
    }
    if ($hostRuntimeProcesses) {
        $descriptions = $hostRuntimeProcesses | ForEach-Object { "PID $($_.ProcessId): $($_.Name)" }
        throw ("Stop existing host API/Worker processes with Ctrl+C before switching: " + ($descriptions -join "; "))
    }

    # One-time Compose project rename: stop the legacy stack, including its PostgreSQL
    # container, before the new project attaches the exact same explicitly named volume.
    # Containers are stopped, never removed; the named volume is never recreated or deleted.
    # From this point onward, a failure may leave the old runtime partially stopped;
    # cleanup is appropriate only after the transition has actually begun.
    $runtimeTransitionStarted = $true
    Invoke-Compose ($legacyComposeArguments + @("--profile", "runtime", "stop", "api", "worker", "postgres")) "Could not stop legacy Compose containers."
    Invoke-Compose ($composeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Could not stop existing API/Worker containers."

    $listeners = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($listeners) {
        $owners = $listeners | Select-Object -ExpandProperty OwningProcess -Unique
        throw "Port 8000 is still occupied by process ID(s): $($owners -join ', '). Refusing to start a second API."
    }

    Invoke-Compose ($composeArguments + @("up", "-d", "postgres")) "PostgreSQL failed to start."
    $postgresArgs = $composeArguments + @("ps", "-q", "postgres")
    $postgresId = (& docker @postgresArgs).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $postgresId) { throw "Could not locate the PostgreSQL container." }

    $healthy = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        $health = (& docker inspect --format "{{.State.Health.Status}}" $postgresId 2>$null).Trim()
        if ($health -eq "healthy") { $healthy = $true; break }
        if ($health -eq "unhealthy") { throw "PostgreSQL healthcheck reported unhealthy." }
        Start-Sleep -Seconds 2
    }
    if (-not $healthy) { throw "Timed out waiting for PostgreSQL healthcheck." }

)
    if ($headMatches.Count -ne 1) {
        throw "Expected exactly one Alembic head in the freshly built migration image; found $($headMatches.Count). Output: $headsOutput"
    }
    $expectedMigrationHead = $headMatches[0].Groups["revision"].Value
    Write-Host "Expected Alembic database revision: $expectedMigrationHead"

    Invoke-Compose ($composeArguments + @("--profile", "migration", "run", "--rm", "migrate")) "Alembic migration failed; API/Worker remain stopped."

    # Verify the actual database revision as the DB administrator. Runtime ACL checks
    # intentionally deny the application Runtime role access to alembic_version.
    $versionQuery = "SELECT version_num FROM public.alembic_version;"
    $versionOutput = Invoke-ComposeOutput \
        ($composeArguments + @("--profile", "migration", "exec", "-T", "postgres", "psql", "-X", "-w", "-U", "gametest_admin", "-d", $database, "-At", "-v", "ON_ERROR_STOP=1", "-c", $versionQuery)) \
        "Could not verify the database Alembic revision; API/Worker remain stopped."
    $actualMigrationHead = $versionOutput.Trim()
    if ($actualMigrationHead -ne $expectedMigrationHead) {
        throw "Database migration verification failed: expected '$expectedMigrationHead', found '$actualMigrationHead'. API/Worker remain stopped."
    }
    Write-Host "ALEMBIC_DATABASE_HEAD_VERIFIED:$actualMigrationHead"

    Invoke-Compose ($composeArguments + @("--profile", "migration", "run", "--rm", "runtime-acl")) "Runtime ACL/catalog verification failed; API/Worker remain stopped."

    Invoke-Compose ($composeArguments + @("--profile", "runtime", "up", "-d", "--build", "--force-recreate", "api", "worker")) "API/Worker containers failed to start."

    $apiReady = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8000/health/ready" -Method Get -TimeoutSec 3
            if ($response.StatusCode -eq 200) { $apiReady = $true; break }
        }
        catch { }
        Start-Sleep -Seconds 2
    }
    if (-not $apiReady) { throw "API did not become ready at http://127.0.0.1:8000/health/ready." }

    # Verify the heartbeat through the Worker container's configured Runtime DB connection.
    # This avoids PowerShell 5.1 native-output capture quirks observed with psql -Atc.
    $heartbeatPython = @'
import asyncio
import os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            count = (await connection.execute(text("""
                SELECT count(*)
                FROM public.ai_worker_heartbeats
                WHERE worker_id = :worker_id
                  AND status = 'active'
                  AND stopped_at IS NULL
                  AND last_seen_at > now() - interval '90 seconds'
            """), {"worker_id": os.environ["AI_WORKER_ID"]})).scalar_one()
            print(f"WORKER_HEARTBEAT_COUNT:{count}", flush=True)
    finally:
        await engine.dispose()

asyncio.run(main())
'@
    $heartbeatReady = $false
    $heartbeatOutput = @()
    for ($attempt = 0; $attempt -lt 45; $attempt++) {
        $heartbeatArgs = $composeArguments + @("exec", "-T", "worker", "python", "-")
        $heartbeatOutput = @($heartbeatPython | & docker @heartbeatArgs 2>&1)
        $heartbeatExitCode = $LASTEXITCODE
        if ($heartbeatExitCode -eq 0 -and ($heartbeatOutput -join "`n") -match 'WORKER_HEARTBEAT_COUNT:1') {
            $heartbeatReady = $true
            break
        }
        Start-Sleep -Seconds 2
    }
    if (-not $heartbeatReady) {
        $diagnostic = ($heartbeatOutput -join " | ").Trim()
        throw "Worker heartbeat verification failed for '$workerId' (exit=$heartbeatExitCode). Output: $diagnostic"
    }

    Write-Host ""
    Write-Host "Environment '$Environment' is active."
    Write-Host "API:    http://127.0.0.1:8000/health/ready"
    Write-Host "Worker: $workerId (active heartbeat verified)"
    Write-Host "Logs:   docker compose --project-name gametest-ai-local --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime logs -f api worker"
    Write-Host "PostgreSQL volume preserved: gametest-ai-local-e2e-pgdata"
}
catch {
    # Write-Error is terminating under $ErrorActionPreference = Stop and would skip cleanup.
    [Console]::Error.WriteLine("Environment switch failed: {0}", $_.Exception.Message)
    # Do not leave a partially switched runtime consuming work. Never touch the DB volume.
    if ($runtimeTransitionStarted -and $composeArguments.Count -gt 0) {
        try {
            Invoke-Compose ($composeArguments + @("--profile", "runtime", "stop", "api", "worker")) "Cleanup stop failed."
        }
        catch {
            [Console]::Error.WriteLine("Cleanup warning: {0}", $_.Exception.Message)
        }
    }
    exit 1
}
finally {
    foreach ($name in ($composeVariableNames + $derivedNames)) {
        [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], "Process")
    }
}
