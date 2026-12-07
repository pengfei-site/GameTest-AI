[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [Parameter(Mandatory = $true)]
    [string]$AclManifestFile,
    [Parameter(Mandatory = $true)]
    [string]$RestoreDatabase,
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$DbUser = "gametest_admin",
    [string]$RestoreOwner = "gametest_e2e_owner"
)

$ErrorActionPreference = "Stop"
$SourceDatabase = "gametest_ai_e2e"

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
$containerArchive = "/tmp/gametest-ai-restore-$token.dump"
$containerManifestSql = "/tmp/gametest-ai-restore-$token.manifest.sql"
$databaseCreated = $false

try {
    $null = Get-Command docker -ErrorAction Stop
    $resolvedBackup = (Resolve-Path -LiteralPath $BackupFile).Path
    $resolvedManifest = (Resolve-Path -LiteralPath $AclManifestFile).Path
    if ((Get-Item -LiteralPath $resolvedBackup).Length -le 0) { throw "Backup archive is empty." }
    if ((Get-Item -LiteralPath $resolvedManifest).Length -le 0) { throw "ACL manifest is empty." }
    if ($resolvedManifest -notmatch '\.acl\.json    if ($RestoreDatabase -eq $SourceDatabase) { throw "Refusing to restore into the source database." }
    if ($RestoreDatabase -notmatch '^gametest_ai_e2e_[a-zA-Z0-9_]+$') {
        throw "Restore database must be a new gametest_ai_e2e_* name."
    }
    if ($RestoreOwner -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') { throw "RestoreOwner must be a simple PostgreSQL identifier." }

    $expectedManifestHashPath = $resolvedManifest -replace '\.acl\.json$','.acl.sha256.txt'
    if (-not (Test-Path -LiteralPath $expectedManifestHashPath)) {
        throw "ACL manifest SHA256 file is missing: $expectedManifestHashPath"
    }
    $manifestHash = Get-FileHash -LiteralPath $resolvedManifest -Algorithm SHA256
    $hashLine = (Get-Content -LiteralPath $expectedManifestHashPath -TotalCount 1).Trim()
    if ($hashLine -notmatch ('^' + [regex]::Escape($manifestHash.Hash) + '\s+')) {
        throw "ACL manifest SHA256 verification failed."
    }

    $expected = Get-Content -LiteralPath $resolvedManifest -Raw | ConvertFrom-Json
    if ($expected.database.owner -ne $RestoreOwner) {
        throw "RestoreOwner '$RestoreOwner' does not match manifest database owner '$($expected.database.owner)'."
    }

    $state = Get-ContainerText -DockerArgs @("inspect","--format","{{.State.Status}}",$Container) -Operation "Inspect PostgreSQL container"
    if ($state -ne "running") { throw "Container '$Container' is not running." }

    $exists = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1",
        "-c",("SELECT count(*) FROM pg_database WHERE datname = '" + $RestoreDatabase + "'")
    ) -Operation "Check isolated restore database name"
    if ($exists -ne "0") { throw "Database '$RestoreDatabase' already exists. Refusing to overwrite or drop it." }

    $scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
    $manifestSqlPath = Join-Path $scriptDirectory "00_capture_acl_manifest.sql"
    if (-not (Test-Path -LiteralPath $manifestSqlPath)) { throw "Missing ACL manifest SQL: $manifestSqlPath" }

    Write-Host "Copying backup and ACL capture SQL into the PostgreSQL container..."
    $null = Invoke-DockerChecked -DockerArgs @("cp",$resolvedBackup,($Container + ":" + $containerArchive)) -Operation "Copy backup into container"
    $null = Invoke-DockerChecked -DockerArgs @("cp",$manifestSqlPath,($Container + ":" + $containerManifestSql)) -Operation "Copy ACL manifest SQL"

    Write-Host "Creating isolated restore database '$RestoreDatabase'..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"createdb","-w","-U",$DbUser,"-T","template0","-O",$RestoreOwner,$RestoreDatabase
    ) -Operation "Create isolated restore database"
    $databaseCreated = $true

    # pg_dump custom archives do not carry database-level ACLs. Rebuild the
    # E2E database CONNECT allowlist explicitly; the manifest comparison below
    # fails closed if this policy does not match the source snapshot.
    $databaseAclSql = @'
REVOKE ALL PRIVILEGES ON DATABASE "__RESTORE_DB__" FROM PUBLIC, postgres, gametest_e2e, gametest_e2e_migrator;
GRANT CONNECT ON DATABASE "__RESTORE_DB__" TO gametest_e2e, gametest_e2e_migrator;
'@
    $databaseAclSql = $databaseAclSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $databaseAclSql | & docker exec -i $Container psql -X -w -U $DbUser -d postgres -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply isolated restore database CONNECT ACL." }

    Write-Host "Restoring archive with --exit-on-error..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_restore","-w","--exit-on-error","-U",$DbUser,"-d",$RestoreDatabase,$containerArchive
    ) -Operation "Restore backup into isolated database"

    $verificationSql = @'
