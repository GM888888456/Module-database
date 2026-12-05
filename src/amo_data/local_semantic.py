from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Sequence



MODEL_DIMENSIONS = 512
MODEL_ID = "BAAI/bge-small-zh-v1.5"


class LocalSemanticUnavailable(RuntimeError):
    pass


class LocalSemanticEncoder:
    """CPU-first encoder that loads a pre-provisioned model directory only."""

    def __init__(self, model_path: str) -> None:
        path = Path(model_path).expanduser().resolve()
        if not path.is_dir():
            raise LocalSemanticUnavailable("local_embedding_model_directory_missing")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise LocalSemanticUnavailable("install_amo_data_semantic_extra") from exc
        # local_files_only prevents an accidental Hub/network fetch at runtime.
        self._model = SentenceTransformer(
            str(path),
            device="cpu",
            local_files_only=True,
            trust_remote_code=False,
        )
        dimensions = self._model.get_sentence_embedding_dimension()
        if dimensions != MODEL_DIMENSIONS:
            raise LocalSemanticUnavailable(
                f"embedding_dimension_mismatch:expected_{MODEL_DIMENSIONS}:got_{dimensions}"
            )
        self.model_id = MODEL_ID

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        import numpy as np

        if not texts:
            return []
        vectors = self._model.encode(
            list(texts),
            batch_size=32,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        array = np.asarray(vectors, dtype=np.float32)
        if array.ndim != 2 or array.shape[1] != MODEL_DIMENSIONS:
            raise LocalSemanticUnavailable("invalid_embedding_output_shape")
        if not np.isfinite(array).all():
            raise LocalSemanticUnavailable("non_finite_embedding_output")
        return array.tolist()


@lru_cache(maxsize=1)
def get_local_semantic_encoder() -> LocalSemanticEncoder:
    model_path = os.getenv("AMO_DATA_LOCAL_EMBEDDING_MODEL_PATH", "").strip()
    if not model_path:
        raise LocalSemanticUnavailable("local_embedding_model_path_not_configured")
    return LocalSemanticEncoder(model_path)
