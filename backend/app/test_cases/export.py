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


def _build_workbook(
    rows: list[tuple[TestCase, TestCaseVersion, TestPointSnapshot]],
) -> bytes:
    workbook = openpyxl.Workbook()
    cases_sheet = workbook.active
    cases_sheet.title = "测试用例"
    sources_sheet = workbook.create_sheet("来源追溯")

    headers = {
        "cases": [
            "测试用例ID",
            "用例标识",
            "当前版本ID",
            "当前版本号",
            "标题",
            "测试目标",
            "优先级",
            "用例内容(JSON)",
            "内容SHA256",
            "变更来源",
            "版本变更摘要",
            "版本创建时间",
        ],
        "sources": [
            "测试用例ID",
            "生成条目ID",
            "来源Snapshot ID",
            "来源测试点批次ID",
            "来源测试点ID",
            "来源测试点版本ID",
            "来源测试点标识",
            "来源内容摘要(JSON)",
            "来源内容SHA256",
            "Snapshot创建时间",
        ],
    }
    for sheet, columns in ((cases_sheet, headers["cases"]), (sources_sheet, headers["sources"])):
        sheet.append(columns)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{sheet.cell(row=1, column=len(columns)).column_letter}1"
        for cell in sheet[1]:
            cell.font = openpyxl.styles.Font(bold=True, color="FFFFFF")
            cell.fill = openpyxl.styles.PatternFill("solid", fgColor="315B7D")
            cell.alignment = openpyxl.styles.Alignment(vertical="center")

    for case, version, snapshot in rows:
        content = version.content
        cases_sheet.append(
            [
                str(case.id),
                _excel_text(case.case_key),
                str(version.id),
                version.version_no,
                _excel_text(content.get("title")),
                _excel_text(content.get("objective")),
                _excel_text(content.get("priority")),
                _json_cell(content),
                version.content_sha256,
                _excel_text(version.change_source),
                _excel_text(version.change_summary),
                _timestamp(version.created_at),
            ]
        )
        sources_sheet.append(
            [
                str(case.id),
                str(case.generation_item_id),
                str(snapshot.id),
                str(snapshot.source_test_point_batch_id),
                str(snapshot.source_test_point_id),
                str(snapshot.source_test_point_version_id),
                _excel_text(snapshot.point_key),
                _json_cell(snapshot.content_snapshot),
                snapshot.content_sha256,
                _timestamp(snapshot.created_at),
            ]
        )

    for sheet in (cases_sheet, sources_sheet):
        last_column = sheet.cell(row=1, column=sheet.max_column).column_letter
        sheet.auto_filter.ref = f"A1:{last_column}{sheet.max_row}"

    for sheet in (cases_sheet, sources_sheet):
        for column in sheet.columns:
            letter = column[0].column_letter
            max_length = max((len(str(cell.value or "")) for cell in column), default=10)
            sheet.column_dimensions[letter].width = min(max(max_length + 2, 12), 60)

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
            select(TestCase, TestCaseVersion, TestPointSnapshot)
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

        validated_rows: list[tuple[TestCase, TestCaseVersion, TestPointSnapshot]] = []
        for case, version, snapshot in rows:
            _validate_export_row(case, version, snapshot)
            assert version is not None and snapshot is not None
            validated_rows.append((case, version, snapshot))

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