DO $body$
DECLARE
  table_count integer;
  function_count integer;
  fk_count integer;
  validated_fk_count integer;
  enabled_trigger_count integer;
  alembic_revision text;
BEGIN
  IF current_database() <> '__RESTORE_DB__' THEN
    RAISE EXCEPTION 'Connected to unexpected database: %', current_database();
  END IF;
  SELECT count(*) INTO table_count
  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND c.relkind IN ('r','p');
  SELECT count(*) INTO function_count
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
  WHERE n.nspname='public' AND p.prokind='f';
  SELECT count(*), count(*) FILTER (WHERE convalidated)
    INTO fk_count, validated_fk_count
  FROM pg_constraint con
  JOIN pg_class c ON c.oid=con.conrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND con.contype='f';
  SELECT count(*) INTO enabled_trigger_count
  FROM pg_trigger t
  JOIN pg_class c ON c.oid=t.tgrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O';
  SELECT version_num INTO alembic_revision FROM public.alembic_version;

  IF table_count <> 34 THEN RAISE EXCEPTION 'Expected 34 ordinary tables, found %', table_count; END IF;
  IF function_count <> 11 THEN RAISE EXCEPTION 'Expected 11 public functions, found %', function_count; END IF;
  IF fk_count <> 75 OR validated_fk_count <> 75 THEN
    RAISE EXCEPTION 'Expected 75/75 validated foreign keys, found %/%', validated_fk_count, fk_count;
  END IF;
  IF enabled_trigger_count <> 13 THEN RAISE EXCEPTION 'Expected 13 enabled user triggers, found %', enabled_trigger_count; END IF;
  IF alembic_revision <> '0016_auth_refresh_sessions' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', alembic_revision;
  END IF;
  RAISE NOTICE 'RESTORE_STRUCTURE_DATA_PASS tables=%, functions=%, fks=%/%, enabled_triggers=%, alembic=%',
    table_count,function_count,validated_fk_count,fk_count,enabled_trigger_count,alembic_revision;
