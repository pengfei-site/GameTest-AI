from __future__ import annotations  # noqa: I001

import hashlib
import json
from datetime import datetime
from io import BytesIO
from uuid import UUID

import openpyxl  # type: ignore[import-untyped]
from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.requirements.models import RequirementAnalysisModule
from app.test_cases.models import (
    TestCase,
    TestCaseGenerationBatch,
    TestCaseVersion,
    TestPointSnapshot,
)


XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _canonical_json(value: dict[str, object]) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _content_sha256(value: dict[str, object]) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _json_cell(value: dict[str, object]) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _excel_text(value: object | None) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _timestamp(value: object | None) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _integrity_error(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def _validate_export_row(
    case: TestCase,
    version: TestCaseVersion | None,
    snapshot: TestPointSnapshot | None,
) -> None:
    if version is None or case.current_version_id is None:
        raise _integrity_error(
            "TEST_CASE_CURRENT_VERSION_UNAVAILABLE",
            "The current TestCase version pointer cannot be resolved",
        )
    if version.version_no != case.current_version_no:
        raise _integrity_error(
            "TEST_CASE_CURRENT_VERSION_MISMATCH",
            "The current TestCase version number does not match its version record",
        )
    if snapshot is None:
        raise _integrity_error(
            "TEST_CASE_SOURCE_SNAPSHOT_UNAVAILABLE",
            "The TestCase source Snapshot is unavailable in its project and batch scope",
        )
    try:
        snapshot_hash = _content_sha256(snapshot.content_snapshot)
    except (TypeError, ValueError):
        raise _integrity_error(
            "TEST_CASE_SOURCE_SNAPSHOT_INTEGRITY_FAILED",
            "The source Snapshot content is not valid canonical JSON",
        ) from None
    if snapshot.content_sha256 != snapshot_hash:
        raise _integrity_error(
            "TEST_CASE_SOURCE_SNAPSHOT_INTEGRITY_FAILED",
            "The source Snapshot content does not match its SHA256 digest",
        )
    try:
        current_hash = _content_sha256(case.current_content)
        version_hash = _content_sha256(version.content)
    except (TypeError, ValueError):
        raise _integrity_error(
            "TEST_CASE_CONTENT_INTEGRITY_FAILED",
            "The current TestCase content is not valid canonical JSON",
        ) from None
    if current_hash != version_hash or version.content_sha256 != version_hash:
        raise _integrity_error(
            "TEST_CASE_CONTENT_INTEGRITY_FAILED",
            "The current TestCase content and version record failed SHA256 integrity checks",
        )


def _numbered_text(value: object | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.splitlines()
    else:
        items = [value]
    lines: list[str] = []
    for index, item in enumerate(items, start=1):
        if isinstance(item, dict):
            item_text = next(
                (
                    item.get(key)
                    for key in ("text", "condition", "description", "content")
                    if isinstance(item.get(key), str) and item.get(key).strip()
                ),
                None,
            )
            if item_text is None:
                item_text = json.dumps(item, ensure_ascii=False, sort_keys=True)
        else:
            item_text = str(item)
        if item_text.strip():
            lines.append(f"{index}. {item_text.strip()}")
    return "\n".join(lines) or None


def _numbered_step_field(steps: object, field: str) -> str | None:
    if not isinstance(steps, list):
        return _numbered_text(steps)
    values: list[str] = []
    for index, step in enumerate(steps, start=1):
        if isinstance(step, dict):
            value = step.get(field)
        else:
            value = step if field == "action" else None
        if value is not None and str(value).strip():
            values.append(f"{index}. {str(value).strip()}")
    return "\n".join(values) or None


def _source_point_text(snapshot: TestPointSnapshot) -> str | None:
    content = snapshot.content_snapshot
    parts = [
        content.get("title"),
        content.get("test_objective"),
        content.get("coverage_description"),
    ]
    lines = [str(part).strip() for part in parts if isinstance(part, str) and part.strip()]
    return "\n".join(lines) or None


def _requirement_basis(snapshot: TestPointSnapshot) -> str | None:
    content = snapshot.content_snapshot
    requirement_id = content.get("requirement_id")
    source_rule = content.get("source_rule")
    if not (
        isinstance(requirement_id, str)
        and requirement_id.strip()
        and isinstance(source_rule, str)
        and source_rule.strip()
    ):
        return None
    return f'{requirement_id.strip()}：“{source_rule.strip()}”'


def _style_sheet(sheet, widths: list[float], body_height: float) -> None:
    thin = openpyxl.styles.Side(style="thin", color="D9E1F2")
    border = openpyxl.styles.Border(left=thin, right=thin, top=thin, bottom=thin)
    for cell in sheet[1]:
        cell.font = openpyxl.styles.Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
        cell.fill = openpyxl.styles.PatternFill("solid", fgColor="1F4E78")
        cell.alignment = openpyxl.styles.Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )
        cell.border = border
    sheet.row_dimensions[1].height = 30
    for row in sheet.iter_rows(min_row=2):
        sheet.row_dimensions[row[0].row].height = body_height
        for cell in row:
            cell.font = openpyxl.styles.Font(name="微软雅黑", size=10)
            cell.alignment = openpyxl.styles.Alignment(vertical="top", wrap_text=True)
            cell.border = border
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[openpyxl.utils.get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    last_cell = sheet.cell(row=sheet.max_row, column=sheet.max_column).coordinate
    sheet.auto_filter.ref = f"A1:{last_cell}"


def _build_workbook(
    rows: list[tuple[TestCase, TestCaseVersion, TestPointSnapshot, str | None]],
) -> bytes:
    workbook = openpyxl.Workbook()
    cases_sheet = workbook.active
    cases_sheet.title = "测试用例"
    sources_sheet = workbook.create_sheet("来源追溯")

    case_headers = [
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
    source_headers = [
        "导出用例编号",
        "来源测试点编号",
        "来源测试点内容",
        "需求分析依据",
    ]
    cases_sheet.append(case_headers)
    sources_sheet.append(source_headers)

    for case, version, snapshot, module_name in rows:
        content = version.content
        steps = content.get("steps")
        cases_sheet.append(
            [
                _excel_text(case.case_key),
                _excel_text(module_name),
                _excel_text(content.get("title")),
                _excel_text(content.get("objective")),
                _excel_text(content.get("priority")),
                _excel_text(_numbered_text(content.get("preconditions"))),
                _excel_text(_numbered_step_field(steps, "action")),
                _excel_text(_numbered_step_field(steps, "expected_result")),
                _excel_text(_numbered_text(content.get("postconditions"))),
            ]
        )
        sources_sheet.append(
            [
                _excel_text(case.case_key),
                _excel_text(snapshot.point_key),
                _excel_text(_source_point_text(snapshot)),
                _excel_text(_requirement_basis(snapshot)),
            ]
        )

    _style_sheet(cases_sheet, [14, 20, 32, 36, 10, 32, 48, 48, 32], 60)
    _style_sheet(sources_sheet, [18, 20, 55, 65], 40)

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class TestCaseBatchExportService:
    """Build a tenant-scoped XLSX export for exactly one generation batch."""

    __test__ = False

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def export_batch(
        self,
        organization_id: UUID,
        project_id: UUID,
        batch_id: UUID,
        *,
        max_cases: int,
        max_file_bytes: int,
    ) -> bytes:
        batch_status = await self.session.scalar(
            select(TestCaseGenerationBatch.status).where(
                TestCaseGenerationBatch.id == batch_id,
                TestCaseGenerationBatch.organization_id == organization_id,
                TestCaseGenerationBatch.project_id == project_id,
            )
        )
        if batch_status is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "TEST_CASE_GENERATION_BATCH_NOT_FOUND",
                    "message": "TestCase generation batch not found",
                },
            )
        if batch_status not in {"succeeded", "partial", "failed", "cancelled"}:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TEST_CASE_EXPORT_BATCH_NOT_READY",
                    "message": "Only terminal test case generation batches can be exported",
                },
            )

        statement = (
            select(
                TestCase,
                TestCaseVersion,
                TestPointSnapshot,
                RequirementAnalysisModule.module_name,
            )
            .outerjoin(
                TestCaseVersion,
                and_(
                    TestCaseVersion.id == TestCase.current_version_id,
                    TestCaseVersion.test_case_id == TestCase.id,
                    TestCaseVersion.organization_id == TestCase.organization_id,
                    TestCaseVersion.project_id == TestCase.project_id,
                ),
            )
            .outerjoin(
                TestPointSnapshot,
                and_(
                    TestPointSnapshot.id == TestCase.test_point_snapshot_id,
                    TestPointSnapshot.test_case_generation_batch_id
                    == TestCase.test_case_generation_batch_id,
                    TestPointSnapshot.organization_id == TestCase.organization_id,
                    TestPointSnapshot.project_id == TestCase.project_id,
                ),
            )
            .outerjoin(
                RequirementAnalysisModule,
                and_(
                    RequirementAnalysisModule.id == TestCase.module_id,
                    RequirementAnalysisModule.organization_id == TestCase.organization_id,
                    RequirementAnalysisModule.project_id == TestCase.project_id,
                ),
            )
            .where(
                TestCase.test_case_generation_batch_id == batch_id,
                TestCase.organization_id == organization_id,
                TestCase.project_id == project_id,
                TestCase.status == "active",
                TestCase.deleted_at.is_(None),
            )
            .order_by(TestCase.created_at, TestCase.id)
            .limit(max_cases + 1)
        )
        result = await self.session.execute(statement)
        rows = list(result.all())
        if len(rows) > max_cases:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "TEST_CASE_EXPORT_CASE_LIMIT_EXCEEDED",
                    "message": (
                        f"The batch exceeds the configured export limit of {max_cases} cases"
                    ),
                    "max_cases": max_cases,
                },
            )

        validated_rows: list[tuple[TestCase, TestCaseVersion, TestPointSnapshot, str | None]] = []
        for case, version, snapshot, module_name in rows:
            _validate_export_row(case, version, snapshot)
            assert version is not None and snapshot is not None
            validated_rows.append((case, version, snapshot, module_name))

        file_bytes = _build_workbook(validated_rows)
        if len(file_bytes) > max_file_bytes:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "TEST_CASE_EXPORT_FILE_LIMIT_EXCEEDED",
                    "message": (
                        f"The generated XLSX exceeds the configured file limit of "
                        f"{max_file_bytes} bytes"
                    ),
                    "max_file_bytes": max_file_bytes,
                    "actual_file_bytes": len(file_bytes),
                },
            )
        return file_bytes
