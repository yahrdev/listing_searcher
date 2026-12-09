from abc import ABC, abstractmethod
from retriever.embedder import Embedder
from shared.errors import ConfigError
from shared.models import NumberRange
import chromadb

class VectorDatabase(ABC):

    def __init__(self, settings, embedder: Embedder):
        self._settings = settings
        self._embedder = embedder

    @abstractmethod
    def add(self, text, id: str, metadata: dict = None):
        pass

    @abstractmethod
    def get(self, id: str):
        pass

    @abstractmethod
    def search(self, text: str, filters: dict = None):
        pass

class ChromaDatabase(VectorDatabase):

    def __init__(self, settings, embedder: Embedder, source_name: str):
        super().__init__(settings, embedder)
        self._client = chromadb.PersistentClient(path=settings.embedding.db_path)
        self._collection = self._client.get_or_create_collection(
                        name=source_name,
                        metadata={"hnsw:space": "cosine"},   # compare vectors by cosine, like util.cos_sim
                    )


    def add(self, text, id: str, metadata: dict = None):
        vector = self._embedder.model_source_encode(text=text)
        metadatas = None
        if metadata:
            metadatas = [metadata]
        # upsert, not add: if the id is already there, it is updated, not doubled
        self._collection.upsert(
                    ids=[id],
                    embeddings=[vector],
                    documents=[text],
                    metadatas=metadatas,
                )


    def get(self, id: str):
        """Read one record by id, without search. None if there is no such id."""
        result = self._collection.get(ids=[id], include=["documents", "metadatas"])
        if not result["ids"]:
            return None
        return {"id": result["ids"][0],
                "text": result["documents"][0],
                "metadata": result["metadatas"][0]}


    def search(self, text: str, filters: dict = None):
        """Return [(id, distance), ...], best first. Distance: smaller is closer."""
        vector = self._embedder.model_request_encode(text=text)
        result = self._collection.query(
                    query_embeddings=[vector],
                    n_results=self._settings.embedding.top_k,
                    where=self._to_where(filters=filters),
                )
        # result has one list per query; we sent one query, so we take [0]
        return list(zip(result["ids"][0], result["distances"][0]))


    def _to_where(self, filters: dict) -> dict | None:
        # NumberRange(min=2, max=3) -> {"rooms": {"$gte": 2}}, {"rooms": {"$lte": 3}}
        # "київ"                    -> {"city": "київ"}
        # all together              -> {"$and": [...]}
        if not filters:
            return None

        conditions = []
        for key, value in filters.items():
            if isinstance(value, NumberRange):
                if value.min is not None:
                    conditions.append({key: {"$gte": value.min}})
                if value.max is not None:
                    conditions.append({key: {"$lte": value.max}})
            else:
                conditions.append({key: value})

        if len(conditions) == 0:
            return None
        if len(conditions) == 1:
            return conditions[0]                  # Chroma does not accept $and with one condition
        return {"$and": conditions}


def get_vector_db(settings):
    DB_REGISTER = {"chroma": ChromaDatabase}
    db = DB_REGISTER.get(settings.embedding.vector_db)
    if db:
        return db
    else:
        raise ConfigError(f"The vector database {settings.embedding.vector_db} is not implemented")








# import chromadb

# # the database is a folder on disk; it is created if missing
# client = chromadb.PersistentClient(path="data/chroma")

# # collection = a table; name: at least 3 characters, latin letters/digits/_-.
# collection = client.get_or_create_collection(
#     name="dim_ria",
#     metadata={"hnsw:space": "cosine"},   # compare vectors by cosine, like util.cos_sim
# )

# texts = [
#     "passage: Квартира з бойлером, гаряча вода завжди",
#     "passage: Квартира, де є водонагрівач, новий ремонт",
#     "passage: Будинок з гаражем і садом",
# ]
# vectors = model.encode(texts, normalize_embeddings=True)

# collection.add(
#     ids=["101", "102", "103"],          # ids must be strings
#     embeddings=vectors,                  # your vectors from e5
#     documents=texts,                     # text (optional, just to see it later)
#     metadatas=[                          # fields for filters
#         {"price": 25000, "rooms": 3, "district": "Шевченківський"},
#         {"price": 32000, "rooms": 2, "district": "Печерський"},
#         {"price": 40000, "rooms": 4, "district": "Шевченківський"},
#     ],
# )

# result = collection.query(
#     query_embeddings=[query],
#     n_results=5,
#     where={"$and": [
#         {"rooms": 3},
#         {"price": {"$lte": 30000}},
#         {"district": "Шевченківський"},
#     ]},
# )