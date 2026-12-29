[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$BackupFile,
    [Parameter(Mandatory = $true)][string]$BackupSha256File,
    [Parameter(Mandatory = $true)][string]$AclManifestFile,
    [Parameter(Mandatory = $true)][string]$AclManifestSha256File
)
$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$envFile = Join-Path $repoRoot ".env.local-e2e"
$composeFile = Join-Path $repoRoot "docker-compose.local-e2e.yml"
$pythonScript = Join-Path $PSScriptRoot "create_ja01_test_accounts.py"
$credentialsRoot = Join-Path $repoRoot "artifacts\postgres-e2e\credentials"
$previousMigrationUrl = [Environment]::GetEnvironmentVariable("APP_MIGRATION_DATABASE_URL", "Process")
$previousCredentialPath = [Environment]::GetEnvironmentVariable("JA01_CREDENTIALS_FILE", "Process")
$previousExpectedOwnerUserId = [Environment]::GetEnvironmentVariable("JA01_EXPECTED_OWNER_USER_ID", "Process")

function Read-PrivateEnvFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Required private environment file is missing: $Path" }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $value = $line.Trim()
        if (-not $value -or $value.StartsWith("#") -or -not $value.Contains("=")) { continue }
        $parts = $value.Split("=", 2)
        $values[$parts[0].Trim()] = $parts[1].Trim().Trim('"').Trim("'")
    }
    return $values
}
function Require-EnvValue([hashtable]$Values, [string]$Key) {
    if (-not $Values.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace($Values[$Key])) {
        throw "Missing required setting $Key in .env.local-e2e."
    }
    return [string]$Values[$Key]
}
function Assert-Sha256Evidence([string]$TargetPath, [string]$HashPath) {
    if (-not (Test-Path -LiteralPath $TargetPath -PathType Leaf)) { throw "Backup evidence file is missing: $TargetPath" }
    if (-not (Test-Path -LiteralPath $HashPath -PathType Leaf)) { throw "SHA256 evidence file is missing: $HashPath" }
    $line = (Get-Content -LiteralPath $HashPath -Raw).Trim()
    if ($line -notmatch '^([A-Fa-f0-9]{64})\s+(.+)$') { throw "SHA256 evidence has an unexpected format: $HashPath" }
    if ($Matches[2].Trim() -ne [IO.Path]::GetFileName($TargetPath)) { throw "SHA256 evidence does not name the supplied file: $HashPath" }
    $actual = (Get-FileHash -LiteralPath $TargetPath -Algorithm SHA256).Hash
    if ($actual -ne $Matches[1].ToUpperInvariant()) { throw "SHA256 verification failed for: $TargetPath" }
}
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw "Docker CLI is not available." }
    if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf)) { throw "JA-01 Python script is missing." }
    $expectedOwnerUserId = [guid]::Empty
    if ([string]::IsNullOrWhiteSpace($env:JA01_EXPECTED_OWNER_USER_ID) -or
        -not [guid]::TryParse($env:JA01_EXPECTED_OWNER_USER_ID, [ref]$expectedOwnerUserId)) {
        throw "Set JA01_EXPECTED_OWNER_USER_ID to the confirmed existing Owner user UUID before running."
    }
    $env:JA01_EXPECTED_OWNER_USER_ID = $expectedOwnerUserId.ToString()

    $e2e = Read-PrivateEnvFile $envFile
    if ((Require-EnvValue $e2e "LOCAL_E2E_POSTGRES_DB") -ne "gametest_ai_e2e") { throw "Refusing to run outside gametest_ai_e2e." }
    if ((Require-EnvValue $e2e "LOCAL_E2E_MIGRATOR_USER") -ne "gametest_e2e_migrator") { throw "Unexpected E2E Migrator login role." }
    $migratorPassword = Require-EnvValue $e2e "LOCAL_E2E_MIGRATOR_PASSWORD"
    $port = Require-EnvValue $e2e "LOCAL_E2E_POSTGRES_PORT"
    if ($port -notmatch '^\d{1,5}$' -or [int]$port -lt 1 -or [int]$port -gt 65535) { throw "LOCAL_E2E_POSTGRES_PORT is invalid." }
    $encodedPassword = [Uri]::EscapeDataString($migratorPassword)
    $env:APP_MIGRATION_DATABASE_URL = "postgresql+asyncpg://gametest_e2e_migrator:$encodedPassword@127.0.0.1:$port/gametest_ai_e2e"

    $backupPath = (Resolve-Path -LiteralPath $BackupFile).Path
    $backupHashPath = (Resolve-Path -LiteralPath $BackupSha256File).Path
    $manifestPath = (Resolve-Path -LiteralPath $AclManifestFile).Path
    $manifestHashPath = (Resolve-Path -LiteralPath $AclManifestSha256File).Path
    $stem = [IO.Path]::GetFileNameWithoutExtension($backupPath)
    if ([IO.Path]::GetFileName($backupPath) -notmatch '^gametest_ai_e2e-\d{8}-\d{6}\.dump$') { throw "Backup filename does not match the verified E2E backup convention." }
    if ([IO.Path]::GetFileName($backupHashPath) -ne "$stem.sha256.txt") { throw "Backup SHA256 filename does not match the archive." }
    if ([IO.Path]::GetFileName($manifestPath) -ne "$stem.acl.json") { throw "ACL Manifest filename does not match the archive." }
    if ([IO.Path]::GetFileName($manifestHashPath) -ne "$stem.acl.sha256.txt") { throw "ACL Manifest SHA256 filename does not match the archive." }
    Assert-Sha256Evidence $backupPath $backupHashPath
    Assert-Sha256Evidence $manifestPath $manifestHashPath
    $backupDirectory = Split-Path -Parent $backupPath
    $latest = Get-ChildItem -LiteralPath $backupDirectory -Filter "gametest_ai_e2e-*.dump" -File |
        Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
    if (-not $latest -or $latest.FullName -ne $backupPath) { throw "Supplied archive is not the latest backup in its directory. Create a fresh backup." }

    $composeFileArgs = @("-f", $composeFile)
    foreach ($project in @("gametest-ai-local", "gametest-ai-local-e2e")) {
        $composeArgs = @("compose", "--project-name", $project, "--profile", "runtime", "--env-file", $envFile) + $composeFileArgs
        $composeOutput = @(& docker @composeArgs ps --services --status running api worker 2>$null)
        $composeExitCode = $LASTEXITCODE

        if ($composeExitCode -ne 0) {
            throw "Could not verify API/Worker stop state for Compose project $project."
        }

        $running = @(
            $composeOutput |
                ForEach-Object { ([string]$_).Trim() } |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
        )

        $unexpected = @($running | Where-Object { $_ -notin @("api", "worker") })
        if ($unexpected.Count -gt 0) {
            throw "Unexpected service names returned by Compose for project $project."
        }

        if ($running.Count -gt 0) {
            throw "API/Worker containers are running in $project. Stop them separately; this script never stops services."
        }
    }

    New-Item -ItemType Directory -Force -Path $credentialsRoot | Out-Null
    $runName = "ja01-" + (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + [guid]::NewGuid().ToString("N").Substring(0, 8)
    $credentialDirectory = Join-Path $credentialsRoot $runName
    New-Item -ItemType Directory -Path $credentialDirectory | Out-Null
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    & icacls.exe $credentialDirectory /inheritance:r /grant:r "$($identity):(OI)(CI)F" "NT AUTHORITY\SYSTEM:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not restrict initial-credential directory ACL." }
    $credentialAcl = Get-Acl -LiteralPath $credentialDirectory
    if (-not $credentialAcl.AreAccessRulesProtected) {
        throw "Initial-credential directory still inherits ACL entries."
    }
    $credentialRules = @($credentialAcl.Access)
    if ($credentialRules.Count -ne 2) {
        throw "Initial-credential directory ACL must contain exactly the current user and SYSTEM."
    }
    $expectedIdentities = @($identity, "NT AUTHORITY\SYSTEM")
    foreach ($rule in $credentialRules) {
        if ($rule.IdentityReference.Value -notin $expectedIdentities -or
            $rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
            ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -ne
                [Security.AccessControl.FileSystemRights]::FullControl) {
            throw "Initial-credential directory ACL does not match the required restricted access."
        }
    }
    $actualIdentitySet = (@($credentialRules | ForEach-Object { $_.IdentityReference.Value }) | Sort-Object) -join "|"
    $expectedIdentitySet = (@($expectedIdentities) | Sort-Object) -join "|"
    if ($actualIdentitySet -ne $expectedIdentitySet) {
        throw "Initial-credential directory ACL identity set is unexpected."
    }

    $credentialFile = Join-Path $credentialDirectory "initial-credentials.json"

    $env:JA01_CREDENTIALS_FILE = $credentialFile
    $venvPython = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $venvPython -PathType Leaf) { $python = $venvPython }
    else { $python = (Get-Command python -ErrorAction Stop).Source }

    Write-Host "JA-01 preflight: gametest_ai_e2e / gametest_e2e_migrator → gametest_e2e_owner."
    Write-Host "Confirmed Owner identity UUID guard is configured."
    Write-Host "Latest backup and ACL Manifest SHA256 checks passed; API/Worker are stopped."
    Write-Host "This script will not stop/start services, run migrations, or alter Docker volumes."
    & $python $pythonScript
    if ($LASTEXITCODE -ne 0) { throw "JA-01 account creation failed (exit=$LASTEXITCODE)." }
    Write-Host "Initial credentials are stored in the protected local file:"
    Write-Host $credentialFile
    Write-Host "Read locally and distribute securely. Never paste or commit its contents."
}
catch {
    [Console]::Error.WriteLine("JA-01 wrapper failed: {0}", $_.Exception.Message)
    exit 1
}
finally {
    [Environment]::SetEnvironmentVariable("APP_MIGRATION_DATABASE_URL", $previousMigrationUrl, "Process")
    [Environment]::SetEnvironmentVariable("JA01_CREDENTIALS_FILE", $previousCredentialPath, "Process")
    [Environment]::SetEnvironmentVariable("JA01_EXPECTED_OWNER_USER_ID", $previousExpectedOwnerUserId, "Process")
}
