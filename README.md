# ResearchMate AI

A **free, local-first research paper assistant**. Organise papers into projects, ask questions and get answers
with **validated page-level citations**, compare papers, draft literature reviews, find candidate research gaps,
review manuscripts, and search OpenAlex, Crossref and arXiv.

Everything core runs on your machine: the LLM (Ollama), embeddings (ONNX MiniLM), SQLite, ChromaDB, your PDFs
and your reports. No paid API, subscription or credit card is needed, and the app never falls back to a cloud model.

> Status: **v0.1.0**. Built, tested and smoke-tested end to end with a live local model. See [STATUS.md](STATUS.md).

---

## Quick start (Windows)

1. **Ollama:** install from <https://ollama.com> (or `winget install Ollama.Ollama`), make sure it is running, then:
   ```powershell
   ollama pull qwen2.5:3b        # ~1.9 GB, good for 8 GB RAM. Smaller: qwen2.5:1.5b
   ```
2. **App:**
   ```powershell
   .\run.ps1
   ```
   This creates `.venv`, installs `requirements.txt` the first time, and opens <http://127.0.0.1:8501>.
   Manual alternative:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python -m streamlit run app.py
   ```
3. The first upload downloads the embedding model once (~80 MB). After that **everything works offline**.

macOS/Linux: the same steps, using `source .venv/bin/activate` and `streamlit run app.py`.

Optional OCR for scanned PDFs: install Tesseract (Windows: the free UB-Mannheim build), add it to PATH, then enable
OCR in **Settings → Ingestion** and click *Reprocess* on the paper.

## Using it

| Screen | What it does |
|---|---|
| Dashboard | Real counts, recent papers/projects/reports, papers needing attention, activity |
| Research Projects | Create / edit / tag / archive / delete projects (with impact preview + confirmation), notes |
| Paper Library | Multi-PDF upload, duplicate detection, metadata editing with provenance, tags, notes, page viewer, extracted text, reprocess, delete |
| Research Chat | Ask questions over a project or chosen papers; the scope is always shown; answers cite `[E1]`-style evidence that is validated and mapped to paper + page; open the cited page |
| Paper Comparison | Evidence-linked table (dataset, model, metrics, results, limitations …); cells are *Reported / Not reported / Not found / Needs manual verification*; manual correction; XLSX/CSV/PDF |
| Literature Review | Thematic outline → section drafts with validated citations (APA or IEEE); references built only from cited papers; DOCX/PDF/MD |
| Research Gap Analysis | Candidate gaps **within the analysed corpus**, each with supporting and counter-evidence; unsupported suggestions are rejected |
| Manuscript Reviewer | PDF/DOCX; automatic structure and consistency checks plus local-model section review; DOCX/PDF report |
| Academic Search | OpenAlex, Crossref, arXiv (online, optional): import metadata, or download a provider-declared open-access PDF |
| Reports & Exports | Paper CSV, BibTeX, notes MD, chat transcripts, every generated file |
| Settings | Model status and choice, retrieval and chunking, OCR, discovery providers, backups and restore, index rebuild, logs |

Daily workflow, troubleshooting and the research-integrity reminder are in [docs/17_OPERATING_GUIDE.md](docs/17_OPERATING_GUIDE.md).

## How answers stay grounded

1. Retrieval is limited to the selected, **indexed** papers. It is hybrid: vector search plus SQLite FTS5 keyword search.
2. Each retrieved passage gets a temporary label (`E1`, `E2` …). The model may cite only those labels.
3. Text inside papers that looks like an instruction to an AI is **redacted** before prompting.
4. Code then validates every label. Unknown labels are flagged `⚠INVALID`, sentences without a citation are listed,
   and numbers that don't appear in the cited passage are flagged for manual verification.
5. If nothing relevant is retrieved, the assistant says *"I could not find this in the selected papers."* without calling the model.

A page citation shows *where* the evidence is. Still verify important claims in the original PDF.

## Project layout

```
app.py                      Streamlit entry point (11 pages)
researchmate/
  config.py  db.py          settings (.env + settings.json) · SQLite with versioned migrations + FTS5
  context.py                wires DB, embeddings, vector store, LLM; applies staged restores at start-up
  services/
    pdf_ingest.py           validation, page-wise extraction, quality/OCR, headings, metadata
    chunking.py             section- and page-aware chunking
    embeddings.py           ONNX MiniLM (default) / sentence-transformers
    vector_store.py         ChromaDB, one collection per embedding model
    retrieval.py            scope, hybrid retrieval, prompt-injection redaction
    citations.py            citation parsing/validation, claim checks
    llm.py                  Ollama client, cloud-model guard
    rag.py  comparison.py  litreview.py  gaps.py  manuscript.py
    library.py              projects, papers, tags, notes, ingestion pipeline, deletion policy
    exports.py  citation_style.py  backup.py
  discovery/providers.py    OpenAlex · Crossref · arXiv (cached, rate-limit aware)
  ui/                       Streamlit pages
