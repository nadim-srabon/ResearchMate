# 15 — Implementation Roadmap

## Phase 0 — Environment inspection

Tasks:
- Inspect OS, Python, RAM, CPU, GPU, disk space.
- Check Ollama availability.
- Confirm model can run locally.
- Create virtual environment.
- Verify package compatibility.

Deliverable: `ENVIRONMENT_REPORT.md` and a working local model test.

Exit criteria: A small prompt can be sent to Ollama and answered locally.

## Phase 1 — Project foundation

Tasks:
- Create modular folder structure.
- Add configuration.
- Initialize SQLite.
- Build Streamlit navigation.
- Create dashboard and empty states.
- Add logging and error handling.

Deliverable: Application launches and creates a local database.

## Phase 2 — Paper library

Tasks:
- Project CRUD.
- PDF upload.
- File validation and hashing.
- Duplicate warning.
- Local storage.
- Metadata editing.
- PDF viewing/opening.

Deliverable: User can manage papers and projects.

## Phase 3 — PDF processing

Tasks:
- Page-wise extraction with PyMuPDF.
- Extraction quality detection.
- Optional OCR path.
- Metadata extraction.
- Section detection.
- Page-aware chunking.

Deliverable: User can inspect extracted text and pages.

## Phase 4 — Local RAG

Tasks:
- Local embedding model.
- ChromaDB persistence.
- Indexing service.
- Project-filtered retrieval.
- Ollama integration.
- Research chat UI.

Deliverable: User can ask questions across selected papers.

## Phase 5 — Citation reliability

Tasks:
- Evidence IDs.
- Citation parser.
- Citation validator.
- Source excerpt display.
- Page open/navigation.
- Abstention behavior.

Deliverable: Every displayed citation maps to a real indexed source.

**Do not move to advanced agents until this phase passes.**

## Phase 6 — Paper comparison

Tasks:
- Structured field extraction.
- Evidence-linked comparison table.
- Missing/ambiguous value labels.
- CSV/XLSX export.

Deliverable: Compare a small selected set of papers.

## Phase 7 — Literature review

Tasks:
- Topic input.
- Paper selection.
- Thematic grouping.
- Outline generation.
- Section-by-section drafting.
- Claim-level citations.
- DOCX/Markdown export.

Deliverable: Evidence-linked review draft.

## Phase 8 — Manuscript reviewer

Tasks:
- PDF/DOCX ingestion.
- Structured review prompts.
- Major/minor issue grouping.
- Page/section references.
- Revision checklist.
- DOCX/PDF export.

Deliverable: Reviewer-style report.

## Phase 9 — Research gap analysis

Tasks:
- Corpus-level theme analysis.
- Repeated limitation extraction.
- Dataset/methodology coverage analysis.
- Conflicting finding detection.
- Evidence-linked candidate gaps.

Deliverable: Candidate research-gap report with clear scope limitations.

## Phase 10 — Academic discovery

Tasks:
- OpenAlex connector.
- Crossref connector.
- arXiv connector.
- Optional Semantic Scholar connector after checking current free access.
- Search UI.
- Metadata import.
- Open-access full-text retrieval where permitted.

Deliverable: Online scholarly discovery that remains optional.

## Phase 11 — Exports and polish

Tasks:
- Report templates.
- Backup/restore.
- Settings.
- Performance improvements.
- Error handling.
- Documentation.
- Full regression tests.

Deliverable: Stable local release.

## Development discipline

At the end of each phase:
1. Run tests.
2. Demonstrate the feature.
3. Update README and docs.
4. List known limitations.
5. Commit the working state to Git.
6. Do not proceed with unresolved critical data-loss or citation bugs.

## Priority order

Reliability > source traceability > usability > advanced features > visual polish.
