# 04 — Product Requirements

## Module 1: Dashboard

Display:
- Total papers.
- Total projects.
- Recently added papers.
- Recent activity.
- Recent reports.
- Shortcuts to common actions.

Requirements:
- Counts must come from the database, not hard-coded sample values.
- Empty states should guide the user to create a project or upload a paper.
- Display indexing status where relevant.

## Module 2: Research projects

Users can:
- Create, rename, archive, and delete projects.
- Add a description and research question.
- Assign papers to projects.
- Add project-level tags.
- View project-specific statistics.

Deletion must require confirmation and must clearly explain what files and records will be affected.

## Module 3: Paper library

Users can:
- Upload one or multiple PDFs.
- View title, authors, year, DOI, abstract, keywords, and file name.
- Edit incorrect metadata.
- Add tags and notes.
- Search and filter.
- Detect duplicates using DOI where available and file hash as a fallback.
- View original PDF.
- Reprocess a paper if extraction or indexing fails.

A duplicate upload must not silently overwrite an existing paper.

## Module 4: Research chat

Users can:
- Select a project or individual papers.
- Ask natural-language questions.
- View answers with citations.
- Expand source excerpts.
- Open the cited page in the original PDF where feasible.
- See which sources were searched.
- Ask follow-up questions while preserving project scope.

The answer must distinguish:
- Directly stated facts.
- Reasonable synthesis across sources.
- Missing or ambiguous evidence.

## Module 5: Paper comparison

Support selection of 2–20 papers, subject to hardware and context limits.

Comparison fields:
- Objective/problem.
- Research question.
- Methodology.
- Dataset.
- Model/architecture.
- Input modality.
- Evaluation metrics.
- Reported results.
- Limitations.
- Future work.

Every cell should support one of:
- Extracted value with source page.
- Not reported.
- Not found in extracted text.
- Needs manual verification.

Never fill missing cells by guessing.

## Module 6: Literature review

Inputs:
- Research topic.
- Selected papers.
- Desired section or outline.
- Optional target word count.
- Citation style preference.

Outputs:
- Outline.
- Thematic grouping.
- Draft paragraphs.
- Citation references.
- Evidence list.

The user must be able to inspect the evidence behind every paragraph. Do not fabricate references or claims.

## Module 7: Research gap analyzer

Analyze only the selected collection unless external discovery is explicitly enabled.

Identify:
- Repeated limitations.
- Underrepresented themes in the collection.
- Differences in datasets and evaluation.
- Conflicting results.
- Future-work suggestions.

Label output as **candidate gaps within the analyzed corpus**. Never claim global novelty or guarantee that a gap is new.

## Module 8: Manuscript reviewer

Accept PDF and DOCX. Review:
- Abstract and introduction.
- Problem statement and contribution.
- Related work.
- Methodology and reproducibility.
- Dataset and experimental design.
- Metrics and results.
- Discussion and limitations.
- Tables and figures.
- Citation/reference consistency.
- Language and structure.

Report:
- Major issues.
- Minor issues.
- Strengths.
- Actionable recommendations.
- Questions for the authors.
- Evidence/page references where possible.

Do not claim to run a real plagiarism database check. Do not predict acceptance as fact.

## Module 9: Academic discovery

Search scholarly metadata sources and show:
- Title.
- Authors.
- Year.
- DOI.
- Venue/source if available.
- Abstract if available.
- Open-access URL if verified.
- Source provider.
- Retrieval date.

Import metadata separately from full text. A record with an abstract is not equivalent to a full-text paper.

## Module 10: Reports and exports

Allow users to export:
- Paper metadata CSV.
- Comparison XLSX/CSV.
- Literature review DOCX.
- Reviewer report DOCX/PDF.
- Research notes Markdown.
- BibTeX references.

All exports must include provenance and citations where applicable.
