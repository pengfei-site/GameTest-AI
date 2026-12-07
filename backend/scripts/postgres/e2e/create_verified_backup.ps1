[CmdletBinding()]
param(
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$Database = "gametest_ai_e2e",
    [string]$DbUser = "gametest_admin",
    [string]$OutputDirectory = ".\artifacts\postgres-e2e\backups",
    [switch]$ConfirmQuiesced
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmQuiesced) {
    throw "Refusing backup: first stop all E2E writers, then rerun with -ConfirmQuiesced."
}
if ($Database -ne "gametest_ai_e2e") {
    throw "This script is restricted to gametest_ai_e2e."
}

function Invoke-DockerChecked {
    param([string[]]$DockerArgs, [string]$Operation)
    $output = & docker @DockerArgs 2>&1
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$Operation failed (exit=$exitCode): $($output | Out-String)"
    }
    return $output
}

function Get-ContainerText {
    param([string[]]$DockerArgs, [string]$Operation)
    $output = Invoke-DockerChecked -DockerArgs $DockerArgs -Operation $Operation
    return (($output | ForEach-Object { [string]$_ }) -join [Environment]::NewLine).Trim()
}

$token = [guid]::NewGuid().ToString("N")
$containerArchive = "/tmp/gametest-ai-e2e-$token.dump"
$containerVerifyCopy = "$containerArchive.verify"
$containerManifestSql = "/tmp/gametest-ai-e2e-$token.manifest.sql"
$containerCatalogSql = "/tmp/gametest-ai-e2e-$token.catalog.sql"
$containerSchemaSql = "/tmp/gametest-ai-e2e-$token.schema.sql"
$containerAclText = "/tmp/gametest-ai-e2e-$token.acl.txt"

