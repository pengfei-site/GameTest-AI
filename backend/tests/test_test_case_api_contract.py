from __future__ import annotations

import inspect
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.test_cases import (
    TestCaseGenerationCreate as _TestCaseGenerationCreate,
)
from app.api.test_cases import (
    TestCaseVersionedContentUpdate as _TestCaseVersionedContentUpdate,
)
from app.api.test_cases import (
    list_generated_test_cases as _list_generated_test_cases,
)
from app.api.test_cases import (
    list_test_case_generation_batches as _list_test_case_generation_batches,
)
from app.api.test_cases import (
    list_test_case_generation_items as _list_test_case_generation_items,
)
from app.api.test_cases import (
    list_test_case_versions as _list_test_case_versions,
)
from app.test_cases.assets import TestCaseAssetService as _TestCaseAssetService
from app.test_cases.service import TestCaseGenerationService as _TestCaseGenerationService


class _Result:
    def __init__(self, row: object | None) -> None:
        self.row = row

    def one_or_none(self) -> object | None:
        return self.row


class _ConfigSession:
    def __init__(self, *, model_row: object, scalar_rows: list[object | None]) -> None:
        self.model_row = model_row
        self.scalar_rows = list(scalar_rows)

    async def execute(self, _statement: object) -> _Result:
        return _Result(self.model_row)

    async def scalar(self, _statement: object) -> object | None:
        return self.scalar_rows.pop(0)


class _SecretStore:
    def decrypt(self, envelope: str, *, associated_data: bytes) -> str:
        assert envelope == "encrypted-envelope"
        assert b"provider_config:" in associated_data
        return json.dumps({"api_key": "must-not-be-snapshotted"})


def test_create_dto_accepts_empty_object_and_applies_frozen_defaults() -> None:
    """验证 G7 Create DTO 空对象合法且默认值与 ADR-021 D10 一致。"""
    payload = _TestCaseGenerationCreate.model_validate({})

    assert payload.generation_profile == "default"
    assert payload.options.model_dump() == {
        "include_test_data": True,
        "include_preconditions": True,
    }
    assert payload.selection.mode == "all_eligible"


@pytest.mark.parametrize(
    "payload",
    [
        {"model_config_id": str(uuid4())},
        {"prompt_version_id": str(uuid4())},
        {"provider_config_id": str(uuid4())},
        {"execution_snapshot": {}},
        {"credential": "secret"},
        {"selection": {"mode": "manual"}},
        {"options": {"unexpected": True}},
    ],
)
def test_create_dto_rejects_internal_fields_and_unsupported_selection(
    payload: dict[str, object],
) -> None:
    """验证客户端不能覆盖服务端配置、快照、凭据或选择其他来源模式。"""
    with pytest.raises(ValueError):
        _TestCaseGenerationCreate.model_validate(payload)


@pytest.mark.asyncio
async def test_config_resolution_prefers_organization_prompt_and_uses_latest_version() -> None:
    """验证 D13 模型继承与 D14 组织级 Prompt 选择、版本快照解析。"""
    organization_id = uuid4()
    model = SimpleNamespace(
        id=uuid4(),
        model_code="tenant-model",
        parameters={"temperature": 0.2},
        capabilities={"json_mode": True},
    )
    provider = SimpleNamespace(
        id=uuid4(),
        base_url="https://provider.example/v1",
        credential_secret_ref="encrypted-envelope",
    )
    catalog = SimpleNamespace(adapter_key="openai_compatible")
    organization_template = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        code="default",
        business_type="test_case_generation",
    )
    latest_prompt = SimpleNamespace(id=uuid4(), version_no=7)
    session = _ConfigSession(
        model_row=(model, provider, catalog),
        scalar_rows=[organization_template, latest_prompt],
    )
    service = _TestCaseGenerationService(
        SimpleNamespace(session=session),  # type: ignore[arg-type]
        secret_store=_SecretStore(),  # type: ignore[arg-type]
    )

    resolved = await service._resolve_execution_configuration(
        organization_id=organization_id,
        model_config_id=model.id,
        generation_profile="default",
    )

    assert resolved == (model, provider, catalog, organization_template, latest_prompt)


