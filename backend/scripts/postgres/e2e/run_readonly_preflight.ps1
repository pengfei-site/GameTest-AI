[CmdletBinding()]
param(
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$Database = "gametest_ai_e2e",
    [string]$PreflightUser = "gametest_admin",
    [string]$BaselineUser = "gametest_admin",
    [string]$EvidenceDirectory = ".\artifacts\postgres-e2e"
)

$ErrorActionPreference = "Stop"

function Invoke-ReadOnlySql {
    param([string]$SqlPath, [string]$DbUser, [string]$OutputPath)
    if (-not (Test-Path -LiteralPath $SqlPath -PathType Leaf)) { throw "SQL file not found: $SqlPath" }
    $sql = Get-Content -LiteralPath $SqlPath -Raw
    $output = $sql | & docker exec -i $Container psql -X -w -v ON_ERROR_STOP=1 -U $DbUser -d $Database 2>&1
    $exitCode = $LASTEXITCODE
    $output | Out-File -LiteralPath $OutputPath -Encoding utf8
    if ($exitCode -ne 0) { throw "psql failed for $SqlPath (exit=$exitCode). See $OutputPath." }
    Write-Host "PASS: $SqlPath -> $OutputPath"
}

try {
    $null = Get-Command docker -ErrorAction Stop
    $containerState = & docker inspect --format '{{.State.Status}}' $Container 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Cannot inspect Docker container '$Container': $containerState" }
    if (($containerState | Out-String).Trim() -ne "running") { throw "Docker container '$Container' is not running." }
    New-Item -ItemType Directory -Force -Path $EvidenceDirectory | Out-Null
    $sqlRoot = Join-Path (Get-Location).Path "backend\scripts\postgres\e2e"
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    Invoke-ReadOnlySql -SqlPath (Join-Path $sqlRoot "00_preflight.sql") -DbUser $PreflightUser -OutputPath (Join-Path $EvidenceDirectory "preflight-$stamp.txt")
    Invoke-ReadOnlySql -SqlPath (Join-Path $sqlRoot "00_capture_baseline.sql") -DbUser $BaselineUser -OutputPath (Join-Path $EvidenceDirectory "baseline-$stamp.txt")
    Write-Host "READ-ONLY PRECHECK COMPLETE. Evidence: $((Resolve-Path $EvidenceDirectory).Path)"
    Write-Host "No role, ACL, ownership, schema, or data changes were requested by this runner."
} catch {
    Write-Error $_
    exit 1
}
