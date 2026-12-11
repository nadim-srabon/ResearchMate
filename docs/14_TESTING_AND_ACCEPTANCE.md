# 14 — Testing and Acceptance Criteria

## 1. Test categories

### Unit tests
- File validation.
- Hash generation.
- Metadata parsing.
- Page extraction.
- Chunk splitting.
- Citation mapping.
- Export formatting.

### Integration tests
- PDF to database pipeline.
- PDF to ChromaDB indexing.
- Query to retrieval.
- Retrieval to local LLM.
- Answer citation validation.
- Delete/re-index lifecycle.

### UI tests
- Navigation.
- Empty states.
- Upload feedback.
- Error messages.
- Disabled actions.
- Destructive-action confirmation.

## 2. Essential test corpus

Start with five research PDFs from one research topic. Include:
- At least one text-based PDF.
- At least one paper with tables.
- If possible, one scanned/image-heavy PDF.
- Papers with different publication layouts.
- A paper whose answer to a test question is absent from the text.

Use papers you are legally allowed to store and process.

## 3. Known-answer test set

Create a small JSON/CSV file of questions with:
- Expected paper.
- Expected page.
- Expected evidence phrase or concept.
- Whether the answer should be “not found”.

Examples:
- “Which dataset does Paper A use?”
- “What metric is reported in Paper B?”
- “Does Paper C report inference time?”
- “Which paper discusses signer-independent recognition?”
- “What is the exact learning rate in Paper D?” where the answer is intentionally absent.

## 4. Acceptance criteria for MVP

The MVP is accepted only when:
- User can create and reopen projects.
- User can upload and view PDFs.
- Duplicate detection works without deleting files.
- Extracted text preserves page references.
- Local embeddings are generated.
- ChromaDB retrieval respects project scope.
- Ollama answers using retrieved evidence.
- Every citation maps to a real paper/page/chunk.
- Invalid citation IDs are rejected or flagged.
- Missing answers produce an explicit abstention.
- The application works offline after setup.
- Errors are visible and recoverable.
- No paid service is required.

## 5. Quality evaluation

Measure:
- Retrieval relevance on the known-answer set.
- Correct paper retrieval.
- Correct page retrieval.
- Citation validity.
- Unsupported-claim rate.
- Abstention behavior.
- Processing time and memory use.

Do not claim “100% accurate” based on a tiny test set. Record limitations and improve iteratively.

## 6. Regression testing

After changing chunking, embeddings, prompts, model, or retrieval logic:
- Re-run known-answer tests.
- Check citation mappings.
- Verify old indexed papers.
- Confirm no data loss.
