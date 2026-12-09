from io import BytesIO

import pytest
from docx import Document
from fastapi import HTTPException

from app.requirements.parser import parse_requirement_file


def test_parse_utf8_markdown_and_normalize_line_endings() -> None:
    parsed = parse_requirement_file(
        "requirements.md",
        "text/markdown",
        b"# Login\r\n\r\nUsers must sign in.",
    )

    assert parsed.extracted_text == "# Login\n\nUsers must sign in."
    assert parsed.content_type == "text/markdown"
    assert parsed.parser_name == "utf8-text"
    assert parsed.parse_metadata["character_count"] == len(parsed.extracted_text)


def test_parse_docx_paragraphs_and_tables() -> None:
    document = Document()
    document.add_paragraph("Account lifecycle")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "State"
    table.rows[0].cells[1].text = "Transition"
    buffer = BytesIO()
    document.save(buffer)

    parsed = parse_requirement_file(
        "account.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        buffer.getvalue(),
    )

    assert "Account lifecycle" in parsed.extracted_text
    assert "State | Transition" in parsed.extracted_text
    assert parsed.parser_name == "python-docx"
    assert parsed.parse_metadata["table_count"] == 1


@pytest.mark.parametrize(
    ("filename", "content_type", "content", "status_code"),
    [
        ("payload.exe", "application/octet-stream", b"binary", 415),
        ("requirements.pdf", "text/plain", b"%PDF-1.7", 415),
        ("requirements.txt", "text/plain", b"\xff\xfe", 422),
        ("requirements.pdf", "application/pdf", b"not-a-pdf", 422),
    ],
)
def test_reject_unsupported_or_unreadable_uploads(
    filename: str, content_type: str, content: bytes, status_code: int
) -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file(filename, content_type, content)

    assert error.value.status_code == status_code


def test_reject_empty_upload() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("empty.txt", "text/plain", b"")

    assert error.value.status_code == 422
