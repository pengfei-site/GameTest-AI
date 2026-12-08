from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_compose_runtime_uses_neutral_project_and_preserves_postgres_volume() -> None:
    compose = (REPO_ROOT / "docker-compose.local-e2e.yml").read_text(encoding="utf-8")
    assert "name: gametest-ai-local" in compose
    assert compose.splitlines()[0] == "name: gametest-ai-local"
    assert "name: gametest-ai-local-e2e-pgdata" in compose  # existing data volume is immutable
    assert "    external: true" in compose
    assert "local_e2e_pgdata:/var/lib/postgresql/data" in compose
    assert "127.0.0.1:8000:8000" in compose
    assert "127.0.0.1:${LOCAL_E2E_POSTGRES_PORT:-55432}:5432" in compose


def test_environment_switch_hands_off_legacy_compose_project_without_volume_replacement() -> None:
    script = (REPO_ROOT / "scripts" / "switch-environment.ps1").read_text(encoding="utf-8")
    assert '$composeProjectName = "gametest-ai-local"' in script
    assert '$legacyComposeProjectName = "gametest-ai-local-e2e"' in script
    assert '"api", "worker", "postgres"' in script
    assert "gametest-ai-local-e2e-pgdata" in script
    assert "down -v" not in script
    assert "volume rm" not in script
    assert "docker volume prune" not in script


def test_api_and_worker_use_one_explicit_runtime_configuration() -> None:
    compose = (REPO_ROOT / "docker-compose.local-e2e.yml").read_text(encoding="utf-8")
    assert '  api:\n    profiles: ["runtime"]' in compose
    assert '  worker:\n    profiles: ["runtime"]' in compose
    assert "APP_RUNTIME_DATABASE_URL" in compose
    assert "FILE_STORAGE_LOCAL_ROOT: /app/var/files" in compose
    assert "DEEPSEEK_API_KEY" not in compose
    api_environment = compose.split("  api:", 1)[1].split("  worker:", 1)[0]
    assert "LOCAL_E2E_ADMIN_PASSWORD" not in api_environment
    assert "APP_DB_ADMIN_PASSWORD" not in api_environment


def test_environment_switch_never_removes_or_recreates_database_volume() -> None:
    script = (REPO_ROOT / "scripts" / "switch-environment.ps1").read_text(encoding="utf-8")
    assert "gametest-ai-local-e2e" in script  # one-time legacy project handover
    assert "gametest-ai-local-e2e-pgdata" in script
    assert "down -v" not in script
    assert "volume rm" not in script
    assert "docker volume prune" not in script
    assert "APP_RUNTIME_DATABASE_URL" in script
    assert "APP_MIGRATION_DATABASE_URL" in script
    assert "DATABASE_PREFLIGHT_PASS" in (
        REPO_ROOT / "backend" / "scripts" / "docker" / "preflight-database.sh"
    ).read_text(encoding="utf-8")


def test_legacy_host_api_worker_launchers_are_retired() -> None:
    backend = REPO_ROOT / "backend"
    retired = (
        "run-api.ps1",
        "run-worker.ps1",
        "run-dev-api.ps1",
        "run-dev-worker.ps1",
    )
    for filename in retired:
        assert not (backend / filename).exists()

    switcher = (REPO_ROOT / "scripts" / "switch-environment.ps1").read_text(encoding="utf-8")
    assert "uvicorn\\s+app\\.main:app" in switcher
    assert "app\\.ai_platform\\.worker_process" in switcher
    assert "Stop existing host API/Worker processes" in switcher


def test_test_runtime_entry_is_independent_and_reports_real_acceptance_status() -> None:
    script = (REPO_ROOT / "scripts" / "test-runtime.ps1").read_text(encoding="utf-8")
    assert '"gametest-ai-local"' in script
    assert '"up","-d","postgres"' in script
    assert (
        '"api"'
        not in script.split('Invoke-Stage "Start isolated Test infrastructure"', 1)[1].split(
            'Invoke-Stage "Test database identity and isolation"', 1
        )[0]
    )
    assert '"gametest_ai_test"' in script
    assert '"gametest-ai-local-e2e-pgdata"' in script
    assert '"label=com.docker.compose.project=gametest-ai-local-e2e"' in script
    assert "shared data volume twice" in script
    assert '"gametest_test"' in script
    assert "$output = $code | & $python -" in script
    assert "$output = & $python -c $code" not in script
    assert '"tests/test_worker_docker_recovery.py"' in script
    assert '"tests/test_worker_docker_soak.py"' in script
    assert '"not_requested"' in script
    assert '"not_run"' in script
    assert "stages_not_run=$notRun" in script
    assert '"TEST_DATABASE_URL", "AUTH_JWT_SECRET"' in script
    assert '"test-runtime-acceptance.json"' in script
    assert '"down -v"' not in script
    assert '"volume prune"' not in script
    assert '"volume rm"' not in script