@pytest.mark.asyncio
async def test_config_resolution_fails_closed_when_selected_prompt_has_no_version() -> None:
    """验证组织级启用 Prompt 缺少版本时拒绝创建且不回退系统级 Prompt。"""
    organization_id = uuid4()
    model = SimpleNamespace(id=uuid4(), model_code="tenant-model")
    provider = SimpleNamespace(
        id=uuid4(),
        base_url="https://provider.example/v1",
        credential_secret_ref="encrypted-envelope",
    )
    catalog = SimpleNamespace(adapter_key="openai_compatible")
    organization_template = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        code="default",
        business_type="test_case_generation",
    )
    session = _ConfigSession(
        model_row=(model, provider, catalog),
        scalar_rows=[organization_template, None],
    )
    service = _TestCaseGenerationService(
        SimpleNamespace(session=session),  # type: ignore[arg-type]
        secret_store=_SecretStore(),  # type: ignore[arg-type]
    )

    with pytest.raises(HTTPException) as error:
        await service._resolve_execution_configuration(
            organization_id=organization_id,
            model_config_id=model.id,
            generation_profile="default",
        )

    assert error.value.status_code == 422
    assert error.value.detail["code"] == "G7_PROMPT_VERSION_NOT_CONFIGURED"
    assert session.scalar_rows == []


def test_versioned_test_case_patch_requires_expected_version_and_strict_content() -> None:
    payload = _TestCaseVersionedContentUpdate.model_validate(
        {
            "expected_version_no": 1,
            "content": {
                "title": "Refund a completed order",
                "objective": "Verify a completed order can be refunded",
                "preconditions": [],
                "steps": [
                    {
                        "step_no": 1,
                        "action": "Open the completed order",
                        "expected_result": "The completed order details are displayed",
                    }
                ],
                "postconditions": [],
                "priority": "P1",
                "test_data": {},
            },
        }
    )
    assert payload.expected_version_no == 1
    assert payload.content.steps[0].step_no == 1

    with pytest.raises(ValueError):
        _TestCaseVersionedContentUpdate.model_validate(
            {
                "expected_version_no": 0,
                "content": {
                    "title": "Invalid",
                    "objective": "Invalid objective",
                    "steps": [{"step_no": 1, "action": "Act", "expected_result": "Done"}],
                    "priority": "P1",
                    "unexpected": True,
                },
            }
        )

    with pytest.raises(ValueError):
        _TestCaseVersionedContentUpdate.model_validate(
            {
                "expected_version_no": 1,
                "content": {
                    "title": "Invalid",
                    "objective": "Invalid objective",
                    "steps": [
                        {"step_no": 1, "action": "Act", "expected_result": "Done", "extra": "no"}
                    ],
                    "priority": "P1",
                },
            }
        )


def test_g7_pagination_defaults_match_adr021() -> None:
    """All G7 collection endpoints and Asset Service defaults follow ADR-021 D10 (1/20)."""
    api_list_routes = (
        _list_test_case_generation_batches,
        _list_test_case_generation_items,
        _list_generated_test_cases,
        _list_test_case_versions,
    )
    for route in api_list_routes:
        parameter = inspect.signature(route).parameters["page_size"]
        assert parameter.default.default == 20

    service_list_methods = (
        _TestCaseAssetService.list_batches,
        _TestCaseAssetService.list_items,
        _TestCaseAssetService.list_cases,
        _TestCaseAssetService.list_versions,
    )
    for method in service_list_methods:
        assert inspect.signature(method).parameters["page_size"].default == 20


class _SequenceSession:
    def __init__(self, rows: list[object | None]) -> None:
        self.rows = list(rows)

    async def scalar(self, _statement: object) -> object | None:
        return self.rows.pop(0)


