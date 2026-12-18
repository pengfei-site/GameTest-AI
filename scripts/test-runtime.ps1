[CmdletBinding()]
param(
    [ValidateRange(2, 16)][int]$SoakWorkers = 2,
    [ValidateRange(60, 1800)][int]$SoakDurationSeconds = 60,
    [switch]$SkipSoak
)
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot "backend"
$composeFile = Join-Path $repoRoot "docker-compose.local-e2e.yml"
$envFile = Join-Path $repoRoot ".env.local-e2e"
$python = Join-Path $backendRoot ".venv\Scripts\python.exe"
$resultsDir = Join-Path $backendRoot "test-results"
$reportPath = Join-Path $resultsDir "test-runtime-acceptance.json"
$stages = [System.Collections.Generic.List[object]]::new()
$startedAt = [DateTimeOffset]::UtcNow
$failure = $null
$networkName = $null
$managedNames = @(
    "APP_ENV", "APP_SETTINGS_FILE", "DATABASE_URL", "DATABASE_MIGRATION_ROLE",
    "TEST_DATABASE_URL", "AUTH_JWT_SECRET", "DB_POOL_SIZE", "DB_MAX_OVERFLOW",
    "DB_POOL_TIMEOUT_SECONDS", "LOG_LEVEL", "AUTH_JWT_ISSUER", "AUTH_JWT_AUDIENCE",
    "AUTH_ACCESS_TOKEN_TTL_MINUTES", "AUTH_REFRESH_TOKEN_TTL_DAYS", "AUTH_COOKIE_SECURE",
    "AI_SECRET_ENCRYPTION_KEY", "AI_SECRET_ENCRYPTION_KEYRING", "AI_SECRET_ENCRYPTION_KEY_VERSION",
    "AI_WORKER_ID", "AI_WORKER_TASK_TYPE", "AI_WORKER_TASK_ID", "AI_WORKER_ORGANIZATION_ID",
    "AI_WORKER_POLL_INTERVAL_SECONDS", "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
    "AI_WORKER_LEASE_SECONDS", "AI_WORKER_MAX_ATTEMPTS", "AI_OUTBOX_POLL_INTERVAL_SECONDS",
    "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS", "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS",
    "AI_METRICS_TOKEN", "FILE_STORAGE_LOCAL_ROOT", "FILE_DELETED_RETENTION_DAYS", "DEEPSEEK_API_KEY",
    "AI_WORKER_DOCKER_NETWORK", "AI_WORKER_DOCKER_DATABASE_URL",
    "AI_WORKER_DOCKER_TEST_IMAGE", "AI_WORKER_DOCKER_TEST_CAN_TERMINATE_BACKENDS",
    "AI_WORKER_DOCKER_E2E", "AI_WORKER_DOCKER_SOAK",
    "AI_WORKER_DOCKER_SOAK_WORKERS", "AI_WORKER_DOCKER_SOAK_DURATION_SECONDS",
    "AI_WORKER_DOCKER_SOAK_PRESSURE_MEMORY_MB", "AI_WORKER_DOCKER_SOAK_TASK_INTERVAL_SECONDS",
    "AI_WORKER_DOCKER_SOAK_PROVIDER_DELAY_SECONDS", "AI_WORKER_DOCKER_SOAK_CPU_LIMIT",
    "AI_WORKER_DOCKER_SOAK_MEMORY_LIMIT", "LOCAL_E2E_POSTGRES_DB", "LOCAL_E2E_POSTGRES_USER",
    "LOCAL_E2E_POSTGRES_PASSWORD", "LOCAL_E2E_POSTGRES_BOOTSTRAP_USER",
    "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD", "LOCAL_E2E_POSTGRES_PORT",
    "LOCAL_E2E_ADMIN_PASSWORD", "LOCAL_E2E_MIGRATOR_USER", "LOCAL_E2E_MIGRATOR_PASSWORD",
    "APP_RUNTIME_DATABASE_URL", "APP_MIGRATION_DATABASE_URL", "APP_DB_ADMIN_PASSWORD",
    "APP_DB_ADMIN_USER", "APP_DB_NAME", "APP_DB_OWNER", "APP_MIGRATOR_USER",
    "APP_MIGRATOR_PASSWORD", "APP_RUNTIME_USER", "APP_RUNTIME_PASSWORD"
)
$previous = @{}
foreach ($name in $managedNames) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
foreach ($name in $managedNames) {
    if ($name -notin @("TEST_DATABASE_URL", "AUTH_JWT_SECRET")) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
}

