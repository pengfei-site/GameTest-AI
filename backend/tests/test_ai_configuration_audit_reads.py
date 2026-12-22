from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.ai_platform.config_service import AIConfigurationService
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIProviderCatalog,
    AIProviderConfig,
)
from app.core.config import Settings
from app.identity.models import Membership, Role, User
from app.identity.service import OrganizationService, hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ai_secret_encryption_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        ai_secret_encryption_key_version="test-v1",
        ai_configuration_audit_writes_enabled=True,
        ai_configuration_provider_writes_enabled=True,
        ai_configuration_model_writes_enabled=True,
        ai_configuration_prompt_writes_enabled=True,
    )


@pytest.mark.asyncio
async def test_configuration_audit_api_filters_paginates_and_isolates_organizations() -> None:
    """Verify authorization, tenant scope, filters, signed cursors, and stable pagination."""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    owner = User(
        email_normalized=f"audit-reader-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Audit Reader",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    viewer = User(
        email_normalized=f"audit-viewer-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Audit Viewer",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    outsider = User(
        email_normalized=f"audit-outsider-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Audit Outsider",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    try:
        async with factory() as session:
            session.add_all([owner, viewer, outsider])
            await session.commit()
            owner_id, outsider_id = owner.id, outsider.id

        async with factory() as session:
            owner_org = await OrganizationService(session).create_for_user(
                owner_id, "Audit Reader Org", f"audit-reader-{suffix}"
            )
            owner_org_id = owner_org.id
        async with factory() as session:
            second_owner_org = await OrganizationService(session).create_for_user(
                owner_id, "Second Audit Reader Org", f"audit-reader-second-{suffix}"
            )
            second_owner_org_id = second_owner_org.id
        async with factory() as session:
            viewer_role = Role(
                organization_id=owner_org_id,
                code=f"audit-no-read-{suffix}",
                name="Audit Without Read Permission",
                is_system=False,
            )
            session.add(viewer_role)
            await session.flush()
            session.add(
                Membership(
                    organization_id=owner_org_id,
                    user_id=viewer.id,
                    role_id=viewer_role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                )
            )
            await session.commit()
        async with factory() as session:
            foreign_org = await OrganizationService(session).create_for_user(
                outsider_id, "Foreign Audit Org", f"audit-outsider-{suffix}"
            )
            foreign_org_id = foreign_org.id

        shared_time = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
        event_ids = sorted((uuid4(), uuid4(), uuid4()))
        async with factory() as session:
            session.add_all(
                [
                    AIConfigurationAuditEvent(
                        id=event_ids[0],
                        organization_id=owner_org_id,
                        actor_user_id=owner_id,
                        action="provider.created",
                        resource_type="provider",
                        resource_id=UUID(int=101),
                        after_snapshot={"display_name": "Provider A"},
                        changed_fields=["display_name"],
                        result="success",
                        request_id="audit-page-1",
                        created_at=shared_time,
                    ),
                    AIConfigurationAuditEvent(
                        id=event_ids[1],
                        organization_id=owner_org_id,
                        actor_user_id=owner_id,
                        action="model.created",
                        resource_type="model",
                        resource_id=UUID(int=102),
                        after_snapshot={"display_name": "Model B"},
                        changed_fields=["display_name"],
                        result="success",
                        request_id="audit-page-2",
                        created_at=shared_time,
                    ),
                    AIConfigurationAuditEvent(
                        id=event_ids[2],
                        organization_id=owner_org_id,
                        actor_user_id=owner_id,
                        action="provider.disabled",
                        resource_type="provider",
                        resource_id=UUID(int=103),
                        before_snapshot={"status": "active"},
                        after_snapshot={"status": "disabled"},
                        changed_fields=["status"],
                        result="success",
                        request_id="audit-page-3",
                        created_at=shared_time,
                    ),
                    AIConfigurationAuditEvent(
                        id=uuid4(),
                        organization_id=foreign_org_id,
                        actor_user_id=outsider_id,
                        action="provider.created",
                        resource_type="provider",
                        resource_id=UUID(int=104),
                        after_snapshot={"display_name": "Foreign Provider"},
                        changed_fields=["display_name"],
                        result="success",
                        request_id="foreign-audit",
                        created_at=shared_time,
                    ),
                ]
            )
            await session.commit()

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": owner.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                base_url = f"/api/v1/organizations/{owner_org_id}/ai/configuration-audit"

                default_page = await client.get(base_url, headers=headers)
                assert default_page.status_code == 200
                assert len(default_page.json()["data"]) == 3
                assert default_page.json()["next_cursor"] is None
                maximum_page = await client.get(base_url, headers=headers, params={"limit": 100})
                assert maximum_page.status_code == 200
                assert len(maximum_page.json()["data"]) == 3
                assert maximum_page.json()["next_cursor"] is None
                above_maximum = await client.get(base_url, headers=headers, params={"limit": 101})
                assert above_maximum.status_code == 422
                below_minimum = await client.get(base_url, headers=headers, params={"limit": 0})
                assert below_minimum.status_code == 422

                unauthenticated = await client.get(base_url)
                assert unauthenticated.status_code == 401

                viewer_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": viewer.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert viewer_login.status_code == 200
                viewer_headers = {
                    "Authorization": f"Bearer {viewer_login.json()['data']['access_token']}"
                }
                denied = await client.get(base_url, headers=viewer_headers)
                assert denied.status_code == 404

                first_page = await client.get(base_url, headers=headers, params={"limit": 2})
                assert first_page.status_code == 200
                assert set(first_page.json()) == {"data", "next_cursor", "meta"}
                assert set(first_page.json()["meta"]) == {"request_id"}
                first_data = first_page.json()["data"]
                assert set(first_data[0]) == {
                    "id",
                    "organization_id",
                    "actor_user_id",
                    "action",
                    "resource_type",
                    "resource_id",
                    "before_snapshot",
                    "after_snapshot",
                    "changed_fields",
                    "result",
                    "request_id",
                    "created_at",
                }
                assert [item["id"] for item in first_data] == [
                    str(event_ids[2]),
                    str(event_ids[1]),
                ]
                cursor = first_page.json()["next_cursor"]
                assert cursor

                second_page = await client.get(
                    base_url, headers=headers, params={"limit": 2, "cursor": cursor}
                )
                assert second_page.status_code == 200
                assert [item["id"] for item in second_page.json()["data"]] == [str(event_ids[0])]
                assert second_page.json()["next_cursor"] is None

                filtered = await client.get(
                    base_url,
                    headers=headers,
                    params={
                        "resource_type": "model",
                        "resource_id": str(UUID(int=102)),
                        "action": "model.created",
                        "actor_user_id": str(owner_id),
                        "from": shared_time.isoformat(),
                        "to": shared_time.isoformat(),
                    },
                )
                assert filtered.status_code == 200
                assert [item["id"] for item in filtered.json()["data"]] == [str(event_ids[1])]

                tampered = await client.get(
                    base_url, headers=headers, params={"limit": 2, "cursor": cursor + "x"}
                )
                assert tampered.status_code == 400

                cross_org_cursor = await client.get(
                    f"/api/v1/organizations/{second_owner_org_id}/ai/configuration-audit",
                    headers=headers,
                    params={"limit": 2, "cursor": cursor},
                )
                assert cross_org_cursor.status_code == 400

                mismatched_filter = await client.get(
                    base_url,
                    headers=headers,
                    params={"limit": 2, "cursor": cursor, "resource_type": "provider"},
                )
                assert mismatched_filter.status_code == 400

                invalid_range = await client.get(
                    base_url,
                    headers=headers,
                    params={
                        "from": "2026-12-22T00:00:00+00:00",
                        "to": "2026-12-21T00:00:00+00:00",
                    },
                )
                assert invalid_range.status_code == 400

                foreign_access = await client.get(
                    f"/api/v1/organizations/{foreign_org_id}/ai/configuration-audit",
                    headers=headers,
                )
                assert foreign_access.status_code == 404

                serialized = first_page.text + second_page.text + filtered.text
                assert "credential_secret_ref" not in serialized
                assert "template_text" not in serialized
                assert "api_key" not in serialized
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_provider_write_is_visible_through_audit_read_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise one real configuration mutation through the audit read endpoint."""
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", True)
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    user = User(
        email_normalized=f"audit-e2e-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Audit E2E",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    try:
        async with factory() as session:
            session.add(user)
            await session.commit()
            user_id = user.id

        async with factory() as session:
            organization = await OrganizationService(session).create_for_user(
                user_id, "Audit E2E Org", f"audit-e2e-{suffix}"
            )
            organization_id = organization.id
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            catalog_id = catalog.id

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": user.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

                created = await client.post(
                    f"/api/v1/organizations/{organization_id}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": str(catalog_id),
                        "display_name": "Audit E2E Provider",
                        "base_url": "https://audit-e2e.example.invalid/v1",
                        "credentials": {"api_key": "never-return-this-secret"},
                    },
                )
                assert created.status_code == 201
                provider_data = created.json()["data"]
                request_id = created.json()["meta"]["request_id"]

                audit = await client.get(
                    f"/api/v1/organizations/{organization_id}/ai/configuration-audit",
                    headers=headers,
                )
                assert audit.status_code == 200
                event = audit.json()["data"][0]
                assert event["action"] == "provider.created"
                assert event["resource_type"] == "provider"
                assert event["resource_id"] == provider_data["id"]
                assert event["actor_user_id"] == str(user_id)
                assert event["request_id"] == request_id
                assert event["after_snapshot"]["display_name"] == "Audit E2E Provider"
                assert "never-return-this-secret" not in created.text + audit.text
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_configuration_write_api_keeps_gate_closed_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The API must fail closed before any configuration or audit row is written."""
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", False)
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    user = User(
        email_normalized=f"audit-gate-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Audit Gate",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    try:
        async with factory() as session:
            session.add(user)
            await session.commit()
            user_id = user.id
        async with factory() as session:
            organization = await OrganizationService(session).create_for_user(
                user_id, "Audit Gate Org", f"audit-gate-{suffix}"
            )
            organization_id = organization.id

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": user.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                response = await client.post(
                    f"/api/v1/organizations/{organization_id}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": str(uuid4()),
                        "display_name": "Blocked By Audit Gate",
                        "base_url": None,
                        "credentials": {"api_key": "must-not-be-used"},
                    },
                )
                assert response.status_code == 503
                assert response.json()["error"]["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"

        async with factory() as session:
            provider_id = await session.scalar(
                select(AIProviderConfig.id)
                .where(
                    AIProviderConfig.organization_id == organization_id,
                    AIProviderConfig.display_name == "Blocked By Audit Gate",
                )
                .limit(1)
            )
            audit_id = await session.scalar(
                select(AIConfigurationAuditEvent.id)
                .where(AIConfigurationAuditEvent.organization_id == organization_id)
                .limit(1)
            )
            assert provider_id is None
            assert audit_id is None
    finally:
        await engine.dispose()
