"""Local embedding generation. No network calls after the one-time model download.

Backends
--------
* ``onnx`` (default): all-MiniLM-L6-v2 via ONNX Runtime, shipped with ChromaDB.
  Same model as sentence-transformers' all-MiniLM-L6-v2 but without PyTorch,
  which matters on 8 GB machines.
* ``sentence-transformers``: optional; used only if the package is installed.
"""

from __future__ import annotations

import threading
from pathlib import Path

from ..logging_setup import get_logger

log = get_logger("embeddings")


class EmbeddingUnavailable(Exception):
    pass


class EmbeddingService:
    def __init__(self, backend: str, model_name: str, models_dir: Path):
        self.backend = backend
        self.model_name = model_name
        self.models_dir = Path(models_dir)
        self._model = None
        self._lock = threading.Lock()

    @property
    def embedding_id(self) -> str:
        return f"{self.backend}:{self.model_name}"

    def _load(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            if self.backend == "onnx":
                if self.model_name != "all-MiniLM-L6-v2":
                    raise EmbeddingUnavailable("The ONNX backend only provides all-MiniLM-L6-v2. Choose the sentence-transformers backend for other models.")
                try:
                    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

                    # keep the model inside the data directory (portable, backed up)
                    ONNXMiniLM_L6_V2.DOWNLOAD_PATH = str(self.models_dir / "onnx" / "all-MiniLM-L6-v2")
                    self._model = ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])
                except Exception as e:
                    raise EmbeddingUnavailable(
                        f"Could not load the local embedding model ({type(e).__name__}: {e}). "
                        "The first run downloads ~80 MB; connect to the internet once, then it works offline."
                    ) from e
            elif self.backend == "sentence-transformers":
                try:
                    from sentence_transformers import SentenceTransformer  # type: ignore
                except ImportError as e:
                    raise EmbeddingUnavailable("sentence-transformers is not installed. Run: pip install sentence-transformers") from e
                self._model = SentenceTransformer(self.model_name, cache_folder=str(self.models_dir / "st"), device="cpu")
            else:
                raise EmbeddingUnavailable(f"Unknown embedding backend '{self.backend}'.")
            log.info("embedding model loaded: %s", self.embedding_id)
            return self._model

    def is_ready(self) -> bool:
        try:
            self._load()
            return True
        except EmbeddingUnavailable:
            return False

    def embed(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        out: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            if self.backend == "onnx":
                vecs = model(batch)
            else:
                vecs = model.encode(batch, normalize_embeddings=True, show_progress_bar=False)
            out.extend([[float(x) for x in v] for v in vecs])
        return out

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]
