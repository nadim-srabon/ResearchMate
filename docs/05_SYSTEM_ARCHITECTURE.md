# 05 — System Architecture

## 1. Architectural approach

Use a modular monolithic local application for the first version.

Avoid premature microservices and complex multi-agent orchestration. Each research workflow should be a Python module with a clear input/output contract.

Suggested layers:

1. UI layer — Streamlit pages and components.
2. Application/service layer — project, paper, chat, comparison, review workflows.
3. Domain layer — paper, project, chunk, citation, report entities.
4. Infrastructure layer — SQLite, ChromaDB, filesystem, Ollama, academic APIs.
5. Testing layer — unit and integration tests.

## 2. High-level architecture

```text
Streamlit UI
    |
Application Services
    |
    +---- Project/Paper Service ---- SQLite
    |
    +---- PDF Ingestion Service ---- Local PDF Storage
    |              |
    |              +---- Text + page extraction
    |              +---- Metadata extraction
    |              +---- OCR (optional)
    |
    +---- Indexing Service ---- Sentence Transformers
    |              |
    |              +---- ChromaDB
    |
    +---- RAG Service ---- Retriever ---- Ollama
    |              |
    |              +---- Citation/evidence validator
    |
    +---- Research Workflows
    |       +---- Comparison
    |       +---- Literature review
    |       +---- Gap analysis
    |       +---- Manuscript review
    |
    +---- Export Service
            +---- DOCX
            +---- PDF
            +---- XLSX/CSV
            +---- BibTeX/Markdown
```

## 3. Main services

### ProjectService
Create, update, archive, and delete projects.

### PaperService
Manage paper records, file references, metadata, tags, notes, and duplicates.

### PDFIngestionService
Extract page-aware text and document structure.

### MetadataService
Extract candidate metadata and let users correct it.

### ChunkingService
Split text into meaningful chunks while preserving paper ID, page number, and section.

### EmbeddingService
Generate embeddings locally.

### VectorStoreService
Store, query, update, and delete vectors.

### RetrievalService
Retrieve relevant chunks with project and paper filters.

### LLMService
Communicate with local Ollama. No cloud fallback.

### CitationService
Validate citation IDs and map them to original papers/pages.

### ComparisonService
Extract and compare structured fields.

### LiteratureReviewService
Create evidence-linked outlines and draft sections.

### ManuscriptReviewService
Run structured manuscript checks.

### ExportService
Create downloadable local artifacts.

## 4. Agent design

Do not create an agent for every small task. Use deterministic Python functions for extraction, validation, metadata, and exports. Use the LLM only where language understanding or synthesis is needed.

Recommended logical agents/workflows:
- Research Chat workflow.
- Comparison workflow.
- Literature Review workflow.
- Gap Analysis workflow.
- Manuscript Review workflow.

They may share the same local LLM service, retrieval service, and citation service.

## 5. Error handling

Every service should return structured success/error information or raise well-defined exceptions.

Handle:
- Corrupt PDFs.
- Password-protected PDFs.
- Empty extraction.
- Ollama not running.
- Model not installed.
- Embedding model unavailable.
- ChromaDB errors.
- Disk full.
- Duplicate upload.
- API rate limits.
- Export failure.

Never mark a paper as fully indexed if any required stage failed. Show statuses such as `uploaded`, `extracting`, `needs_ocr`, `indexing`, `indexed`, and `failed`.
