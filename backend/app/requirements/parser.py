from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException

MAX_EXTRACTED_CHARACTERS = 5_000_000
MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_DOCX_ENTRIES = 10_000
MAX_PDF_PAGES = 1_000

CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
}


@dataclass(frozen=True)
class ParsedRequirementFile:
    extracted_text: str
    content_type: str
    parser_name: str
    parser_version: str
    parse_metadata: dict[str, object]


def _package_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "unknown"


def _normalize_text(value: str) -> str:
    lines = [line.rstrip() for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip()


def _validate_docx_archive(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ENTRIES:
                raise HTTPException(
                    status_code=413, detail="DOCX contains too many archive entries"
                )
            total_size = sum(entry.file_size for entry in entries)
            if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise HTTPException(
                    status_code=413, detail="DOCX expands beyond the permitted size"
                )
            if any(
                entry.file_size > 0
                and (entry.compress_size == 0 or entry.file_size / entry.compress_size > 200)
                for entry in entries
            ):
                raise HTTPException(
                    status_code=413, detail="DOCX compression ratio is not permitted"
                )
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise HTTPException(status_code=422, detail="The uploaded DOCX package is invalid")
    except BadZipFile as exc:
        raise HTTPException(status_code=422, detail="The uploaded DOCX package is invalid") from exc


def parse_requirement_file(
    filename: str, declared_content_type: str | None, content: bytes
) -> ParsedRequirementFile:
    """Extract readable text from PDF, DOCX, UTF-8 TXT, and Markdown uploads."""
    safe_filename = filename.replace(chr(92), "/").rsplit("/", 1)[-1]
    suffix = safe_filename.rsplit(".", 1)[-1].lower() if "." in safe_filename else ""
    suffix = f".{suffix}" if suffix else ""
    canonical_type = CONTENT_TYPES.get(suffix)
    if canonical_type is None:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file format. Upload PDF, DOCX, TXT, or Markdown.",
        )
    if not content:
        raise HTTPException(status_code=422, detail="The uploaded file is empty")
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="The uploaded file exceeds the 25 MiB limit")
    supplied_type = (declared_content_type or "").split(";", 1)[0].strip().lower()
    allowed_types = {canonical_type, "application/octet-stream"}
    if suffix == ".md":
        allowed_types.add("text/plain")
    if supplied_type and supplied_type not in allowed_types:
        raise HTTPException(
            status_code=415, detail="Filename extension and content type do not match"
        )

    metadata: dict[str, object] = {"format": suffix[1:]}
    try:
        if suffix == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise HTTPException(status_code=422, detail="The uploaded PDF signature is invalid")
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise HTTPException(status_code=422, detail="Encrypted PDF files are not supported")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise HTTPException(status_code=413, detail="PDF exceeds the 1000-page limit")
            extracted = "\n\n".join(page.extract_text() or "" for page in reader.pages)
            metadata["page_count"] = len(reader.pages)
            parser_name = "pypdf"
            parser_version = _package_version("pypdf")
        elif suffix == ".docx":
            _validate_docx_archive(content)
            from docx import Document

            document = Document(BytesIO(content))
            blocks = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    cells = [" ".join(cell.text.split()) for cell in row.cells]
                    if any(cells):
                        blocks.append(" | ".join(cells))
            extracted = "\n".join(blocks)
            metadata["paragraph_count"] = len(document.paragraphs)
            metadata["table_count"] = len(document.tables)
            parser_name = "python-docx"
            parser_version = _package_version("python-docx")
        else:
            extracted = content.decode("utf-8-sig", errors="strict")
            parser_name = "utf8-text"
            parser_version = "1"
    except HTTPException:
        raise
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=422, detail="TXT and Markdown files must use UTF-8 encoding"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail="The uploaded document could not be parsed"
        ) from exc

    extracted_text = _normalize_text(extracted)
    if not extracted_text:
        raise HTTPException(
            status_code=422, detail="No readable text was found in the uploaded document"
        )
    if len(extracted_text) > MAX_EXTRACTED_CHARACTERS:
        raise HTTPException(
            status_code=413, detail="Extracted text exceeds the 5-million-character limit"
        )
    metadata["character_count"] = len(extracted_text)
    return ParsedRequirementFile(
        extracted_text=extracted_text,
        content_type=canonical_type,
        parser_name=parser_name,
        parser_version=parser_version,
        parse_metadata=metadata,
    )