function Invoke-Native([string]$Executable, [string[]]$Arguments, [string]$FailureMessage) {
    & $Executable @Arguments
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "$FailureMessage (exit code $code)" }
}
function Invoke-Stage([string]$Name, [scriptblock]$Action) {
    $begin = [DateTimeOffset]::UtcNow
    Write-Host ""
    Write-Host "========== Test Runtime: $Name ==========" -ForegroundColor Cyan
    try {
        & $Action
        $stages.Add([pscustomobject]@{
            name = $Name; status = "passed"; started_at_utc = $begin.ToString("o")
            elapsed_seconds = [Math]::Round(([DateTimeOffset]::UtcNow - $begin).TotalSeconds, 3)
            failure_reason = $null
        })
        Write-Host "PASS: $Name" -ForegroundColor Green
    } catch {
        $reason = $_.Exception.Message
        $stages.Add([pscustomobject]@{
            name = $Name; status = "failed"; started_at_utc = $begin.ToString("o")
            elapsed_seconds = [Math]::Round(([DateTimeOffset]::UtcNow - $begin).TotalSeconds, 3)
            failure_reason = $reason
        })
        throw
    }
}
function Get-TestDatabaseMetadata {
    $code = @'
import asyncio, json, os, asyncpg
from sqlalchemy.engine import make_url
url = make_url(os.environ["TEST_DATABASE_URL"])
async def main():
    conn = await asyncpg.connect(user=url.username, password=url.password, host=url.host,
        port=url.port or 5432, database=url.database)
    try:
        row = await conn.fetchrow("SELECT current_database() AS db, session_user AS usr, current_setting('server_version_num')::int AS ver")
        owner = await conn.fetchval("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()")
        role = await conn.fetchrow("SELECT rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolreplication, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname=session_user")
        access = await conn.fetchrow("SELECT has_database_privilege(session_user,'gametest_ai','CONNECT') AS dev, has_database_privilege(session_user,'gametest_ai_e2e','CONNECT') AS e2e")
        print(json.dumps({"database":row["db"],"username":row["usr"],"version":row["ver"],"owner":owner,"role":dict(role),"dev_connect":access["dev"],"e2e_connect":access["e2e"]}))
    finally:
        await conn.close()
asyncio.run(main())
'@
    # Feed the multiline script through stdin. PowerShell 5.1's native argument
    # quoting can strip quotes from a multiline -c argument on Windows.
    $output = $code | & $python -
    if ($LASTEXITCODE -ne 0) { throw "Test DB identity query failed." }
    $m = (($output | Select-Object -Last 1) | ConvertFrom-Json)
    if ($m.database -ne "gametest_ai_test" -or $m.username -ne "gametest_test") { throw "Expected gametest_test@gametest_ai_test." }
    if ($m.version -lt 160000 -or $m.version -ge 170000) { throw "Expected PostgreSQL 16." }
    if ($m.owner -ne "gametest_admin") { throw "Test DB owner must be gametest_admin." }
    if ($m.role.rolsuper -or $m.role.rolcreatedb -or $m.role.rolcreaterole -or $m.role.rolinherit -or $m.role.rolreplication -or $m.role.rolbypassrls -or -not $m.role.rolcanlogin) { throw "gametest_test role violates least privilege." }
    if ($m.dev_connect -or $m.e2e_connect) { throw "Test role must not connect to Dev or E2E databases." }
    return $m
}