try {
    $null = Get-Command docker -ErrorAction Stop
    $scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
    $manifestSqlPath = Join-Path $scriptDirectory "00_capture_acl_manifest.sql"
    $catalogSqlPath = Join-Path $scriptDirectory "05_verify_catalog.sql"
    foreach ($requiredPath in @($manifestSqlPath, $catalogSqlPath)) {
        if (-not (Test-Path -LiteralPath $requiredPath)) {
            throw "Required SQL file is missing: $requiredPath"
        }
    }

    $state = Get-ContainerText -DockerArgs @("inspect", "--format", "{{.State.Status}}", $Container) -Operation "Inspect PostgreSQL container"
    if ($state -ne "running") {
        throw "Container '$Container' is not running."
    }

    New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
    $resolvedOutput = (Resolve-Path -LiteralPath $OutputDirectory).Path
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $baseName = "gametest_ai_e2e-$stamp"
    $archivePath = Join-Path $resolvedOutput "$baseName.dump"
    $listPath = Join-Path $resolvedOutput "$baseName.toc.txt"
    $hashPath = Join-Path $resolvedOutput "$baseName.sha256.txt"
    $manifestPath = Join-Path $resolvedOutput "$baseName.acl.json"
    $manifestHashPath = Join-Path $resolvedOutput "$baseName.acl.sha256.txt"
    $aclTextPath = Join-Path $resolvedOutput "$baseName.acl-statements.txt"

    foreach ($candidate in @($archivePath,$listPath,$hashPath,$manifestPath,$manifestHashPath,$aclTextPath)) {
        if (Test-Path -LiteralPath $candidate) {
            throw "Refusing to overwrite existing backup evidence: $candidate"
        }
    }

    $adminCheck = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1",
        "-c","SELECT CASE WHEN session_user='gametest_admin' AND (SELECT rolsuper FROM pg_roles WHERE rolname=session_user) THEN 'ADMIN_PASS' ELSE 'ADMIN_FAIL' END"
    ) -Operation "Verify separate cluster administrator"
    if ($adminCheck -ne "ADMIN_PASS") { throw "Expected authenticated gametest_admin superuser." }

    $sessionCheckSql = "SELECT count(*) FROM pg_stat_activity WHERE datname='$Database' AND backend_type='client backend';"
    $sessionsBefore = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1","-c",$sessionCheckSql
    ) -Operation "Check E2E client sessions before backup"
    if ($sessionsBefore -ne "0") {
        throw "E2E quiescence check failed: $sessionsBefore client connection(s) remain. Stop API/Worker/other E2E clients and retry."
    }

    $null = Invoke-DockerChecked -DockerArgs @("cp",$manifestSqlPath,($Container + ":" + $containerManifestSql)) -Operation "Copy ACL manifest SQL"
    $null = Invoke-DockerChecked -DockerArgs @("cp",$catalogSqlPath,($Container + ":" + $containerCatalogSql)) -Operation "Copy catalog verifier SQL"

    Write-Host "Running read-only E2E catalog / Runtime ACL verification..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d",$Database,"-v","ON_ERROR_STOP=1","-f",$containerCatalogSql
    ) -Operation "Verify source E2E security catalog"

    Write-Host "Capturing ACL manifest immediately before pg_dump..."
    $manifestBefore = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d",$Database,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture pre-backup ACL manifest"

    Write-Host "Creating PostgreSQL custom-format backup..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_dump","-w","-Fc","-U",$DbUser,"-d",$Database,"-f",$containerArchive
    ) -Operation "pg_dump"

    $null = Invoke-DockerChecked -DockerArgs @("cp",($Container + ":" + $containerArchive),$archivePath) -Operation "Copy backup from container"
    $archive = Get-Item -LiteralPath $archivePath
    if ($archive.Length -le 0) { throw "Backup archive is empty: $archivePath" }

    $null = Invoke-DockerChecked -DockerArgs @("cp",$archivePath,($Container + ":" + $containerVerifyCopy)) -Operation "Copy archive for integrity check"
    $toc = Invoke-DockerChecked -DockerArgs @("exec","-i",$Container,"pg_restore","--list",$containerVerifyCopy) -Operation "pg_restore archive integrity check"
    $toc | Out-File -LiteralPath $listPath -Encoding utf8

    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_restore","--schema-only","--file=$containerSchemaSql",$containerVerifyCopy
    ) -Operation "Render archive schema for ACL inspection"
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"sh","-c","grep -E '^(GRANT|REVOKE|ALTER DEFAULT PRIVILEGES)' '$containerSchemaSql' > '$containerAclText' || true; test -s '$containerAclText'"
    ) -Operation "Verify archive contains ACL SQL"
    $aclLines = Get-ContainerText -DockerArgs @("exec","-i",$Container,"wc","-l",$containerAclText) -Operation "Count archived ACL statements"
    $null = Invoke-DockerChecked -DockerArgs @("cp",($Container + ":" + $containerAclText),$aclTextPath) -Operation "Save archived ACL statements"

    Write-Host "Capturing ACL manifest immediately after pg_dump..."
    $manifestAfter = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d",$Database,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture post-backup ACL manifest"
    if ($manifestBefore -cne $manifestAfter) {
        throw "ACL manifest changed during backup. Archive retained for investigation but is NOT a verified current-state backup."
    }

    $sessionsAfter = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1","-c",$sessionCheckSql
    ) -Operation "Check E2E client sessions after backup"
    if ($sessionsAfter -ne "0") {
        throw "E2E client connections appeared during backup ($sessionsAfter). Archive retained but not marked verified."
    }

    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($manifestPath,($manifestAfter + [Environment]::NewLine),$utf8NoBom)

    $archiveHash = Get-FileHash -LiteralPath $archivePath -Algorithm SHA256
    ($archiveHash.Hash + "  " + [IO.Path]::GetFileName($archivePath)) | Out-File -LiteralPath $hashPath -Encoding ascii
    $manifestHash = Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256
    ($manifestHash.Hash + "  " + [IO.Path]::GetFileName($manifestPath)) | Out-File -LiteralPath $manifestHashPath -Encoding ascii

    Write-Host ""
    Write-Host "CURRENT-STATE BACKUP AND ACL MANIFEST CAPTURE PASSED."
    Write-Host "Archive:       $archivePath"
    Write-Host "Bytes:         $($archive.Length)"
    Write-Host "SHA256:        $($archiveHash.Hash)"
    Write-Host "TOC:           $listPath"
    Write-Host "ACL manifest:  $manifestPath"
    Write-Host "ACL SHA256:    $($manifestHash.Hash)"
    Write-Host "ACL SQL lines: $aclLines"
    Write-Host "ACL evidence:  $aclTextPath"
    Write-Host ""
    Write-Host "Archive readability and stable ACL state across the dump window are verified; isolated restore + manifest comparison is still required."
} catch {
    Write-Error $_
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive $containerVerifyCopy $containerManifestSql $containerCatalogSql $containerSchemaSql $containerAclText 2>$null | Out-Null
}
