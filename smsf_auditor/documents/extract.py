"""Text extraction from PDFs, images and CSV files.

PyMuPDF reads the text layer. A page without one (a scan) is sent to Tesseract OCR
through PyMuPDF when Tesseract is installed (it is in the Docker image).

Lines are rebuilt from word positions, so table columns survive: a wide horizontal gap
between words becomes a run of spaces, and each word keeps its x position for parsers
that need to know which column a number sits in.
"""
from __future__ import annotations

import csv
import io
import logging
import shutil
from dataclasses import dataclass, field

import pymupdf

logger = logging.getLogger(__name__)

MIN_TEXT_CHARS = 25  # fewer characters than this on a page means it needs OCR
COLUMN_GAP_PT = 12.0


@dataclass
class Word:
    x0: float
    x1: float
    text: str


@dataclass
class Line:
    y: float
    words: list[Word]

    @property
    def text(self) -> str:
        out, prev = "", None
        for w in self.words:
            if prev is not None:
                out += "    " if w.x0 - prev.x1 > COLUMN_GAP_PT else " "
            out += w.text
            prev = w
        return out


@dataclass
class Page:
    number: int  # 1-based
    lines: list[Line] = field(default_factory=list)
    method: str = "text"

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


@dataclass
class ExtractedDocument:
    pages: list[Page]
    method: str  # text | ocr | mixed | csv
    csv_rows: list[dict] | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _lines_from_words(words: list[tuple], y_tolerance: float = 3.0) -> list[Line]:
    # words: (x0, y0, x1, y1, text, block, line, word_no)
    items = sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines: list[Line] = []
    for x0, y0, x1, y1, text, *_ in items:
        yc = (y0 + y1) / 2
        if lines and abs(lines[-1].y - yc) <= y_tolerance:
            lines[-1].words.append(Word(x0, x1, text))
        else:
            lines.append(Line(yc, [Word(x0, x1, text)]))
    for line in lines:
        line.words.sort(key=lambda w: w.x0)
    return lines


def extract_pdf(data: bytes) -> ExtractedDocument:
    pages: list[Page] = []
    methods = set()
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for i, page in enumerate(doc, start=1):
            words = page.get_text("words")
            method = "text"
            if sum(len(w[4]) for w in words) < MIN_TEXT_CHARS and ocr_available():
                try:
                    tp = page.get_textpage_ocr(language="eng", dpi=300, full=True)
                    words = page.get_text("words", textpage=tp)
                    method = "ocr"
                except Exception as exc:  # Tesseract missing language data, etc.
                    logger.warning("OCR failed on page %s: %s", i, exc)
            methods.add(method)
            pages.append(Page(number=i, lines=_lines_from_words(words), method=method))
    method = methods.pop() if len(methods) == 1 else ("mixed" if methods else "text")
    return ExtractedDocument(pages=pages, method=method)


def extract_image(data: bytes) -> ExtractedDocument:
    """OCR a scanned image (PNG/JPEG/TIFF) by wrapping it in a one-page PDF."""
    with pymupdf.open(stream=data) as img:
        pdf_bytes = img.convert_to_pdf()
    doc = extract_pdf(pdf_bytes)
    if not ocr_available():
        logger.warning("Image uploaded but Tesseract is not installed; no text extracted.")
    return doc


def extract_csv(data: bytes) -> ExtractedDocument:
    text = data.decode("utf-8-sig", errors="replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    lines = [Line(float(i), [Word(0, 0, raw)]) for i, raw in enumerate(text.splitlines())]
    return ExtractedDocument(pages=[Page(1, lines, "csv")], method="csv", csv_rows=rows)


def extract(data: bytes, filename: str, content_type: str | None = None) -> ExtractedDocument:
    name = filename.lower()
    if name.endswith(".csv") or content_type == "text/csv":
        return extract_csv(data)
    if name.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff")):
        return extract_image(data)
    if name.endswith(".txt"):
        text = data.decode("utf-8", errors="replace")
        return ExtractedDocument([Page(1, [Line(float(i), [Word(0, 0, t)]) for i, t in enumerate(text.splitlines())])], "text")
    return extract_pdf(data)