END
$body$;
'@
    $verificationSql = $verificationSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $verificationSql | & docker exec -i $Container psql -X -w -U $DbUser -d $RestoreDatabase -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Post-restore structure/data verification failed." }

    Write-Host "Capturing restored ACL manifest for exact comparison..."
    $actualManifest = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-q","-w","-U",$DbUser,"-d",$RestoreDatabase,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture restored ACL manifest"
    $expectedText = [System.IO.File]::ReadAllText($resolvedManifest).Trim()
    $actualManifestPath = Join-Path (Split-Path -Parent $resolvedManifest) "$RestoreDatabase.actual-acl.json"
    if (Test-Path -LiteralPath $actualManifestPath) {
        throw "Refusing to overwrite existing restored ACL evidence: $actualManifestPath"
    }
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($actualManifestPath,($actualManifest + [Environment]::NewLine),$utf8NoBom)

    if ($expectedText -cne $actualManifest) {
        throw "ACL manifest comparison FAILED. Expected: $resolvedManifest; actual: $actualManifestPath. Restore database retained for inspection."
    }

    Write-Host ""
    Write-Host "RESTORE_STRUCTURE_DATA_PASS"
    Write-Host "RESTORE_ACL_MANIFEST_PASS"
    Write-Host "Source database was not targeted: $SourceDatabase"
    Write-Host "Verified isolated database: $RestoreDatabase"
    Write-Host "ACL manifest: $actualManifestPath"
    Write-Host "The restore database is intentionally retained for inspection."
} catch {
    Write-Error $_
    if ($databaseCreated) {
        Write-Warning "Restore database '$RestoreDatabase' may be partially restored. It has NOT been dropped; inspect it before any cleanup."
    }
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive $containerManifestSql 2>$null | Out-Null
}
 -or $resolvedBackup -notmatch '\.dump    if ($RestoreDatabase -eq $SourceDatabase) { throw "Refusing to restore into the source database." }
    if ($RestoreDatabase -notmatch '^gametest_ai_e2e_[a-zA-Z0-9_]+$') {
        throw "Restore database must be a new gametest_ai_e2e_* name."
    }
    if ($RestoreOwner -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') { throw "RestoreOwner must be a simple PostgreSQL identifier." }

    $expectedManifestHashPath = $resolvedManifest -replace '\.acl\.json$','.acl.sha256.txt'
    if (-not (Test-Path -LiteralPath $expectedManifestHashPath)) {
        throw "ACL manifest SHA256 file is missing: $expectedManifestHashPath"
    }
    $manifestHash = Get-FileHash -LiteralPath $resolvedManifest -Algorithm SHA256
    $hashLine = (Get-Content -LiteralPath $expectedManifestHashPath -TotalCount 1).Trim()
    if ($hashLine -notmatch ('^' + [regex]::Escape($manifestHash.Hash) + '\s+')) {
        throw "ACL manifest SHA256 verification failed."
    }

    $expected = Get-Content -LiteralPath $resolvedManifest -Raw | ConvertFrom-Json
    if ($expected.database.owner -ne $RestoreOwner) {
        throw "RestoreOwner '$RestoreOwner' does not match manifest database owner '$($expected.database.owner)'."
    }

    $state = Get-ContainerText -DockerArgs @("inspect","--format","{{.State.Status}}",$Container) -Operation "Inspect PostgreSQL container"
    if ($state -ne "running") { throw "Container '$Container' is not running." }

    $exists = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1",
        "-c",("SELECT count(*) FROM pg_database WHERE datname = '" + $RestoreDatabase + "'")
    ) -Operation "Check isolated restore database name"
    if ($exists -ne "0") { throw "Database '$RestoreDatabase' already exists. Refusing to overwrite or drop it." }

    $scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
    $manifestSqlPath = Join-Path $scriptDirectory "00_capture_acl_manifest.sql"
    if (-not (Test-Path -LiteralPath $manifestSqlPath)) { throw "Missing ACL manifest SQL: $manifestSqlPath" }

    Write-Host "Copying backup and ACL capture SQL into the PostgreSQL container..."
    $null = Invoke-DockerChecked -DockerArgs @("cp",$resolvedBackup,($Container + ":" + $containerArchive)) -Operation "Copy backup into container"
    $null = Invoke-DockerChecked -DockerArgs @("cp",$manifestSqlPath,($Container + ":" + $containerManifestSql)) -Operation "Copy ACL manifest SQL"

    Write-Host "Creating isolated restore database '$RestoreDatabase'..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"createdb","-w","-U",$DbUser,"-T","template0","-O",$RestoreOwner,$RestoreDatabase
    ) -Operation "Create isolated restore database"
    $databaseCreated = $true

    # pg_dump custom archives do not carry database-level ACLs. Rebuild the
    # E2E database CONNECT allowlist explicitly; the manifest comparison below
    # fails closed if this policy does not match the source snapshot.
    $databaseAclSql = @'
