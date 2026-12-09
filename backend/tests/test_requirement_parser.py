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

def _pdf_bytes(*, pages: int = 1, encrypted: bool = False) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    if encrypted:
        writer.encrypt("test-password")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_reject_encrypted_pdf() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("encrypted.pdf", "application/pdf", _pdf_bytes(encrypted=True))

    assert error.value.status_code == 422
    assert "Encrypted PDF" in str(error.value.detail)


def test_reject_pdf_without_extractable_text() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("blank.pdf", "application/pdf", _pdf_bytes())

    assert error.value.status_code == 422
    assert "No readable text" in str(error.value.detail)


def test_reject_pdf_page_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.requirements.parser as parser

    monkeypatch.setattr(parser, "MAX_PDF_PAGES", 1)
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("too-many-pages.pdf", "application/pdf", _pdf_bytes(pages=2))

    assert error.value.status_code == 413


def test_reject_extracted_text_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.requirements.parser as parser

    monkeypatch.setattr(parser, "MAX_EXTRACTED_CHARACTERS", 8)
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("long.txt", "text/plain", b"123456789")

    assert error.value.status_code == 413


def test_reject_file_size_limit() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("large.txt", "text/plain", b"x" * (25 * 1024 * 1024 + 1))

    assert error.value.status_code == 413


def test_reject_docx_with_invalid_zip_container() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("broken.docx", None, b"not-a-zip-container")

    assert error.value.status_code == 422


def test_reject_docx_compression_ratio_limit() -> None:
    from zipfile import ZIP_DEFLATED, ZipFile

    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "A" * 100_000)
        archive.writestr("word/document.xml", "<document/>")

    with pytest.raises(HTTPException) as error:
        parse_requirement_file(
            "compressed.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            archive_buffer.getvalue(),
        )

    assert error.value.status_code == 413
    assert "compression ratio" in str(error.value.detail)


def test_reject_docx_archive_entry_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.requirements.parser as parser

    document = Document()
    document.add_paragraph("Requirement")
    buffer = BytesIO()
    document.save(buffer)
    monkeypatch.setattr(parser, "MAX_DOCX_ENTRIES", 1)

    with pytest.raises(HTTPException) as error:
        parse_requirement_file(
            "many-entries.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            buffer.getvalue(),
        )

    assert error.value.status_code == 413


def test_accept_windows_path_filename_and_case_insensitive_extension() -> None:
    parsed = parse_requirement_file(r"C:\\temp\\Requirements.TXT", "text/plain", b"Login required.")

    assert parsed.extracted_text == "Login required."
    assert parsed.content_type == "text/plain"


def test_reject_mismatched_docx_content_type() -> None:
    with pytest.raises(HTTPException) as error:
        parse_requirement_file("requirements.docx", "application/pdf", b"PK\\x03\\x04")

    assert error.value.status_code == 415

