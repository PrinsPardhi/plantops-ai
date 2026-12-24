"""Validation, text extraction and chunking, without the API."""

import io
import zipfile

import pytest

from app.ingestion.chunking import split_into_parents
from app.ingestion.loaders import DocumentLoadError, Section, load_document
from app.ingestion.validation import (
    DocumentType,
    InvalidFileError,
    clean_file_name,
    validate_file,
)
from tests.conftest import SAMPLE_DATA, make_pdf

LIMIT = 1024 * 1024


@pytest.mark.parametrize(
    ("file_name", "expected_text", "expected_location"),
    [
        ("EL-8 maintenance report.pdf", "coolant filter F-80", "Page 1"),
        ("EL-9 maintenance report.docx", "ejector drive belt", "Work carried out"),
        ("Cooling system SOP.md", "at least 25 litres per minute", "Operating limits"),
        ("Machine overheating incident report.pdf", "emergency stop", "Page 1"),
        ("Production performance report.xlsx", "Machine: EL-8; Reason: Over", "Sheet Downtime"),
    ],
)
def test_sample_documents_are_readable_and_labelled(
    file_name: str, expected_text: str, expected_location: str
) -> None:
    content = (SAMPLE_DATA / file_name).read_bytes()

    loaded = load_document(validate_file(file_name, content, max_bytes=LIMIT), content)

    section = next(item for item in loaded.sections if item.location == expected_location)
    assert expected_text in " ".join(section.text.split())
    assert "SAMPLE DATA" in " ".join(item.text for item in loaded.sections)


def test_pdf_pages_and_metadata_are_extracted() -> None:
    loaded = load_document(DocumentType.PDF, make_pdf("First page", "Second page"))

    assert [(section.text, section.location) for section in loaded.sections] == [
        ("First page", "Page 1"),
        ("Second page", "Page 2"),
    ]
    assert loaded.metadata["page_count"] == 2


def test_csv_rows_keep_their_column_names() -> None:
    loaded = load_document(DocumentType.CSV, b"Machine;Hours\nEL-8;46\nEL-9;8\n")

    assert loaded.sections[0].text == "Machine: EL-8; Hours: 46\nMachine: EL-9; Hours: 8"


def test_text_from_older_windows_programs_is_decoded() -> None:
    loaded = load_document(DocumentType.TXT, "Temperature 78 °C".encode("cp1252"))

    assert loaded.sections == [Section("Temperature 78 °C")]


def test_pdf_without_text_is_rejected() -> None:
    with pytest.raises(DocumentLoadError, match="No readable text"):
        load_document(DocumentType.PDF, make_pdf(""))


def test_damaged_pdf_is_rejected() -> None:
    with pytest.raises(DocumentLoadError):
        load_document(DocumentType.PDF, b"%PDF-1.7 this is not really a PDF")


@pytest.mark.parametrize(
    ("file_name", "content", "status_code"),
    [
        ("program.exe", b"MZ", 415),
        ("empty.txt", b"", 422),
        ("renamed.pdf", b"plain text", 422),
        ("renamed.docx", b"plain text", 422),
        ("binary.txt", b"\x00\x01", 422),
        ("large.txt", b"a" * (LIMIT + 1), 413),
    ],
)
def test_invalid_files_are_rejected(file_name: str, content: bytes, status_code: int) -> None:
    with pytest.raises(InvalidFileError) as error:
        validate_file(file_name, content, max_bytes=LIMIT)

    assert error.value.status_code == status_code


def test_zip_bomb_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ingestion.validation.MAX_UNPACKED_BYTES", LIMIT)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * (LIMIT + 1))

    with pytest.raises(InvalidFileError, match="unpacking"):
        validate_file("bomb.docx", buffer.getvalue(), max_bytes=LIMIT)


def test_folders_are_removed_from_file_names() -> None:
    assert clean_file_name("..\\..\\secret/report.pdf") == "report.pdf"


def test_parents_and_chunks_respect_their_sizes_and_keep_the_location() -> None:
    sections = [Section("word " * 100, "Page 1"), Section("short", "Page 2")]

    parents = split_into_parents(sections, parent_size=300, chunk_size=100, chunk_overlap=20)

    assert [parent.index for parent in parents] == [0, 1, 2]
    assert [parent.location for parent in parents] == ["Page 1", "Page 1", "Page 2"]
    assert all(len(parent.text) <= 300 for parent in parents)
    assert len(parents[0].chunks) > 1
    for parent in parents:
        assert all(len(chunk) <= 100 and chunk in parent.text for chunk in parent.chunks)