REVOKE ALL PRIVILEGES ON DATABASE "__RESTORE_DB__" FROM PUBLIC, postgres, gametest_e2e, gametest_e2e_migrator;
GRANT CONNECT ON DATABASE "__RESTORE_DB__" TO gametest_e2e, gametest_e2e_migrator;
'@
    $databaseAclSql = $databaseAclSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $databaseAclSql | & docker exec -i $Container psql -X -w -U $DbUser -d postgres -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply isolated restore database CONNECT ACL." }

    Write-Host "Restoring archive with --exit-on-error..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_restore","-w","--exit-on-error","-U",$DbUser,"-d",$RestoreDatabase,$containerArchive
    ) -Operation "Restore backup into isolated database"

    $verificationSql = @'
DO $body$
DECLARE
  table_count integer;
  function_count integer;
  fk_count integer;
  validated_fk_count integer;
  enabled_trigger_count integer;
  alembic_revision text;
BEGIN
  IF current_database() <> '__RESTORE_DB__' THEN
    RAISE EXCEPTION 'Connected to unexpected database: %', current_database();
  END IF;
  SELECT count(*) INTO table_count
  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND c.relkind IN ('r','p');
  SELECT count(*) INTO function_count
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
  WHERE n.nspname='public' AND p.prokind='f';
  SELECT count(*), count(*) FILTER (WHERE convalidated)
    INTO fk_count, validated_fk_count
  FROM pg_constraint con
  JOIN pg_class c ON c.oid=con.conrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND con.contype='f';
  SELECT count(*) INTO enabled_trigger_count
  FROM pg_trigger t
  JOIN pg_class c ON c.oid=t.tgrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O';
  SELECT version_num INTO alembic_revision FROM public.alembic_version;

  IF table_count <> 34 THEN RAISE EXCEPTION 'Expected 34 ordinary tables, found %', table_count; END IF;
  IF function_count <> 11 THEN RAISE EXCEPTION 'Expected 11 public functions, found %', function_count; END IF;
  IF fk_count <> 75 OR validated_fk_count <> 75 THEN
    RAISE EXCEPTION 'Expected 75/75 validated foreign keys, found %/%', validated_fk_count, fk_count;
  END IF;
  IF enabled_trigger_count <> 13 THEN RAISE EXCEPTION 'Expected 13 enabled user triggers, found %', enabled_trigger_count; END IF;
  IF alembic_revision <> '0016_auth_refresh_sessions' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', alembic_revision;
  END IF;
  RAISE NOTICE 'RESTORE_STRUCTURE_DATA_PASS tables=%, functions=%, fks=%/%, enabled_triggers=%, alembic=%',
    table_count,function_count,validated_fk_count,fk_count,enabled_trigger_count,alembic_revision;
