from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.test_points.assets import TestPointAssetService as _TestPointAssetService
from app.test_points.assets import _content_sha256
from app.test_points.models import TestPointVersion as _TestPointVersion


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