@pytest.mark.asyncio
async def test_test_case_response_reads_module_metadata_from_scoped_database_rows() -> None:
    from app.api.test_cases import _test_case as serialize_test_case

    analysis_id, module_id = uuid4(), uuid4()
    organization_id, project_id, batch_id = uuid4(), uuid4(), uuid4()
    snapshot = SimpleNamespace(
        id=uuid4(),
        test_case_generation_batch_id=batch_id,
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=analysis_id,
        module_id=module_id,
    )
    module = SimpleNamespace(module_key="M-001", module_name="账号登录模块", is_other=False)
    case = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        project_id=project_id,
        test_case_generation_batch_id=batch_id,
        generation_item_id=uuid4(),
        test_point_snapshot_id=snapshot.id,
        case_key="TC-0001",
        current_version_id=uuid4(),
        current_version_no=1,
        current_content={"title": "登录"},
        status="active",
        created_at=None,
        updated_at=None,
        deleted_at=None,
    )

    payload = await serialize_test_case(case, _SequenceSession([snapshot, module]))  # type: ignore[arg-type]

    assert payload["analysis_id"] == analysis_id
    assert payload["module_id"] == module_id
    assert payload["module_key"] == "M-001"
    assert payload["module_name"] == "账号登录模块"
    assert payload["is_other"] is False
    assert "module" not in payload["current_content"]


@pytest.mark.asyncio
async def test_test_case_response_fails_closed_when_module_row_is_missing() -> None:
    from app.api.test_cases import _test_case as serialize_test_case

    organization_id, project_id, batch_id = uuid4(), uuid4(), uuid4()
    snapshot = SimpleNamespace(
        id=uuid4(),
        test_case_generation_batch_id=batch_id,
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=uuid4(),
        module_id=uuid4(),
    )
    case = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        project_id=project_id,
        test_case_generation_batch_id=batch_id,
        test_point_snapshot_id=snapshot.id,
    )

    with pytest.raises(HTTPException) as error:
        await serialize_test_case(case, _SequenceSession([snapshot, None]))  # type: ignore[arg-type]

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "TEST_CASE_MODULE_METADATA_UNAVAILABLE"


@pytest.mark.asyncio
async def test_generation_item_source_snapshot_includes_authoritative_module_metadata() -> None:
    from app.api.test_cases import _generation_item as serialize_item

    organization_id, project_id, batch_id = uuid4(), uuid4(), uuid4()
    snapshot = SimpleNamespace(
        id=uuid4(),
        test_case_generation_batch_id=batch_id,
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=uuid4(),
        module_id=uuid4(),
        source_test_point_batch_id=uuid4(),
        source_test_point_id=uuid4(),
        source_test_point_version_id=uuid4(),
        point_key="TP-0001",
        content_snapshot={"title": "登录"},
        content_sha256="a" * 64,
        created_at=None,
    )
    module = SimpleNamespace(module_key="M-001", module_name="账号登录模块", is_other=False)
    item = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        project_id=project_id,
        test_case_generation_batch_id=batch_id,
        test_point_snapshot_id=snapshot.id,
        status="succeeded",
        generated_count=1,
        validation_summary={},
        error_code=None,
        error_message=None,
        started_at=None,
        finished_at=None,
        created_at=None,
        updated_at=None,
    )

    payload = await serialize_item(item, _SequenceSession([snapshot, module]))  # type: ignore[arg-type]

    assert payload["source_snapshot"]["module_id"] == snapshot.module_id
    assert payload["source_snapshot"]["module_key"] == "M-001"
    assert payload["source_snapshot"]["module_name"] == "账号登录模块"
    assert payload["source_snapshot"]["is_other"] is False


def test_test_case_version_response_reuses_immutable_case_module_projection() -> None:
    from app.api.test_cases import _test_case_version as serialize_version

    version = SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        project_id=uuid4(),
        test_case_id=uuid4(),
        version_no=1,
        content={"title": "登录"},
        content_sha256="b" * 64,
        change_source="generated",
        change_summary=None,
        created_by=None,
        created_at=None,
    )
    module_metadata = {
        "analysis_id": uuid4(),
        "module_id": uuid4(),
        "module_key": "OTHER",
        "module_name": "其他模块",
        "is_other": True,
    }

    payload = serialize_version(version, module_metadata)

    assert payload["module_key"] == "OTHER"
    assert payload["module_name"] == "其他模块"
    assert payload["is_other"] is True
    assert "module_id" not in payload["content"]