tests/                      52 unit/integration/UI tests + synthetic corpus with known answers
scripts/smoke_test.py       live end-to-end smoke test → logs/smoke/
docs/                       the original build-pack specification (01–18) + 19_DECISIONS_LOG.md
```

Data lives in `researchmate-data/` by default (set `RM_DATA_DIR` in `.env` to move it):
`database/`, `papers/<id>/original.pdf` (read-only), `vector_store/`, `generated_reports/`, `backups/`, `logs/`.

## Tests

```powershell
.venv\Scripts\python -m pytest tests -q             # 52 tests, ~45 s, no Ollama needed (fake LLM)
$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python scripts\smoke_test.py   # live, ~10–15 min on CPU
```

## Dependencies

All free and open source. See `requirements.txt` for pinned versions and licenses. Note that PyMuPDF is AGPL-3.0
and qwen2.5:3b uses the Qwen Research License; both are fine for personal research use, but check them before
commercial redistribution.

---

## Build-pack specification (original documents)

- [01 Project overview](docs/01_PROJECT_OVERVIEW.md) · [02 Zero-cost rules](docs/02_ZERO_COST_RULES.md) · [03 Tech stack & setup](docs/03_TECH_STACK_AND_SETUP.md)
- [04 Product requirements](docs/04_PRODUCT_REQUIREMENTS.md) · [05 Architecture](docs/05_SYSTEM_ARCHITECTURE.md) · [06 Data model](docs/06_DATA_MODEL_AND_STORAGE.md)
- [07 PDF ingestion](docs/07_PDF_INGESTION_AND_METADATA.md) · [08 RAG & citations](docs/08_RAG_AND_CITATIONS.md) · [09 Research workflows](docs/09_SPECIALIZED_RESEARCH_WORKFLOWS.md)
- [10 Academic discovery](docs/10_ACADEMIC_DISCOVERY.md) · [11 UI/UX](docs/11_UI_UX_SPECIFICATION.md) · [12 Exports](docs/12_EXPORTS_AND_REPORTS.md)
- [13 Privacy & backups](docs/13_PRIVACY_SECURITY_AND_BACKUPS.md) · [14 Testing](docs/14_TESTING_AND_ACCEPTANCE.md) · [15 Roadmap](docs/15_IMPLEMENTATION_ROADMAP.md)
- [16 Coding-agent prompt](docs/16_CODING_AGENT_MASTER_PROMPT.md) · [17 Operating guide](docs/17_OPERATING_GUIDE.md) · [18 Open questions](docs/18_DECISIONS_AND_OPEN_QUESTIONS.md)
- [19 Implementation decisions log](docs/19_DECISIONS_LOG.md) ← what changed from the plan and why

Operating principle: **reliability > source traceability > usability > advanced features > visual polish.**
