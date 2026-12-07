[CmdletBinding()]
param(
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$Database = "gametest_ai_e2e",
    [string]$DbUser = "gametest_admin",
    [string]$OutputDirectory = ".\artifacts\postgres-e2e\backups"
)

$ErrorActionPreference = "Stop"

function Invoke-DockerChecked {
    param([string[]]$DockerArgs, [string]$Operation)
    $output = & docker @DockerArgs 2>&1
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$Operation failed (exit=$exitCode): $($output | Out-String)"
    }
    return $output
}

$containerArchive = "/tmp/gametest-ai-e2e-$([guid]::NewGuid().ToString('N')).dump"
$containerVerifyCopy = "$containerArchive.verify"

try {
    $null = Get-Command docker -ErrorAction Stop
    $state = Invoke-DockerChecked -DockerArgs @("inspect", "--format", "{{.State.Status}}", $Container) -Operation "Inspect PostgreSQL container"
    if (($state | Out-String).Trim() -ne "running") {
        throw "Container '$Container' is not running."
    }

    New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
    $resolvedOutput = (Resolve-Path -LiteralPath $OutputDirectory).Path
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $archivePath = Join-Path $resolvedOutput "gametest_ai_e2e-$stamp.dump"
    $listPath = Join-Path $resolvedOutput "gametest_ai_e2e-$stamp.toc.txt"
    $hashPath = Join-Path $resolvedOutput "gametest_ai_e2e-$stamp.sha256.txt"

    if (Test-Path -LiteralPath $archivePath) {
        throw "Refusing to overwrite existing backup: $archivePath"
    }

    Write-Host "Creating PostgreSQL custom-format backup (this operation does not modify the database)..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec", "-i", $Container, "pg_dump", "-w", "-Fc",
        "-U", $DbUser, "-d", $Database, "-f", $containerArchive
    ) -Operation "pg_dump"

    $null = Invoke-DockerChecked -DockerArgs @("cp", ($Container + ":" + $containerArchive), $archivePath) -Operation "Copy backup from container"

    $archive = Get-Item -LiteralPath $archivePath
    if ($archive.Length -le 0) {
        throw "Backup archive is empty: $archivePath"
    }

    # Verify the archive can be parsed by the PostgreSQL client tools.
    $null = Invoke-DockerChecked -DockerArgs @("cp", $archivePath, ($Container + ":" + $containerVerifyCopy)) -Operation "Copy archive for integrity check"
    $toc = Invoke-DockerChecked -DockerArgs @(
        "exec", "-i", $Container, "pg_restore", "--list", $containerVerifyCopy
    ) -Operation "pg_restore archive integrity check"
    $toc | Out-File -LiteralPath $listPath -Encoding utf8

    $hash = Get-FileHash -LiteralPath $archivePath -Algorithm SHA256
    ($hash.Hash + "  " + [IO.Path]::GetFileName($archivePath)) |
        Out-File -LiteralPath $hashPath -Encoding ascii

    Write-Host ""
    Write-Host "BACKUP CREATED AND ARCHIVE INTEGRITY CHECK PASSED."
    Write-Host "Archive: $archivePath"
    Write-Host "Bytes:   $($archive.Length)"
    Write-Host "SHA256:  $($hash.Hash)"
    Write-Host "TOC:     $listPath"
    Write-Host "Hash:    $hashPath"
    Write-Host ""
    Write-Host "IMPORTANT: pg_restore --list validates archive readability only; it does NOT prove a successful database restore."
    Write-Host "A separate isolated-database restore test is still required before any migration write phase."
} catch {
    Write-Error $_
    exit 1
} finally {
    # Temporary files are in container /tmp, never in the PostgreSQL data volume.
    & docker exec $Container rm -f $containerArchive $containerVerifyCopy 2>$null | Out-Null
}
