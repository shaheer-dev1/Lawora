from __future__ import annotations

import hashlib
import io
import shutil
from dataclasses import dataclass
from pathlib import Path

import pymupdf

# Cap OCR pages so a massive scanned PDF cannot stall a university dev server.
_MAX_OCR_PAGES = 20
_MIN_CHARS_FOR_TEXT_PDF = 40
_PDF_MAGIC = b"%PDF-"
_PREVIEW_CHARS = 500
_CHUNK_CHAR_SIZE = 3000


class DocumentExtractionError(Exception):
    """Raised when a PDF is invalid, empty, corrupted, or cannot be read."""

    def __init__(self, message: str, *, code: str = "invalid_pdf") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class ExtractedPageChunk:
    chunk_index: int
    content: str
    page_start: int
    page_end: int
    token_count: int


@dataclass(frozen=True)
class PdfExtractionResult:
    page_count: int
    full_text: str
    preview: str
    ocr_used: bool
    ocr_warning: str | None
    sha256_checksum: str
    chunks: list[ExtractedPageChunk]


def validate_pdf_bytes(data: bytes, *, max_size_bytes: int) -> None:
    if not data:
        raise DocumentExtractionError("Uploaded file is empty.", code="empty_file")
    if len(data) > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise DocumentExtractionError(
            f"File exceeds the maximum allowed size of {max_mb} MB.",
            code="file_too_large",
        )
    if not data.lstrip().startswith(_PDF_MAGIC):
        raise DocumentExtractionError(
            "Invalid file format. Only valid PDF documents are supported.",
            code="unsupported_file_type",
        )


def _find_tesseract_cmd() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    windows_default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if windows_default.is_file():
        return str(windows_default)
    return None


def _run_ocr_on_doc(doc: pymupdf.Document, tesseract_cmd: str) -> tuple[str, list[tuple[int, str]]]:
    import pytesseract
    from PIL import Image

    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    page_texts: list[tuple[int, str]] = []
    pages_to_scan = min(len(doc), _MAX_OCR_PAGES)
    for page_idx in range(pages_to_scan):
        page = doc[page_idx]
        pixmap = page.get_pixmap(dpi=200)
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
        text = pytesseract.image_to_string(image).strip()
        if text:
            page_texts.append((page_idx + 1, text))
    combined = "\n\n".join(text for _, text in page_texts).strip()
    return combined, page_texts


def _build_chunks(page_texts: list[tuple[int, str]]) -> list[ExtractedPageChunk]:
    chunks: list[ExtractedPageChunk] = []
    buffer: list[str] = []
    buffer_len = 0
    start_page: int | None = None
    end_page: int | None = None

    def flush() -> None:
        nonlocal buffer, buffer_len, start_page, end_page
        if not buffer or start_page is None or end_page is None:
            return
        content = "\n\n".join(buffer).strip()
        if content:
            chunks.append(
                ExtractedPageChunk(
                    chunk_index=len(chunks),
                    content=content,
                    page_start=start_page,
                    page_end=end_page,
                    token_count=max(1, len(content) // 4),
                )
            )
        buffer = []
        buffer_len = 0
        start_page = None
        end_page = None

    for page_num, text in page_texts:
        # Split oversized single pages into bounded chunks.
        pos = 0
        while pos < len(text):
            piece = text[pos : pos + _CHUNK_CHAR_SIZE].strip()
            pos += _CHUNK_CHAR_SIZE
            if not piece:
                continue
            if buffer_len > 0 and buffer_len + len(piece) > _CHUNK_CHAR_SIZE:
                flush()
            if start_page is None:
                start_page = page_num
            end_page = page_num
            buffer.append(piece)
            buffer_len += len(piece)

    flush()
    return chunks


def extract_pdf_text(data: bytes, *, max_size_bytes: int) -> PdfExtractionResult:
    """Extract text from a PDF using PyMuPDF, falling back to Tesseract OCR for scans.

    Designed to run inside a worker thread (`asyncio.to_thread`).
    """
    validate_pdf_bytes(data, max_size_bytes=max_size_bytes)
    checksum = hashlib.sha256(data).hexdigest()

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentExtractionError(
            "The uploaded PDF appears corrupted or unreadable.",
            code="corrupted_pdf",
        ) from exc

    try:
        if doc.is_encrypted:
            raise DocumentExtractionError(
                "Password-protected PDFs are not supported yet.",
                code="encrypted_pdf",
            )

        page_count = len(doc)
        if page_count == 0:
            raise DocumentExtractionError(
                "The uploaded PDF contains no pages.",
                code="empty_pdf",
            )

        page_texts: list[tuple[int, str]] = []
        for idx in range(page_count):
            text = (doc[idx].get_text("text") or "").strip()
            if text:
                page_texts.append((idx + 1, text))

        combined = "\n\n".join(text for _, text in page_texts).strip()
        ocr_used = False
        ocr_warning: str | None = None

        if len(combined) < _MIN_CHARS_FOR_TEXT_PDF:
            tesseract_cmd = _find_tesseract_cmd()
            if tesseract_cmd:
                try:
                    ocr_combined, ocr_pages = _run_ocr_on_doc(doc, tesseract_cmd)
                    if ocr_combined:
                        combined = ocr_combined
                        page_texts = ocr_pages
                        ocr_used = True
                    else:
                        ocr_warning = "OCR completed but no readable text was detected in this PDF."
                except Exception:
                    ocr_warning = "OCR failed while processing this scanned PDF."
            else:
                ocr_warning = (
                    "No selectable text found (likely a scanned PDF). "
                    "Install Tesseract OCR on the backend server to extract text from scanned pages."
                )

        chunks = _build_chunks(page_texts)
        preview = combined[:_PREVIEW_CHARS] if combined else ""
        return PdfExtractionResult(
            page_count=page_count,
            full_text=combined,
            preview=preview,
            ocr_used=ocr_used,
            ocr_warning=ocr_warning,
            sha256_checksum=checksum,
            chunks=chunks,
        )
    finally:
        doc.close()