try {
    Invoke-Stage "Preflight" {
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker CLI is unavailable." }
        if (-not (Test-Path -LiteralPath $composeFile -PathType Leaf)) { throw "Compose file is missing." }
        if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) { throw "Missing .env.local-e2e; it supplies existing PostgreSQL service credentials." }
        if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing backend/.venv; install backend dependencies first." }
        if ([string]::IsNullOrWhiteSpace($env:TEST_DATABASE_URL)) { throw "Set TEST_DATABASE_URL in this PowerShell session." }
        if ([string]::IsNullOrWhiteSpace($env:AUTH_JWT_SECRET)) { throw "Set a local test-only AUTH_JWT_SECRET in this PowerShell session." }
        $raw = & $python -c "import os; from sqlalchemy.engine import make_url; u=make_url(os.environ['TEST_DATABASE_URL']); print('|'.join([u.drivername,u.username or '',u.database or '',u.host or '',str(u.port or 5432)]))"
        if ($LASTEXITCODE -ne 0) { throw "TEST_DATABASE_URL cannot be parsed." }
        $p = $raw.Trim().Split("|")
        if ($p.Count -ne 5 -or $p[0] -ne "postgresql+asyncpg" -or $p[1] -ne "gametest_test" -or $p[2] -ne "gametest_ai_test" -or $p[3] -notin @("127.0.0.1","localhost") -or $p[4] -ne "55432") {
            throw "TEST_DATABASE_URL must target gametest_test@gametest_ai_test at localhost:55432 using postgresql+asyncpg."
        }
        $env:APP_ENV = "test"
        $env:DATABASE_URL = $env:TEST_DATABASE_URL
        $env:AI_WORKER_DOCKER_TEST_IMAGE = "gametest-ai-worker-local:test"
        Write-Host "Target: gametest_test@gametest_ai_test (credentials redacted)"
    }

    Invoke-Stage "Start isolated Test infrastructure" {
        $legacyPostgres = @(& docker ps --filter "label=com.docker.compose.project=gametest-ai-local-e2e" --filter "label=com.docker.compose.service=postgres" --format "{{.Names}}")
        if ($LASTEXITCODE -ne 0) { throw "Could not inspect legacy Compose PostgreSQL containers." }
        if ($legacyPostgres.Count -gt 0) {
            throw "Legacy Compose PostgreSQL is still running ($($legacyPostgres -join ', ')); refusing to attach the shared data volume twice. Stop the legacy PostgreSQL container through the controlled environment handover first."
        }
        $compose = @("compose","--project-name","gametest-ai-local","--env-file",$envFile,"-f",$composeFile)
        Invoke-Native "docker" ($compose + @("up","-d","postgres")) "Could not start existing PostgreSQL service."
        $psArgs = $compose + @("ps","-q","postgres")
        $id = (& docker @psArgs).Trim()
        if ($LASTEXITCODE -ne 0 -or -not $id) { throw "Could not resolve PostgreSQL container." }
        $healthy = $false
        for ($i=0; $i -lt 60; $i++) {
            $health = (& docker inspect --format "{{.State.Health.Status}}" $id 2>$null).Trim()
            if ($health -eq "healthy") { $healthy = $true; break }
            if ($health -eq "unhealthy") { throw "PostgreSQL healthcheck is unhealthy." }
            Start-Sleep -Seconds 2
        }
        if (-not $healthy) { throw "Timed out waiting for PostgreSQL healthy." }
        $mounts = @((& docker inspect --format "{{json .Mounts}}" $id | ConvertFrom-Json))
        $dataMount = @($mounts | Where-Object { $_.Destination -eq "/var/lib/postgresql/data" })
        if ($dataMount.Count -ne 1 -or $dataMount[0].Type -ne "volume" -or
            $dataMount[0].Name -ne "gametest-ai-local-e2e-pgdata") {
            throw "PostgreSQL is not using the inventoried external volume gametest-ai-local-e2e-pgdata; refusing to continue."
        }
        $nets = @(& docker network ls --filter "label=com.docker.compose.project=gametest-ai-local" --filter "label=com.docker.compose.network=default" --format "{{.Name}}")
        if ($LASTEXITCODE -ne 0 -or $nets.Count -ne 1) { throw "Expected exactly one existing Compose default network." }
        $script:networkName = $nets[0].Trim()
        $attached = (& docker inspect --format "{{json .NetworkSettings.Networks}}" $id | ConvertFrom-Json)
        if ($attached.PSObject.Properties.Name -notcontains $script:networkName) { throw "PostgreSQL is not attached to the expected Compose network." }
        Write-Host "PostgreSQL healthy; network=$($script:networkName)"
        Write-Host "Only postgres was started. Dev/E2E API and Worker were not started."
    }

    Invoke-Stage "Test database identity and isolation" {
        $m = Get-TestDatabaseMetadata
        Write-Host ("Verified {0}@{1}; PostgreSQL {2}; owner={3}; Dev/E2E CONNECT denied." -f $m.username,$m.database,$m.version,$m.owner)
    }

    Invoke-Stage "Alembic upgrade and drift check" {
        Invoke-Native $python @("-m","alembic","upgrade","head") "Alembic upgrade head failed."
        Invoke-Native $python @("-m","alembic","check") "Alembic check found schema drift."
    }

    Invoke-Stage "Backend full pytest" {
        Invoke-Native $python @("-m","pytest") "Backend full pytest failed."
    }

    Invoke-Stage "Build dedicated Worker test image" {
        Invoke-Native "docker" @("build","--tag",$env:AI_WORKER_DOCKER_TEST_IMAGE,"--file",(Join-Path $backendRoot "Dockerfile"),$backendRoot) "Worker test image build failed."
    }

    Invoke-Stage "Docker Worker Recovery" {
        $env:AI_WORKER_DOCKER_NETWORK = $script:networkName
        $env:AI_WORKER_DOCKER_DATABASE_URL = & $python -c "import os; from sqlalchemy.engine import make_url; print(make_url(os.environ['TEST_DATABASE_URL']).set(host='postgres',port=5432).render_as_string(hide_password=False))"
        if ($LASTEXITCODE -ne 0 -or -not $env:AI_WORKER_DOCKER_DATABASE_URL) { throw "Could not derive Docker-internal Test DB URL." }
        $env:AI_WORKER_DOCKER_TEST_CAN_TERMINATE_BACKENDS = "0"
        $env:AI_WORKER_DOCKER_E2E = "1"
        Invoke-Native $python @("-m","pytest","tests/test_worker_docker_recovery.py","-s") "Docker Worker Recovery failed."
    }

    if ($SkipSoak) {
        $stages.Add([pscustomobject]@{name="Docker multi-container Soak";status="not_requested";started_at_utc=$null;elapsed_seconds=0;failure_reason="Explicitly skipped with -SkipSoak."})
        Write-Host "Soak skipped; it is NOT counted as passed." -ForegroundColor Yellow
    } else {
        Invoke-Stage "Docker multi-container Soak" {
            $env:AI_WORKER_DOCKER_SOAK = "1"
            $env:AI_WORKER_DOCKER_SOAK_WORKERS = [string]$SoakWorkers
            $env:AI_WORKER_DOCKER_SOAK_DURATION_SECONDS = [string]$SoakDurationSeconds
            $env:AI_WORKER_DOCKER_SOAK_PRESSURE_MEMORY_MB = "320"
            Invoke-Native $python @("-m","pytest","tests/test_worker_docker_soak.py","-s") "Docker multi-container Soak failed."
        }
    }
} catch {
    $failure = $_.Exception.Message
    Write-Host "Test Runtime acceptance stopped: $failure" -ForegroundColor Red
} finally {
    $plannedStages = @(
        "Preflight", "Start isolated Test infrastructure", "Test database identity and isolation",
        "Alembic upgrade and drift check", "Backend full pytest", "Build dedicated Worker test image",
        "Docker Worker Recovery", "Docker multi-container Soak"
    )
    foreach ($planned in $plannedStages) {
        $existingStage = @($stages | Where-Object { $_.name -eq $planned })
        if ($existingStage.Count -eq 0) {
            $status = if ($SkipSoak -and $planned -eq "Docker multi-container Soak") { "not_requested" } else { "not_run" }
            $reason = if ($status -eq "not_requested") { "Explicitly skipped with -SkipSoak." } else { "Not reached because an earlier stage did not complete." }
            $stages.Add([pscustomobject]@{
                name = $planned; status = $status; started_at_utc = $null
                elapsed_seconds = 0; failure_reason = $reason
            })
        }
    }
    New-Item -ItemType Directory -Force -Path $resultsDir | Out-Null
    $passed = @($stages | Where-Object { $_.status -eq "passed" }).Count
    $failed = @($stages | Where-Object { $_.status -eq "failed" }).Count
    $skipped = @($stages | Where-Object { $_.status -eq "not_requested" }).Count
    $notRun = @($stages | Where-Object { $_.status -eq "not_run" }).Count
    $overall = if ($failed -gt 0 -or $failure) { "failed" } elseif ($skipped -gt 0) { "partial" } else { "passed" }
    $report = [ordered]@{
        schema_version=1; runtime="test"; target_database="gametest_ai_test"; target_role="gametest_test"
        started_at_utc=$startedAt.ToString("o"); finished_at_utc=[DateTimeOffset]::UtcNow.ToString("o")
        elapsed_seconds=[Math]::Round(([DateTimeOffset]::UtcNow-$startedAt).TotalSeconds,3)
        host_os=[Environment]::OSVersion.VersionString; powershell_version=$PSVersionTable.PSVersion.ToString()
        overall_status=$overall; stages_passed=$passed; stages_failed=$failed
        stages_not_requested=$skipped; stages_not_run=$notRun
        failure_reason=$failure; docker_network=$networkName
        soak_workers=if($SkipSoak){$null}else{$SoakWorkers}
        soak_duration_seconds=if($SkipSoak){$null}else{$SoakDurationSeconds}
        stages=@($stages)
    }
    $report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $reportPath -Encoding UTF8
    foreach ($name in $managedNames) { [Environment]::SetEnvironmentVariable($name,$previous[$name],"Process") }
    Write-Host ""
    Write-Host "Test Runtime result: $overall"
    Write-Host "Passed=$passed Failed=$failed NotRequested=$skipped"
    Write-Host "Report: $reportPath"
}
if ($failure) { exit 1 }
