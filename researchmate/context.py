"""Wires settings, database and infrastructure services together (lazily)."""

from __future__ import annotations

from pathlib import Path

from .config import Settings, get_settings
from .db import Database
from .logging_setup import setup_logging
from .services.embeddings import EmbeddingService
from .services.llm import OllamaLLM
from .services.vector_store import VectorStore


class AppContext:
    def __init__(self, settings: Settings | None = None, llm=None):
        self.settings = settings or get_settings()
        self.settings.ensure_dirs()
        self.log = setup_logging(self.settings.logs_dir)
        # A staged restore is applied before anything opens the database/vector store.
        from .services.backup import apply_pending_restore

        self.restore_message = apply_pending_restore(self.settings)
        self.db = Database(self.settings.db_path)
        self._embedder: EmbeddingService | None = None
        self._vectors: VectorStore | None = None
        self._llm = llm  # tests may inject a fake LLM

    # -- lazily created heavy services --------------------------------------
    @property
    def embedder(self) -> EmbeddingService:
        s = self.settings
        if self._embedder is None or self._embedder.embedding_id != s.embedding_id:
            self._embedder = EmbeddingService(s.embedding_backend, s.embedding_model, s.models_dir)
        return self._embedder

    @property
    def vectors(self) -> VectorStore:
        if self._vectors is None or self._vectors.embedding_id != self.settings.embedding_id:
            self._vectors = VectorStore(self.settings.vector_dir, self.settings.embedding_id)
        return self._vectors

    @property
    def llm(self):
        s = self.settings
        if self._llm is not None and not isinstance(self._llm, OllamaLLM):
            return self._llm  # injected fake
        if self._llm is None or self._llm.model != s.llm_model or self._llm.base_url != s.ollama_base_url.rstrip("/"):
            self._llm = OllamaLLM(s.ollama_base_url, s.llm_model, s.llm_num_ctx, s.llm_temperature, s.llm_timeout_s)
        else:
            self._llm.num_ctx, self._llm.temperature, self._llm.timeout_s = s.llm_num_ctx, s.llm_temperature, s.llm_timeout_s
        return self._llm

    def reset_vectors(self) -> None:
        """Drop cached Chroma client (e.g. after restore)."""
        self._vectors = None

    def close(self) -> None:
        """Release the SQLite connection and Chroma's file handles."""
        self.db.close()
        self._vectors = None
        try:
            import gc

            from chromadb.api.shared_system_client import SharedSystemClient

            SharedSystemClient.clear_system_cache()
            gc.collect()
        except Exception:  # pragma: no cover
            pass


def make_context(data_dir: str | Path | None = None, llm=None) -> AppContext:
    return AppContext(get_settings(data_dir=data_dir) if data_dir else get_settings(), llm=llm)