@pytest.mark.asyncio
async def test_export_endpoint_requires_test_case_export_permission(monkeypatch) -> None:
    from app.api import test_cases as routes
    from app.identity.service import IdentityRepository

    organization_id, project_id, batch_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()
    permissions: list[str] = []
    export_calls: list[tuple[object, ...]] = []

    class _Session:
        async def scalar(self, _statement):
            return organization_id

    async def has_permission(self, _user_id, _organization_id, permission_code):
        permissions.append(permission_code)
        return True

    async def export_batch(self, *args, **kwargs):
        export_calls.append(args)
        return b"xlsx-content"

    monkeypatch.setattr(IdentityRepository, "has_permission", has_permission)
    monkeypatch.setattr(routes.TestCaseBatchExportService, "export_batch", export_batch)

    response = await routes.export_generated_test_cases(
        project_id,
        batch_id,
        principal=SimpleNamespace(user=SimpleNamespace(id=user_id)),
        session=_Session(),
        settings=SimpleNamespace(
            test_case_export_max_cases=100,
            test_case_export_max_file_bytes=1024 * 1024,
        ),
    )

    assert permissions == ["test_case.export"]
    assert export_calls == [(organization_id, project_id, batch_id)]
    assert response.body == b"xlsx-content"
    assert response.headers["content-disposition"].endswith('.xlsx"')


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [True, False])
async def test_batch_detail_exposes_server_calculated_export_permission(
    monkeypatch, allowed: bool
) -> None:
    from app.api import test_cases as routes
    from app.identity.service import IdentityRepository
    from app.test_cases.assets import TestCaseAssetService

    organization_id, project_id, batch_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()
    batch = SimpleNamespace(
        id=batch_id,
        organization_id=organization_id,
        project_id=project_id,
        document_id=uuid4(),
        document_version_id=uuid4(),
        analysis_id=uuid4(),
        source_test_point_batch_id=uuid4(),
        ai_task_id=uuid4(),
        batch_no=1,
        status="succeeded",
        prompt_version_id=uuid4(),
        model_config_id=uuid4(),
        requested_by=user_id,
        started_at=None,
        finished_at=None,
        result_summary={},
        created_at=None,
        updated_at=None,
    )

    class _Session:
        async def scalar(self, _statement):
            return organization_id

    async def has_permission(self, _user_id, _organization_id, permission_code):
        return permission_code == "test_case.read" or allowed

    async def get_batch(self, _organization_id, _project_id, _batch_id):
        return batch

    monkeypatch.setattr(IdentityRepository, "has_permission", has_permission)
    monkeypatch.setattr(TestCaseAssetService, "get_batch", get_batch)

    response = await routes.get_test_case_generation_batch(
        project_id,
        batch_id,
        request=SimpleNamespace(state=SimpleNamespace(request_id="req-export")),
        principal=SimpleNamespace(user=SimpleNamespace(id=user_id)),
        session=_Session(),
    )

    assert response["data"]["can_export"] is allowed


@pytest.mark.asyncio
async def test_export_endpoint_denies_users_without_export_permission(
    monkeypatch,
) -> None:
    from app.api import test_cases as routes
    from app.identity.service import IdentityRepository

    organization_id, project_id, batch_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()

    class _Session:
        async def scalar(self, _statement):
            return organization_id

    async def has_permission(self, _user_id, _organization_id, _permission_code):
        return False

    async def export_batch(self, *_args, **_kwargs):
        raise AssertionError("Export must not run without permission")

    monkeypatch.setattr(IdentityRepository, "has_permission", has_permission)
    monkeypatch.setattr(routes.TestCaseBatchExportService, "export_batch", export_batch)

    with pytest.raises(HTTPException) as error:
        await routes.export_generated_test_cases(
            project_id,
            batch_id,
            principal=SimpleNamespace(user=SimpleNamespace(id=user_id)),
            session=_Session(),
            settings=SimpleNamespace(
                test_case_export_max_cases=100,
                test_case_export_max_file_bytes=1024 * 1024,
            ),
        )

    assert error.value.status_code == 404
