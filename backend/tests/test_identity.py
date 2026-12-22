from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.identity.models import Membership, Organization, Role, User, UserSession
from app.identity.service import hash_password, verify_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


async def _create_user(factory, email: str):
    user = User(
        id=uuid4(),
        email_normalized=email,
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="PR02 Integration User",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    async with factory() as session:
        session.add(user)
        await session.commit()
    return user


@pytest.mark.asyncio
async def test_login_me_and_logout_revoke_session() -> None:
    """验证用户登录、当前用户查询及退出登录后的会话撤销流程。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = await _create_user(factory, f"pr02-{uuid4().hex}@example.com")
    try:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                anonymous = await client.get("/api/v1/me")
                assert anonymous.status_code == 401
                no_refresh = await client.post("/api/v1/auth/refresh")
                assert no_refresh.status_code == 401

                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user.email_normalized, "password": "Correct-Horse-Battery-12!"},
                )
                assert login.status_code == 200
                token = login.json()["data"]["access_token"]
                old_refresh = client.cookies.get("gt_refresh")
                assert old_refresh
                cookie_header = login.headers.get("set-cookie", "").lower()
                assert "httponly" in cookie_header
                assert "samesite=strict" in cookie_header
                cross_origin = await client.post(
                    "/api/v1/auth/refresh",
                    headers={"Origin": "https://attacker.example"},
                )
                assert cross_origin.status_code == 403

                refreshed = await client.post("/api/v1/auth/refresh")
                assert refreshed.status_code == 200
                refreshed_token = refreshed.json()["data"]["access_token"]
                assert refreshed_token != token
                expired_access = await client.get(
                    "/api/v1/me", headers={"Authorization": f"Bearer {token}"}
                )
                assert expired_access.status_code == 401
                headers = {"Authorization": f"Bearer {refreshed_token}"}

                replay = await client.post(
                    "/api/v1/auth/refresh",
                    headers={"Cookie": f"gt_refresh={old_refresh}"},
                )
                assert replay.status_code == 401

                me = await client.get("/api/v1/me", headers=headers)
                assert me.status_code == 200
                assert me.json()["data"]["id"] == str(user.id)

                logout = await client.post(
                    "/api/v1/auth/logout",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert logout.status_code == 204
                assert "gt_refresh=" in logout.headers.get("set-cookie", "")
                assert "max-age=0" in logout.headers.get("set-cookie", "").lower()
                after_logout_refresh = await client.post("/api/v1/auth/refresh")
                assert after_logout_refresh.status_code == 401
                revoked = await client.get("/api/v1/me", headers=headers)
                assert revoked.status_code == 401
                assert revoked.json()["error"]["code"] == "UNAUTHENTICATED"

                bad_login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user.email_normalized, "password": "incorrect"},
                )
                assert bad_login.status_code == 401
    finally:
        async with factory() as session:
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_expired_refresh_session_cannot_be_restored() -> None:
    """验证超过 Refresh Session 有效期后不能恢复登录。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = await _create_user(factory, f"pr02-expired-{uuid4().hex}@example.com")
    try:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user.email_normalized, "password": "Correct-Horse-Battery-12!"},
                )
                assert login.status_code == 200
                async with factory() as session:
                    user_session = await session.scalar(
                        select(UserSession).where(UserSession.user_id == user.id)
                    )
                    assert user_session is not None
                    user_session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                    await session.commit()

                restored = await client.post("/api/v1/auth/refresh")
                assert restored.status_code == 401
    finally:
        async with factory() as session:
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_organization_creation_assigns_owner_membership_and_is_scoped() -> None:
    """验证创建组织时自动授予创建者 Owner 成员身份，并正确隔离组织数据。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = await _create_user(factory, f"pr02-org-{uuid4().hex}@example.com")
    organization_id = None
    try:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user.email_normalized, "password": "Correct-Horse-Battery-12!"},
                )
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                slug = f"pr02-{uuid4().hex[:12]}"
                created = await client.post(
                    "/api/v1/organizations",
                    headers=headers,
                    json={"name": "PR02 Org", "slug": slug},
                )
                assert created.status_code == 201
                organization_id = created.json()["data"]["id"]
                listed = await client.get("/api/v1/me/organizations", headers=headers)
                assert listed.status_code == 200
                assert any(row["id"] == organization_id for row in listed.json()["data"])

                duplicate = await client.post(
                    "/api/v1/organizations",
                    headers=headers,
                    json={"name": "Duplicate", "slug": slug},
                )
                assert duplicate.status_code == 409

        async with factory() as session:
            result = await session.execute(
                select(Membership).where(
                    Membership.organization_id == organization_id,
                    Membership.user_id == user.id,
                )
            )
            membership = result.scalar_one()
            assert membership.status == "active"
            owner_role = await session.get(Role, membership.role_id)
            assert owner_role is not None
            assert owner_role.code == "owner"
            from app.identity.service import IdentityRepository

            assert await IdentityRepository(session).has_permission(
                user.id, UUID(organization_id), "organization.update"
            )
    finally:
        async with factory() as session:
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            if organization_id is not None:
                await session.execute(
                    delete(Organization).where(Organization.id == organization_id)
                )
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()


def test_password_hash_uses_argon2id_and_verifies_password() -> None:
    """验证密码使用 Argon2id 哈希，并能正确校验正确及错误密码。"""
    encoded = hash_password("Correct-Horse-Battery-12!")
    assert encoded.startswith("$argon2id$")
    assert verify_password(encoded, "Correct-Horse-Battery-12!")
    assert not verify_password(encoded, "wrong-password")


@pytest.mark.asyncio
async def test_organization_permissions_returns_membership_role_and_permissions() -> None:
    """组织权限上下文只返回当前有效 Membership 的实际角色权限。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = await _create_user(factory, f"org-permissions-{uuid4().hex}@example.com")
    organization_id = None
    try:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user.email_normalized, "password": "Correct-Horse-Battery-12!"},
                )
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                created = await client.post(
                    "/api/v1/organizations",
                    headers=headers,
                    json={"name": "Permissions Org", "slug": f"permissions-{uuid4().hex[:12]}"},
                )
                assert created.status_code == 201
                organization_id = created.json()["data"]["id"]

                response = await client.get(
                    f"/api/v1/organizations/{organization_id}/me/permissions",
                    headers=headers,
                )
                assert response.status_code == 200
                data = response.json()["data"]
                assert data["organization_id"] == organization_id
                assert data["role_code"] == "owner"
                assert data["permission_codes"] == sorted(data["permission_codes"])
                assert "ai_config.read" in data["permission_codes"]
                assert "ai_config.manage" in data["permission_codes"]

                async with factory() as session:
                    membership = await session.scalar(
                        select(Membership).where(
                            Membership.organization_id == organization_id,
                            Membership.user_id == user.id,
                        )
                    )
                    assert membership is not None
                    membership.status = "suspended"
                    await session.commit()

                denied = await client.get(
                    f"/api/v1/organizations/{organization_id}/me/permissions",
                    headers=headers,
                )
                assert denied.status_code == 404

                # Membership suspension must also block direct AI configuration APIs.
                denied_provider_read = await client.get(
                    f"/api/v1/organizations/{organization_id}/ai/providers",
                    headers=headers,
                )
                assert denied_provider_read.status_code == 404

                denied_provider_write = await client.post(
                    f"/api/v1/organizations/{organization_id}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": str(uuid4()),
                        "display_name": "Must Be Denied",
                        "credentials": {"api_key": "test-only-never-stored"},
                    },
                )
                assert denied_provider_write.status_code == 404
    finally:
        async with factory() as session:
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            if organization_id is not None:
                await session.execute(
                    delete(Organization).where(Organization.id == organization_id)
                )
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()
