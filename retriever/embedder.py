"""Embedders: turn text into vectors."""
from abc import ABC, abstractmethod

from sentence_transformers import SentenceTransformer, util

from shared.errors import ConfigError


class Embedder(ABC):

    def __init__(self, settings):
        self._settings = settings

    @abstractmethod
    def model_request_encode(self, text):
        """Vector of a search request."""

    @abstractmethod
    def model_source_encode(self, text):
        """Vector of a listing text."""

    @abstractmethod
    def get_score(self, query, vector):
        """Similarity of two vectors."""


class SentenceTransformerEmbedder(Embedder):

    def __init__(self, settings):
        super().__init__(settings)
        # the first run downloads the model (about 1 GB for e5-base) to the Hugging Face cache
        self._model = SentenceTransformer(settings.embedding.model_name)

    # e5 models are trained with these prefixes: "query: " for requests,
    # "passage: " for documents. Without them the results are worse.
    def model_request_encode(self, text):
        return self._model.encode(f"query: {text}", normalize_embeddings=True)

    def model_source_encode(self, text):
        return self._model.encode(f"passage: {text}", normalize_embeddings=True)

    def get_score(self, query, vector):
        return util.cos_sim(query, vector)


def get_embedder(settings):
    """Embedder class by its name in config (settings.embedding.embedder)."""
    embedders = {"SentenceTransformer": SentenceTransformerEmbedder}
    embedder = embedders.get(settings.embedding.embedder)
    if embedder:
        return embedder
    raise ConfigError(f"The embedder {settings.embedding.embedder} is not implemented")
