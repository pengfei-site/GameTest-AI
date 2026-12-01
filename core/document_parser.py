from io import BytesIO
from pathlib import Path

import pymupdf
from docx import Document
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


def _decode_text(file_bytes: bytes) -> str:
    """统一处理文本文件编码。"""

    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise ValueError("文件编码无法识别，目前支持 UTF-8 和 GB18030")


def _build_result(
    content: str,
    file_type: str,
    page_count: int | None = None,
) -> dict:
    """统一构建解析结果。"""

    content = content.strip()

    if not content:
        raise ValueError("文档中没有提取到有效文本")

    return {
        "content": content,
        "file_type": file_type,
        "page_count": page_count,
        "char_count": len(content),
    }


def parse_document(file_name: str, file_bytes: bytes) -> dict:
    """
    解析游戏策划文档。

    支持：DOCX、PDF、XLSX、MD、TXT
    """

    suffix = Path(file_name).suffix.lower()

    if not file_bytes:
        raise ValueError("上传的文件内容为空")

    if suffix == ".docx":
        return parse_docx(file_bytes)

    elif suffix == ".pdf":
        return parse_pdf(file_bytes)

    elif suffix == ".xlsx":
        return parse_xlsx(file_bytes)

    elif suffix == ".md":
        return parse_markdown(file_bytes)

    elif suffix == ".txt":
        return parse_txt(file_bytes)

    else:
        raise ValueError(f"暂不支持该文件类型：{suffix}")


def parse_docx(file_bytes: bytes) -> dict:
    """解析 Word 文档。"""

    try:
        doc = Document(BytesIO(file_bytes))
    except Exception as e:
        raise ValueError(f"Word 文档解析失败，文件可能已损坏：{e}") from e

    content = []

    # 提取段落
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text:
            content.append(text)

    # 提取表格
    for table in doc.tables:
        for row in table.rows:
            cells = [
                cell.text.strip().replace("\n", " / ")
                for cell in row.cells
            ]
            content.append(" | ".join(cells))

    text = "\n".join(content)

    return _build_result(text, "DOCX")


def parse_pdf(file_bytes: bytes) -> dict:
    """解析 PDF 文档。"""

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        raise ValueError(f"PDF 文件无法打开，可能已损坏：{e}") from e

    try:
        if doc.needs_pass:
            raise ValueError("PDF 文件已加密，暂不支持解析")

        content = []

        for page in doc:
            text = page.get_text("text").strip()
            if text:
                content.append(text)

        page_count = len(doc)

    except ValueError:
        raise

    except Exception as e:
        raise ValueError(f"PDF 文本提取失败：{e}") from e

    finally:
        doc.close()

    text = "\n\n".join(content)

    if not text.strip():
        raise ValueError(
            "PDF 未提取到文本，可能是扫描版 PDF，暂不支持 OCR"
        )

    return _build_result(text, "PDF", page_count)


def parse_xlsx(file_bytes: bytes) -> dict:
    """
    解析 Excel 工作簿。

    每个工作表的首个非空行作为表头，后续非空行按“字段名：值”输出。
    保留工作表名称和 Excel 原始行号；空工作表和空行会被跳过。
    公式文本会被保留；若文件包含缓存计算结果，也会一并输出。
    openpyxl 不负责重新计算公式。
    """

    try:
        formula_workbook = load_workbook(
            BytesIO(file_bytes), data_only=False, read_only=False
        )
        value_workbook = load_workbook(
            BytesIO(file_bytes), data_only=True, read_only=False
        )
    except Exception as e:
        raise ValueError(
            f"Excel 文件解析失败，文件可能已损坏或格式不正确：{e}"
        ) from e

    content = []

    try:
        for formula_sheet in formula_workbook.worksheets:
            value_sheet = value_workbook[formula_sheet.title]
            non_empty_rows = []

            for row_index, row in enumerate(
                formula_sheet.iter_rows(), start=1
            ):
                cells = []

                for column_index, cell in enumerate(row, start=1):
                    cell_value = cell.value
                    if cell_value is None:
                        continue

                    if isinstance(cell_value, str):
                        cell_value = cell_value.strip()
                        if not cell_value:
                            continue

                    display_value = str(cell_value)

                    if (
                        isinstance(cell_value, str)
                        and cell_value.startswith("=")
                    ):
                        cached_value = value_sheet.cell(
                            row=row_index, column=column_index
                        ).value
                        if cached_value is not None:
                            display_value = (
                                f"{cell_value}（缓存结果：{cached_value}）"
                            )

                    cells.append((column_index, display_value))

                if cells:
                    non_empty_rows.append((row_index, cells))

            if not non_empty_rows:
                continue

            header_row_number, header_cells = non_empty_rows[0]
            headers = {}
            used_headers = set()

            for column_index, header_value in header_cells:
                header = header_value.strip() or (
                    f"{get_column_letter(column_index)}列"
                )

                if header in used_headers:
                    header = f"{header}_{get_column_letter(column_index)}"

                used_headers.add(header)
                headers[column_index] = header

            sheet_lines = [
                f"===== Sheet：{formula_sheet.title} =====",
                f"[表头行：{header_row_number}] "
                + " | ".join(
                    f"{headers[column]}：{value}"
                    for column, value in header_cells
                ),
            ]

            for row_index, cells in non_empty_rows[1:]:
                fields = [
                    f"{headers.get(column, get_column_letter(column) + '列')}：{value}"
                    for column, value in cells
                ]
                if fields:
                    sheet_lines.append(
                        f"[Excel 行号：{row_index}] " + "；".join(fields)
                    )

            content.append("\n".join(sheet_lines))

    finally:
        formula_workbook.close()
        value_workbook.close()

    return _build_result("\n\n".join(content), "XLSX")


def parse_markdown(file_bytes: bytes) -> dict:
    """解析 Markdown 文档。"""

    text = _decode_text(file_bytes)

    return _build_result(text, "MD")


def parse_txt(file_bytes: bytes) -> dict:
    """解析 TXT 文本文件。"""

    text = _decode_text(file_bytes)

    return _build_result(text, "TXT")
