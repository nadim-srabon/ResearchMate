# Environment Report (Phase 0)

Inspected on 2026-12-11/12 on the development machine.

| Item | Finding |
|---|---|
| OS | Windows 11 Home Single Language, build 10.0.26300 |
| CPU | AMD Ryzen 5 5500U (6 cores / 12 threads) |
| GPU | AMD Radeon integrated (512 MB shared) — **no CUDA**; inference is CPU-only |
| RAM | 7.4 GB total; only ~0.9–1.5 GB free with the usual desktop apps (Chrome, VS Code) open |
| Disk | C: 9.8 GB free (tight) · D: 104 GB free · E: 62 GB free |
| Python | 3.13.5 (Anaconda); project venv `.venv` created with `uv` |
| Ollama | Not installed → installed v0.40.21 via `winget install Ollama.Ollama` |
| Ollama model store | `OLLAMA_MODELS=D:\ollama-models` (user env var) to protect the small C: drive |
| LLM | `qwen2.5:3b` (Q4, ~1.9 GB) pulled |
| Embeddings | `all-MiniLM-L6-v2` via ONNX Runtime (~80 MB), cached under `.cache/models` (tests) or `<data>/models` (app) |
| Tesseract (OCR) | Not installed → OCR disabled; scanned PDFs are marked **needs OCR** |
| Git | 2.50.1 available |

## Model recommendation

* **Default: `qwen2.5:3b`** — fits 8 GB RAM, no "thinking" overhead, reliable JSON mode.
  Measured on this machine: about 30–90 s per evidence-grounded answer (6 passages, CPU only).
* **Low-memory fallback: `qwen2.5:1.5b`** (`ollama pull qwen2.5:1.5b`, then select it in Settings).
* Not recommended here: `qwen3.5:4b` (Ollama lists ~6 GB) and anything 7B+ (swap thrashing on 7.4 GB).
* **Refused by design:** Ollama `:cloud` models. Ollama 0.40 advertises cloud models that need a paid plan and
  run remotely; ResearchMate blocks them so document text never leaves the machine.

## Limitations caused by the hardware

* CPU inference is slow; multi-call workflows (comparison, literature review, manuscript review) take minutes.
  The UI shows progress and estimates the number of model calls before you start.
* Close memory-heavy apps before long runs; the LLM and the app together use ~2.5–3 GB.
* Phase 0 exit criterion — "a small prompt can be sent to Ollama and answered locally" — is checked by step 1 of
  `scripts/smoke_test.py` (see `logs/smoke/`).
