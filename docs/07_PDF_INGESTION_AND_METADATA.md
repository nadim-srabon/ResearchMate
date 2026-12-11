# 07 — PDF Ingestion and Metadata

## 1. Ingestion pipeline

```text
PDF upload
  -> validate file
  -> calculate SHA-256
  -> detect duplicate
  -> save original PDF
  -> extract page text
  -> detect extraction quality
  -> OCR if user enables it and extraction is poor
  -> extract candidate metadata
  -> user reviews/corrects metadata
  -> create chunks
  -> embed chunks
  -> index in ChromaDB
  -> mark paper indexed
```

## 2. PDF validation

Check:
- File extension and MIME/content signature where feasible.
- File size limit configurable by user.
- Whether the PDF opens.
- Whether it is encrypted/password protected.
- Whether pages exist.
- Whether extraction produces meaningful text.

Do not execute embedded scripts or trust document content as instructions.

## 3. Page preservation

This is mandatory.

For each page:
- Store one-based PDF page number for user-facing references.
- Extract text separately by page.
- Preserve page boundaries during chunking.
- If a chunk spans pages, store both start and end page.
- Never infer page numbers from chunk order alone.

The UI must make it possible to inspect the original page.

## 4. OCR

Use Tesseract only when needed for scanned PDFs or image-only pages.

Requirements:
- OCR must be optional and clearly indicated.
- Preserve the original PDF.
- Record which pages were OCR processed.
- Mark OCR-derived text as lower confidence.
- Allow the user to rerun OCR if language packs or settings change.

## 5. Metadata extraction

Extract candidate:
- Title.
- Authors.
- Abstract.
- Year.
- DOI.
- Venue/journal/conference.
- Keywords.

Possible sources:
- PDF metadata.
- First pages.
- DOI metadata lookup through Crossref/OpenAlex when online search is enabled.

Every field must be editable. Show uncertain or missing values as such.

Do not assume the first large text line is always the title. Do not treat a citation in the references section as the paper's DOI.

## 6. Section detection

Try to detect common headings:
- Abstract.
- Introduction.
- Related Work.
- Literature Review.
- Methodology.
- Methods.
- Experiments.
- Results.
- Discussion.
- Limitations.
- Conclusion.
- Future Work.
- References.

PDF layouts vary. Section detection should be best-effort and must not corrupt extracted text.

## 7. Chunking

Use section-aware, page-aware chunking.

Initial tunable parameters:
- Chunk size: approximately 500–900 tokens.
- Overlap: approximately 80–150 tokens.

These are starting points, not universal constants. Benchmark on actual papers.

Avoid:
- Chunks with only headings.
- Chunks that merge unrelated sections.
- Losing page provenance.
- Splitting tables in a way that makes values meaningless.

For tables, preserve table text and nearby captions where extraction supports it.

## 8. Ingestion status

Display clear states:
- Uploaded.
- Extracting.
- OCR required.
- Metadata review.
- Indexing.
- Indexed.
- Failed.

Show actionable error messages and allow retry.
