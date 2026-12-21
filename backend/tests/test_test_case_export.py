from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from app.test_cases.export import (
    TestCaseBatchExportService,
    _build_workbook,
    _content_sha256,
    _validate_export_row,
)


def _rows():
    organization_id, project_id, batch_id = uuid4(), uuid4(), uuid4()
    content = {
        "title": "登录成功",
        "objective": "验证用户可以登录",
        "preconditions": ["账号已注册"],
        "steps": [{"step_no": 1, "action": "输入账号密码", "expected_result": "进入首页"}],
        "postconditions": ["用户保持登录"],
        "priority": "P1",
        "test_data": {},
    }
    snapshot_content = {
        "point_id": "TP-001",
        "requirement_id": "R9",
        "category": "positive",
        "title": "登录成功",
        "test_objective": "验证用户可以登录",
        "coverage_description": "覆盖账号密码正确的登录路径",
        "priority": "P1",
        "source_rule": "账号密码正确时允许用户登录",
    }
    case = SimpleNamespace(
        id=uuid4(),
        organization_id=organization_id,
        project_id=project_id,
        test_case_generation_batch_id=batch_id,
        generation_item_id=uuid4(),
        test_point_snapshot_id=uuid4(),
        module_id=uuid4(),
        case_key="TC-001",
        current_version_id=uuid4(),
        current_version_no=2,
        current_content=content,
        created_at=datetime.now(UTC),
    )
    version = SimpleNamespace(
        id=case.current_version_id,
        organization_id=organization_id,
        project_id=project_id,
        test_case_id=case.id,
        version_no=2,
        content=content,
        content_sha256=_content_sha256(content),
        change_source="user_edit",
        change_summary="补充登录校验",
        created_at=datetime.now(UTC),
    )
    snapshot = SimpleNamespace(
        id=case.test_point_snapshot_id,
        module_id=case.module_id,
        organization_id=organization_id,
        project_id=project_id,
        test_case_generation_batch_id=batch_id,
        source_test_point_batch_id=uuid4(),
        source_test_point_id=uuid4(),
        source_test_point_version_id=uuid4(),
        point_key="TP-001",
        content_snapshot=snapshot_content,
        content_sha256=_content_sha256(snapshot_content),
        created_at=datetime.now(UTC),
    )
    return case, version, snapshot


def test_export_workbook_matches_business_template_and_preserves_source_trace() -> None:
    case, version, snapshot = _rows()

    content = _build_workbook([(case, version, snapshot, "任务系统")])
    workbook = load_workbook(BytesIO(content))

    assert workbook.sheetnames == ["测试用例", "来源追溯"]
    case_sheet = workbook["测试用例"]
    source_sheet = workbook["来源追溯"]
    assert [cell.value for cell in case_sheet[1]] == [
        "用例编号",
        "模块",
        "用例标题",
        "测试目的",
        "优先级",
        "前置条件",
        "测试步骤",
        "预期结果",
        "后置条件",
    ]
    assert [cell.value for cell in source_sheet[1]] == [
        "导出用例编号",
        "来源测试点编号",
        "来源测试点内容",
        "需求分析依据",
    ]
    assert case_sheet.max_row == 2
    assert source_sheet.max_row == 2
    assert case_sheet.auto_filter.ref == "A1:I2"
    assert source_sheet.auto_filter.ref == "A1:D2"
    assert case_sheet.freeze_panes == "A2"
    assert source_sheet.freeze_panes == "A2"
    assert case_sheet["A2"].value == "TC-001"
    assert case_sheet["B2"].value == "任务系统"
    assert case_sheet["C2"].value == "登录成功"
    assert case_sheet["D2"].value == "验证用户可以登录"
    assert case_sheet["E2"].value == "P1"
    assert case_sheet["F2"].value == "1. 账号已注册"
    assert case_sheet["G2"].value == "1. 输入账号密码"
    assert case_sheet["H2"].value == "1. 进入首页"
    assert case_sheet["I2"].value == "1. 用户保持登录"
    assert source_sheet["A2"].value == "TC-001"
    assert source_sheet["B2"].value == "TP-001"
    assert source_sheet["C2"].value == ("登录成功\n验证用户可以登录\n覆盖账号密码正确的登录路径")
    assert source_sheet["D2"].value == "R9：“账号密码正确时允许用户登录”"
    assert case_sheet["A1"].fill.fgColor.rgb.endswith("1F4E78")
    assert case_sheet["A1"].font.name == "微软雅黑"
    assert case_sheet["A1"].alignment.horizontal == "center"
    assert case_sheet["F2"].alignment.wrap_text is True
    assert case_sheet.column_dimensions["B"].width == 20


