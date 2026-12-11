"""PDF validation, page-wise extraction, quality detection, optional OCR,
best-effort section detection and candidate metadata extraction.

Pure functions over bytes / a PyMuPDF document; no database access here.
Document content is treated as untrusted data and never executed.
"""

from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

MIN_CHARS_PER_PAGE = 40  # below this a page is considered "empty" for extraction


class IngestError(Exception):
    """User-facing ingestion error with an actionable message."""


@dataclass
class PageText:
    page_number: int  # 1-based
    text: str
    has_images: bool = False
    is_ocr: bool = False
    status: str = "ok"  # ok | empty | ocr | ocr_failed

    @property
    def char_count(self) -> int:
        return len(self.text.strip())


@dataclass
class ExtractionResult:
    pages: list[PageText]
    quality: str  # good | partial | poor | ocr
    needs_ocr: bool
    pdf_metadata: dict = field(default_factory=dict)
    first_page_spans: list[tuple[float, str]] = field(default_factory=list)  # (font size, text)


# --------------------------------------------------------------------------- validation


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sanitize_filename(name: str, default: str = "document.pdf") -> str:
    name = Path(name or "").name  # strip any directory components (path traversal)
    name = re.sub(r"[^\w.\- ()]+", "_", name, flags=re.UNICODE).strip(" ._")
    return (name or default)[:150]


def validate_pdf_bytes(data: bytes, max_mb: int) -> pymupdf.Document:
    """Validate and open a PDF. Raises IngestError with a friendly message."""
    if not data:
        raise IngestError("The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise IngestError(f"The file is larger than the configured limit of {max_mb} MB (Settings → Ingestion).")
    if not data[:1024].lstrip().startswith(b"%PDF-") and b"%PDF-" not in data[:1024]:
        raise IngestError("This does not look like a PDF file (missing %PDF header).")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # corrupt / unreadable
        raise IngestError(f"The PDF could not be opened; it may be corrupt ({type(e).__name__}).") from e
    if doc.needs_pass or doc.is_encrypted:
        doc.close()
        raise IngestError("The PDF is password-protected. Remove the password in a PDF tool and upload it again.")
    if doc.page_count == 0:
        doc.close()
        raise IngestError("The PDF has no pages.")
    return doc


# --------------------------------------------------------------------------- extraction


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _clean_text(t: str) -> str:
    t = t.replace("\x00", "")
    t = re.sub(r"-\n(?=[a-z])", "", t)  # de-hyphenate line-break hyphenation
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def extract_pages(doc: pymupdf.Document, ocr: bool = False, ocr_language: str = "eng") -> ExtractionResult:
    pages: list[PageText] = []
    for i, page in enumerate(doc):
        text = _clean_text(page.get_text("text", sort=True) or "")
        has_images = bool(page.get_images(full=False))
        pt = PageText(page_number=i + 1, text=text, has_images=has_images)
        if pt.char_count < MIN_CHARS_PER_PAGE:
            pt.status = "empty"
            if ocr and tesseract_available():
                try:
                    tp = page.get_textpage_ocr(language=ocr_language, dpi=300, full=True)
                    ocr_text = _clean_text(page.get_text("text", textpage=tp, sort=True) or "")
                    if len(ocr_text) >= MIN_CHARS_PER_PAGE:
                        pt.text, pt.is_ocr, pt.status = ocr_text, True, "ocr"
                    else:
                        pt.status = "ocr_failed"
                except Exception:
                    pt.status = "ocr_failed"
        pages.append(pt)

    n = len(pages)
    empty = sum(1 for p in pages if p.status in ("empty", "ocr_failed"))
    ocrd = sum(1 for p in pages if p.is_ocr)
    if empty == n:
        quality = "poor"
    elif ocrd:
        quality = "ocr"
    elif empty / n > 0.25:
        quality = "partial"
    else:
        quality = "good"
    needs_ocr = empty / n > 0.5

    spans: list[tuple[float, str]] = []
    try:
        d = doc[0].get_text("dict")
        for b in d.get("blocks", []):
            for line in b.get("lines", []):
                txt = " ".join(s.get("text", "") for s in line.get("spans", [])).strip()
                size = max((s.get("size", 0) for s in line.get("spans", [])), default=0)
                if txt:
                    spans.append((float(size), txt))
    except Exception:
        pass

    return ExtractionResult(
        pages=pages, quality=quality, needs_ocr=needs_ocr, pdf_metadata=dict(doc.metadata or {}), first_page_spans=spans
    )


# --------------------------------------------------------------------------- sections

SECTION_NAMES = [
    "abstract",
    "introduction",
    "background",
    "related work",
    "related works",
    "literature review",
    "preliminaries",
    "methodology",
    "methods",
    "method",
    "materials and methods",
    "proposed method",
    "proposed approach",
    "approach",
    "system overview",
    "dataset",
    "datasets",
    "data",
    "experimental setup",
    "experiments",
    "experiment",
    "experimental results",
    "evaluation",
    "results",
    "results and discussion",
    "discussion",
    "limitations",
    "limitations and future work",
    "conclusion",
    "conclusions",
    "conclusion and future work",
    "future work",
    "acknowledgments",
    "acknowledgements",
    "references",
    "bibliography",
    "appendix",
]
_NUM = r"(?:(?:\d+(?:\.\d+)*|[IVXLC]+|[A-Z])[.)]?\s+)?"
_HEADING_RE = re.compile(r"^\s*" + _NUM + r"(" + "|".join(re.escape(s) for s in sorted(SECTION_NAMES, key=len, reverse=True)) + r")\s*[:.]?\s*$", re.IGNORECASE)
_NUMBERED_HEADING_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\.?\s+([A-Z][A-Za-z][A-Za-z \-&:,]{2,60})$")


def detect_heading(line: str) -> str | None:
    """Return a normalized section name if the line looks like a heading."""
    s = line.strip()
    if not s or len(s) > 80:
        return None
    m = _HEADING_RE.match(s)
    if m:
        return m.group(1).strip().title()
    m = _NUMBERED_HEADING_RE.match(s)
    if m and not s.endswith(".") and len(s.split()) <= 8:
        return m.group(2).strip().title()
    return None


def is_references_section(name: str) -> bool:
    return (name or "").strip().lower() in ("references", "bibliography")


# --------------------------------------------------------------------------- metadata

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>,;]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
ARXIV_RE = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5})(v\d+)?", re.IGNORECASE)
_TITLE_BAD = re.compile(r"^(arxiv|preprint|journal|proceedings|vol\.|volume|doi|http|www\.|copyright|©|received|accepted|published)", re.I)


