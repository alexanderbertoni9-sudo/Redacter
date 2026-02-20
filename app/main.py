from __future__ import annotations

import io
from pathlib import Path, PurePath

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.models import RedactionOptions
from app.ocr import tesseract_available
from app.pdf_pipeline import process_pdf_bytes

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024
PDF_MIME_HINTS = {
    "application/pdf",
    "application/x-pdf",
    "application/acrobat",
    "applications/vnd.pdf",
    "text/pdf",
    "text/x-pdf",
}


app = FastAPI(title="Local PDF Pseudo-Redactor")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _safe_pdf_filename(raw_name: str | None, index: int) -> str:
    candidate = PurePath(raw_name or f"document_{index}.pdf").name
    if not candidate or candidate in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not candidate.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"{candidate}: only .pdf files are allowed")
    return candidate


def _parse_seed(seed_value: str | None) -> int | None:
    if seed_value is None or seed_value.strip() == "":
        return None
    try:
        return int(seed_value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="seed must be an integer") from exc


def _output_name(input_filename: str) -> str:
    stem = Path(input_filename).stem or "document"
    return f"{stem}_redacted.pdf"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/styles.css")
def styles() -> FileResponse:
    return FileResponse(STATIC_DIR / "styles.css")


@app.get("/app.js")
def script() -> FileResponse:
    return FileResponse(STATIC_DIR / "app.js")


@app.post("/api/redact")
async def redact_pdf(
    file: UploadFile | None = File(None),
    files: list[UploadFile] | None = File(None),
    miss_rate: float = Form(0.02),
    seed: str | None = Form(None),
) -> StreamingResponse:
    uploads: list[UploadFile] = []
    if file is not None:
        uploads.append(file)
    if files:
        uploads.extend(files)

    if not uploads:
        raise HTTPException(status_code=400, detail="No file uploaded")
    if len(uploads) != 1:
        raise HTTPException(status_code=400, detail="Upload exactly one PDF at a time")
    if miss_rate < 0.0 or miss_rate > 1.0:
        raise HTTPException(status_code=400, detail="miss_rate must be in [0.0, 1.0]")

    parsed_seed = _parse_seed(seed)
    options = RedactionOptions(
        miss_rate=miss_rate,
        seed=parsed_seed,
        ocr_enabled=tesseract_available(),
    )

    upload = uploads[0]
    safe_name = _safe_pdf_filename(upload.filename, 1)
    content_type = (upload.content_type or "").lower().strip()
    if content_type and content_type not in PDF_MIME_HINTS and "pdf" not in content_type:
        raise HTTPException(status_code=400, detail=f"{safe_name}: invalid PDF content type")

    content = await upload.read()
    if not content:
        raise HTTPException(status_code=400, detail=f"{safe_name}: file is empty")
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"{safe_name}: file exceeds {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB limit",
        )

    try:
        redacted_bytes = process_pdf_bytes(content, safe_name, options)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{safe_name}: failed to process PDF ({exc})",
        ) from exc

    output_filename = _output_name(safe_name)
    return StreamingResponse(
        io.BytesIO(redacted_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{output_filename}"'},
    )