END
$body$;
'@
    $verificationSql = $verificationSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $verificationSql | & docker exec -i $Container psql -X -w -U $DbUser -d $RestoreDatabase -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Post-restore structure/data verification failed." }

    Write-Host "Capturing restored ACL manifest for exact comparison..."
    $actualManifest = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-q","-w","-U",$DbUser,"-d",$RestoreDatabase,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture restored ACL manifest"
    $expectedText = [System.IO.File]::ReadAllText($resolvedManifest).Trim()
    $actualManifestPath = Join-Path (Split-Path -Parent $resolvedManifest) "$RestoreDatabase.actual-acl.json"
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($actualManifestPath,($actualManifest + [Environment]::NewLine),$utf8NoBom)

    if ($expectedText -cne $actualManifest) {
        throw "ACL manifest comparison FAILED. Expected: $resolvedManifest; actual: $actualManifestPath. Restore database retained for inspection."
    }

    Write-Host ""
    Write-Host "RESTORE_STRUCTURE_DATA_PASS"
    Write-Host "RESTORE_ACL_MANIFEST_PASS"
    Write-Host "Source database was not targeted: $SourceDatabase"
    Write-Host "Verified isolated database: $RestoreDatabase"
    Write-Host "ACL manifest: $actualManifestPath"
    Write-Host "The restore database is intentionally retained for inspection."
} catch {
    Write-Error $_
    if ($databaseCreated) {
        Write-Warning "Restore database '$RestoreDatabase' may be partially restored. It has NOT been dropped; inspect it before any cleanup."
    }
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive $containerManifestSql 2>$null | Out-Null
}
) {
        throw "Expected a .dump archive and its matching .acl.json manifest."
    }
    $archiveHashPath = $resolvedBackup -replace '\.dump    if ($RestoreDatabase -eq $SourceDatabase) { throw "Refusing to restore into the source database." }
    if ($RestoreDatabase -notmatch '^gametest_ai_e2e_[a-zA-Z0-9_]+$') {
        throw "Restore database must be a new gametest_ai_e2e_* name."
    }
    if ($RestoreOwner -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') { throw "RestoreOwner must be a simple PostgreSQL identifier." }

    $expectedManifestHashPath = $resolvedManifest -replace '\.acl\.json$','.acl.sha256.txt'
    if (-not (Test-Path -LiteralPath $expectedManifestHashPath)) {
        throw "ACL manifest SHA256 file is missing: $expectedManifestHashPath"
    }
    $manifestHash = Get-FileHash -LiteralPath $resolvedManifest -Algorithm SHA256
    $hashLine = (Get-Content -LiteralPath $expectedManifestHashPath -TotalCount 1).Trim()
    if ($hashLine -notmatch ('^' + [regex]::Escape($manifestHash.Hash) + '\s+')) {
        throw "ACL manifest SHA256 verification failed."
    }

    $expected = Get-Content -LiteralPath $resolvedManifest -Raw | ConvertFrom-Json
    if ($expected.database.owner -ne $RestoreOwner) {
        throw "RestoreOwner '$RestoreOwner' does not match manifest database owner '$($expected.database.owner)'."
    }

    $state = Get-ContainerText -DockerArgs @("inspect","--format","{{.State.Status}}",$Container) -Operation "Inspect PostgreSQL container"
    if ($state -ne "running") { throw "Container '$Container' is not running." }

    $exists = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1",
        "-c",("SELECT count(*) FROM pg_database WHERE datname = '" + $RestoreDatabase + "'")
    ) -Operation "Check isolated restore database name"
    if ($exists -ne "0") { throw "Database '$RestoreDatabase' already exists. Refusing to overwrite or drop it." }

    $scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
    $manifestSqlPath = Join-Path $scriptDirectory "00_capture_acl_manifest.sql"
    if (-not (Test-Path -LiteralPath $manifestSqlPath)) { throw "Missing ACL manifest SQL: $manifestSqlPath" }

    Write-Host "Copying backup and ACL capture SQL into the PostgreSQL container..."
    $null = Invoke-DockerChecked -DockerArgs @("cp",$resolvedBackup,($Container + ":" + $containerArchive)) -Operation "Copy backup into container"
    $null = Invoke-DockerChecked -DockerArgs @("cp",$manifestSqlPath,($Container + ":" + $containerManifestSql)) -Operation "Copy ACL manifest SQL"

    Write-Host "Creating isolated restore database '$RestoreDatabase'..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"createdb","-w","-U",$DbUser,"-T","template0","-O",$RestoreOwner,$RestoreDatabase
    ) -Operation "Create isolated restore database"
    $databaseCreated = $true

    # pg_dump custom archives do not carry database-level ACLs. Rebuild the
    # E2E database CONNECT allowlist explicitly; the manifest comparison below
    # fails closed if this policy does not match the source snapshot.
    $databaseAclSql = @'
REVOKE ALL PRIVILEGES ON DATABASE "__RESTORE_DB__" FROM PUBLIC, postgres, gametest_e2e, gametest_e2e_migrator;
GRANT CONNECT ON DATABASE "__RESTORE_DB__" TO gametest_e2e, gametest_e2e_migrator;
'@
    $databaseAclSql = $databaseAclSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $databaseAclSql | & docker exec -i $Container psql -X -w -U $DbUser -d postgres -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply isolated restore database CONNECT ACL." }

    Write-Host "Restoring archive with --exit-on-error..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_restore","-w","--exit-on-error","-U",$DbUser,"-d",$RestoreDatabase,$containerArchive
    ) -Operation "Restore backup into isolated database"

    $verificationSql = @'
