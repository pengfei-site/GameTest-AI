from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import shutil
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text, update

from app.ai_platform.config_service import provider_secret_aad
from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    AITaskAttempt,
    AITaskEvent,
    AIWorkerHeartbeat,
    OutboxEvent,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import AESGCMSecretStore
from app.core.config import Settings
from app.identity.models import Organization, User
from app.identity.service import hash_password
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory
from app.projects.models import Project
from app.requirements.models import RequirementDocument, RequirementDocumentVersion
from app.requirements.service import RequirementService
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret=os.environ.get(
            "AUTH_JWT_SECRET",
            "test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ),
    )


def _run_docker(*args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _docker_network() -> str:
    return os.getenv("AI_WORKER_DOCKER_NETWORK", "host").strip()


def _docker_network_args() -> list[str]:
    network = _docker_network()
    if not network:
        raise RuntimeError("AI_WORKER_DOCKER_NETWORK must not be empty")
    args = ["--network", network]
    return args


def _container_database_url(host_database_url: str) -> str:
    return os.getenv("AI_WORKER_DOCKER_DATABASE_URL", host_database_url)


def _provider_host() -> str:
    return "127.0.0.1" if _docker_network() == "host" else "host.docker.internal"


def _worker_env(
    *,
    database_url: str,
    auth_secret: str,
    encoded_key: str,
    worker_id: str,
    poll_interval: str,
    outbox_poll_interval: str,
    task_id: UUID | None = None,
) -> list[str]:
    values = {
        "APP_ENV": "test",
        "DATABASE_URL": database_url,
        "AUTH_JWT_SECRET": auth_secret,
        "AI_SECRET_ENCRYPTION_KEY": encoded_key,
        "AI_SECRET_ENCRYPTION_KEY_VERSION": "v1",
        "AI_WORKER_ID": worker_id,
        "AI_WORKER_TASK_TYPE": "requirement_analysis",
        **({"AI_WORKER_TASK_ID": str(task_id)} if task_id is not None else {}),
        "AI_WORKER_LEASE_SECONDS": "30",
        "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS": "5",
        "AI_WORKER_POLL_INTERVAL_SECONDS": poll_interval,
        "AI_OUTBOX_POLL_INTERVAL_SECONDS": outbox_poll_interval,
        "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS": "2",
    }
    return [argument for key, value in values.items() for argument in ("--env", f"{key}={value}")]


def _run_dispatcher_container(
    *,
    image: str,
    database_url: str,
    auth_secret: str,
    crash_after_publish: bool,
    task_id: UUID,
) -> subprocess.CompletedProcess[str]:
    crash_hook = (
        "class CrashAfterPublish(PostgresNotifyPublisher):\n"
        "    async def publish(self, task_id):\n"
        "        await super().publish(task_id)\n"
        "        os._exit(86)\n"
        "publisher_type = CrashAfterPublish\n"
        if crash_after_publish
        else "publisher_type = PostgresNotifyPublisher\n"
    )
    source = (
        "import asyncio, os\n"
        "from uuid import UUID\n"
        "from app.ai_platform.worker import OutboxDispatcher, PostgresNotifyPublisher\n"
        "from app.core.config import get_settings\n"
        "from app.infrastructure.db.session import create_engine, create_session_factory\n"
        + crash_hook
        + "async def main():\n"
        "    engine = create_engine(get_settings())\n"
        "    factory = create_session_factory(engine)\n"
        "    dispatcher = OutboxDispatcher(factory, publisher_type(factory), lease_seconds=30)\n"
        f"    count = await dispatcher.dispatch_once(batch_size=1, task_id=UUID('{task_id}'))\n"
        "    if count != 1:\n"
        "        raise RuntimeError(f'expected one Outbox dispatch, got {count}')\n"
        "    await engine.dispose()\n"
        "asyncio.run(main())\n"
    )
    env = [
        "--env",
        "APP_ENV=test",
        "--env",
        f"DATABASE_URL={_container_database_url(database_url)}",
        "--env",
        f"AUTH_JWT_SECRET={auth_secret}",
    ]
    return subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            *_docker_network_args(),
            *env,
            image,
            "python",
            "-c",
            source,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_docker_worker_network_defaults_to_linux_ci_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AI_WORKER_DOCKER_NETWORK", raising=False)
    assert _docker_network_args() == ["--network", "host"]
    assert _provider_host() == "127.0.0.1"


def test_docker_worker_network_rejects_empty_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_WORKER_DOCKER_NETWORK", "")
    with pytest.raises(RuntimeError, match="must not be empty"):
        _docker_network_args()


def test_docker_worker_network_supports_local_compose_bridge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_WORKER_DOCKER_NETWORK", "gametest-ai-local_default")
    monkeypatch.setenv(
        "AI_WORKER_DOCKER_DATABASE_URL",
        "postgresql+asyncpg://test:test@postgres:5432/gametest_ai_test",
    )
    assert _docker_network_args() == ["--network", "gametest-ai-local_default"]
    assert _provider_host() == "host.docker.internal"
    assert _container_database_url("postgresql+asyncpg://host/db").endswith(
        "@postgres:5432/gametest_ai_test"
    )


@pytest.mark.asyncio
async def test_docker_worker_container_restart_recovers_expired_attempt() -> None:
    """验证 Docker Worker listener 重连、Dispatcher 重发及完整 Attempt lease 超时恢复。"""
    if os.getenv("AI_WORKER_DOCKER_E2E") != "1":
        pytest.skip("Docker Worker E2E is enabled only in the dedicated CI step")
    pytest.skip(
        "Requirement Analysis 1.0 remains gated; do not execute a requirement-analysis "
        "worker task until explicit contract activation approval."
    )
    if shutil.which("docker") is None:
        pytest.fail("Docker CLI is required when AI_WORKER_DOCKER_E2E=1")
    image = os.environ.get("AI_WORKER_DOCKER_TEST_IMAGE")
    if not image:
        pytest.fail("AI_WORKER_DOCKER_TEST_IMAGE must name the prebuilt backend image")

    settings = _settings()
    database_url = settings.database_url.get_secret_value()
    container_database_url = _container_database_url(database_url)
    auth_secret = settings.auth_jwt_secret.get_secret_value()
    key = os.urandom(32)
    encoded_key = base64.b64encode(key).decode("ascii")
    secret_store = AESGCMSecretStore(keys={"v1": key}, active_key_version="v1")
    suffix = uuid4().hex[:12]
    worker_id = f"docker-restart-{suffix}"
    listener_hash = hashlib.sha256(worker_id.encode("utf-8")).hexdigest()[:16]
    listener_application_name = f"gametest-ai-listener-{listener_hash}"
    first_container = f"gametest-worker-crash-{suffix}"
    restarted_container = f"gametest-worker-restart-{suffix}"
    provider_entered = threading.Event()
    provider_release = threading.Event()

    class BlockingProviderHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            content_length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(content_length)
            provider_entered.set()
            provider_release.wait(timeout=60)
            payload = json.dumps(
                {
                    "id": "docker-worker-recovery",
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps({"analysis_result": {}, "questions": []})
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {},
                }
            ).encode("utf-8")
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except OSError:
                pass

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("0.0.0.0", 0), BlockingProviderHandler)
    server.daemon_threads = True
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    provider_url = f"http://{_provider_host()}:{server.server_port}/v1"

    engine = create_engine(settings)
    factory = create_session_factory(engine)
    task_id = uuid4()
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"docker-worker-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Docker Worker Recovery Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Docker Worker Recovery Test",
                slug=f"docker-worker-{suffix}",
            )
            session.add_all([user, organization])
            await session.flush()
            project = Project(
                organization_id=organization.id,
                name="Docker Worker Recovery Project",
                key=f"REC{suffix[:8]}",
                created_by=user.id,
            )
            session.add(project)
            await session.flush()
            document = RequirementDocument(
                organization_id=organization.id,
                project_id=project.id,
                title="Docker Worker Recovery Requirement",
                created_by=user.id,
            )
            session.add(document)
            await session.flush()
            requirement_text = "The worker must recover after its container is killed."
            document_version = RequirementDocumentVersion(
                organization_id=organization.id,
                project_id=project.id,
                requirement_document_id=document.id,
                version_no=1,
                extracted_text=requirement_text,
                content_sha256=hashlib.sha256(requirement_text.encode("utf-8")).hexdigest(),
                parse_status="succeeded",
                created_by=user.id,
            )
            session.add(document_version)
            await session.flush()
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            provider = AIProviderConfig(
                organization_id=organization.id,
                provider_catalog_id=catalog.id,
                display_name="Docker Recovery Provider",
                base_url=provider_url,
                credential_secret_ref="pending-envelope",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            provider.credential_secret_ref = secret_store.encrypt(
                json.dumps({"api_key": "docker-worker-test-key"}),
                associated_data=provider_secret_aad(organization.id, provider.id),
            )
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code="docker-recovery-model",
                display_name="Docker Recovery Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"docker-recovery-{suffix}",
                name="Docker Recovery Prompt",
                business_type="requirement_analysis",
            )
            session.add_all([model, template])
            await session.flush()
            prompt = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Analyze {{ requirement }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(prompt)
            await session.commit()
            organization_id, user_id = organization.id, user.id
            project_id, document_id = project.id, document.id
            version_id = document_version.id
            model_id, prompt_id = model.id, prompt.id

        common_env = _worker_env(
            database_url=container_database_url,
            auth_secret=auth_secret,
            encoded_key=encoded_key,
            worker_id=worker_id,
            poll_interval="60",
            outbox_poll_interval="60",
            task_id=task_id,
        )
        _run_docker(
            "run",
            "-d",
            "--name",
            first_container,
            *_docker_network_args(),
            *common_env,
            image,
            "python",
            "-m",
            "app.ai_platform.worker_process",
        )

        async def listener_pid() -> int | None:
            async with factory() as session:
                value = await session.scalar(
                    text(
                        "SELECT pid FROM pg_stat_activity "
                        "WHERE application_name = :application_name "
                        "AND datname = current_database() "
                        "ORDER BY backend_start DESC LIMIT 1"
                    ),
                    {"application_name": listener_application_name},
                )
                return int(value) if value is not None else None

        original_listener_pid = None
        for _ in range(100):
            original_listener_pid = await listener_pid()
            if original_listener_pid is not None:
                break
            await asyncio.sleep(0.1)
        if original_listener_pid is None:
            container_state = subprocess.run(
                [
                    "docker",
                    "inspect",
                    "--format",
                    "{{.State.Status}} exit={{.State.ExitCode}} error={{.State.Error}}",
                    first_container,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            container_logs = subprocess.run(
                ["docker", "logs", "--tail", "200", first_container],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            network_state = subprocess.run(
                [
                    "docker",
                    "inspect",
                    "--format",
                    "{{json .NetworkSettings.Networks}}",
                    first_container,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            pytest.fail(
                "Worker Notification Listener did not register within 10 seconds. "
                "This check runs before the optional pg_terminate_backend subcheck. "
                f"container_state={container_state.stdout} {container_state.stderr}; "
                f"network={network_state.stdout} {network_state.stderr}; "
                f"worker_logs={container_logs.stdout} {container_logs.stderr}"
            )

        if os.getenv("AI_WORKER_DOCKER_TEST_CAN_TERMINATE_BACKENDS") == "1":
            async with factory() as session:
                terminated = await session.scalar(
                    text("SELECT pg_terminate_backend(:pid)"),
                    {"pid": original_listener_pid},
                )
                await session.commit()
                assert terminated is True

            reconnected_listener_pid = None
            for _ in range(150):
                reconnected_listener_pid = await listener_pid()
                if (
                    reconnected_listener_pid is not None
                    and reconnected_listener_pid != original_listener_pid
                ):
                    break
                await asyncio.sleep(0.1)
            assert reconnected_listener_pid is not None
            assert reconnected_listener_pid != original_listener_pid
        else:
            print(
                "LISTENER_RECONNECT_SUBCHECK_SKIPPED: Test Runtime role does not receive "
                "cluster-wide pg_signal_backend; container restart recovery remains enabled."
            )

        async with factory() as session:
            _analysis, task = await RequirementService(session).create_analysis_task(
                organization_id=organization_id,
                project_id=project_id,
                document_id=document_id,
                version_id=version_id,
                actor_user_id=user_id,
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                idempotency_key=f"docker-worker-recovery-{suffix}",
                analysis_schema_version="1.0",
                analysis_contract_version=None,
                task_id=task_id,
            )
            task_id = task.id

        crashed_dispatcher = _run_dispatcher_container(
            image=image,
            database_url=database_url,
            auth_secret=auth_secret,
            crash_after_publish=True,
            task_id=task_id,
        )
        assert crashed_dispatcher.returncode == 86, (
            "Dispatcher must exit immediately after the committed PostgreSQL NOTIFY "
            "and before marking the Outbox row dispatched; "
            f"stdout={crashed_dispatcher.stdout} stderr={crashed_dispatcher.stderr}"
        )

        provider_reached = await asyncio.to_thread(provider_entered.wait, 20)
        if not provider_reached:
            logs = subprocess.run(
                ["docker", "logs", first_container],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            pytest.fail(
                f"Worker did not reach the blocking Provider endpoint: {logs.stdout}\n{logs.stderr}"
            )

        async with factory() as session:
            task_state = await session.get(AITask, task_id)
            attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id == task_id)
                    )
                ).all()
            )
            assert task_state is not None and task_state.status == "running"
            assert len(attempts) == 1
            assert attempts[0].status == "running"
            attempt_id = attempts[0].id

        # The first Dispatcher committed NOTIFY and crashed before the dispatched update.
        # Expire its lease, then let a second real Dispatcher publish the duplicate notification.
        async with factory() as session:
            first_delivery = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == task_id)
            )
            assert first_delivery is not None
            assert first_delivery.status == "dispatching"
            assert first_delivery.attempt_count == 1
            await session.execute(
                update(OutboxEvent)
                .where(OutboxEvent.id == first_delivery.id)
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()

        replayed_dispatcher = _run_dispatcher_container(
            image=image,
            database_url=database_url,
            auth_secret=auth_secret,
            crash_after_publish=False,
            task_id=task_id,
        )
        assert replayed_dispatcher.returncode == 0, (
            f"Outbox replay Dispatcher failed: {replayed_dispatcher.stdout} "
            f"{replayed_dispatcher.stderr}"
        )
        await asyncio.sleep(0.2)
        async with factory() as session:
            attempts_after_duplicates = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id == task_id)
                    )
                ).all()
            )
            replayed_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == task_id)
            )
            assert len(attempts_after_duplicates) == 1
            assert replayed_outbox is not None
            assert replayed_outbox.status == "dispatched"
            assert replayed_outbox.attempt_count == 2

        _run_docker("kill", "--signal=KILL", first_container)
        exit_code = _run_docker("wait", first_container).stdout.strip()
        assert exit_code == "137"

        # Do not rewrite heartbeat_at or lease_until: recovery must wait for real time to pass.
        async with factory() as session:
            lease_row = (
                await session.execute(
                    text(
                        "SELECT lease_until, lease_until <= now() "
                        "FROM ai_task_attempts WHERE id = :attempt_id"
                    ),
                    {"attempt_id": attempt_id},
                )
            ).one()
            assert lease_row[0] is not None
            assert lease_row[1] is False, (
                "Attempt lease unexpectedly expired before recovery starts"
            )

        restart_env = _worker_env(
            database_url=container_database_url,
            auth_secret=auth_secret,
            encoded_key=encoded_key,
            worker_id=worker_id,
            poll_interval="0.25",
            outbox_poll_interval="60",
            task_id=task_id,
        )
        _run_docker(
            "run",
            "-d",
            "--name",
            restarted_container,
            *_docker_network_args(),
            *restart_env,
            image,
            "python",
            "-m",
            "app.ai_platform.worker_process",
        )

        recovered = False
        recovery_deadline = asyncio.get_running_loop().time() + 60
        lease_expired = False
        while asyncio.get_running_loop().time() < recovery_deadline:
            async with factory() as session:
                lease_state = (
                    await session.execute(
                        text(
                            "SELECT lease_until <= now() "
                            "FROM ai_task_attempts WHERE id = :attempt_id"
                        ),
                        {"attempt_id": attempt_id},
                    )
                ).scalar_one()
                lease_expired = bool(lease_state)
                task_state = await session.get(AITask, task_id)
                attempt = await session.get(AITaskAttempt, attempt_id)
                retry_outbox = await session.scalar(
                    select(OutboxEvent).where(
                        OutboxEvent.task_id == task_id,
                        OutboxEvent.event_type == "task.retry.1",
                    )
                )
                heartbeat = await session.get(AIWorkerHeartbeat, worker_id)
                lease_event = await session.scalar(
                    select(AITaskEvent).where(
                        AITaskEvent.task_id == task_id,
                        AITaskEvent.event_type == "task.lease_expired",
                    )
                )
                if not lease_expired:
                    assert task_state is not None and task_state.status == "running"
                    assert attempt is not None and attempt.status == "running"
                    assert retry_outbox is None
                    assert lease_event is None
                recovered = (
                    lease_expired
                    and task_state is not None
                    and task_state.status == "queued"
                    and attempt is not None
                    and attempt.status == "failed"
                    and attempt.error_code == "WORKER_LEASE_EXPIRED"
                    and retry_outbox is not None
                    and retry_outbox.status == "pending"
                    and lease_event is not None
                    and heartbeat is not None
                    and heartbeat.status == "active"
                )
            if recovered:
                break
            await asyncio.sleep(0.2)
        if not recovered:
            logs = subprocess.run(
                ["docker", "logs", restarted_container],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            pytest.fail(
                "Restarted Worker did not recover the expired Attempt: "
                f"{logs.stdout}\n{logs.stderr}"
            )

        _run_docker("stop", "--time=10", restarted_container)
        restart_exit_code = _run_docker("wait", restarted_container).stdout.strip()
        assert restart_exit_code == "0"
        async with factory() as session:
            heartbeat = await session.get(AIWorkerHeartbeat, worker_id)
            assert heartbeat is not None and heartbeat.status == "stopped"
    finally:
        provider_release.set()
        for container in (first_container, restarted_container):
            subprocess.run(
                ["docker", "rm", "-f", container],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        server_thread.join(timeout=5)
        # TaskEvent and PromptVersion are append-only; retain task fixtures and audit history.
        async with factory() as session:
            await session.execute(
                delete(AIWorkerHeartbeat).where(AIWorkerHeartbeat.worker_id == worker_id)
            )
            await session.commit()
        await engine.dispose()
