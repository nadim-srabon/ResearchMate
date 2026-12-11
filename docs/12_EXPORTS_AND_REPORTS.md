# 12 — Exports and Reports

## 1. Supported formats

| Artifact | Format |
|---|---|
| Paper metadata | CSV |
| Paper comparison | XLSX, CSV |
| Literature review draft | DOCX, PDF, Markdown |
| Manuscript reviewer report | DOCX, PDF |
| Research notes | Markdown |
| References | BibTeX |
| Chat transcript | Markdown, PDF |
| Project backup manifest | JSON |

## 2. Citation preservation

Every generated report should preserve:
- Paper title.
- Author/year when available.
- DOI or stable URL when available.
- Page number for uploaded PDFs.
- Source excerpt or evidence ID in an appendix where useful.

Do not generate fake DOI values or URLs.

## 3. DOCX requirements

- Use professional academic formatting.
- Include title and generation date.
- Use headings and tables consistently.
- Keep references readable.
- Avoid claiming that the draft is publication-ready.
- Include a note that AI-generated content requires author verification.

## 4. PDF requirements

- Ensure text is selectable where possible.
- Use readable fonts and margins.
- Avoid clipped tables.
- Include page numbers for long reports.
- Include source/evidence appendix.

## 5. XLSX requirements

- Freeze header rows.
- Use clear column names.
- Preserve numeric values and units.
- Include source paper and page columns.
- Mark missing or uncertain values explicitly.

## 6. Export workflow

1. User previews the report.
2. User selects format.
3. Generate to the local reports directory.
4. Verify the output exists and is readable.
5. Show the exact file location and a download/open action in the UI.