DO $body$
DECLARE
  table_count integer;
  function_count integer;
  fk_count integer;
  validated_fk_count integer;
  enabled_trigger_count integer;
  alembic_revision text;
BEGIN
  IF current_database() <> '__RESTORE_DB__' THEN
    RAISE EXCEPTION 'Connected to unexpected database: %', current_database();
  END IF;
  SELECT count(*) INTO table_count
  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND c.relkind IN ('r','p');
  SELECT count(*) INTO function_count
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
  WHERE n.nspname='public' AND p.prokind='f';
  SELECT count(*), count(*) FILTER (WHERE convalidated)
    INTO fk_count, validated_fk_count
  FROM pg_constraint con
  JOIN pg_class c ON c.oid=con.conrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND con.contype='f';
  SELECT count(*) INTO enabled_trigger_count
  FROM pg_trigger t
  JOIN pg_class c ON c.oid=t.tgrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O';
  SELECT version_num INTO alembic_revision FROM public.alembic_version;

  IF table_count <> 34 THEN RAISE EXCEPTION 'Expected 34 ordinary tables, found %', table_count; END IF;
  IF function_count <> 11 THEN RAISE EXCEPTION 'Expected 11 public functions, found %', function_count; END IF;
  IF fk_count <> 75 OR validated_fk_count <> 75 THEN
    RAISE EXCEPTION 'Expected 75/75 validated foreign keys, found %/%', validated_fk_count, fk_count;
  END IF;
  IF enabled_trigger_count <> 13 THEN RAISE EXCEPTION 'Expected 13 enabled user triggers, found %', enabled_trigger_count; END IF;
  IF alembic_revision <> '0016_auth_refresh_sessions' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', alembic_revision;
  END IF;
  RAISE NOTICE 'RESTORE_STRUCTURE_DATA_PASS tables=%, functions=%, fks=%/%, enabled_triggers=%, alembic=%',
    table_count,function_count,validated_fk_count,fk_count,enabled_trigger_count,alembic_revision;
