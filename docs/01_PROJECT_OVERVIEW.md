# 01 — Project Overview

## 1. Project identity

**Name:** ResearchMate AI  
**Type:** Local-first AI research workspace  
**Primary user:** A university student or independent researcher managing academic papers and manuscripts.  
**Primary objective:** Help users organize papers, ask evidence-grounded questions, compare studies, draft literature-review material, inspect manuscripts, and discover related research.

## 2. Product vision

ResearchMate AI should behave like a research workspace with AI capabilities—not merely a general-purpose chatbot.

The user should be able to:
- Create research projects.
- Upload and organize PDFs.
- Search across their own collection.
- Ask questions with page-level references.
- Compare papers systematically.
- Draft literature-review sections using selected sources.
- Review a manuscript and receive actionable feedback.
- Discover relevant scholarly records through free public sources.
- Export research artifacts in standard formats.

## 3. Core principles

1. **Evidence before fluency:** A less polished answer with valid evidence is better than a fluent unsupported answer.
2. **Local-first privacy:** User documents and local-model prompts should remain on the machine by default.
3. **Transparent uncertainty:** Missing information must be marked as missing, not guessed.
4. **Traceability:** Every extracted claim should be traceable to a paper and page where possible.
5. **Human-in-the-loop:** The system assists research; the user verifies claims and makes academic decisions.
6. **Incremental development:** Build and test the core before adding advanced agent workflows.
7. **Zero paid dependencies:** No paid API or subscription is required for core functionality.

## 4. Target workflows

### Workflow A — Build a paper library
Create a project, upload PDFs, inspect extracted metadata, correct errors, and tag papers.

### Workflow B — Ask questions across papers
Select one paper, several papers, or a whole project. Ask a question and receive an answer with paper title, author/year, page number, and evidence excerpt.

### Workflow C — Compare papers
Select papers and generate a structured comparison of objective, method, dataset, model, metrics, results, limitations, and future work.

### Workflow D — Draft a literature review
Choose a topic and source papers. Generate an outline and evidence-linked draft sections for human editing.

### Workflow E — Review a manuscript
Upload a draft and request structured feedback on clarity, methodology reporting, experiments, results, citations, and writing.

### Workflow F — Discover literature
Search free scholarly metadata services, inspect results, and import metadata or legally accessible full text.

## 5. MVP scope

The first usable release must include:
- Local project management.
- PDF upload and library.
- PDF text extraction with page mapping.
- Metadata editing.
- Local embeddings and vector search.
- RAG chat with source citations.
- Citation/page verification.
- Basic paper comparison.
- Basic export of chat answers and comparison tables.

Do not make the initial release depend on external academic APIs.

## 6. Success criteria

The MVP is successful when:
- A user can create a project and upload five research PDFs.
- Text and page numbers are extracted correctly for ordinary text-based PDFs.
- A user can ask questions across selected papers.
- Answers cite relevant papers and correct source pages.
- The system refuses to invent answers when evidence is absent.
- The user can inspect the cited source excerpt.
- The application works with the network disconnected after required software and models are installed.

## 7. Out of scope for the first release

- Autonomous paper submission.
- Automated email sending.
- Guaranteed novelty detection.
- Plagiarism certification.
- Guaranteed conference acceptance prediction.
- Paywall bypassing.
- Cloud multi-user hosting.
- Training a foundation model from scratch.
