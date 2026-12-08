from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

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


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 3)


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret=os.environ.get(
            "AUTH_JWT_SECRET",
            "test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ),
    )


def _docker(*args: str, check: bool = True, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=check,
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


def test_soak_network_defaults_to_linux_ci_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AI_WORKER_DOCKER_NETWORK", raising=False)
    assert _docker_network_args() == ["--network", "host"]
    assert _provider_host() == "127.0.0.1"


def test_soak_network_supports_local_compose_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_WORKER_DOCKER_NETWORK", "gametest-ai-local_default")
    assert _docker_network_args() == ["--network", "gametest-ai-local_default"]
    assert _provider_host() == "host.docker.internal"
    monkeypatch.setenv(
        "AI_WORKER_DOCKER_DATABASE_URL",
        "postgresql+asyncpg://test:test@postgres:5432/gametest_ai_test",
    )
    assert _container_database_url("postgresql+asyncpg://host/db").endswith(
        "@postgres:5432/gametest_ai_test"
    )


def _container_running(container_name: str) -> bool:
    result = _docker("inspect", "--format", "{{.State.Running}}", container_name, check=False)
    return result.returncode == 0 and result.stdout.strip() == "true"


def _container_logs(container_name: str) -> str:
    result = _docker("logs", "--tail", "100", container_name, check=False, timeout=20)
    return result.stdout + result.stderr


def _worker_env(
    *,
    database_url: str,
    auth_secret: str,
    encoded_key: str,
    worker_id: str,
    organization_id: UUID,
) -> list[str]:
    values = {
        "APP_ENV": "test",
        "DATABASE_URL": database_url,
        "AUTH_JWT_SECRET": auth_secret,
        "AI_SECRET_ENCRYPTION_KEY": encoded_key,
        "AI_SECRET_ENCRYPTION_KEY_VERSION": "v1",
        "AI_WORKER_ID": worker_id,
        "AI_WORKER_ORGANIZATION_ID": str(organization_id),
        "AI_WORKER_LEASE_SECONDS": "30",
        "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS": "5",
        "AI_WORKER_POLL_INTERVAL_SECONDS": "0.25",
        "AI_OUTBOX_POLL_INTERVAL_SECONDS": "0.25",
        "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS": "2",
        "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS": "15",
        "AI_WORKER_MAX_ATTEMPTS": "3",
    }
    return [item for key, value in values.items() for item in ("--env", f"{key}={value}")]


def _start_worker(
    *,
    image: str,
    container_name: str,
    worker_id: str,
    database_url: str,
    auth_secret: str,
    encoded_key: str,
    organization_id: UUID,
) -> None:
    cpu_limit = os.getenv("AI_WORKER_DOCKER_SOAK_CPU_LIMIT", "0.75")
    memory_limit = os.getenv("AI_WORKER_DOCKER_SOAK_MEMORY_LIMIT", "512m")
    _docker(
        "run",
        "-d",
        "--name",
        container_name,
        *_docker_network_args(),
        "--cpus",
        cpu_limit,
        "--memory",
        memory_limit,
        "--memory-swap",
        memory_limit,
        *_worker_env(
            database_url=database_url,
            auth_secret=auth_secret,
            encoded_key=encoded_key,
            worker_id=worker_id,
            organization_id=organization_id,
        ),
        image,
        "python",
        "-m",
        "app.ai_platform.worker_process",
    )


def _apply_worker_pressure(container_name: str) -> None:
    """Apply bounded CPU/memory pressure only after the Worker has registered ready."""
    pressure_memory_mb = int(os.getenv("AI_WORKER_DOCKER_SOAK_PRESSURE_MEMORY_MB", "320"))
    pressure_code = (
        "import hashlib,time; "
        f"buf=bytearray({pressure_memory_mb}*1024*1024); "
        "[buf.__setitem__(i,1) for i in range(0,len(buf),4096)]; "
        "exec('while True: hashlib.sha256(buf[:4096]).digest()')"
    )
    _docker("exec", "-d", container_name, "python", "-c", pressure_code)


@pytest.mark.asyncio
async def test_multi_process_multi_container_worker_soak() -> None:
    """Run real independent Worker processes in Docker containers against shared PostgreSQL."""
    if os.getenv("AI_WORKER_DOCKER_SOAK") != "1":
        pytest.skip("Docker multi-process soak is enabled only in its dedicated workflow")
    if shutil.which("docker") is None:
        pytest.fail("Docker CLI is required when AI_WORKER_DOCKER_SOAK=1")

    image = os.environ.get("AI_WORKER_DOCKER_TEST_IMAGE")
    if not image:
        pytest.fail("AI_WORKER_DOCKER_TEST_IMAGE must name the prebuilt backend image")
    worker_count = int(os.getenv("AI_WORKER_DOCKER_SOAK_WORKERS", "6"))
    duration_seconds = int(os.getenv("AI_WORKER_DOCKER_SOAK_DURATION_SECONDS", "600"))
    task_interval_seconds = float(os.getenv("AI_WORKER_DOCKER_SOAK_TASK_INTERVAL_SECONDS", "0.25"))
    provider_delay_seconds = float(
        os.getenv("AI_WORKER_DOCKER_SOAK_PROVIDER_DELAY_SECONDS", "0.35")
    )
    assert 2 <= worker_count <= 16
    assert 60 <= duration_seconds <= 1800
    assert 0.1 <= task_interval_seconds <= 5
    assert 0 <= provider_delay_seconds <= 2

    settings = _settings()
    database_url = settings.database_url.get_secret_value()
    container_database_url = _container_database_url(database_url)
    auth_secret = settings.auth_jwt_secret.get_secret_value()
    key = os.urandom(32)
    encoded_key = base64.b64encode(key).decode("ascii")
    secret_store = AESGCMSecretStore(keys={"v1": key}, active_key_version="v1")
    suffix = uuid4().hex[:12]
    worker_ids = [f"docker-soak-{suffix}-{index}" for index in range(worker_count)]
    container_names = [f"gametest-soak-{suffix}-{index}" for index in range(worker_count)]
    request_count = 0
    request_count_lock = threading.Lock()
    crash_hold_enabled = threading.Event()
    crash_release = threading.Event()
    crash_release.set()
    blocked_provider_event = threading.Event()
    blocked_provider_requests = 0
    crash_hold_target = min(3, worker_count)

    class MockProviderHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            nonlocal request_count, blocked_provider_requests
            content_length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(content_length)
            time.sleep(provider_delay_seconds)
            # Check the gate immediately before responding. Requests already in flight
            # when the gate opens must be held too, not only later arrivals.
            if crash_hold_enabled.is_set():
                with request_count_lock:
                    blocked_provider_requests += 1
                    if blocked_provider_requests >= crash_hold_target:
                        blocked_provider_event.set()
                # Hold responses until Docker confirms the selected Workers are dead.
                if not crash_release.wait(timeout=120):
                    return
            with request_count_lock:
                request_count += 1
                request_number = request_count
            body = json.dumps(
                {
                    "id": f"worker-soak-{request_number}",
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps({"analysis_result": {}, "questions": []})
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("0.0.0.0", 0), MockProviderHandler)
    server.daemon_threads = True
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    provider_url = f"http://{_provider_host()}:{server.server_port}/v1"

    engine = create_engine(settings)
    factory = create_session_factory(engine)
    task_ids = []
    soak_started_at: float | None = None
    crash_worker_id: str | None = None
    crash_attempt_id = None
    crash_worker_ids: list[str] = []
    crash_attempt_ids: list[object] = []
    crash_replacement_started = False
    crash_injected_at: datetime | None = None
    crash_injected_monotonic: float | None = None
    sample_stats: list[dict[str, object]] = []
    cpu_percent_samples: list[float] = []
    memory_percent_samples: list[float] = []
    db_connection_samples: list[int] = []
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"docker-soak-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Docker Worker Soak",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="Docker Worker Soak", slug=f"docker-soak-{suffix}")
            session.add_all([user, organization])
            await session.flush()
            project = Project(
                organization_id=organization.id,
                name="Docker Worker Soak Project",
                key=f"SOAK{suffix[:8]}",
                created_by=user.id,
            )
            session.add(project)
            await session.flush()
            document = RequirementDocument(
                organization_id=organization.id,
                project_id=project.id,
                title="Docker Worker Soak Requirement",
                created_by=user.id,
            )
            session.add(document)
            await session.flush()
            requirement_text = "A stable multi-container worker soak requirement."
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
                display_name="Docker Soak Mock Provider",
                base_url=provider_url,
                credential_secret_ref="pending-envelope",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            provider.credential_secret_ref = secret_store.encrypt(
                json.dumps({"api_key": "docker-soak-test-key"}),
                associated_data=provider_secret_aad(organization.id, provider.id),
            )
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code="docker-soak-model",
                display_name="Docker Soak Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"docker-soak-{suffix}",
                name="Docker Soak Prompt",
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

        for container_name, worker_id in zip(container_names, worker_ids, strict=True):
            _start_worker(
                image=image,
                container_name=container_name,
                worker_id=worker_id,
                database_url=container_database_url,
                auth_secret=auth_secret,
                encoded_key=encoded_key,
                organization_id=organization_id,
            )

        # Require every independent process to register its process heartbeat and LISTEN session.
        readiness_deadline = time.monotonic() + 90
        listener_application_names = [
            "gametest-ai-listener-" + hashlib.sha256(worker_id.encode("utf-8")).hexdigest()[:16]
            for worker_id in worker_ids
        ]
        while time.monotonic() < readiness_deadline:
            async with factory() as session:
                active_workers = int(
                    await session.scalar(
                        select(func.count())
                        .select_from(AIWorkerHeartbeat)
                        .where(
                            AIWorkerHeartbeat.worker_id.in_(worker_ids),
                            AIWorkerHeartbeat.status == "active",
                        )
                    )
                    or 0
                )
                listener_count = int(
                    await session.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE application_name = ANY(CAST(:names AS text[])) "
                            "AND datname = current_database()"
                        ),
                        {"names": listener_application_names},
                    )
                    or 0
                )
            if active_workers == worker_count and listener_count >= worker_count:
                break
            await asyncio.sleep(0.5)
        if active_workers != worker_count:
            diagnostics = "\\n".join(
                f"{name}: running={_container_running(name)}\\n{_container_logs(name)}"
                for name in container_names
            )
            pytest.fail(
                f"Only {active_workers}/{worker_count} Worker processes became active; "
                f"listener_sessions={listener_count}/{worker_count}\\n{diagnostics}"
            )
        assert listener_count >= worker_count, (
            f"Only {listener_count}/{worker_count} PostgreSQL LISTEN sessions became ready"
        )

        # Do not consume the container's constrained memory/CPU budget until
        # every Worker has connected to PostgreSQL and registered its heartbeat.
        for container_name in container_names:
            _apply_worker_pressure(container_name)

        async def create_one_task(index: int) -> None:
            async with factory() as session:
                _analysis, task = await RequirementService(session).create_analysis_task(
                    organization_id,
                    project_id,
                    document_id,
                    version_id,
                    user_id,
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    idempotency_key=f"docker-soak-{suffix}-{index}",
                    analysis_schema_version="v1",
                )
                task_ids.append(task.id)

        soak_started_at = time.monotonic()
        producer_deadline = soak_started_at + duration_seconds
        next_task_at = soak_started_at
        next_stats_at = soak_started_at
        next_health_check_at = soak_started_at
        task_index = 0
        crash_deadline = soak_started_at + duration_seconds / 2
        while time.monotonic() < producer_deadline:
            now = time.monotonic()
            if now >= next_task_at:
                await create_one_task(task_index)
                task_index += 1
                next_task_at += task_interval_seconds

            # Detect unexpected process exits before injecting the planned crash.
            if now >= next_health_check_at:
                stopped = [name for name in container_names if not _container_running(name)]
                if stopped:
                    details = "\\n".join(f"{name}:\\n{_container_logs(name)}" for name in stopped)
                    pytest.fail(f"Worker container exited unexpectedly: {details}")
                next_health_check_at += 5

            # Gate provider responses before selecting Attempts. This prevents a
            # short mock response from completing between the DB query and Docker kill.
            if not crash_worker_ids and now >= crash_deadline:
                crash_hold_enabled.set()
                crash_release.clear()
                hold_deadline = time.monotonic() + 30
                # Keep feeding the queue while the first Worker is held inside the
                # Provider call. The normal producer is paused in this fault-injection
                # branch; without this feeder, the second Worker can become idle before
                # it gets a task and the barrier can never reach two requests.
                next_hold_task_at = time.monotonic()
                while (
                    not blocked_provider_event.is_set()
                    and time.monotonic() < hold_deadline
                ):
                    now = time.monotonic()
                    if now >= next_hold_task_at:
                        await create_one_task(task_index)
                        task_index += 1
                        next_hold_task_at = now + task_interval_seconds
                    await asyncio.sleep(0.05)
                if not blocked_provider_event.is_set():
                    crash_release.set()
                    pytest.fail(
                        "Could not hold enough in-flight provider requests for simultaneous "
                        f"Worker failure: blocked={blocked_provider_requests}, "
                        f"required={crash_hold_target}, queued_tasks={len(task_ids)}"
                    )

                live_worker_ids = [
                    worker_id
                    for worker_id, name in zip(worker_ids, container_names, strict=True)
                    if _container_running(name)
                ]
                async with factory() as session:
                    running_attempts = list(
                        (
                            await session.scalars(
                                select(AITaskAttempt)
                                .where(
                                    AITaskAttempt.worker_id.in_(live_worker_ids),
                                    AITaskAttempt.status == "running",
                                )
                                .order_by(AITaskAttempt.started_at.desc())
                                .limit(worker_count)
                            )
                        ).all()
                    )
                attempts_by_worker = {}
                for attempt in running_attempts:
                    attempts_by_worker.setdefault(attempt.worker_id, attempt)
                selected = list(attempts_by_worker.items())[:crash_hold_target]
                if len(selected) != crash_hold_target:
                    crash_release.set()
                    pytest.fail(
                        "Provider barrier was reached but distinct Workers did not retain "
                        f"running Attempts: selected={len(selected)}, "
                        f"workers={sorted(attempts_by_worker)}"
                    )
                if len(selected) == crash_hold_target:
                    crash_worker_ids = [worker_id for worker_id, _attempt in selected]
                    crash_attempt_ids = [attempt.id for _worker_id, attempt in selected]
                    crash_worker_id = crash_worker_ids[0]
                    crash_attempt_id = crash_attempt_ids[0]
                    crash_injected_at = datetime.now(UTC)
                    crash_injected_monotonic = time.monotonic()
                    selected_names = [
                        container_names[worker_ids.index(worker_id)]
                        for worker_id in crash_worker_ids
                    ]
                    killed = _docker(
                        "kill",
                        "--signal=KILL",
                        *selected_names,
                        check=False,
                    )
                    if killed.returncode != 0:
                        crash_release.set()
                        pytest.fail(
                            "Could not simultaneously SIGKILL selected Worker containers "
                            f"{selected_names}: {killed.stderr}"
                        )
                    # Release mock HTTP handlers only after Docker confirms the kill.
                    crash_release.set()
                    _docker("rm", "-f", *selected_names)
                    for worker_id, container_name in zip(
                        crash_worker_ids, selected_names, strict=True
                    ):
                        _start_worker(
                            image=image,
                            container_name=container_name,
                            worker_id=worker_id,
                            database_url=container_database_url,
                            auth_secret=auth_secret,
                            encoded_key=encoded_key,
                            organization_id=organization_id,
                        )
                        replacement_listener_name = (
                            "gametest-ai-listener-"
                            + hashlib.sha256(worker_id.encode("utf-8")).hexdigest()[:16]
                        )
                        replacement_deadline = time.monotonic() + 60
                        while time.monotonic() < replacement_deadline:
                            async with factory() as session:
                                replacement_active = await session.scalar(
                                    select(AIWorkerHeartbeat.worker_id).where(
                                        AIWorkerHeartbeat.worker_id == worker_id,
                                        AIWorkerHeartbeat.status == "active",
                                    )
                                )
                                replacement_listener = int(
                                    await session.scalar(
                                        text(
                                            "SELECT count(*) FROM pg_stat_activity "
                                            "WHERE application_name = :name "
                                            "AND datname = current_database()"
                                        ),
                                        {"name": replacement_listener_name},
                                    )
                                    or 0
                                )
                            if replacement_active is not None and replacement_listener >= 1:
                                break
                            await asyncio.sleep(0.5)
                        if replacement_active is None or replacement_listener < 1:
                            pytest.fail(
                                f"Replacement Worker {worker_id} did not become ready; "
                                f"running={_container_running(container_name)}\\n"
                                f"{_container_logs(container_name)}"
                            )
                        _apply_worker_pressure(container_name)
                    crash_replacement_started = True

            if now >= next_stats_at:
                stats = _docker(
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{json .}}",
                    *container_names,
                    check=False,
                )
                if stats.returncode == 0:
                    for line in stats.stdout.splitlines():
                        try:
                            sample = json.loads(line)
                            sample_stats.append(sample)
                            cpu_value = str(sample.get("CPUPerc", "")).rstrip("%")
                            memory_value = str(sample.get("MemPerc", "")).rstrip("%")
                            if cpu_value:
                                cpu_percent_samples.append(float(cpu_value))
                            if memory_value:
                                memory_percent_samples.append(float(memory_value))
                        except (json.JSONDecodeError, ValueError):
                            continue
                async with factory() as session:
                    db_connections = int(
                        await session.scalar(
                            text(
                                "SELECT count(*) FROM pg_stat_activity "
                                "WHERE datname = current_database()"
                            )
                        )
                        or 0
                    )
                    db_connection_samples.append(db_connections)
                next_stats_at += 30
            await asyncio.sleep(0.1)

        # Drain queued work after the fixed-duration arrival window.
        drain_deadline = time.monotonic() + 180
        while time.monotonic() < drain_deadline:
            async with factory() as session:
                remaining = int(
                    await session.scalar(
                        select(func.count())
                        .select_from(AITask)
                        .where(AITask.id.in_(task_ids), AITask.status.in_(("queued", "running")))
                    )
                    or 0
                )
                undispatched_outbox = int(
                    await session.scalar(
                        select(func.count())
                        .select_from(OutboxEvent)
                        .where(
                            OutboxEvent.task_id.in_(task_ids),
                            OutboxEvent.status != "dispatched",
                        )
                    )
                    or 0
                )
            if remaining == 0 and undispatched_outbox == 0:
                break
            await asyncio.sleep(1)

        async with factory() as session:
            tasks = list(
                (await session.scalars(select(AITask).where(AITask.id.in_(task_ids)))).all()
            )
            attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id.in_(task_ids))
                    )
                ).all()
            )
            outbox_rows = list(
                (
                    await session.scalars(
                        select(OutboxEvent).where(OutboxEvent.task_id.in_(task_ids))
                    )
                ).all()
            )
            heartbeats = list(
                (
                    await session.scalars(
                        select(AIWorkerHeartbeat).where(AIWorkerHeartbeat.worker_id.in_(worker_ids))
                    )
                ).all()
            )
            lease_expired_count = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AITaskEvent)
                    .where(
                        AITaskEvent.task_id.in_(task_ids),
                        AITaskEvent.event_type == "task.lease_expired",
                    )
                )
                or 0
            )

        elapsed = time.monotonic() - soak_started_at
        succeeded = sum(task.status == "succeeded" for task in tasks)
        crashed_attempts = [
            attempt
            for attempt in attempts
            if attempt.id in crash_attempt_ids and attempt.status == "failed"
        ]
        crashed_task_ids = {attempt.task_id for attempt in crashed_attempts}
        recovered_crashed_tasks = [
            task for task in tasks if task.id in crashed_task_ids and task.finished_at is not None
        ]
        recovery_seconds = (
            max(
                (task.finished_at - crash_injected_at).total_seconds()
                for task in recovered_crashed_tasks
                if task.finished_at is not None and crash_injected_at is not None
            )
            if crashed_task_ids and len(recovered_crashed_tasks) == len(crashed_task_ids)
            else None
        )
        fault_window_completions = (
            sum(
                task.status == "succeeded"
                and task.finished_at is not None
                and crash_injected_at is not None
                and recovery_seconds is not None
                and crash_injected_at
                <= task.finished_at
                <= crash_injected_at + timedelta(seconds=recovery_seconds)
                and task.id not in crashed_task_ids
                for task in tasks
            )
            if recovery_seconds is not None
            else 0
        )
        fault_window_throughput = (
            round(fault_window_completions / recovery_seconds, 2)
            if recovery_seconds and recovery_seconds > 0
            else 0
        )
        cpu_limit_cores = float(os.getenv("AI_WORKER_DOCKER_SOAK_CPU_LIMIT", "0.75"))
        cpu_quota_capacity_percent = cpu_limit_cores * 100
        cpu_quota_utilization_percent = (
            round(max(cpu_percent_samples, default=0) / cpu_quota_capacity_percent * 100, 2)
            if cpu_quota_capacity_percent > 0
            else 0
        )
        healthy_window_completions = (
            sum(
                task.status == "succeeded"
                and task.finished_at is not None
                and crash_injected_at is not None
                and task.finished_at < crash_injected_at
                for task in tasks
            )
            if crash_injected_at is not None
            else 0
        )
        healthy_window_seconds = (
            crash_injected_monotonic - soak_started_at
            if crash_injected_monotonic is not None
            else 0
        )
        healthy_window_throughput = (
            round(healthy_window_completions / healthy_window_seconds, 2)
            if healthy_window_seconds > 0
            else 0
        )
        claim_latencies = [
            (task.started_at - task.created_at).total_seconds()
            for task in tasks
            if task.started_at is not None
        ]
        end_to_end_latencies = [
            (task.finished_at - task.created_at).total_seconds()
            for task in tasks
            if task.finished_at is not None
        ]
        failed = sum(task.status == "failed" for task in tasks)
        queued_or_running = sum(task.status in {"queued", "running"} for task in tasks)
        result = {
            "workers": worker_count,
            "duration_seconds": duration_seconds,
            "elapsed_seconds": round(elapsed, 2),
            "arrival_window_seconds": duration_seconds,
            "tasks_created": len(task_ids),
            "arrival_rate_tasks_per_second": round(len(task_ids) / duration_seconds, 2),
            "completion_rate_tasks_per_second": round(succeeded / elapsed, 2) if elapsed else 0,
            "claim_latency_p50_seconds": _percentile(claim_latencies, 0.50),
            "claim_latency_p95_seconds": _percentile(claim_latencies, 0.95),
            "claim_latency_p99_seconds": _percentile(claim_latencies, 0.99),
            "end_to_end_latency_p95_seconds": _percentile(end_to_end_latencies, 0.95),
            "db_connections_peak": max(db_connection_samples, default=0),
            "db_connection_samples": db_connection_samples,
            "tasks_succeeded": succeeded,
            "tasks_failed": failed,
            "tasks_queued_or_running": queued_or_running,
            "attempts_total": len(attempts),
            "attempts_succeeded": sum(attempt.status == "succeeded" for attempt in attempts),
            "attempts_failed": sum(attempt.status == "failed" for attempt in attempts),
            "lease_expired_events": lease_expired_count,
            "outbox_dispatched": sum(event.status == "dispatched" for event in outbox_rows),
            "outbox_pending_or_dispatching": sum(
                event.status in {"pending", "dispatching"} for event in outbox_rows
            ),
            "outbox_failed": sum(event.status == "failed" for event in outbox_rows),
            "provider_requests": request_count,
            "worker_heartbeats_active": sum(item.status == "active" for item in heartbeats),
            "worker_heartbeats_total": len(heartbeats),
            "worker_ids_seen": sorted({attempt.worker_id for attempt in attempts}),
            "crashed_worker_id": crash_worker_id,
            "crash_attempt_id": str(crash_attempt_id) if crash_attempt_id else None,
            "simultaneously_crashed_worker_ids": crash_worker_ids,
            "simultaneously_crashed_attempt_ids": [str(item) for item in crash_attempt_ids],
            "crash_replacement_started": crash_replacement_started,
            "crash_recovery_seconds": round(recovery_seconds, 3)
            if recovery_seconds is not None
            else None,
            "healthy_window_tasks_succeeded": healthy_window_completions,
            "healthy_window_throughput_tasks_per_second": healthy_window_throughput,
            "fault_window_tasks_succeeded_excluding_recovered_task": fault_window_completions,
            "fault_window_throughput_tasks_per_second": fault_window_throughput,
            "cpu_limit": os.getenv("AI_WORKER_DOCKER_SOAK_CPU_LIMIT", "0.75"),
            "memory_limit": os.getenv("AI_WORKER_DOCKER_SOAK_MEMORY_LIMIT", "512m"),
            "pressure_memory_mb_per_worker": int(
                os.getenv("AI_WORKER_DOCKER_SOAK_PRESSURE_MEMORY_MB", "128")
            ),
            "cpu_percent_peak": max(cpu_percent_samples, default=0),
            "cpu_quota_utilization_percent": cpu_quota_utilization_percent,
            "memory_percent_peak": max(memory_percent_samples, default=0),
            "docker_stats_samples": sample_stats,
        }
        output_path = Path("test-results/worker-docker-soak.json")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print("DOCKER_MULTI_PROCESS_SOAK_RESULT " + json.dumps(result, sort_keys=True))

        assert len(tasks) >= worker_count * 5, "Soak created too few tasks to be meaningful"
        assert succeeded == len(task_ids), (
            f"Not all tasks succeeded: succeeded={succeeded}, failed={failed}, "
            f"queued_or_running={queued_or_running}"
        )
        assert queued_or_running == 0
        assert all(attempt.status in {"succeeded", "failed"} for attempt in attempts)
        assert all(event.status == "dispatched" for event in outbox_rows)
        retry_outbox_rows = [event for event in outbox_rows if event.event_type == "task.retry.1"]
        assert len(retry_outbox_rows) == len(crashed_attempts)
        assert len(outbox_rows) == len(task_ids) + len(retry_outbox_rows)
        assert all(item.status == "active" for item in heartbeats)
        assert len({attempt.worker_id for attempt in attempts}) >= min(worker_count, 2)
        assert crash_replacement_started, "No in-flight Worker container was killed and replaced"
        assert recovery_seconds is not None and recovery_seconds > 0, (
            "Could not measure time from injected Worker failure to recovered task completion"
        )
        assert fault_window_throughput > 0, (
            "No successful task completion was observed during the injected failure/recovery window"
        )
        assert cpu_quota_utilization_percent >= 70, (
            "CPU quota utilization did not reach 70% of the configured per-container limit"
        )
        assert max(memory_percent_samples, default=0) >= 70, (
            "Memory pressure did not reach 70% of the configured container limit"
        )
        assert len(crash_worker_ids) == min(3, worker_count), (
            "Expected at least two independent Worker containers to fail in the same injection"
        )
        assert len(set(crash_worker_ids)) == len(crash_worker_ids)
        assert len(crash_attempt_ids) == len(crash_worker_ids)
        assert len(crashed_attempts) >= 2, (
            "At least two of the simultaneously killed Workers must have lost in-flight Attempts"
        )
        for crashed_attempt in crashed_attempts:
            assert crashed_attempt.error_code == "WORKER_LEASE_EXPIRED"
            assert len([a for a in attempts if a.task_id == crashed_attempt.task_id]) >= 2
        assert lease_expired_count >= len(crashed_attempts)
        assert failed == 0
        assert request_count >= succeeded
    finally:
        # Do not leave mock-provider handler threads blocked if an assertion fails.
        crash_release.set()
        if sys.exc_info()[0] is not None:
            for container_name in container_names:
                if _container_running(container_name):
                    print(
                        f"SOAK_FAILURE_CONTAINER_LOGS {container_name}\\n"
                        f"{_container_logs(container_name)}"
                    )
        for container_name in container_names:
            _docker("rm", "-f", container_name, check=False, timeout=20)
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        server_thread.join(timeout=5)
        await engine.dispose()
