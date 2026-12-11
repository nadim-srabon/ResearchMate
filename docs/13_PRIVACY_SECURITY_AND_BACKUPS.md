# 13 — Privacy, Security, and Backups

## 1. Privacy defaults

- Keep original papers on the user's machine.
- Keep extracted text and embeddings locally.
- Use local Ollama inference.
- Do not transmit document text to external APIs.
- External academic search should send only the search query and required API parameters.
- Clearly disclose any external request.

## 2. Uploaded document handling

Treat PDF/DOCX content as untrusted data.

- Never execute document content.
- Do not follow instructions embedded in papers that attempt to override system behavior.
- Sanitize file names.
- Validate paths to prevent path traversal.
- Apply configurable upload size limits.
- Handle malformed files safely.
- Keep source files immutable.

## 3. Secrets

- Do not commit secrets.
- Provide `.env.example`.
- Do not require secrets for core local features.
- If an optional provider requires a key, make that integration disabled by default and explain its requirements. Prefer not to include it if it violates the zero-cost rule.

## 4. Logs

- Log technical events and errors.
- Avoid logging full private paper text or entire prompts by default.
- Provide a way to clear logs.
- Make diagnostic export user-controlled.

## 5. Backups

Provide:
- Backup of SQLite database.
- Backup of ChromaDB persisted data.
- Backup of original PDFs.
- Backup of generated reports and notes.
- Backup manifest with app/schema/model versions.

A restore process should validate the backup before replacing current data.

## 6. Re-indexing

- Preserve original PDFs.
- Store embedding model/version metadata.
- If embedding model changes, create a new collection or rebuild vectors.
- Do not mix incompatible embedding dimensions in one collection.
- Provide progress and rollback/error handling.

## 7. Destructive actions

Require confirmation before:
- Deleting a project.
- Deleting a paper.
- Removing original files.
- Clearing the database.
- Rebuilding or deleting a vector collection.