END
$body$;
'@
    $verificationSql = $verificationSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $verificationSql | & docker exec -i $Container psql -X -w -U $DbUser -d $RestoreDatabase -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Post-restore structure/data verification failed." }

    Write-Host "Capturing restored ACL manifest for exact comparison..."
    $actualManifest = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-q","-w","-U",$DbUser,"-d",$RestoreDatabase,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture restored ACL manifest"
    $expectedText = [System.IO.File]::ReadAllText($resolvedManifest).Trim()
    $actualManifestPath = Join-Path (Split-Path -Parent $resolvedManifest) "$RestoreDatabase.actual-acl.json"
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($actualManifestPath,($actualManifest + [Environment]::NewLine),$utf8NoBom)

    if ($expectedText -cne $actualManifest) {
        throw "ACL manifest comparison FAILED. Expected: $resolvedManifest; actual: $actualManifestPath. Restore database retained for inspection."
    }

    Write-Host ""
    Write-Host "RESTORE_STRUCTURE_DATA_PASS"
    Write-Host "RESTORE_ACL_MANIFEST_PASS"
    Write-Host "Source database was not targeted: $SourceDatabase"
    Write-Host "Verified isolated database: $RestoreDatabase"
    Write-Host "ACL manifest: $actualManifestPath"
    Write-Host "The restore database is intentionally retained for inspection."
} catch {
    Write-Error $_
    if ($databaseCreated) {
        Write-Warning "Restore database '$RestoreDatabase' may be partially restored. It has NOT been dropped; inspect it before any cleanup."
    }
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive $containerManifestSql 2>$null | Out-Null
}
,'.sha256.txt'
    if (-not (Test-Path -LiteralPath $archiveHashPath)) { throw "Archive SHA256 file is missing: $archiveHashPath" }
    $archiveHash = Get-FileHash -LiteralPath $resolvedBackup -Algorithm SHA256
    $archiveHashLine = (Get-Content -LiteralPath $archiveHashPath -TotalCount 1).Trim()
    if ($archiveHashLine -notmatch ('^' + [regex]::Escape($archiveHash.Hash) + '\s+')) {
        throw "Backup archive SHA256 verification failed."
    }
    if ($RestoreDatabase -eq $SourceDatabase) { throw "Refusing to restore into the source database." }
    if ($RestoreDatabase -notmatch '^gametest_ai_e2e_[a-zA-Z0-9_]+$') {
        throw "Restore database must be a new gametest_ai_e2e_* name."
    }
    if ($RestoreOwner -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') { throw "RestoreOwner must be a simple PostgreSQL identifier." }

    $expectedManifestHashPath = $resolvedManifest -replace '\.acl\.json$','.acl.sha256.txt'
    if (-not (Test-Path -LiteralPath $expectedManifestHashPath)) {
        throw "ACL manifest SHA256 file is missing: $expectedManifestHashPath"
    }
    $manifestHash = Get-FileHash -LiteralPath $resolvedManifest -Algorithm SHA256
    $hashLine = (Get-Content -LiteralPath $expectedManifestHashPath -TotalCount 1).Trim()
    if ($hashLine -notmatch ('^' + [regex]::Escape($manifestHash.Hash) + '\s+')) {
        throw "ACL manifest SHA256 verification failed."
    }

    $expected = Get-Content -LiteralPath $resolvedManifest -Raw | ConvertFrom-Json
    if ($expected.database.owner -ne $RestoreOwner) {
        throw "RestoreOwner '$RestoreOwner' does not match manifest database owner '$($expected.database.owner)'."
    }

    $state = Get-ContainerText -DockerArgs @("inspect","--format","{{.State.Status}}",$Container) -Operation "Inspect PostgreSQL container"
    if ($state -ne "running") { throw "Container '$Container' is not running." }

    $exists = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-w","-U",$DbUser,"-d","postgres","-At","-v","ON_ERROR_STOP=1",
        "-c",("SELECT count(*) FROM pg_database WHERE datname = '" + $RestoreDatabase + "'")
    ) -Operation "Check isolated restore database name"
    if ($exists -ne "0") { throw "Database '$RestoreDatabase' already exists. Refusing to overwrite or drop it." }

    $scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
    $manifestSqlPath = Join-Path $scriptDirectory "00_capture_acl_manifest.sql"
    if (-not (Test-Path -LiteralPath $manifestSqlPath)) { throw "Missing ACL manifest SQL: $manifestSqlPath" }

    Write-Host "Copying backup and ACL capture SQL into the PostgreSQL container..."
    $null = Invoke-DockerChecked -DockerArgs @("cp",$resolvedBackup,($Container + ":" + $containerArchive)) -Operation "Copy backup into container"
    $null = Invoke-DockerChecked -DockerArgs @("cp",$manifestSqlPath,($Container + ":" + $containerManifestSql)) -Operation "Copy ACL manifest SQL"

    Write-Host "Creating isolated restore database '$RestoreDatabase'..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"createdb","-w","-U",$DbUser,"-T","template0","-O",$RestoreOwner,$RestoreDatabase
    ) -Operation "Create isolated restore database"
    $databaseCreated = $true

    # pg_dump custom archives do not carry database-level ACLs. Rebuild the
    # E2E database CONNECT allowlist explicitly; the manifest comparison below
    # fails closed if this policy does not match the source snapshot.
    $databaseAclSql = @'
REVOKE ALL PRIVILEGES ON DATABASE "__RESTORE_DB__" FROM PUBLIC, postgres, gametest_e2e, gametest_e2e_migrator;
GRANT CONNECT ON DATABASE "__RESTORE_DB__" TO gametest_e2e, gametest_e2e_migrator;
'@
    $databaseAclSql = $databaseAclSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $databaseAclSql | & docker exec -i $Container psql -X -w -U $DbUser -d postgres -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply isolated restore database CONNECT ACL." }

    Write-Host "Restoring archive with --exit-on-error..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec","-i",$Container,"pg_restore","-w","--exit-on-error","-U",$DbUser,"-d",$RestoreDatabase,$containerArchive
    ) -Operation "Restore backup into isolated database"

    $verificationSql = @'
