[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [string]$Container = "gametest-ai-local-e2e-postgres-1",
    [string]$DbUser = "gametest_admin",
    [string]$RestoreDatabase = "gametest_ai_e2e_restore_drill_20261207",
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

$containerArchive = "/tmp/gametest-ai-restore-drill-$([guid]::NewGuid().ToString('N')).dump"
$databaseCreated = $false

try {
    $null = Get-Command docker -ErrorAction Stop
    $resolvedBackup = (Resolve-Path -LiteralPath $BackupFile).Path
    if ((Get-Item -LiteralPath $resolvedBackup).Length -le 0) {
        throw "Backup file is empty."
    }
    if ($RestoreDatabase -eq $SourceDatabase) {
        throw "Refusing to restore into the source database."
    }
    if ($RestoreDatabase -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') {
        throw "Restore database name must be a simple PostgreSQL identifier."
    }

    $state = Invoke-DockerChecked -DockerArgs @("inspect", "--format", "{{.State.Status}}", $Container) -Operation "Inspect PostgreSQL container"
    if (($state | Out-String).Trim() -ne "running") {
        throw "Container '$Container' is not running."
    }

    $exists = Invoke-DockerChecked -DockerArgs @(
        "exec", "-i", $Container, "psql", "-X", "-w", "-U", $DbUser,
        "-d", "postgres", "-At", "-v", "ON_ERROR_STOP=1",
        "-c", ("SELECT count(*) FROM pg_database WHERE datname = '" + $RestoreDatabase + "'")
    ) -Operation "Check isolated restore database name"
    if (($exists | Out-String).Trim() -ne "0") {
        throw "Database '$RestoreDatabase' already exists. Refusing to overwrite or drop it."
    }

    Write-Host "Copying backup archive into the PostgreSQL container..."
    $null = Invoke-DockerChecked -DockerArgs @("cp", $resolvedBackup, ($Container + ":" + $containerArchive)) -Operation "Copy backup into container"

    Write-Host "Creating isolated restore database '$RestoreDatabase' (source '$SourceDatabase' remains untouched)..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec", "-i", $Container, "createdb", "-w", "-U", $DbUser,
        "-T", "template0", "-O", $RestoreOwner, $RestoreDatabase
    ) -Operation "Create isolated restore database"
    $databaseCreated = $true

    Write-Host "Restoring archive with --exit-on-error..."
    $null = Invoke-DockerChecked -DockerArgs @(
        "exec", "-i", $Container, "pg_restore", "-w", "--exit-on-error",
        "-U", $DbUser, "-d", $RestoreDatabase, $containerArchive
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

  IF table_count <> 34 THEN
    RAISE EXCEPTION 'Expected 34 ordinary tables, found %', table_count;
  END IF;
  IF function_count <> 11 THEN
    RAISE EXCEPTION 'Expected 11 public functions, found %', function_count;
  END IF;
  IF fk_count <> 75 OR validated_fk_count <> 75 THEN
    RAISE EXCEPTION 'Expected 75/75 validated foreign keys, found %/%', validated_fk_count, fk_count;
  END IF;
  IF enabled_trigger_count <> 13 THEN
    RAISE EXCEPTION 'Expected 13 enabled user triggers, found %', enabled_trigger_count;
  END IF;
  IF alembic_revision <> '0016_auth_refresh_sessions' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', alembic_revision;
  END IF;

  RAISE NOTICE 'RESTORE_DRILL_PASS tables=%, functions=%, fks=%/%, enabled_triggers=%, alembic=%',
    table_count, function_count, validated_fk_count, fk_count,
    enabled_trigger_count, alembic_revision;
END
$body$;
'@
    $verificationSql = $verificationSql.Replace("__RESTORE_DB__", $RestoreDatabase)
    $verificationSql | & docker exec -i $Container psql -X -w -U $DbUser -d $RestoreDatabase -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) {
        throw "Post-restore catalog verification failed."
    }

    Write-Host ""
    Write-Host "BACKUP RESTORE DRILL PASSED."
    Write-Host "Source database was not targeted: $SourceDatabase"
    Write-Host "Verified isolated database: $RestoreDatabase"
    Write-Host "The restore database is intentionally retained for inspection."
    Write-Host "Do not drop it until its evidence has been reviewed."
} catch {
    Write-Error $_
    if ($databaseCreated) {
        Write-Warning "Restore database '$RestoreDatabase' may be partially restored. It has NOT been dropped; inspect it before any cleanup."
    }
    exit 1
} finally {
    & docker exec $Container rm -f $containerArchive 2>$null | Out-Null
}
