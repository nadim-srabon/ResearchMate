# 02 — Zero-Cost Rules

## 1. Hard constraints

The project must not require:
- Paid subscriptions.
- Paid LLM APIs.
- Paid embedding APIs.
- Credit-card registration.
- Paid hosting.
- Paid vector-database services.
- Paid academic database access.
- Commercial services that are essential to core workflows.

Do not use OpenAI API, Anthropic API, Gemini API, Pinecone paid plans, paid hosted inference, or subscription-only document processing.

## 2. Local-first defaults

- Run the language model locally through Ollama.
- Run embedding generation locally through Sentence Transformers.
- Store metadata in SQLite.
- Store vectors locally with ChromaDB.
- Store PDFs and generated reports on the user's disk.
- Do not send uploaded document text to external services.
- Make external scholarly search integrations optional and clearly label them as online features.

## 3. Suggested free components

| Need | Suggested component | Notes |
|---|---|---|
| Local LLM runtime | Ollama | Local model inference |
| Initial LLM | Qwen2.5 3B or another compatible small instruct model | Verify current availability and hardware fit |
| Embeddings | Sentence Transformers | Local embedding model |
| Vector store | ChromaDB | Local persistence |
| PDF extraction | PyMuPDF | Page-aware extraction |
| OCR | Tesseract | Optional, for scanned documents |
| UI | Streamlit | Local web interface |
| Relational DB | SQLite | Local metadata |
| Backend API | FastAPI | Add only if useful |
| Data processing | Pandas | Tables and exports |
| DOCX | python-docx | Document generation |
| PDF export | ReportLab | PDF reports |
| XLSX | openpyxl | Excel export |
| Academic metadata | OpenAlex, Crossref, arXiv | Free public access subject to terms/limits |

## 4. Free does not mean unlimited

- Public APIs can have rate limits, usage policies, and availability changes.
- Open-access status does not mean every paper is available as a full-text PDF.
- Some models may have license restrictions; check the model license before redistribution or commercial use.
- Local inference is not literally costless: it uses electricity, disk space, RAM, and CPU/GPU resources.
- Model downloads and Python package installation require internet access initially.

## 5. Dependency policy

Before adding any dependency, the coding agent must:
1. Identify what feature needs it.
2. Check that it is open-source or otherwise free for the intended use.
3. Check its license.
4. Confirm it does not require a paid hosted service.
5. Prefer a smaller, established dependency over a large framework.
6. Record it in `requirements.txt` and the README.

## 6. No hidden paid fallback

If a local model is unavailable or fails:
- Show a clear setup/error message.
- Offer another locally runnable compatible model.
- Do not silently switch to a paid cloud API.
- Do not require a user to enter a credit card.

## 7. Offline mode

After installation and model downloads:
- Paper library must work offline.
- PDF extraction must work offline.
- RAG retrieval must work offline.
- Local LLM chat must work offline.
- Local exports must work offline.

Academic discovery is an optional online feature and should display an offline/unavailable state when disconnected.
