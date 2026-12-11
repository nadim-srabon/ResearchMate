# 09 — Specialized Research Workflows

## A. Paper comparison

### Inputs
- Selected papers.
- Fields to compare.
- Optional research topic.

### Process
1. Retrieve relevant sections from each paper.
2. Search for structured fields such as dataset, model, metrics, results, limitations.
3. Extract candidate values with evidence IDs.
4. Validate evidence IDs.
5. Produce a comparison table.
6. Mark missing values explicitly.
7. Allow user edits and export.

### Output states
- Reported.
- Not reported.
- Not found in extracted text.
- Ambiguous.
- Needs manual verification.

Do not fabricate missing information.

## B. Literature review generator

### Inputs
- Research topic or research question.
- Selected source papers.
- Desired section/outline.
- Optional length and citation style.

### Process
1. Retrieve relevant evidence from selected papers.
2. Group papers by theme/methodology/dataset.
3. Create an outline.
4. Generate one section at a time.
5. Attach citations to claims.
6. Validate citations.
7. Display evidence excerpts.
8. Allow editing and export.

### Quality rules
- Do not generate a citation without a source record.
- Do not claim a paper supports a sentence unless the retrieved passage supports it.
- Avoid one-paragraph-per-paper summaries when thematic synthesis is more appropriate.
- Mark claims requiring human verification.
- Do not copy long passages from copyrighted papers; summarize in original wording.

## C. Research gap analyzer

### Inputs
- Selected research collection.
- Research question.
- Optional external search results.

### Analysis dimensions
- Research themes.
- Methods and model families.
- Datasets and participant/population coverage.
- Evaluation metrics.
- Real-world deployment constraints.
- Repeated author-stated limitations.
- Conflicting findings.
- Future-work suggestions.

### Output
For each candidate gap:
- Gap statement.
- Why it may matter.
- Papers supporting the observation.
- Evidence excerpts/pages.
- Counterexamples or conflicting papers.
- Confidence/coverage note.
- Suggested validation search.

Always phrase findings as gaps or patterns **within the analyzed corpus** unless broader evidence has been gathered. Do not guarantee novelty.

## D. Manuscript reviewer

### Inputs
- Manuscript PDF or DOCX.
- Optional target conference/journal scope and author-provided requirements.
- Optional selected related papers.

### Review sections
1. Summary of contribution.
2. Strengths.
3. Major concerns.
4. Minor concerns.
5. Methodology and reproducibility.
6. Dataset and evaluation.
7. Results and discussion.
8. Related work.
9. Figures/tables.
10. References.
11. Writing and organization.
12. Actionable revision checklist.

### Safety and honesty
- Do not claim to detect plagiarism against the internet.
- Do not guarantee publication acceptance.
- Do not invent missing experiments or references.
- Clearly distinguish observed issues from suggestions.
- Give manuscript page/section references when possible.

## E. Research assistant behavior

The assistant should ask clarifying questions only when required. It should retain selected project scope and make the active source collection visible in the UI.

Example tasks:
- “Summarize the methodology used in these papers.”
- “Compare the datasets in papers 2, 4, and 6.”
- “Which studies report real-time performance?”
- “Create an outline for a literature review on isolated sign language recognition.”
- “Review the experimental design in my manuscript.”
