"""Retriever: connects a listing source, an embedder and a vector database."""
from retriever.embedder import get_embedder
from retriever.vector_db import get_vector_db
from shared.models import Listing


class EmbeddingProcess:

    def __init__(self, settings, source):
        # source: the site object, it turns listings into metadata and criteria into filters
        self._source = source

        embedder_class = get_embedder(settings)
        embedder = embedder_class(settings)

        db_class = get_vector_db(settings)
        self._db = db_class(settings, embedder, source_name=settings.current_source)

    def new_listings_to_db(self, listings: list[Listing]):
        for listing in listings:
            text = self._listing_to_text(listing)
            metadata = self._source.listing_to_metadata(listing)
            self._db.add(text=text, id=str(listing.id), metadata=metadata)

    def delete_listings(self, ids: list[int]):
        str_ids = []
        for listing_id in ids:
            str_ids.append(str(listing_id))       # the vector database keeps ids as str
        self._db.delete(ids=str_ids)

    def search_ids(self, text: str, criteria) -> list[int]:
        """Ids of the closest listings that pass the criteria filters, best first.
        Full listings are read from the json store by these ids.

        TODO: add keyword search (BM25) next to the embeddings and merge both
        rankings (hybrid search, e.g. Reciprocal Rank Fusion). Embeddings find
        the topic, but miss exact words: a short listing without "бойлер" can be
        closer to the request "бойлер" than a long listing that has it.
        Ukrainian word forms ("бойлер", "бойлером") need lemmatization first.
        """
        filters = self._source.criteria_to_filter(criteria)
        found = self._db.search(text=text, filters=filters)

        result = []
        for listing_id, distance in found:
            result.append(int(listing_id))
        return result

    def _listing_to_text(self, listing: Listing) -> str:
        # only the text with meaning: numbers go to the metadata
        return f"{listing.title}. {listing.description}"
