[CmdletBinding()]
param(
    [string]$ComposeFile = ".\docker-compose.local-e2e.yml",
    [string]$EnvFile = ".env.local-e2e",
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$AdminUser = "gametest_admin"
)

$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param([string[]]$Arguments, [string]$Operation)
    $output = & docker @Arguments 2>&1
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw "$Operation failed (exit=$code): $($output | Out-String)"
    }
    return @($output | ForEach-Object { [string]$_ })
}

Write-Host "=== E2E RESTORE RUNTIME AUDIT (READ ONLY) ==="
Write-Host "No database, role, ACL, container, volume, or backup mutation is performed."
Write-Host ""

$null = Get-Command docker -ErrorAction Stop
if (-not (Test-Path -LiteralPath $ComposeFile)) { throw "Compose file not found: $ComposeFile" }
if (-not (Test-Path -LiteralPath $EnvFile)) { throw "Environment file not found: $EnvFile" }

Write-Host "=== 1. Compose service states ==="
$composeArgs = @("compose","--env-file",$EnvFile,"-f",$ComposeFile,"--profile","runtime","ps","--all")
$composeOutput = Invoke-Checked -Arguments $composeArgs -Operation "Read Compose service states"
$composeOutput | ForEach-Object { Write-Host $_ }

Write-Host ""
Write-Host "=== 2. Effective API / Worker DATABASE_URL targets (secrets redacted) ==="
$configArgs = @("compose","--env-file",$EnvFile,"-f",$ComposeFile,"--profile","runtime","config","--format","json")
$configLines = Invoke-Checked -Arguments $configArgs -Operation "Render Compose config in memory"
$config = ($configLines -join [Environment]::NewLine) | ConvertFrom-Json
foreach ($serviceName in @("api","worker")) {
    $service = $config.services.$serviceName
    if ($null -eq $service) {
        Write-Host "$serviceName : SERVICE_NOT_DEFINED"
        continue
    }
    $databaseUrl = [string]$service.environment.DATABASE_URL
    if ([string]::IsNullOrWhiteSpace($databaseUrl)) {
        Write-Host "$serviceName : DATABASE_URL_MISSING"
        continue
    }
    try {
        $uri = [Uri]$databaseUrl
        $database = ($uri.AbsolutePath.TrimStart("/").Split("?")[0])
        $user = [Uri]::UnescapeDataString(($uri.UserInfo.Split(":")[0]))
        $target = "{0}://{1}:{2}/{3}" -f $uri.Scheme,$uri.Host,$uri.Port,$database
        Write-Host ("{0} : user={1}; target={2}" -f $serviceName,$user,$target)
    } catch {
        Write-Host "$serviceName : DATABASE_URL_PRESENT_BUT_UNPARSEABLE"
    }
}

Write-Host ""
Write-Host "=== 3. PostgreSQL container state ==="
$containerState = Invoke-Checked -Arguments @("inspect","--format","{{.State.Status}};health={{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",$Container) -Operation "Inspect PostgreSQL container"
$containerState | ForEach-Object { Write-Host $_ }
if (($containerState -join "").Split(";")[0] -ne "running") {
    throw "PostgreSQL container is not running; database catalog audit cannot continue."
}

Write-Host ""
Write-Host "=== 4. Database ownership, ACL capabilities, and active sessions ==="
$sql = @'
SELECT
  d.datname,
  pg_get_userbyid(d.datdba) AS owner,
  has_database_privilege('gametest_e2e', d.datname, 'CONNECT') AS runtime_connect,
  has_database_privilege('gametest_e2e', d.datname, 'CREATE') AS runtime_create,
  has_database_privilege('gametest_e2e', d.datname, 'TEMP') AS runtime_temp,
  has_database_privilege('gametest_e2e_migrator', d.datname, 'CONNECT') AS migrator_connect,
  (SELECT count(*) FROM pg_stat_activity a WHERE a.datname=d.datname AND a.backend_type='client backend') AS client_sessions,
  (SELECT count(*) FROM pg_stat_activity a WHERE a.datname=d.datname AND a.usename IN ('gametest_e2e','gametest_e2e_migrator')) AS app_role_sessions
FROM pg_database d
WHERE d.datname IN (
  'gametest_ai_e2e',
  'gametest_ai_e2e_restore_acl_20261208',
  'gametest_ai_e2e_restore_usb_20261208'
)
ORDER BY d.datname;
'@
$sqlOutput = Invoke-Checked -Arguments @(
    "exec","-i",$Container,"psql","-X","-w","-U",$AdminUser,"-d","postgres",
    "-P","pager=off","-F","|","-At","-v","ON_ERROR_STOP=1","-c",$sql
) -Operation "Read database ownership / ACL / session catalog"
$sqlOutput | ForEach-Object { Write-Host $_ }

Write-Host ""
Write-Host "=== 5. Relevant application-role sessions across E2E databases ==="
$sessionSql = @'
SELECT datname, usename, application_name, state, count(*)
FROM pg_stat_activity
WHERE datname LIKE 'gametest_ai_e2e%'
  AND backend_type='client backend'
GROUP BY datname, usename, application_name, state
ORDER BY datname, usename, application_name, state;
'@
$sessionOutput = Invoke-Checked -Arguments @(
    "exec","-i",$Container,"psql","-X","-w","-U",$AdminUser,"-d","postgres",
    "-P","pager=off","-F","|","-At","-v","ON_ERROR_STOP=1","-c",$sessionSql
) -Operation "Read E2E client sessions"
if ($sessionOutput.Count -eq 0 -or ($sessionOutput -join "").Trim().Length -eq 0) {
    Write-Host "(no E2E client sessions)"
} else {
    $sessionOutput | ForEach-Object { Write-Host $_ }
}

Write-Host ""
Write-Host "=== AUDIT COMPLETE: READ ONLY ==="
Write-Host "Interpretation gates:"
Write-Host "- api / worker must be stopped before considering service recovery."
Write-Host "- Both restore databases must exist, be owned by gametest_e2e_owner, and have zero client sessions."
Write-Host "- API / Worker DATABASE_URL must target only gametest_ai_e2e, never either restore database."
Write-Host "- Runtime and Migrator CONNECT grants on restore DBs are expected from the exact source ACL manifest; isolation therefore depends on connection target, not absence of CONNECT."
Write-Host "- This script does not start services or certify application readiness."
