from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.test_points import _project_scope
from app.identity.service import IdentityRepository
from app.test_points.assets import TestPointAssetService as _TestPointAssetService
from app.test_points.assets import _content_sha256
from app.test_points.models import TestPointVersion as _TestPointVersion


class _SessionStub:
    def __init__(
        self,
        item: object | None,
        *,
        batch: object | None = None,
        siblings: list[object] | None = None,
    ) -> None:
        self.item = item
        self.batch = batch
        self.siblings = siblings if siblings is not None else ([item] if item else [])
        self.scalar_calls = 0
        self.added: list[object] = []
        self.commits = 0
        self.refreshes = 0

    async def scalar(self, statement: object) -> object | None:
        self.scalar_calls += 1
        return self.item if self.scalar_calls == 1 else self.batch

    async def scalars(self, statement: object) -> list[object]:
        return self.siblings

    def add(self, item: object) -> None:
        self.added.append(item)

    async def commit(self) -> None:
        self.commits += 1

    async def refresh(self, item: object) -> None:
        self.refreshes += 1


def _valid_point_content(title: str = "有效账号登录") -> dict[str, object]:
    return {
        "module": "登录模块",
        "point_id": "TP-001",
        "requirement_id": "BR-001",
        "category": "positive",
        "title": title,
        "test_objective": "验证有效账号可以成功登录",
        "coverage_description": "输入有效账号和密码并提交登录请求",
        "priority": "P1",
        "source_rule": "账号密码正确时允许登录",
    }


def _batch_context() -> object:
    return SimpleNamespace(
        context_snapshot={
            "business_rules": [
                {
                    "rule_id": "BR-001",
                    "rule_text": "账号密码正确时允许登录",
                    "status": "confirmed",
                }
            ]
        }
    )


@pytest.mark.asyncio
async def test_list_test_points_orders_by_server_point_key() -> None:
    """测试点列表必须由数据库按服务端 point_key 升序返回。"""
    organization_id = uuid4()
    project_id = uuid4()
    batch_id = uuid4()
    first = SimpleNamespace(point_key="TP-0001")
    later = SimpleNamespace(point_key="TP-0025")

    class _ListSession:
        statement: object | None = None

        async def scalar(self, statement: object) -> object:
            return SimpleNamespace(id=batch_id)

        async def scalars(self, statement: object) -> list[object]:
            self.statement = statement
            # Deliberately return an unsorted stub result: the SQL statement itself
            # must carry the ordering so PostgreSQL, not the page, owns the order.
            return [later, first]

    session = _ListSession()
    result = await _TestPointAssetService(session).list_points(
        organization_id, project_id, batch_id
    )

    assert result == [later, first]
    assert session.statement is not None
    sql = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "ORDER BY test_points.point_key ASC" in sql
    assert "ORDER BY test_points.created_at" not in sql


@pytest.mark.asyncio
async def test_update_test_point_appends_immutable_user_version() -> None:
    """合法编辑应通过批次冻结规则校验并追加不可变版本。"""
    point_id = uuid4()
    organization_id = uuid4()
    project_id = uuid4()
    actor_id = uuid4()
    original = _valid_point_content()
    current = SimpleNamespace(
        id=point_id,
        organization_id=organization_id,
        project_id=project_id,
        generation_batch_id=uuid4(),
        status="active",
        current_version_id=uuid4(),
        current_version_no=2,
        current_content=original,
    )
    session = _SessionStub(current, batch=_batch_context())
    content = _valid_point_content("有效账号登录成功")
    result = await _TestPointAssetService(session).update_point(
        organization_id=organization_id,
        project_id=project_id,
        test_point_id=point_id,
        actor_user_id=actor_id,
        expected_version_no=2,
        content=content,
        change_summary="补充成功路径描述",
    )

    version = cast(_TestPointVersion, session.added[0])
    assert result is current
    assert version.test_point_id == point_id
    assert version.version_no == 3
    assert version.content == content
    assert version.content_sha256 == _content_sha256(content)
    assert version.change_source == "user_edit"
    assert version.change_summary == "补充成功路径描述"
    assert version.created_by == actor_id
    assert current.current_version_id == version.id
    assert current.current_version_no == 3
    assert current.current_content == content
    assert session.commits == 1
    assert session.refreshes == 1


@pytest.mark.asyncio
async def test_update_test_point_rejects_source_rule_tampering() -> None:
    """编辑不能篡改冻结需求规则原文。"""
    current_content = _valid_point_content()
    current = SimpleNamespace(
        id=uuid4(),
        generation_batch_id=uuid4(),
        status="active",
        current_version_no=1,
        current_content=current_content,
    )
    edited = {**current_content, "title": "修改标题", "source_rule": "模型自行改写的规则"}
    session = _SessionStub(current, batch=_batch_context())

    with pytest.raises(HTTPException) as exc_info:
        await _TestPointAssetService(session).update_point(
            organization_id=uuid4(),
            project_id=uuid4(),
            test_point_id=current.id,
            actor_user_id=uuid4(),
            expected_version_no=1,
            content=edited,
            change_summary=None,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "TEST_POINT_CONTENT_VALIDATION_FAILED"
    assert session.added == []
    assert session.commits == 0


@pytest.mark.asyncio
async def test_update_test_point_rejects_point_id_change() -> None:
    """编辑不得改变 AI point_id 稳定标识。"""
    current_content = _valid_point_content()
    current = SimpleNamespace(
        id=uuid4(),
        generation_batch_id=uuid4(),
        status="active",
        current_version_no=1,
        current_content=current_content,
    )
    session = _SessionStub(current, batch=_batch_context())

    with pytest.raises(HTTPException) as exc_info:
        await _TestPointAssetService(session).update_point(
            organization_id=uuid4(),
            project_id=uuid4(),
            test_point_id=current.id,
            actor_user_id=uuid4(),
            expected_version_no=1,
            content={**current_content, "point_id": "TP-CHANGED"},
            change_summary=None,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "TEST_POINT_ID_IMMUTABLE"
    assert session.added == []
    assert session.commits == 0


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
    assert exc_info.value.detail["expected_version_no"] == 3
    assert exc_info.value.detail["current_version_no"] == 4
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
