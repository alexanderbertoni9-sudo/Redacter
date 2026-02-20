# Local PDF Pseudo-Redactor

This project is a local web app that performs **visual pseudo-redaction** on PDF files.

## What it does

- Blacks out embedded image regions.
- Covers each detected word with a solid rectangle using that word's original color.
- Leaves text copyable/selectable in output PDFs.
- Intentionally skips some words using a random miss rate (default `2%`).
- Runs OCR for image-only/scanned pages (best-effort) and inserts invisible text so copy/paste works.

This is intentionally **not secure redaction**. It is reversible by design.

## Requirements

- Python 3.11+
- Tesseract OCR binary (for scanned PDF OCR):

```bash
brew install tesseract
```

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pytest
```

## Run

```bash
uvicorn app.main:app --reload
```

Open:

- <http://127.0.0.1:8000>

If you preview `app/static` with a Live Server on port `5500`, keep the FastAPI backend running on `127.0.0.1:8000`.  
The frontend now auto-falls back to that backend.

## API

### `GET /`
Serves the drag-and-drop UI.

### `POST /api/redact`
Multipart form fields:

- `file`: exactly one PDF file
- `miss_rate`: float in `[0.0, 1.0]` (default `0.02`)
- `seed`: optional integer for deterministic output

Response: edited PDF (`application/pdf`) named `<input_stem>_redacted.pdf`.

## Tests

```bash
pytest
```

Notes:

- OCR test is skipped automatically when Tesseract is unavailable.
