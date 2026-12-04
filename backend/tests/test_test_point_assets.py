from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.test_points.assets import TestPointAssetService as _TestPointAssetService
from app.test_points.assets import _content_sha256
from app.test_points.models import TestPointVersion as _TestPointVersion
from app.api.test_points import _project_scope
from app.identity.service import IdentityRepository


class _SessionStub:
    def __init__(self, item: object | None) -> None:
        self.item = item
        self.added: list[object] = []
        self.commits = 0
        self.refreshes = 0

    async def scalar(self, statement: object) -> object | None:
        return self.item

    def add(self, item: object) -> None:
        self.added.append(item)

    async def commit(self) -> None:
        self.commits += 1

    async def refresh(self, item: object) -> None:
        self.refreshes += 1


@pytest.mark.asyncio
async def test_update_test_point_appends_immutable_user_version() -> None:
    """编辑测试点应追加新版本、更新当前投影并在同一事务提交。"""
    point_id = uuid4()
    organization_id = uuid4()
    project_id = uuid4()
    actor_id = uuid4()
    current = SimpleNamespace(
        id=point_id,
        organization_id=organization_id,
        project_id=project_id,
        status="active",
        current_version_id=uuid4(),
        current_version_no=2,
        current_content={"title": "old"},
    )
    session = _SessionStub(current)
    content = {"title": "new", "steps": ["open"]}
    result = await _TestPointAssetService(session).update_point(
        organization_id=organization_id,
        project_id=project_id,
        test_point_id=point_id,
        actor_user_id=actor_id,
        expected_version_no=2,
        content=content,
        change_summary="clarify steps",
    )

    version = cast(_TestPointVersion, session.added[0])
    assert result is current
    assert version.test_point_id == point_id
    assert version.version_no == 3
    assert version.content == content
    assert version.content_sha256 == _content_sha256(content)
    assert version.change_source == "user_edit"
    assert version.change_summary == "clarify steps"
    assert version.created_by == actor_id
    assert current.current_version_id == version.id
    assert current.current_version_no == 3
    assert current.current_content == content
    assert session.commits == 1
    assert session.refreshes == 1


@pytest.mark.asyncio
async def test_update_test_point_rejects_stale_expected_version() -> None:
    """expected_version_no 落后于当前版本时应返回 409 且不写入新版本。"""
    current = SimpleNamespace(
        id=uuid4(),
        status="active",
        current_version_no=4,
    )
    session = _SessionStub(current)

    with pytest.raises(HTTPException) as exc_info:
        await _TestPointAssetService(session).update_point(
            organization_id=uuid4(),
            project_id=uuid4(),
            test_point_id=current.id,
            actor_user_id=uuid4(),
            expected_version_no=3,
            content={"title": "stale"},
            change_summary=None,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["code"] == "RESOURCE_VERSION_CONFLICT"
    assert session.added == []
    assert session.commits == 0


@pytest.mark.asyncio
async def test_update_test_point_hides_missing_or_deleted_resource() -> None:
    """不存在或已软删除的测试点应统一返回 404，不泄露资源状态。"""
    session = _SessionStub(None)

    with pytest.raises(HTTPException) as exc_info:
        await _TestPointAssetService(session).update_point(
            organization_id=uuid4(),
            project_id=uuid4(),
            test_point_id=uuid4(),
            actor_user_id=uuid4(),
            expected_version_no=1,
            content={"title": "new"},
            change_summary=None,
        )

    assert exc_info.value.status_code == 404
    assert session.added == []
    assert session.commits == 0


def test_content_sha256_is_canonical_for_object_key_order() -> None:
    """内容哈希应基于规范化 JSON，不受对象键顺序影响。"""
    assert _content_sha256({"title": "测试", "priority": "P1"}) == _content_sha256(
        {"priority": "P1", "title": "测试"}
    )


@pytest.mark.asyncio
async def test_project_scope_hides_resources_without_test_point_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """缺少测试点读取权限时，项目作用域解析应统一返回 404。"""
    organization_id = uuid4()
    user_id = uuid4()
    calls: list[tuple[object, object, str]] = []

    async def deny_permission(
        self: IdentityRepository,
        checked_user_id: object,
        checked_organization_id: object,
        permission: str,
    ) -> bool:
        calls.append((checked_user_id, checked_organization_id, permission))
        return False

    monkeypatch.setattr(IdentityRepository, "has_permission", deny_permission)

    class _ScopeSession:
        async def scalar(self, statement: object) -> object:
            return organization_id

    principal = SimpleNamespace(user=SimpleNamespace(id=user_id))
    with pytest.raises(HTTPException) as exc_info:
        await _project_scope(uuid4(), principal, _ScopeSession(), "test_point.read")

    assert exc_info.value.status_code == 404
    assert calls == [(user_id, organization_id, "test_point.read")]


@pytest.mark.asyncio
async def test_asset_queries_always_include_organization_and_project_scope() -> None:
    """批次和测试点资源查询必须同时限定 organization_id 与 project_id。"""

    class _QuerySession:
        statement: object | None = None

        async def scalar(self, statement: object) -> None:
            self.statement = statement
            return None

    session = _QuerySession()
    service = _TestPointAssetService(session)
    organization_id = uuid4()
    project_id = uuid4()

    with pytest.raises(HTTPException) as batch_error:
        await service.get_batch(organization_id, project_id, uuid4())
    assert batch_error.value.status_code == 404
    assert session.statement is not None
    batch_sql = str(session.statement)
    assert "test_point_generation_batches.organization_id" in batch_sql
    assert "test_point_generation_batches.project_id" in batch_sql

    with pytest.raises(HTTPException) as point_error:
        await service.get_point(organization_id, project_id, uuid4())
    assert point_error.value.status_code == 404
    assert session.statement is not None
    point_sql = str(session.statement)
    assert "test_points.organization_id" in point_sql
    assert "test_points.project_id" in point_sql
