"""Vector databases: keep listing vectors with metadata and search by meaning."""
from abc import ABC, abstractmethod

import chromadb

from retriever.embedder import Embedder
from shared.errors import ConfigError
from shared.models import NumberRange


class VectorDatabase(ABC):

    def __init__(self, settings, embedder: Embedder):
        self._settings = settings
        self._embedder = embedder

    @abstractmethod
    def add(self, text, id: str, metadata: dict = None):
        """Add a record or update it if the id is already there."""

    @abstractmethod
    def get(self, id: str):
        """One record by id, or None."""

    @abstractmethod
    def get_texts(self, filters: dict = None) -> dict[int, str]:
        """{id: text} of ALL records that pass the filters (no top_k limit)."""

    @abstractmethod
    def search(self, text: str, filters: dict = None):
        """[(id, distance), ...] of the closest records, best first."""

    @abstractmethod
    def delete(self, ids: list[str]):
        """Remove records by id."""


class ChromaDatabase(VectorDatabase):
    """One collection per source, stored on disk (settings.embedding.db_path)."""

    def __init__(self, settings, embedder: Embedder, source_name: str):
        super().__init__(settings, embedder)
        self._client = chromadb.PersistentClient(path=settings.embedding.db_path)
        self._collection = self._client.get_or_create_collection(
            name=source_name,
            metadata={"hnsw:space": "cosine"},   # distance = 1 - cosine similarity
        )

    def add(self, text, id: str, metadata: dict = None):
        vector = self._embedder.model_source_encode(text=text)
        metadatas = None
        if metadata:
            metadatas = [metadata]
        # upsert, not add: the same id is updated, not doubled
        self._collection.upsert(
            ids=[id],
            embeddings=[vector],
            documents=[text],
            metadatas=metadatas,
        )

    def get(self, id: str):
        result = self._collection.get(ids=[id], include=["documents", "metadatas"])
        if not result["ids"]:
            return None
        return {"id": result["ids"][0],
                "text": result["documents"][0],
                "metadata": result["metadatas"][0]}

    def search(self, text: str, filters: dict = None):
        """Distance: smaller is closer. Returns at most settings.embedding.merge_depth records."""
        vector = self._embedder.model_request_encode(text=text)
        result = self._collection.query(
            query_embeddings=[vector],
            n_results=self._settings.embedding.merge_depth,
            where=self._to_where(filters=filters),
        )
        # one list per query; we sent one query
        return list(zip(result["ids"][0], result["distances"][0]))

    def get_texts(self, filters: dict = None) -> dict[int, str]:
        result = self._collection.get(
            where=self._to_where(filters=filters),
            include=["documents"],
        )
        texts = {}
        for listing_id, text in zip(result["ids"], result["documents"]):
            texts[int(listing_id)] = text          # Chroma keeps ids as str
        return texts

    def delete(self, ids: list[str]):
        if not ids:
            return
        self._collection.delete(ids=ids)

    def _to_where(self, filters: dict) -> dict | None:
        """Neutral filter (shared/models.py: SearchFilter) -> Chroma "where".

        NumberRange(min=2, max=3) -> {"rooms": {"$gte": 2}}, {"rooms": {"$lte": 3}}
        "київ"                    -> {"city": "київ"}
        ["шулявка", "нивки"]      -> {"district": {"$in": ["шулявка", "нивки"]}}
        several conditions        -> {"$and": [...]}
        """
        if not filters:
            return None

        conditions = []
        for key, value in filters.items():
            if isinstance(value, NumberRange):
                if value.min is not None:
                    conditions.append({key: {"$gte": value.min}})
                if value.max is not None:
                    conditions.append({key: {"$lte": value.max}})
            elif isinstance(value, list):
                conditions.append({key: {"$in": value}})      # one of these values
            else:
                conditions.append({key: value})

        if len(conditions) == 0:
            return None
        if len(conditions) == 1:
            return conditions[0]                  # Chroma does not accept $and with one condition
        return {"$and": conditions}


def get_vector_db(settings):
    """Vector database class by its name in config (settings.embedding.vector_db)."""
    databases = {"chroma": ChromaDatabase}
    db = databases.get(settings.embedding.vector_db)
    if db:
        return db
    raise ConfigError(f"The vector database {settings.embedding.vector_db} is not implemented")
