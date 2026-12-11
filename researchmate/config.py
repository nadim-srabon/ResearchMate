"""Application configuration.

Precedence (lowest -> highest): built-in defaults, environment / ``.env`` file,
``<data_dir>/settings.json`` (written by the Settings screen).
Nothing here requires a secret or a paid service.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Settings the user may change from the UI (persisted in settings.json).
USER_EDITABLE = {
    "llm_model",
    "ollama_base_url",
    "llm_num_ctx",
    "llm_temperature",
    "llm_timeout_s",
    "embedding_backend",
    "embedding_model",
    "chunk_words",
    "chunk_overlap_words",
    "top_k",
    "min_similarity",
    "hybrid_retrieval",
    "exclude_references_from_retrieval",
    "max_upload_mb",
    "ocr_enabled",
    "ocr_language",
    "discovery_enabled",
    "provider_openalex",
    "provider_crossref",
    "provider_arxiv",
    "contact_email",
    "citation_style",
}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("RM_DATA_DIR", PROJECT_ROOT / "researchmate-data")))
    # --- local LLM (Ollama) ---
    ollama_base_url: str = os.getenv("RM_OLLAMA_URL", "http://127.0.0.1:11434")
    llm_model: str = os.getenv("RM_LLM_MODEL", "qwen2.5:3b")
    llm_num_ctx: int = int(os.getenv("RM_LLM_NUM_CTX", "4096"))
    llm_temperature: float = float(os.getenv("RM_LLM_TEMPERATURE", "0.1"))
    llm_timeout_s: int = int(os.getenv("RM_LLM_TIMEOUT_S", "600"))
    # --- embeddings ---
    # "onnx" = all-MiniLM-L6-v2 via ONNX Runtime (bundled with ChromaDB, no PyTorch).
    # "sentence-transformers" = same model family via PyTorch, if installed.
    embedding_backend: str = os.getenv("RM_EMBED_BACKEND", "onnx")
    embedding_model: str = os.getenv("RM_EMBED_MODEL", "all-MiniLM-L6-v2")
    # --- chunking (words, not tokens; MiniLM truncates at 256 word-pieces) ---
    chunk_words: int = int(os.getenv("RM_CHUNK_WORDS", "180"))
    chunk_overlap_words: int = int(os.getenv("RM_CHUNK_OVERLAP_WORDS", "40"))
    # --- retrieval ---
    top_k: int = int(os.getenv("RM_TOP_K", "6"))
    min_similarity: float = float(os.getenv("RM_MIN_SIMILARITY", "0.20"))
    hybrid_retrieval: bool = os.getenv("RM_HYBRID", "1") == "1"
    exclude_references_from_retrieval: bool = True
    # --- ingestion ---
    max_upload_mb: int = int(os.getenv("RM_MAX_UPLOAD_MB", "100"))
    ocr_enabled: bool = os.getenv("RM_OCR", "0") == "1"
    ocr_language: str = os.getenv("RM_OCR_LANG", "eng")
    # --- academic discovery (optional, online) ---
    discovery_enabled: bool = os.getenv("RM_DISCOVERY", "1") == "1"
    provider_openalex: bool = True
    provider_crossref: bool = True
    provider_arxiv: bool = True
    contact_email: str = os.getenv("RM_CONTACT_EMAIL", "")  # optional polite-pool email
    # --- output ---
    citation_style: str = "APA"  # APA | IEEE

    # ---------- derived paths ----------
    @property
    def db_path(self) -> Path:
        return self.data_dir / "database" / "researchmate.sqlite"

    @property
    def papers_dir(self) -> Path:
        return self.data_dir / "papers"

    @property
    def vector_dir(self) -> Path:
        return self.data_dir / "vector_store"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "generated_reports"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def models_dir(self) -> Path:
        # RM_MODELS_DIR lets several data directories share one model cache (tests).
        return Path(os.getenv("RM_MODELS_DIR") or (self.data_dir / "models"))

    @property
    def orphaned_dir(self) -> Path:
        return self.data_dir / "orphaned_files"

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    def ensure_dirs(self) -> None:
        for p in (
            self.db_path.parent,
            self.papers_dir,
            self.vector_dir,
            self.reports_dir,
            self.exports_dir,
            self.backups_dir,
            self.logs_dir,
            self.models_dir,
        ):
            p.mkdir(parents=True, exist_ok=True)

    # ---------- persistence of user-editable settings ----------
    def load_overrides(self) -> "Settings":
        if self.settings_file.exists():
            try:
                data = json.loads(self.settings_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            types = {f.name: f.type for f in fields(self)}
            for k, v in data.items():
                if k in USER_EDITABLE and k in types:
                    setattr(self, k, v)
        return self

    def save_overrides(self) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        data = {k: v for k, v in asdict(self).items() if k in USER_EDITABLE}
        self.settings_file.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    @property
    def embedding_id(self) -> str:
        """Identifies the embedding space. Vectors from different ids never mix."""
        return f"{self.embedding_backend}:{self.embedding_model}"


_settings: Settings | None = None


def get_settings(data_dir: str | Path | None = None, reload: bool = False) -> Settings:
    """Return the process-wide settings (created on first use)."""
    global _settings
    if _settings is None or reload or data_dir is not None:
        s = Settings()
        if data_dir is not None:
            s.data_dir = Path(data_dir)
        s.data_dir = Path(s.data_dir)
        s.ensure_dirs()
        s.load_overrides()
        _settings = s
    return _settings
