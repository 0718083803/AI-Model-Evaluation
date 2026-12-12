"""Text extraction with page provenance. Original files are opened read-only and never modified."""
from __future__ import annotations

import csv
import io
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..config import get_settings

log = logging.getLogger(__name__)

SUPPORTED_EXTS = {".pdf", ".docx", ".doc", ".txt", ".md", ".markdown", ".csv", ".png", ".jpg", ".jpeg"}
MIN_TEXT_CHARS = 40  # below this a page is treated as having no text layer


@dataclass
class PageText:
    page_number: int
    text: str
    method: str  # text | ocr | none
    image_count: int = 0
    ocr_confidence: float | None = None


@dataclass
class ExtractionResult:
    pages: list[PageText] = field(default_factory=list)
    text_kind: str = "text"  # digital | scanned | mixed | text | image
    status: str = "extracted"  # extracted | needs_ocr | partial | failed | unsupported
    error: str | None = None
    page_count: int | None = None


def ocr_available() -> tuple[bool, str]:
    s = get_settings()
    if not s.ocr_enabled:
        return False, "OCR disabled in Settings"
    try:
        import pytesseract

        if s.tesseract_path:
            pytesseract.pytesseract.tesseract_cmd = s.tesseract_path
        elif not shutil.which("tesseract"):
            return False, "Tesseract not found. Install it and set its path in Settings."
        ver = pytesseract.get_tesseract_version()
        return True, f"tesseract {ver}"
    except Exception as e:  # pragma: no cover - depends on host
        return False, f"OCR unavailable: {e}"


def _ocr_image(img) -> tuple[str, float | None]:  # noqa: ANN001
    import pytesseract

    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    words, confs = [], []
    for w, c in zip(data["text"], data["conf"]):
        if w.strip():
            words.append(w)
            try:
                if float(c) >= 0:
                    confs.append(float(c))
            except ValueError:
                pass
    text = pytesseract.image_to_string(img)
    return text, (sum(confs) / len(confs) / 100) if confs else None


def extract_pdf(path: Path, ocr: bool = True, max_ocr_pages: int = 400) -> ExtractionResult:
    import pypdfium2 as pdfium

    res = ExtractionResult(text_kind="digital")
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as e:
        return ExtractionResult(status="failed", error=f"Cannot open PDF: {e}")
    n = len(pdf)
    res.page_count = n
    plumber = None
    try:
        import pdfplumber

        plumber = pdfplumber.open(str(path))
    except Exception:
        plumber = None
    can_ocr, ocr_msg = ocr_available() if ocr else (False, "OCR not requested")
    no_text_pages = 0
    ocr_done = 0
    for i in range(n):
        page = pdf[i]
        try:
            img_count = sum(1 for o in page.get_objects() if o.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE)
        except Exception:
            img_count = 0
        text = ""
        if plumber is not None:
            try:
                text = plumber.pages[i].extract_text() or ""
            except Exception:
                text = ""
        if len(text.strip()) < MIN_TEXT_CHARS:
            try:
                t2 = page.get_textpage().get_text_range() or ""
                if len(t2.strip()) > len(text.strip()):
                    text = t2
            except Exception:
                pass
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(text.strip()) >= MIN_TEXT_CHARS:
            res.pages.append(PageText(i + 1, text, "text", img_count))
            continue
        no_text_pages += 1
        if can_ocr and ocr_done < max_ocr_pages:
            try:
                img = page.render(scale=200 / 72).to_pil()
                otext, conf = _ocr_image(img)
                ocr_done += 1
                res.pages.append(PageText(i + 1, otext, "ocr", img_count, conf))
                continue
            except Exception as e:
                log.warning("OCR failed on %s p%s: %s", path.name, i + 1, e)
        res.pages.append(PageText(i + 1, text, "none", img_count))
    if plumber is not None:
        plumber.close()
    pdf.close()
    if n == 0:
        res.status, res.error = "failed", "PDF has no pages"
    elif no_text_pages == 0:
        res.text_kind = "digital"
    elif no_text_pages >= max(1, int(0.8 * n)):
        res.text_kind = "scanned"
    else:
        res.text_kind = "mixed"
    if no_text_pages and ocr_done < no_text_pages:
        res.status = "needs_ocr" if no_text_pages == n else "partial"
        res.error = f"{no_text_pages - ocr_done} page(s) without a text layer were not OCR'd ({ocr_msg})"
    return res


def extract_docx(path: Path) -> ExtractionResult:
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    text = "\n".join(parts)
    # DOCX has no fixed pages; we chunk into ~3000-char logical pages for provenance.
    pages, buf, num = [], "", 1
    for para in text.split("\n"):
        if len(buf) + len(para) > 3000 and buf:
            pages.append(PageText(num, buf, "text"))
            num += 1
            buf = ""
        buf += para + "\n"
    if buf.strip() or not pages:
        pages.append(PageText(num, buf, "text"))
    img_count = sum(1 for r in d.part.rels.values() if "image" in r.reltype)
    if pages:
        pages[0].image_count = img_count
    return ExtractionResult(pages=pages, text_kind="text", page_count=len(pages))


def extract_plain(path: Path) -> ExtractionResult:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if path.suffix.lower() == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        text = "\n".join(" | ".join(r) for r in rows)
    return ExtractionResult(pages=[PageText(1, text, "text")], text_kind="text", page_count=1)


def extract_image(path: Path) -> ExtractionResult:
    can, msg = ocr_available()
    if not can:
        return ExtractionResult(pages=[PageText(1, "", "none", 1)], text_kind="image", status="needs_ocr", error=msg, page_count=1)
    from PIL import Image

    with Image.open(path) as img:
        text, conf = _ocr_image(img)
    return ExtractionResult(pages=[PageText(1, text, "ocr", 1, conf)], text_kind="image", page_count=1)


def extract(path: Path) -> ExtractionResult:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return extract_pdf(path)
        if ext == ".docx":
            return extract_docx(path)
        if ext in (".txt", ".md", ".markdown", ".csv"):
            return extract_plain(path)
        if ext in (".png", ".jpg", ".jpeg"):
            return extract_image(path)
        if ext == ".doc":
            return ExtractionResult(
                status="unsupported", text_kind="text",
                error="Legacy .doc is catalogued but not parsed (no safe pure-Python parser). Save as .docx or PDF to extract.",
            )
    except Exception as e:
        return ExtractionResult(status="failed", error=f"{type(e).__name__}: {e}")
    return ExtractionResult(status="unsupported", error=f"Unsupported extension {ext}")