@pytest.mark.parametrize(
    ("version_no", "expected_code"),
    [
        (1, "TEST_CASE_CURRENT_VERSION_MISMATCH"),
        (2, "TEST_CASE_CONTENT_INTEGRITY_FAILED"),
    ],
)
def test_export_rejects_current_version_number_or_content_mismatch(
    version_no: int, expected_code: str
) -> None:
    case, version, snapshot = _rows()
    if expected_code == "TEST_CASE_CURRENT_VERSION_MISMATCH":
        version.version_no = version_no
    else:
        case.current_content = {"title": "内容已被篡改"}

    with pytest.raises(HTTPException) as error:
        _validate_export_row(case, version, snapshot)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == expected_code


def test_export_rejects_source_snapshot_hash_mismatch() -> None:
    case, version, snapshot = _rows()
    snapshot.content_sha256 = "0" * 64

    with pytest.raises(HTTPException) as error:
        _validate_export_row(case, version, snapshot)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "TEST_CASE_SOURCE_SNAPSHOT_INTEGRITY_FAILED"


def test_export_rejects_version_hash_mismatch() -> None:
    case, version, snapshot = _rows()
    version.content_sha256 = "0" * 64

    with pytest.raises(HTTPException) as error:
        _validate_export_row(case, version, snapshot)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "TEST_CASE_CONTENT_INTEGRITY_FAILED"


@pytest.mark.parametrize(
    ("version", "snapshot", "expected_code"),
    [
        (None, SimpleNamespace(), "TEST_CASE_CURRENT_VERSION_UNAVAILABLE"),
        (SimpleNamespace(), None, "TEST_CASE_SOURCE_SNAPSHOT_UNAVAILABLE"),
    ],
)
def test_export_rejects_missing_version_or_source_snapshot(
    version: object | None, snapshot: object | None, expected_code: str
) -> None:
    case, valid_version, valid_snapshot = _rows()
    if version is not None:
        version = valid_version
    if snapshot is not None:
        snapshot = valid_snapshot

    with pytest.raises(HTTPException) as error:
        _validate_export_row(case, version, snapshot)  # type: ignore[arg-type]

    assert error.value.status_code == 409
    assert error.value.detail["code"] == expected_code


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Session:
    def __init__(self, rows):
        self.rows = rows
        self.scalar_calls = 0
        self.batch_status = "succeeded"
        self.statement = None

    async def scalar(self, _statement):
        self.scalar_calls += 1
        return self.batch_status

    async def execute(self, statement):
        self.statement = statement
        return _Result(self.rows)


@pytest.mark.asyncio
async def test_export_enforces_case_limit_before_integrity_validation() -> None:
    case, version, snapshot = _rows()
    session = _Session(
        [(case, version, snapshot, "任务系统"), (case, version, snapshot, "任务系统")]
    )

    with pytest.raises(HTTPException) as error:
        await TestCaseBatchExportService(session).export_batch(
            case.organization_id,
            case.project_id,
            case.test_case_generation_batch_id,
            max_cases=1,
            max_file_bytes=1024 * 1024,
        )

    assert error.value.status_code == 413
    assert error.value.detail["code"] == "TEST_CASE_EXPORT_CASE_LIMIT_EXCEEDED"


@pytest.mark.asyncio
async def test_export_enforces_actual_generated_file_size() -> None:
    case, version, snapshot = _rows()
    session = _Session([(case, version, snapshot, "任务系统")])

    with pytest.raises(HTTPException) as error:
        await TestCaseBatchExportService(session).export_batch(
            case.organization_id,
            case.project_id,
            case.test_case_generation_batch_id,
            max_cases=10,
            max_file_bytes=1,
        )

    assert error.value.status_code == 413
    assert error.value.detail["code"] == "TEST_CASE_EXPORT_FILE_LIMIT_EXCEEDED"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["queued", "running"])
async def test_export_rejects_non_terminal_generation_batch(status: str) -> None:
    case, _version, _snapshot = _rows()
    session = _Session([])
    session.batch_status = status

    with pytest.raises(HTTPException) as error:
        await TestCaseBatchExportService(session).export_batch(
            case.organization_id,
            case.project_id,
            case.test_case_generation_batch_id,
            max_cases=10,
            max_file_bytes=1024 * 1024,
        )

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "TEST_CASE_EXPORT_BATCH_NOT_READY"
    assert session.statement is None


@pytest.mark.asyncio
async def test_export_query_excludes_soft_deleted_cases() -> None:
    case, version, snapshot = _rows()
    session = _Session([(case, version, snapshot, "任务系统")])

    await TestCaseBatchExportService(session).export_batch(
        case.organization_id,
        case.project_id,
        case.test_case_generation_batch_id,
        max_cases=10,
        max_file_bytes=1024 * 1024,
    )

    assert session.statement is not None
    assert "test_cases.deleted_at IS NULL" in str(session.statement)
    assert "ORDER BY test_cases.case_no" in str(session.statement)
