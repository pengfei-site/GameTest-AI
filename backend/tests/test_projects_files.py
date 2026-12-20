import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.files.models import StoredFile
from app.files.service import StoredFileService
from app.files.storage import LocalFilesystemStorage
from app.identity.models import (
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    UserSession,
)
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from app.projects.models import Project
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


async def _user(factory, email: str) -> User:
    user = User(
        email_normalized=email,
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="PR03 Test User",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    async with factory() as session:
        session.add(user)
        await session.commit()
    return user


@pytest.mark.asyncio
async def test_project_api_is_tenant_scoped_and_key_is_unique() -> None:
    """验证项目 API 执行组织租户隔离，并保证项目标识在约束范围内唯一。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    owner = await _user(factory, f"pr03-owner-{uuid4().hex}@example.com")
    outsider = await _user(factory, f"pr03-outsider-{uuid4().hex}@example.com")
    organization_id = None
    second_organization_id = None
    project_id = None
    archived_project_id = None
    try:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                owner_login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": owner.email_normalized, "password": "Correct-Horse-Battery-12!"},
                )
                owner_headers = {
                    "Authorization": f"Bearer {owner_login.json()['data']['access_token']}"
                }
                org_response = await client.post(
                    "/api/v1/organizations",
                    headers=owner_headers,
                    json={"name": "PR03 Org", "slug": f"pr03-{uuid4().hex[:12]}"},
                )
                assert org_response.status_code == 201
                organization_id = org_response.json()["data"]["id"]
                second_organization_id = uuid4()
                async with factory() as session:
                    owner_role_result = await session.execute(
                        select(Role).where(Role.code == "owner", Role.organization_id.is_(None))
                    )
                    owner_role = owner_role_result.scalar_one()
                    session.add(
                        Organization(
                            id=second_organization_id,
                            name="PR03 Second Org",
                            slug=f"pr03-second-{uuid4().hex[:12]}",
                        )
                    )
                    await session.flush()
                    session.add(
                        Membership(
                            organization_id=second_organization_id,
                            user_id=outsider.id,
                            role_id=owner_role.id,
                            status="active",
                            joined_at=datetime.now(UTC),
                        )
                    )
                    await session.commit()
                create = await client.post(
                    f"/api/v1/organizations/{organization_id}/projects",
                    headers=owner_headers,
                    json={"name": "Alpha", "key": "alpha", "description": " First project "},
                )
                assert create.status_code == 201
                project_id = create.json()["data"]["id"]
                assert create.json()["data"]["key"] == "ALPHA"
                duplicate = await client.post(
                    f"/api/v1/organizations/{organization_id}/projects",
                    headers=owner_headers,
                    json={"name": "Duplicate", "key": "ALPHA"},
                )
                assert duplicate.status_code == 409
                listed = await client.get(
                    f"/api/v1/organizations/{organization_id}/projects", headers=owner_headers
                )
                assert [row["id"] for row in listed.json()["data"]] == [project_id]

                outsider_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": outsider.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                outsider_headers = {
                    "Authorization": f"Bearer {outsider_login.json()['data']['access_token']}"
                }
                foreign_org_projects = await client.get(
                    f"/api/v1/organizations/{second_organization_id}/projects",
                    headers=outsider_headers,
                )
                assert foreign_org_projects.status_code == 200
                assert foreign_org_projects.json()["data"] == []

                hidden = await client.get(
                    f"/api/v1/projects/{project_id}", headers=outsider_headers
                )
                assert hidden.status_code == 404

                updated = await client.patch(
                    f"/api/v1/projects/{project_id}",
                    headers=owner_headers,
                    json={"name": "Alpha Updated"},
                )
                assert updated.status_code == 200
                assert updated.json()["data"]["name"] == "Alpha Updated"
                deleted = await client.delete(
                    f"/api/v1/projects/{project_id}", headers=owner_headers
                )
                assert deleted.status_code == 204
                hidden_after_delete = await client.get(
                    f"/api/v1/projects/{project_id}", headers=owner_headers
                )
                assert hidden_after_delete.status_code == 404

                deleted_list = await client.get(
                    f"/api/v1/organizations/{organization_id}/projects/deleted",
                    headers=owner_headers,
                )
                assert deleted_list.status_code == 200
                assert [row["id"] for row in deleted_list.json()["data"]] == [project_id]

                foreign_deleted_list = await client.get(
                    f"/api/v1/organizations/{second_organization_id}/projects/deleted",
                    headers=outsider_headers,
                )
                assert foreign_deleted_list.status_code == 200
                assert foreign_deleted_list.json()["data"] == []

                foreign_restore = await client.post(
                    f"/api/v1/projects/{project_id}/restore", headers=outsider_headers
                )
                assert foreign_restore.status_code == 404

                restored = await client.post(
                    f"/api/v1/projects/{project_id}/restore", headers=owner_headers
                )
                assert restored.status_code == 200
                assert restored.json()["data"]["id"] == project_id
                assert restored.json()["data"]["status"] == "active"
                assert restored.json()["data"]["deleted_at"] is None
                assert restored.json()["data"]["deleted_previous_status"] is None

                restored_list = await client.get(
                    f"/api/v1/organizations/{organization_id}/projects",
                    headers=owner_headers,
                )
                assert restored_list.status_code == 200
                assert [row["id"] for row in restored_list.json()["data"]] == [project_id]

                restored_detail = await client.get(
                    f"/api/v1/projects/{project_id}", headers=owner_headers
                )
                assert restored_detail.status_code == 200
                assert restored_detail.json()["data"]["status"] == "active"

                duplicate_restore = await client.post(
                    f"/api/v1/projects/{project_id}/restore", headers=owner_headers
                )
                assert duplicate_restore.status_code == 404

                async with factory() as session:
                    restored_record = await session.get(Project, project_id)
                    assert restored_record is not None
                    assert restored_record.deleted_at is None
                    assert restored_record.status == "active"
                    assert restored_record.deleted_previous_status is None

                archived_create = await client.post(
                    f"/api/v1/organizations/{organization_id}/projects",
                    headers=owner_headers,
                    json={"name": "Archived Lifecycle", "key": "ARCHIVED"},
                )
                assert archived_create.status_code == 201
                archived_project_id = archived_create.json()["data"]["id"]

                archived_update = await client.patch(
                    f"/api/v1/projects/{archived_project_id}",
                    headers=owner_headers,
                    json={"status": "archived"},
                )
                assert archived_update.status_code == 200
                assert archived_update.json()["data"]["status"] == "archived"

                archived_delete = await client.delete(
                    f"/api/v1/projects/{archived_project_id}", headers=owner_headers
                )
                assert archived_delete.status_code == 204

                archived_restore = await client.post(
                    f"/api/v1/projects/{archived_project_id}/restore",
                    headers=owner_headers,
                )
                assert archived_restore.status_code == 200
                assert archived_restore.json()["data"]["status"] == "archived"
                assert archived_restore.json()["data"]["deleted_at"] is None
                assert archived_restore.json()["data"]["deleted_previous_status"] is None

                async with factory() as session:
                    archived_record = await session.get(Project, archived_project_id)
                    assert archived_record is not None
                    assert archived_record.deleted_at is None
                    assert archived_record.status == "archived"
                    assert archived_record.deleted_previous_status is None
    finally:
        async with factory() as session:
            if project_id is not None:
                await session.execute(delete(Project).where(Project.id == project_id))
            if archived_project_id is not None:
                await session.execute(delete(Project).where(Project.id == archived_project_id))
            if organization_id is not None:
                await session.execute(
                    delete(Membership).where(Membership.organization_id == organization_id)
                )
                await session.execute(
                    delete(Organization).where(Organization.id == organization_id)
                )
            if second_organization_id is not None:
                await session.execute(
                    delete(Membership).where(Membership.organization_id == second_organization_id)
                )
                await session.execute(
                    delete(Organization).where(Organization.id == second_organization_id)
                )
            await session.execute(
                delete(UserSession).where(UserSession.user_id.in_([owner.id, outsider.id]))
            )
            await session.execute(delete(User).where(User.id.in_([owner.id, outsider.id])))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_project_list_uses_database_pagination_and_total() -> None:
    """验证项目列表分页、total、稳定排序、租户隔离及软删除语义。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    owner = await _user(factory, f"project-pagination-{uuid4().hex}@example.com")
    organization_ids: list[UUID] = []
    project_ids = {
        "alpha_first": UUID(int=101),
        "alpha_second": UUID(int=102),
        "bravo": UUID(int=103),
        "charlie": UUID(int=104),
        "deleted": UUID(int=105),
        "foreign": UUID(int=106),
    }
    try:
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
                headers = {
                    "Authorization": f"Bearer {login.json()['data']['access_token']}"
                }

                for name in ("Pagination Org", "Foreign Org", "Empty Org"):
                    response = await client.post(
                        "/api/v1/organizations",
                        headers=headers,
                        json={"name": name, "slug": f"pagination-{uuid4().hex[:12]}"},
                    )
                    assert response.status_code == 201
                    organization_ids.append(UUID(response.json()["data"]["id"]))

                organization_id, foreign_organization_id, empty_organization_id = (
                    organization_ids
                )
                async with factory() as session:
                    session.add_all(
                        [
                            Project(
                                id=project_ids["alpha_first"],
                                organization_id=organization_id,
                                name="Alpha",
                                key="ALPHA1",
                                created_by=owner.id,
                            ),
                            Project(
                                id=project_ids["alpha_second"],
                                organization_id=organization_id,
                                name="Alpha",
                                key="ALPHA2",
                                status="archived",
                                created_by=owner.id,
                            ),
                            Project(
                                id=project_ids["bravo"],
                                organization_id=organization_id,
                                name="Bravo",
                                key="BRAVO",
                                created_by=owner.id,
                            ),
                            Project(
                                id=project_ids["charlie"],
                                organization_id=organization_id,
                                name="Charlie",
                                key="CHARLIE",
                                created_by=owner.id,
                            ),
                            Project(
                                id=project_ids["deleted"],
                                organization_id=organization_id,
                                name="Deleted",
                                key="DELETED",
                                status="archived",
                                deleted_at=datetime.now(UTC),
                                deleted_previous_status="active",
                                created_by=owner.id,
                            ),
                            Project(
                                id=project_ids["foreign"],
                                organization_id=foreign_organization_id,
                                name="Aardvark",
                                key="FOREIGN",
                                created_by=owner.id,
                            ),
                        ]
                    )
                    await session.commit()

                base_url = f"/api/v1/organizations/{organization_id}/projects"
                default_page = await client.get(base_url, headers=headers)
                assert default_page.status_code == 200
                default_payload = default_page.json()
                assert default_payload["meta"]["page"] == 1
                assert default_payload["meta"]["page_size"] == 20
                assert default_payload["meta"]["total"] == 4
                assert [row["id"] for row in default_payload["data"]] == [
                    str(project_ids["alpha_first"]),
                    str(project_ids["alpha_second"]),
                    str(project_ids["bravo"]),
                    str(project_ids["charlie"]),
                ]
                assert default_payload["data"][1]["status"] == "archived"

                first_page = await client.get(
                    base_url, params={"page": 1, "page_size": 2}, headers=headers
                )
                second_page = await client.get(
                    base_url, params={"page": 2, "page_size": 2}, headers=headers
                )
                overflow_page = await client.get(
                    base_url, params={"page": 3, "page_size": 2}, headers=headers
                )
                assert [row["id"] for row in first_page.json()["data"]] == [
                    str(project_ids["alpha_first"]),
                    str(project_ids["alpha_second"]),
                ]
                assert [row["id"] for row in second_page.json()["data"]] == [
                    str(project_ids["bravo"]),
                    str(project_ids["charlie"]),
                ]
                assert first_page.json()["meta"]["total"] == 4
                assert second_page.json()["meta"]["total"] == 4
                assert overflow_page.json()["data"] == []
                assert overflow_page.json()["meta"]["total"] == 4

                foreign_page = await client.get(
                    f"/api/v1/organizations/{foreign_organization_id}/projects",
                    headers=headers,
                )
                assert foreign_page.status_code == 200
                assert foreign_page.json()["meta"]["total"] == 1
                assert [row["id"] for row in foreign_page.json()["data"]] == [
                    str(project_ids["foreign"])
                ]

                empty_page = await client.get(
                    f"/api/v1/organizations/{empty_organization_id}/projects",
                    headers=headers,
                )
                assert empty_page.status_code == 200
                assert empty_page.json()["data"] == []
                assert empty_page.json()["meta"]["total"] == 0

                for params in (
                    {"page": 0, "page_size": 2},
                    {"page": 1, "page_size": 0},
                    {"page": 1, "page_size": 101},
                ):
                    invalid = await client.get(base_url, params=params, headers=headers)
                    assert invalid.status_code == 422

                deleted = await client.delete(
                    f"/api/v1/projects/{project_ids['charlie']}", headers=headers
                )
                assert deleted.status_code == 204
                after_delete = await client.get(
                    base_url, params={"page_size": 20}, headers=headers
                )
                assert after_delete.json()["meta"]["total"] == 3
                assert str(project_ids["charlie"]) not in {
                    row["id"] for row in after_delete.json()["data"]
                }

                restored = await client.post(
                    f"/api/v1/projects/{project_ids['charlie']}/restore", headers=headers
                )
                assert restored.status_code == 200
                after_restore = await client.get(
                    base_url, params={"page_size": 20}, headers=headers
                )
                assert after_restore.json()["meta"]["total"] == 4
                assert str(project_ids["charlie"]) in {
                    row["id"] for row in after_restore.json()["data"]
                }
    finally:
        async with factory() as session:
            if organization_ids:
                await session.execute(
                    delete(Project).where(Project.organization_id.in_(organization_ids))
                )
                await session.execute(
                    delete(Membership).where(
                        Membership.organization_id.in_(organization_ids)
                    )
                )
                await session.execute(
                    delete(Organization).where(Organization.id.in_(organization_ids))
                )
            await session.execute(delete(UserSession).where(UserSession.user_id == owner.id))
            await session.execute(delete(User).where(User.id == owner.id))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_stored_file_upload_records_hash_and_scoped_project(tmp_path: Path) -> None:
    """验证文件上传会记录内容哈希，并将文件正确关联到有权限访问的项目。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = await _user(factory, f"pr03-file-{uuid4().hex}@example.com")
    organization_id = uuid4()
    project_id = uuid4()
    foreign_organization_id = uuid4()
    file_id = None
    async with factory() as session:
        organization = Organization(
            id=organization_id, name="File Org", slug=f"file-{uuid4().hex[:12]}"
        )
        foreign_organization = Organization(
            id=foreign_organization_id, name="Foreign Org", slug=f"foreign-{uuid4().hex[:12]}"
        )
        session.add_all([organization, foreign_organization])
        await session.flush()
        project = Project(
            id=project_id,
            organization_id=organization_id,
            name="Files",
            key="FILES",
            created_by=user.id,
        )
        session.add(project)
        owner_role_result = await session.execute(
            select(Role).where(Role.code == "owner", Role.organization_id.is_(None))
        )
        owner_role = owner_role_result.scalar_one()
        session.add_all(
            [
                Membership(
                    organization_id=organization_id,
                    user_id=user.id,
                    role_id=owner_role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                ),
                Membership(
                    organization_id=foreign_organization_id,
                    user_id=user.id,
                    role_id=owner_role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                ),
            ]
        )
        await session.commit()
    try:
        async with factory() as session:
            storage = LocalFilesystemStorage(tmp_path)
            service = StoredFileService(session, storage)
            record = await service.upload(
                organization_id,
                user.id,
                project_id=project_id,
                filename="folder/../spec.txt",
                content_type="text/plain",
                content=b"test payload",
            )
            file_id = record.id
            assert record.status == "available"
            assert record.original_filename == "spec.txt"
            assert await storage.get(record.bucket, record.object_key) == b"test payload"
            assert record.size_bytes == 12
            assert record.sha256 == hashlib.sha256(b"test payload").hexdigest()
            scoped = await service.get(organization_id, user.id, record.id, project_id)
            assert scoped.id == record.id
            with pytest.raises(HTTPException) as foreign_scope:
                await service.get(foreign_organization_id, user.id, record.id)
            assert foreign_scope.value.status_code == 404
            deleted = await service.mark_deleted(organization_id, user.id, record.id)
            assert deleted.status == "deleted"
            with pytest.raises(HTTPException) as missing:
                await service.get(organization_id, user.id, record.id, project_id)
            assert missing.value.status_code == 404
            object_path = tmp_path / record.bucket / record.object_key
            assert object_path.exists()
            await session.execute(
                update(StoredFile)
                .where(StoredFile.id == record.id)
                .values(deleted_at=datetime.now(UTC) - timedelta(days=6))
            )
            await session.commit()
            assert await service.purge_expired(retention_days=7) == 0
            assert object_path.exists()
            await session.execute(
                update(StoredFile)
                .where(StoredFile.id == record.id)
                .values(deleted_at=datetime.now(UTC) - timedelta(days=8))
            )
            await session.commit()
            assert await service.purge_expired(retention_days=7) == 1
            assert not object_path.exists()

        async with factory() as session:
            session.add(
                StoredFile(
                    organization_id=foreign_organization_id,
                    project_id=project_id,
                    storage_provider="test",
                    bucket="test",
                    object_key=f"{foreign_organization_id}/{uuid4()}",
                    original_filename="cross-tenant.txt",
                    content_type="text/plain",
                    size_bytes=1,
                    sha256=hashlib.sha256(b"x").hexdigest(),
                    created_by=user.id,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()
    finally:
        async with factory() as session:
            if file_id is not None:
                await session.execute(delete(StoredFile).where(StoredFile.id == file_id))
            await session.execute(delete(Project).where(Project.id == project_id))
            await session.execute(
                delete(Membership).where(
                    Membership.organization_id.in_([organization_id, foreign_organization_id])
                )
            )
            await session.execute(
                delete(Organization).where(
                    Organization.id.in_([organization_id, foreign_organization_id])
                )
            )
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_project_restore_requires_project_update_permission() -> None:
    """验证只有 project.read 权限的组织成员不能恢复已删除项目，且数据保持不变。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    owner = await _user(factory, f"pr08-restore-owner-{uuid4().hex}@example.com")
    reader = await _user(factory, f"pr08-restore-reader-{uuid4().hex}@example.com")
    organization_id = uuid4()
    project_id = uuid4()
    role_id = uuid4()
    try:
        async with factory() as session:
            organization = Organization(
                id=organization_id,
                name="PR08 Restore Permission Org",
                slug=f"pr08-restore-{uuid4().hex[:12]}",
            )
            session.add(organization)
            await session.flush()

            owner_role_result = await session.execute(
                select(Role).where(Role.code == "owner", Role.organization_id.is_(None))
            )
            owner_role = owner_role_result.scalar_one()
            read_role = Role(
                id=role_id,
                organization_id=organization_id,
                code=f"project-reader-{uuid4().hex[:8]}",
                name="Project Reader",
                is_system=False,
            )
            session.add(read_role)
            await session.flush()

            read_permission_result = await session.execute(
                select(Permission).where(Permission.code == "project.read")
            )
            read_permission = read_permission_result.scalar_one()
            session.add(RolePermission(role_id=role_id, permission_id=read_permission.id))
            session.add_all(
                [
                    Membership(
                        organization_id=organization_id,
                        user_id=owner.id,
                        role_id=owner_role.id,
                        status="active",
                        joined_at=datetime.now(UTC),
                    ),
                    Membership(
                        organization_id=organization_id,
                        user_id=reader.id,
                        role_id=role_id,
                        status="active",
                        joined_at=datetime.now(UTC),
                    ),
                    Project(
                        id=project_id,
                        organization_id=organization_id,
                        name="Restore Permission",
                        key="RESTOREPERMISSION",
                        created_by=owner.id,
                    ),
                ]
            )
            await session.commit()

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                owner_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": owner.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert owner_login.status_code == 200
                owner_headers = {
                    "Authorization": f"Bearer {owner_login.json()['data']['access_token']}"
                }
                reader_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": reader.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert reader_login.status_code == 200
                reader_headers = {
                    "Authorization": f"Bearer {reader_login.json()['data']['access_token']}"
                }

                deleted = await client.delete(
                    f"/api/v1/projects/{project_id}", headers=owner_headers
                )
                assert deleted.status_code == 204

                forbidden_restore = await client.post(
                    f"/api/v1/projects/{project_id}/restore", headers=reader_headers
                )
                assert forbidden_restore.status_code == 404

        async with factory() as session:
            project = await session.get(Project, project_id)
            assert project is not None
            assert project.deleted_at is not None
            assert project.status == "archived"
            assert project.deleted_previous_status == "active"
    finally:
        async with factory() as session:
            await session.execute(delete(Project).where(Project.id == project_id))
            await session.execute(
                delete(UserSession).where(UserSession.user_id.in_([owner.id, reader.id]))
            )
            await session.execute(
                delete(Membership).where(Membership.organization_id == organization_id)
            )
            await session.execute(delete(Role).where(Role.id == role_id))
            await session.execute(delete(Organization).where(Organization.id == organization_id))
            await session.execute(delete(User).where(User.id.in_([owner.id, reader.id])))
            await session.commit()
        await engine.dispose()
