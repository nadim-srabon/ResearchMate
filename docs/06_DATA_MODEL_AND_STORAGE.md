# 06 — Data Model and Storage

## 1. Storage principles

- Original PDFs are immutable.
- Generated artifacts are stored separately.
- SQLite stores structured metadata and workflow history.
- ChromaDB stores embeddings and chunk metadata.
- Every chunk must map back to a paper and page.
- Backups must include both relational data and vector data, or provide a rebuild-from-original-PDF option.

## 2. Suggested SQLite entities

### projects
- `id` — primary key.
- `name`.
- `description`.
- `research_question`.
- `created_at`.
- `updated_at`.
- `archived`.

### papers
- `id` — primary key.
- `project_id` — foreign key, nullable if unassigned.
- `file_name`.
- `stored_file_path`.
- `file_hash`.
- `title`.
- `authors_json`.
- `abstract`.
- `publication_year`.
- `venue`.
- `doi`.
- `keywords_json`.
- `source_type` — user upload or academic discovery.
- `full_text_available`.
- `processing_status`.
- `created_at`.
- `updated_at`.

### paper_pages
- `id`.
- `paper_id`.
- `page_number`.
- `extracted_text`.
- `extraction_status`.

### chunks
- `id`.
- `paper_id`.
- `page_start`.
- `page_end`.
- `section_name`.
- `chunk_text`.
- `chunk_index`.
- `embedding_model`.
- `vector_id`.

The actual vectors may live in ChromaDB; this table can retain references and indexing metadata.

### tags
- `id`.
- `name`.

### paper_tags
- `paper_id`.
- `tag_id`.

### notes
- `id`.
- `paper_id` or `project_id`.
- `content`.
- `created_at`.
- `updated_at`.

### chat_sessions
- `id`.
- `project_id`.
- `title`.
- `created_at`.

### chat_messages
- `id`.
- `session_id`.
- `role`.
- `content`.
- `created_at`.

### citations
- `id`.
- `message_id` or `report_id`.
- `paper_id`.
- `page_number`.
- `chunk_id`.
- `quoted_evidence`.

### reports
- `id`.
- `project_id`.
- `report_type`.
- `file_path`.
- `created_at`.
- `model_name`.
- `prompt_version`.

## 3. File layout

```text
researchmate-data/
├── database/
│   └── researchmate.sqlite
├── papers/
│   └── <paper-id>/
│       └── original.pdf
├── vector_store/
├── generated_reports/
│   └── <project-id>/
├── exports/
├── backups/
└── logs/
```

Keep application source code separate from user data. Allow the user to choose a data directory.

## 4. Referential integrity

- Use SQLite foreign keys.
- Deleting a project should require a clear choice: archive, detach papers, or delete project and its records.
- Deleting a paper must remove its vectors, chunks, page text, tags, and citations according to a documented policy.
- Never delete an original PDF as a side effect of re-indexing.
- Use transactions for related database changes.

## 5. Duplicate detection

Use:
1. DOI match when present.
2. SHA-256 file hash.
3. Optional title/author similarity as a warning, not automatic deletion.

Let the user decide whether a likely duplicate should be skipped or imported as a separate version.

## 6. Database migrations

Use a migration strategy or versioned schema. Do not silently destroy or recreate the database when schema changes.
