"""Multilingual sentence embeddings via fastembed (ONNX Runtime, no PyTorch).

The model is loaded lazily on first use: importing this module is cheap, which
keeps the API process small when query embeddings are disabled.
"""

from functools import lru_cache
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    model_name: str

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


# e5 models expect task prefixes; sentence-transformers models do not.
_PREFIXES = {"intfloat/multilingual-e5-small": ("passage: ", "query: ")}


class FastEmbedEmbedder:
    def __init__(self, model_name: str, cache_dir: str | None = None) -> None:
        from fastembed import TextEmbedding  # heavy import kept local

        self.model_name = model_name
        if model_name == "intfloat/multilingual-e5-small":
            _register_e5_small()
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)
        self._passage_prefix, self._query_prefix = _PREFIXES.get(model_name, ("", ""))

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors = list(self._model.embed(texts, batch_size=16))
        return [normalize(v).tolist() for v in vectors]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._embed([self._passage_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self._query_prefix + text])[0]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """Symmetric embeddings (every text gets the query prefix), which is what e5
        recommends for comparing texts of the same kind, e.g. two headlines."""
        return self._embed([self._query_prefix + t for t in texts])


def normalize(v: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(v)
    return v / norm if norm else v


@lru_cache
def _register_e5_small() -> None:
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    TextEmbedding.add_custom_model(
        model="intfloat/multilingual-e5-small",
        pooling=PoolingType.MEAN,
        normalization=True,
        sources=ModelSource(hf="intfloat/multilingual-e5-small"),
        dim=384,
        model_file="onnx/model.onnx",
    )


@lru_cache
def get_embedder(model_name: str) -> FastEmbedEmbedder:
    return FastEmbedEmbedder(model_name)
