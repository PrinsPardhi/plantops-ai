"""Extracts text and metadata from each file type.

Every loader returns sections: pieces of text with their location in the file. The location
travels with the text all the way to the citation, e.g. "Page 3" or "Sheet Downtime".

Example:
    loaded = load_document(DocumentType.PDF, content)
    loaded.sections[0].location  # "Page 1"
"""

import csv
import io
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

import docx
import openpyxl
import pypdf
from docx.table import Table

from app.core.exceptions import AppError
from app.ingestion.untrusted_text import remove_invisible
from app.ingestion.validation import DocumentType

MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")


@dataclass(frozen=True)
class Section:
    text: str
    location: str | None = None


@dataclass(frozen=True)
class LoadedDocument:
    sections: list[Section]
    metadata: dict[str, Any] = field(default_factory=dict)


class DocumentLoadError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="document_load_failed", status_code=422)


def load_document(document_type: DocumentType, content: bytes) -> LoadedDocument:
    """Read a file. This is slow, blocking work, so call it from a worker thread."""
    try:
        loaded = LOADERS[document_type](content)
    except DocumentLoadError:
        raise
    except Exception as error:
        # The parsers raise many different exceptions for damaged files.
        raise DocumentLoadError("The file is damaged and cannot be read.") from error

    cleaned = [
        Section(remove_invisible(section.text), section.location) for section in loaded.sections
    ]
    sections = [section for section in cleaned if section.text.strip()]
    if not sections:
        raise DocumentLoadError(
            "No readable text was found. Scanned documents are not supported yet."
        )
    return LoadedDocument(sections, loaded.metadata)


def _load_pdf(content: bytes) -> LoadedDocument:
    reader = pypdf.PdfReader(io.BytesIO(content))
    if reader.is_encrypted and not reader.decrypt(""):
        raise DocumentLoadError("The PDF is protected with a password.")
    sections = [
        Section(page.extract_text(), f"Page {number}")
        for number, page in enumerate(reader.pages, start=1)
    ]
    info = reader.metadata
    return LoadedDocument(
        sections,
        _without_empty(
            title=info.title if info else None,
            author=info.author if info else None,
            page_count=len(reader.pages),
        ),
    )


def _load_docx(content: bytes) -> LoadedDocument:
    document = docx.Document(io.BytesIO(content))

    def read_lines() -> Iterator[tuple[str, bool]]:
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                rows = [[cell.text.strip() for cell in row.cells] for row in block.rows]
                yield from ((line, False) for line in _table_lines(rows))
            else:
                style = block.style.name if block.style else None
                yield block.text, (style or "").startswith(("Heading", "Title"))

    properties = document.core_properties
    return LoadedDocument(
        _split_by_heading(read_lines()),
        _without_empty(title=properties.title, author=properties.author),
    )


def _load_markdown(content: bytes) -> LoadedDocument:
    def read_lines() -> Iterator[tuple[str, bool]]:
        for line in _decode(content).splitlines():
            heading = MARKDOWN_HEADING.match(line)
            yield (heading.group(1), True) if heading else (line, False)

    return LoadedDocument(_split_by_heading(read_lines()))


def _load_text(content: bytes) -> LoadedDocument:
    return LoadedDocument([Section(_decode(content))])


def _load_csv(content: bytes) -> LoadedDocument:
    text = _decode(content)
    try:
        # Spreadsheet programs in many countries separate columns with semicolons.
        dialect: type[csv.Dialect] = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text), dialect)]
    lines = _table_lines(rows)
    return LoadedDocument([Section("\n".join(lines))], {"row_count": len(lines)})


def _load_xlsx(content: bytes) -> LoadedDocument:
    # data_only returns the last calculated values instead of the formulas.
    workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sections = []
    for sheet in workbook.worksheets:
        rows = [
            ["" if value is None else str(value).strip() for value in row]
            for row in sheet.iter_rows(values_only=True)
        ]
        sections.append(Section("\n".join(_table_lines(rows)), f"Sheet {sheet.title}"))
    properties = workbook.properties
    return LoadedDocument(
        sections,
        _without_empty(
            title=properties.title,
            author=properties.creator,
            sheet_count=len(workbook.worksheets),
        ),
    )


LOADERS: dict[DocumentType, Callable[[bytes], LoadedDocument]] = {
    DocumentType.PDF: _load_pdf,
    DocumentType.DOCX: _load_docx,
    DocumentType.MARKDOWN: _load_markdown,
    DocumentType.TXT: _load_text,
    DocumentType.CSV: _load_csv,
    DocumentType.XLSX: _load_xlsx,
}


def _split_by_heading(lines: Iterable[tuple[str, bool]]) -> list[Section]:
    """Start a new section at every heading. Each line comes with "is this a heading?"."""
    sections: list[Section] = []
    heading: str | None = None
    collected: list[str] = []
    for text, is_heading in lines:
        if is_heading and text.strip():
            sections.append(Section("\n".join(collected), heading))
            heading = text.strip()
            collected = []
        collected.append(text)
    sections.append(Section("\n".join(collected), heading))
    return sections


def _table_lines(rows: list[list[str]]) -> list[str]:
    """Write each row as "Column: value; ...", so it still makes sense when it is cut out."""
    filled_rows = [row for row in rows if any(row)]
    if len(filled_rows) < 2:
        return ["; ".join(filter(None, row)) for row in filled_rows]
    header, *data_rows = filled_rows
    return [
        "; ".join(
            f"{name}: {value}" if name else value
            for name, value in zip(header, row, strict=False)
            if value
        )
        for row in data_rows
    ]


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        # The usual encoding of older Windows and Excel exports.
        return content.decode("cp1252", errors="replace")


def _without_empty(**values: str | int | None) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value}
