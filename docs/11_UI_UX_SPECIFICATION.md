# 11 — UI/UX Specification

## 1. Design direction

Build a clean, professional academic workspace. Avoid a cluttered chatbot-only layout.

Use:
- Clear typography.
- Consistent spacing.
- Readable tables.
- Visible processing states.
- Helpful empty states.
- Responsive layout where Streamlit supports it.
- Accessible contrast and labels.

## 2. Main navigation

1. Dashboard
2. Research Projects
3. Paper Library
4. Research Chat
5. Paper Comparison
6. Literature Review
7. Research Gap Analysis
8. Manuscript Reviewer
9. Academic Search
10. Reports & Exports
11. Settings

## 3. Dashboard screen

Show:
- Paper count.
- Project count.
- Recently added papers.
- Recently used projects.
- Recent reports.
- Failed or pending processing tasks.

Do not use fake sample statistics in production.

## 4. Project screen

Show:
- Project title and description.
- Research question.
- Papers in project.
- Tags.
- Recent activity.
- Actions to add papers, open chat, compare papers, or generate a review.

## 5. Paper library screen

Provide:
- Upload control.
- Search box.
- Project filter.
- Year filter.
- Tag filter.
- Processing status.
- Paper list/table.
- Metadata detail panel.
- PDF viewer/open action.
- Edit metadata and notes.

## 6. Research chat screen

Layout:
- Project/paper selector.
- Chat history.
- Question input.
- Answer panel.
- Evidence/citation panel.
- Retrieved sources panel.
- Model status indicator.

The selected scope must remain visible. Users must know which papers the assistant can access for the current question.

## 7. Comparison screen

- Select papers.
- Select comparison fields.
- Run analysis.
- Show comparison table.
- Allow manual correction.
- Open evidence for each value.
- Export.

## 8. Literature review screen

- Topic and research question input.
- Source-paper selector.
- Outline editor.
- Draft section editor.
- Claim-level citation/evidence panel.
- Export controls.

## 9. Manuscript review screen

- Upload manuscript.
- Select review criteria.
- Optional conference scope/requirements input.
- Run review.
- Display categorized findings.
- Show page/section references.
- Export report.

## 10. Settings screen

Allow:
- Select local LLM model.
- Check Ollama connection.
- Select embedding model.
- View model/download status.
- Configure chunking and retrieval.
- Set data directory.
- Manage backups.
- View application version and logs.
- Enable/disable external academic providers.

## 11. Interaction rules

- Do not show buttons that do nothing.
- Disable actions when prerequisites are missing.
- Show progress for long-running work.
- Provide cancel/retry where practical.
- Confirm destructive actions.
- Explain errors in user-friendly language.
