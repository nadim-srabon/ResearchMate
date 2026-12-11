# 17 — Operating Guide

## 1. First-time setup

1. Install Python.
2. Install Ollama from its official website.
3. Install project dependencies in a virtual environment.
4. Download the chosen local LLM.
5. Launch ResearchMate AI.
6. Confirm that the model status is healthy.
7. Create a research project.
8. Upload five test papers.
9. Wait for extraction and indexing to finish.

## 2. Recommended first test

Use five papers from one research area, for example sign language recognition.

Ask:
- What problem does each paper address?
- Which datasets are used?
- Which models or architectures are proposed?
- What evaluation metrics are reported?
- Which papers mention real-time recognition?
- What limitations are explicitly stated?

Open the citations and compare each answer against the original PDFs.

## 3. Daily workflow

1. Open the relevant research project.
2. Add new papers.
3. Check metadata and indexing status.
4. Ask focused questions.
5. Save useful notes.
6. Compare papers when needed.
7. Export evidence-linked summaries.
8. Back up the library regularly.

## 4. Troubleshooting

### Ollama is unavailable
- Confirm Ollama is installed and running.
- Check the configured local endpoint.
- Confirm the selected model is downloaded.
- Do not switch to a paid API.

### Model is too slow
- Try a smaller quantized model.
- Reduce context size and retrieved chunk count.
- Close other memory-intensive applications.
- Process fewer papers per request.

### PDF extraction is empty
- Check whether the PDF is scanned.
- Enable optional OCR.
- Verify required Tesseract language data is installed.
- Mark OCR text as lower confidence.

### Citations are wrong
- Stop using the generated report as authoritative.
- Inspect the retrieved evidence.
- Check page mapping and chunk metadata.
- Run citation regression tests.
- Fix the pipeline before relying on the feature.

### Search returns irrelevant passages
- Check project/paper filters.
- Review chunk size and overlap.
- Inspect retrieved chunks.
- Tune top-k.
- Consider hybrid retrieval or local reranking only after baseline tests.

### Disk space is low
- Check model downloads, PDFs, vector store, and generated reports.
- Back up before deleting anything.
- Never delete original papers automatically.

## 5. Research integrity reminder

AI-generated summaries, literature reviews, research-gap suggestions, and reviewer reports are drafts and analytical aids. Verify all important statements against the source papers and follow your university/conference policies for AI assistance.
