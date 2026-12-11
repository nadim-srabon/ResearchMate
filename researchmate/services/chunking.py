"""Section-aware, page-aware chunking.

Every word carries its page number, so a chunk's page range is computed from
the words it actually contains (never inferred from chunk order). Chunks never
cross a section boundary. Short sections (e.g. a lone heading) are merged
forward so we do not create heading-only chunks.
"""

from __future__ import annotations

from dataclasses import dataclass

from .pdf_ingest import detect_heading, is_references_section

MIN_SEGMENT_WORDS = 30
MIN_PAGE_PIECE_WORDS = 40  # smaller page tails may span a page boundary


@dataclass
class Chunk:
    chunk_index: int
    page_start: int
    page_end: int
    section_name: str
    text: str
    is_references: bool
    is_ocr: bool = False


@dataclass
class _Word:
    w: str
    page: int
    newline: bool  # word ends a line (used to keep line structure for tables)


def _segments(pages: list[tuple[int, str]]) -> list[tuple[str, list[_Word]]]:
    """Split the document into (section_name, words) segments."""
    segs: list[tuple[str, list[_Word]]] = []
    section = "Front matter"
    cur: list[_Word] = []
    for page_no, text in pages:
        for line in text.splitlines():
            heading = detect_heading(line)
            if heading:
                if cur:
                    segs.append((section, cur))
                section, cur = heading, []
            toks = line.split()
            for j, t in enumerate(toks):
                cur.append(_Word(t, page_no, j == len(toks) - 1))
    if cur:
        segs.append((section, cur))

    # merge too-short segments forward (keep the name of the bigger part)
    merged: list[tuple[str, list[_Word]]] = []
    carry: tuple[str, list[_Word]] | None = None
    for name, words in segs:
        if carry:
            cname, cwords = carry
            words = cwords + words
            name = name if len(words) - len(cwords) >= len(cwords) else cname
            carry = None
        if len(words) < MIN_SEGMENT_WORDS:
            carry = (name, words)
            continue
        merged.append((name, words))
    if carry:
        if merged and not is_references_section(carry[0]):
            n, w = merged[-1]
            merged[-1] = (n, w + carry[1])
        else:
            merged.append(carry)
    return merged


def _join(words: list[_Word]) -> str:
    out = []
    for w in words:
        out.append(w.w + ("\n" if w.newline else " "))
    return "".join(out).strip()


def chunk_pages(
    pages: list[tuple[int, str]],
    chunk_words: int = 180,
    overlap_words: int = 40,
    ocr_pages: set[int] | None = None,
) -> list[Chunk]:
    if chunk_words < 20:
        raise ValueError("chunk_words must be >= 20")
    overlap_words = max(0, min(overlap_words, chunk_words // 2))
    ocr_pages = ocr_pages or set()
    chunks: list[Chunk] = []
    for section, words in _segments(pages):
        start = 0
        n = len(words)
        while start < n:
            end = min(start + chunk_words, n)
            page_cut = False
            # Prefer page boundaries: keeps citations to a single page where possible.
            for k in range(start + 1, end):
                if words[k].page != words[k - 1].page:
                    if k - start >= MIN_PAGE_PIECE_WORDS and n - k >= MIN_PAGE_PIECE_WORDS:
                        end, page_cut = k, True
                    break
            if end < n and not page_cut:
                # prefer to cut at a sentence end within the last 30 words
                for k in range(end, max(start + chunk_words // 2, end - 30), -1):
                    if words[k - 1].w.endswith((".", "?", "!")):
                        end = k
                        break
            piece = words[start:end]
            pages_in = [w.page for w in piece]
            chunks.append(
                Chunk(
                    chunk_index=len(chunks),
                    page_start=min(pages_in),
                    page_end=max(pages_in),
                    section_name=section,
                    text=_join(piece),
                    is_references=is_references_section(section),
                    is_ocr=any(p in ocr_pages for p in set(pages_in)),
                )
            )
            if end >= n:
                break
            # no overlap across a page cut (overlap would re-create a page-spanning chunk)
            start = end if page_cut else max(end - overlap_words, start + 1)
    return chunks
