# 03 — Technology Stack and Setup

## 1. Recommended initial stack

Keep the first version simple.

| Layer | Choice |
|---|---|
| Language | Python |
| UI | Streamlit |
| Local model runtime | Ollama |
| LLM | Small instruction model compatible with Ollama |
| Embeddings | Sentence Transformers |
| Vector database | ChromaDB |
| Metadata database | SQLite |
| PDF text | PyMuPDF |
| OCR | Tesseract (optional) |
| Data tables | Pandas |
| DOCX export | python-docx |
| PDF export | ReportLab |
| XLSX export | openpyxl |
| Testing | pytest |

FastAPI is optional. Start with Streamlit calling modular Python service functions. Add FastAPI only if a separate API is genuinely needed.

## 2. Hardware-aware model selection

Do not assume a particular laptop configuration. Before choosing a model, inspect:
- Operating system and version.
- Total RAM and available RAM.
- CPU model.
- Whether a compatible GPU exists.
- Free disk space.
- Whether Ollama is installed.

For a laptop with a modest CPU and 8 GB RAM:
- Start with a small quantized model around 1B–3B parameters if available and suitable.
- Keep context length modest.
- Process a small number of retrieved chunks.
- Expect CPU inference to be slower.
- Avoid loading several models simultaneously.

For 16 GB RAM:
- A 3B–4B quantized model is a reasonable starting point.
- A larger model may work, but benchmark actual speed and memory use before adopting it.

A 7B model may be slow or memory-constrained on CPU-only hardware. Do not make it a requirement.

## 3. Model choices

Initial candidate:
- Qwen2.5 3B instruct model through Ollama, if available in the installed Ollama library and compatible with the machine.

Alternative:
- Another small, instruction-tuned model supported by Ollama.

Embedding candidate:
- `sentence-transformers/all-MiniLM-L6-v2`

Important:
- LLM and embedding model are separate.
- The embedding model must be used consistently for indexing and querying.
- If the embedding model changes, re-embed the collection or use a separate collection/version.
- Check model licenses and current availability before downloading.

## 4. Installation sequence

The coding agent should provide OS-specific instructions. A typical workflow is:

1. Install Python 3.10 or a compatible newer version supported by dependencies.
2. Create a virtual environment.
3. Install project requirements.
4. Install Ollama using its official instructions.
5. Download the selected local model.
6. Run a model health check.
7. Download the embedding model once.
8. Start the Streamlit application.

Example commands (adapt to OS and tested dependency versions):

```bash
python -m venv .venv
```

Windows PowerShell:
```powershell
.venv\Scripts\Activate.ps1
```

macOS/Linux:
```bash
source .venv/bin/activate
```

Install:
```bash
pip install -r requirements.txt
```

Start Ollama separately, pull the selected model using the current official model identifier, then launch:
```bash
streamlit run app.py
```

Do not hard-code an outdated model tag. Confirm the current identifier from Ollama's official library.

## 5. Configuration

Provide a local configuration file or `.env` with:
- Application name.
- Data directory.
- SQLite database path.
- ChromaDB persistence path.
- Ollama base URL.
- LLM model name.
- Embedding model name.
- Chunk size and overlap.
- Retrieval top-k.
- Optional external API contact email/user-agent where required.

Commit `.env.example`, never a real secret file.

## 6. Resource management

- Process PDFs sequentially or in small batches.
- Show progress for large uploads.
- Avoid keeping every full PDF and all extracted text in RAM.
- Cache model instances where appropriate.
- Provide a way to unload or switch local models.
- Log model errors without exposing private document contents.