DO $body$
DECLARE
  table_count integer;
  function_count integer;
  fk_count integer;
  validated_fk_count integer;
  enabled_trigger_count integer;
  alembic_revision text;
BEGIN
  IF current_database() <> '__RESTORE_DB__' THEN
    RAISE EXCEPTION 'Connected to unexpected database: %', current_database();
  END IF;
  SELECT count(*) INTO table_count
  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND c.relkind IN ('r','p');
  SELECT count(*) INTO function_count
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
  WHERE n.nspname='public' AND p.prokind='f';
  SELECT count(*), count(*) FILTER (WHERE convalidated)
    INTO fk_count, validated_fk_count
  FROM pg_constraint con
  JOIN pg_class c ON c.oid=con.conrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND con.contype='f';
  SELECT count(*) INTO enabled_trigger_count
  FROM pg_trigger t
  JOIN pg_class c ON c.oid=t.tgrelid
  JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O';
  SELECT version_num INTO alembic_revision FROM public.alembic_version;

  IF table_count <> 34 THEN RAISE EXCEPTION 'Expected 34 ordinary tables, found %', table_count; END IF;
  IF function_count <> 11 THEN RAISE EXCEPTION 'Expected 11 public functions, found %', function_count; END IF;
  IF fk_count <> 75 OR validated_fk_count <> 75 THEN
    RAISE EXCEPTION 'Expected 75/75 validated foreign keys, found %/%', validated_fk_count, fk_count;
  END IF;
  IF enabled_trigger_count <> 13 THEN RAISE EXCEPTION 'Expected 13 enabled user triggers, found %', enabled_trigger_count; END IF;
  IF alembic_revision <> '0016_auth_refresh_sessions' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', alembic_revision;
  END IF;
  RAISE NOTICE 'RESTORE_STRUCTURE_DATA_PASS tables=%, functions=%, fks=%/%, enabled_triggers=%, alembic=%',
    table_count,function_count,validated_fk_count,fk_count,enabled_trigger_count,alembic_revision;
END
$body$;
'@
    $verificationSql = $verificationSql.Replace("__RESTORE_DB__",$RestoreDatabase)
    $verificationSql | & docker exec -i $Container psql -X -w -U $DbUser -d $RestoreDatabase -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "Post-restore structure/data verification failed." }

    Write-Host "Capturing restored ACL manifest for exact comparison..."
    $actualManifest = Get-ContainerText -DockerArgs @(
        "exec","-i",$Container,"psql","-X","-q","-w","-U",$DbUser,"-d",$RestoreDatabase,"-At","-v","ON_ERROR_STOP=1","-f",$containerManifestSql
    ) -Operation "Capture restored ACL manifest"
    $expectedText = [System.IO.File]::ReadAllText($resolvedManifest).Trim()
    $actualManifestPath = Join-Path (Split-Path -Parent $resolvedManifest) "$RestoreDatabase.actual-acl.json"
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($actualManifestPath,($actualManifest + [Environment]::NewLine),$utf8NoBom)

    if ($expectedText -cne $actualManifest) {
        throw "ACL manifest comparison FAILED. Expected: $resolvedManifest; actual: $actualManifestPath. Restore database retained for inspection."
    }

    Write-Host ""
    Write-Host "RESTORE_STRUCTURE_DATA_PASS"
    Write-Host "RESTORE_ACL_MANIFEST_PASS"
    Write-Host "Source database was not targeted: $SourceDatabase"
    Write-Host "Verified isolated database: $RestoreDatabase"
    Write-Host "ACL manifest: $actualManifestPath"
    Write-Host "The restore database is intentionally retained for inspection."
} catch {
    Write-Error $_
    if ($databaseCreated) {
        Write-Warning "Restore database '$RestoreDatabase' may be partially restored. It has NOT been dropped; inspect it before any cleanup."
    }
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive $containerManifestSql 2>$null | Out-Null
}