def _clean_doi(d: str) -> str:
    return d.rstrip(".)]}").lower()


def extract_metadata(ex: ExtractionResult) -> tuple[dict, dict]:
    """Return (candidate metadata, per-field provenance). Missing fields stay empty.

    Heuristics are deliberately conservative: DOIs are searched only before the
    references section and only on the first two pages; the title is never just
    "the first line".
    """
    meta: dict = {"title": "", "authors": [], "abstract": "", "publication_year": None, "doi": "", "venue": "", "keywords": []}
    src: dict = {}
    pm = ex.pdf_metadata or {}

    # Text of the first two pages, cut at a references heading.
    head_lines: list[str] = []
    for p in ex.pages[:2]:
        for line in p.text.splitlines():
            if is_references_section(detect_heading(line) or ""):
                break
            head_lines.append(line)
    head = "\n".join(head_lines)

    # DOI
    m = DOI_RE.search(head)
    if m:
        meta["doi"], src["doi"] = _clean_doi(m.group(1)), "first pages (regex)"
    elif pm.get("subject") and DOI_RE.search(pm["subject"]):
        meta["doi"], src["doi"] = _clean_doi(DOI_RE.search(pm["subject"]).group(1)), "PDF metadata"

    # Title: PDF metadata if plausible, else largest-font lines on page 1.
    pm_title = (pm.get("title") or "").strip()
    if 10 <= len(pm_title) <= 300 and not re.search(r"\.(docx?|pdf|tex|dvi)$|^untitled|^microsoft word", pm_title, re.I):
        meta["title"], src["title"] = pm_title, "PDF metadata"
    elif ex.first_page_spans:
        cands = [(sz, t) for sz, t in ex.first_page_spans if len(t) >= 4 and not _TITLE_BAD.match(t) and not DOI_RE.search(t)]
        if cands:
            top = max(sz for sz, _ in cands)
            if top > 0:
                lines = [t for sz, t in cands if abs(sz - top) < 0.6][:3]
                title = " ".join(lines).strip()
                if 10 <= len(title) <= 300:
                    meta["title"], src["title"] = title, "page 1 largest font (verify)"

    # Authors: PDF metadata only (layout-based author detection is unreliable).
    if pm.get("author"):
        authors = [a.strip() for a in re.split(r";|,\s(?=[A-Z][a-z]+\s[A-Z])| and ", pm["author"]) if a.strip()]
        if authors:
            meta["authors"], src["authors"] = authors, "PDF metadata"

    # Abstract: text after an "Abstract" heading up to the next heading.
    lines = head.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if re.match(r"^\s*abstract\b", s, re.I):
            rest = re.sub(r"^\s*abstract\s*[-—:.]?\s*", "", s, flags=re.I)
            buf = [rest] if rest else []
            for nxt in lines[i + 1 :]:
                if detect_heading(nxt) or re.match(r"^\s*(keywords|index terms)\b", nxt, re.I):
                    break
                buf.append(nxt.strip())
                if sum(len(b) for b in buf) > 2500:
                    break
            abstract = " ".join(b for b in buf if b).strip()
            if len(abstract) > 80:
                meta["abstract"], src["abstract"] = abstract, "first pages (after 'Abstract')"
            break

    # Keywords
    km = re.search(r"(?:keywords|index terms)\s*[-—:.]\s*(.+)", head, re.I)
    if km:
        kws = [k.strip(" .") for k in re.split(r"[;,·•]", km.group(1)) if 1 < len(k.strip()) < 60]
        if kws:
            meta["keywords"], src["keywords"] = kws[:12], "first pages ('Keywords')"

    # Year: PDF creation date is unreliable (it is the file date). Prefer arXiv id or
    # a year near a copyright/conference line on page 1; otherwise leave empty.
    am = ARXIV_RE.search(head)
    if am:
        yy = int(am.group(1)[:2])
        meta["publication_year"], src["publication_year"] = 2000 + yy, "arXiv identifier"
    else:
        for line in head_lines[:60]:
            if re.search(r"©|copyright|proceedings|conference|journal|published|accepted", line, re.I):
                ym = YEAR_RE.search(line)
                if ym:
                    meta["publication_year"], src["publication_year"] = int(ym.group(1)), "page 1 (verify)"
                    break
    return meta, src
