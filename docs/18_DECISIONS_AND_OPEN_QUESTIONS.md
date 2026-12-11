# 18 — Decisions and Open Questions

These are implementation decisions to verify, not blockers for the initial architecture.

## 1. Hardware

Before model selection, confirm:
- Laptop RAM: 8 GB, 16 GB, or other?
- Operating system: Windows, Linux, or macOS?
- Free disk space?
- CPU-only or GPU available?

The project should adapt to the actual machine.

## 2. Interface

Default recommendation: Streamlit local web interface.

Possible later alternatives:
- Desktop wrapper.
- Local web app with richer frontend.
- Telegram interface as an optional remote control layer.

Do not build multiple interfaces in the MVP.

## 3. Local model

Start with a small Ollama-compatible instruction model. Benchmark:
- Response speed.
- RAM use.
- Ability to follow evidence-only instructions.
- Quality of structured extraction.
- Performance on long academic passages.

Do not choose solely based on model popularity.

## 4. Embedding model

Start with `all-MiniLM-L6-v2`. Confirm:
- Language coverage.
- Embedding dimensions.
- Retrieval quality on the actual paper collection.
- License and local runtime compatibility.

If changed later, rebuild the vector index or create a separate versioned collection.

## 5. Citation style

Potential styles:
- IEEE.
- APA.
- ACM.
- Vancouver.
- BibTeX export.

Implement one or two first; add more after validating reference formatting.

## 6. OCR languages

Determine whether English-only OCR is sufficient initially. Add other language packs only if the user's documents require them.

## 7. External academic discovery

Start with OpenAlex and Crossref, then add arXiv. Add other providers only after checking current API terms, limits, and technical feasibility.

## 8. Questions for the project owner

1. How much RAM is installed?
2. Which operating system will run the app?
3. Should the initial interface be English-only?
4. Is Streamlit acceptable for the first version?
5. Should the first test corpus be the user's sign-language-recognition papers?

The coding agent should inspect what it can directly and ask only for details it cannot determine.
