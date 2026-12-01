from io import BytesIO

import pytest
from openpyxl import Workbook

from core.document_parser import parse_document, parse_xlsx


def _make_workbook_bytes() -> bytes:
    workbook = Workbook()
    rules = workbook.active
    rules.title = "活动规则"
    rules.append(["需求项", "需求描述", None])
    rules.append(["开放时间", "每周五开启", None])
    rules.append([None, None, None])
    rules.append(["参与条件", "玩家等级达到 10 级", None])

    rewards = workbook.create_sheet("奖励配置")
    rewards.append(["奖励类型", "奖励数量"])
    rewards.append(["金币", 100])
    rewards.append(["钻石", 10])

    workbook.create_sheet("空工作表")

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_parse_xlsx_reads_multiple_sheets_and_keeps_row_numbers():
    result = parse_document("活动需求.xlsx", _make_workbook_bytes())

    assert result["file_type"] == "XLSX"
    assert "Sheet：活动规则" in result["content"]
    assert "Sheet：奖励配置" in result["content"]
    assert "需求项：开放时间" in result["content"]
    assert "需求描述：每周五开启" in result["content"]
    assert "[Excel 行号：4]" in result["content"]
    assert "Sheet：空工作表" not in result["content"]
    assert result["char_count"] == len(result["content"])


def test_parse_xlsx_rejects_empty_workbook():
    workbook = Workbook()
    workbook.active.title = "空工作表"
    output = BytesIO()
    workbook.save(output)

    with pytest.raises(ValueError, match="没有提取到有效文本"):
        parse_xlsx(output.getvalue())


def test_parse_xlsx_rejects_invalid_file():
    with pytest.raises(ValueError, match="Excel 文件解析失败"):
        parse_xlsx(b"this is not an xlsx file")


def test_parse_document_rejects_xls_extension():
    with pytest.raises(ValueError, match="暂不支持该文件类型"):
        parse_document("legacy.xls", b"not an xls file")
