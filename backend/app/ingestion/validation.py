"""Checks an upload before anything else touches it.

The file name and content type come from the client and can be wrong or malicious, so the
content itself has to match the file type.
"""

import io
import zipfile
from enum import StrEnum
from pathlib import PureWindowsPath

from app.core.exceptions import AppError

MAX_FILE_NAME_LENGTH = 255
# DOCX and XLSX are ZIP files. A tiny ZIP can unpack to gigabytes and exhaust the memory.
MAX_UNPACKED_BYTES = 200 * 1024 * 1024


class DocumentType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    MARKDOWN = "md"
    CSV = "csv"
    XLSX = "xlsx"


# The file that every ZIP of this type must contain.
OFFICE_MAIN_FILES = {
    DocumentType.DOCX: "word/document.xml",
    DocumentType.XLSX: "xl/workbook.xml",
}


class InvalidFileError(AppError):
    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message, code="invalid_file", status_code=status_code)


def clean_file_name(raw_name: str | None) -> str:
    """Keep only the last part of the name, without folders or control characters."""
    # PureWindowsPath understands both "/" and "\" as separators.
    name = PureWindowsPath(raw_name or "").name
    name = "".join(character for character in name if character.isprintable()).strip()
    if not name:
        raise InvalidFileError("The file has no name.")
    if len(name) > MAX_FILE_NAME_LENGTH:
        raise InvalidFileError("The file name is too long.")
    return name


def validate_file(file_name: str, content: bytes, *, max_bytes: int) -> DocumentType:
    """Return the document type, or raise InvalidFileError with a message for the user."""
    document_type = _type_from_name(file_name)
    if not content:
        raise InvalidFileError("The file is empty.")
    if len(content) > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise InvalidFileError(f"The file is larger than {limit_mb:g} MB.", status_code=413)

    if document_type is DocumentType.PDF:
        # The PDF standard allows a few unrelated bytes before the marker.
        matches = b"%PDF-" in content[:1024]
    elif document_type in OFFICE_MAIN_FILES:
        matches = _is_office_file(content, OFFICE_MAIN_FILES[document_type])
    else:
        # Binary files practically always contain zero bytes; text files never do.
        matches = b"\x00" not in content
    if not matches:
        raise InvalidFileError(f"The content is not a valid .{document_type} file.")
    return document_type


def _type_from_name(file_name: str) -> DocumentType:
    extension = PureWindowsPath(file_name).suffix.lower().removeprefix(".")
    if extension == "markdown":
        return DocumentType.MARKDOWN
    try:
        return DocumentType(extension)
    except ValueError:
        supported = ", ".join(item.value.upper() for item in DocumentType)
        raise InvalidFileError(
            f"This file type is not supported. Use one of: {supported}.", status_code=415
        ) from None


def _is_office_file(content: bytes, main_file: str) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            unpacked_size = sum(item.file_size for item in archive.infolist())
            has_main_file = main_file in archive.namelist()
    except zipfile.BadZipFile:
        return False
    if unpacked_size > MAX_UNPACKED_BYTES:
        raise InvalidFileError("The file is too large after unpacking.", status_code=413)
    return has_main_file
