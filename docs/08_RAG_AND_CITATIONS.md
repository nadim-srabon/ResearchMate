# 08 — RAG and Citation Reliability

## 1. Purpose

The RAG system must answer questions using evidence retrieved from the user's selected papers. It must not behave as though it has read documents that were not selected or indexed.

## 2. Indexing

For each chunk, store metadata such as:
- `paper_id`.
- `paper_title`.
- `authors`.
- `year`.
- `doi`.
- `page_start`.
- `page_end`.
- `section_name`.
- `chunk_id`.
- `source_file`.
- `embedding_model_version`.

Use a stable vector ID that maps back to the relational database.

## 3. Query flow

```text
User question
  -> determine selected project/papers
  -> embed query locally
  -> retrieve candidate chunks
  -> apply project/paper filters
  -> rank and deduplicate
  -> build evidence context
  -> prompt local LLM
  -> parse answer and citations
  -> validate citation IDs
  -> display answer + evidence
```

## 4. Retrieval behavior

- Filter by selected project and selected papers.
- Retrieve a configurable number of chunks.
- Do not retrieve from unrelated projects unless explicitly requested.
- Deduplicate overlapping chunks.
- Consider a hybrid keyword + vector approach later.
- Optional reranking may be added if it runs locally and is free.
- Show retrieved sources so users can inspect what the model received.

## 5. Answer format

A useful response structure:

1. Direct answer.
2. Explanation or synthesis.
3. Evidence list.
4. Limitations or missing information.

Each evidence item should show:
- Paper title.
- Author/year if available.
- PDF page number.
- Section heading if available.
- Short supporting excerpt.
- Button/link to open the source page.

## 6. Citation validation

Do not allow the LLM to invent arbitrary citation labels.

Recommended method:
1. Assign each retrieved chunk a temporary evidence ID, e.g. `E1`, `E2`.
2. Provide the model only those evidence IDs.
3. Ask it to attach IDs to claims.
4. Parse the response.
5. Reject or flag any ID not in the retrieved evidence set.
6. Map each valid ID to paper ID and page number in the database.
7. Display the source excerpt.

If the model gives an unsupported citation ID, do not silently accept it.

## 7. Evidence sufficiency

The model should be instructed:
- Use only supplied evidence for claims about the selected papers.
- Say “I could not find this in the selected papers” when evidence is absent.
- Distinguish direct statements from synthesis.
- Do not infer exact accuracy values, dataset sizes, or model configurations.
- Do not fill gaps using general model knowledge without clearly labeling it as external background.

## 8. Numerical facts

For values such as accuracy, F1, dataset size, and sample count:
- Prefer deterministic extraction and structured verification.
- Preserve units and evaluation context.
- Distinguish validation, test, and training metrics.
- Do not compare metrics across different datasets or protocols as though they are directly equivalent.
- If a table is poorly extracted, flag manual verification.

## 9. Citation quality testing

Create test questions with known answers and page locations. Evaluate:
- Whether the correct paper is retrieved.
- Whether the correct page is retrieved.
- Whether the evidence supports the claim.
- Whether the model abstains when the answer is absent.
- Whether citation mapping remains correct after re-indexing.

## 10. Important limitation

A page-level citation indicates where extracted evidence was found. It does not automatically prove that the model's interpretation is correct. Users must verify important claims against the original PDF.
