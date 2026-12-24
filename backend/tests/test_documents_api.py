"""Uploading, processing, listing and deleting documents through the API."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.exceptions import AppError
from tests.conftest import make_pdf, upload
from tests.fakes import FakeEmbeddings


def test_pdf_is_processed_and_indexed(
    client: TestClient, embeddings: FakeEmbeddings, el8_report: bytes
) -> None:
    document_id = upload(client, "EL-8 maintenance report.pdf", el8_report)

    document = client.get(f"/api/v1/documents/{document_id}").json()
    assert document["status"] == "ready"
    assert document["file_metadata"]["page_count"] == 1
    assert document["error_message"] is None
    # Every chunk is embedded once, together with the file name.
    assert document["chunk_count"] == len(embeddings.embedded_texts) > 1
    assert all("EL-8 maintenance report.pdf" in text for text in embeddings.embedded_texts)


def test_same_content_is_rejected_even_with_another_name(client: TestClient) -> None:
    content = make_pdf("Pump inspection")
    upload(client, "original.pdf", content)

    response = client.post("/api/v1/documents/upload", files={"file": ("copy.pdf", content)})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_document"
    assert "original.pdf" in response.json()["error"]["message"]
    assert client.get("/api/v1/documents").json()["total"] == 1


def test_failed_document_shows_the_reason_and_can_be_uploaded_again(
    client: TestClient, embeddings: FakeEmbeddings
) -> None:
    content = make_pdf("Pump inspection")
    embeddings.error = AppError("The AI provider is not available right now.")
    first_id = upload(client, "pump.pdf", content)

    failed = client.get(f"/api/v1/documents/{first_id}").json()
    assert failed["status"] == "failed"
    assert failed["error_message"] == "The AI provider is not available right now."

    embeddings.error = None
    second_id = upload(client, "pump.pdf", content)

    assert client.get(f"/api/v1/documents/{second_id}").json()["status"] == "ready"
    assert client.get("/api/v1/documents").json()["total"] == 1


def test_damaged_file_is_marked_as_failed(client: TestClient) -> None:
    document_id = upload(client, "damaged.pdf", b"%PDF-1.7 not really a PDF")

    assert client.get(f"/api/v1/documents/{document_id}").json()["status"] == "failed"


def test_invalid_upload_is_not_saved(client: TestClient) -> None:
    response = client.post("/api/v1/documents/upload", files={"file": ("tool.exe", b"MZ")})

    assert response.status_code == 415
    assert client.get("/api/v1/documents").json() == {"items": [], "total": 0}


def test_deleted_document_is_no_longer_found(client: TestClient, el8_report: bytes) -> None:
    document_id = upload(client, "EL-8 maintenance report.pdf", el8_report)

    assert client.delete(f"/api/v1/documents/{document_id}").status_code == 204

    assert client.get(f"/api/v1/documents/{document_id}").status_code == 404
    answer = client.post("/api/v1/chat", json={"question": "Why did machine EL-8 overheat?"})
    assert answer.json()["grounded"] is False


def test_unknown_document_returns_404(client: TestClient) -> None:
    response = client.get(f"/api/v1/documents/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"
