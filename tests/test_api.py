from __future__ import annotations

import fitz
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def _make_text_pdf(text: str = "hello world") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), text, fontsize=16, color=(0, 0, 0))
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_api_upload_single_file_returns_pdf() -> None:
    pdf_bytes = _make_text_pdf("single file")

    response = client.post(
        "/api/redact",
        files=[("file", ("sample.pdf", pdf_bytes, "application/pdf"))],
        data={"miss_rate": "0.02", "seed": "123"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert "sample_redacted.pdf" in response.headers.get("content-disposition", "")
    assert response.content.startswith(b"%PDF")


def test_api_rejects_multiple_uploads() -> None:
    one = _make_text_pdf("one")
    two = _make_text_pdf("two")

    response = client.post(
        "/api/redact",
        files=[
            ("file", ("one.pdf", one, "application/pdf")),
            ("files", ("two.pdf", two, "application/pdf")),
        ],
        data={"miss_rate": "0.0", "seed": "42"},
    )

    assert response.status_code == 400
    assert "exactly one" in response.json()["detail"].lower()


def test_api_rejects_non_pdf_file() -> None:
    response = client.post(
        "/api/redact",
        files=[("file", ("notes.txt", b"hello", "text/plain"))],
        data={"miss_rate": "0.02"},
    )

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "only .pdf files are allowed" in detail
