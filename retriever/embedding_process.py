from pipeline.listing_store import ListingStore
from retriever.embedder import get_embedder
from retriever.vector_db import get_vector_db
from shared.models import Listing


class EmbeddingProcess():
    def __init__(self, settings, source):
        # source: the site object (ListingSource), it knows how to make metadata and filters
        self._source = source
        self._store = ListingStore(settings)          # data/listings/<source>.json

        Embedder = get_embedder(settings)
        embedder = Embedder(settings)

        VectorDB = get_vector_db(settings)
        self._db = VectorDB(settings, embedder, source_name=settings.current_source)

    def new_listings_to_db(self, listings: list[Listing]):
        # listings come from the json file: self._store.read_all() or a part of it
        for listing in listings:
            # format for db
            text = self._listing_to_text(listing)
            metadata = self._source.listing_to_metadata(listing)
            # send to db
            self._db.add(text=text, id=str(listing.id), metadata=metadata)

    def get_listings_from_db(self, text: str, criteria) -> list[Listing]:
        # get from db: ids of the closest listings, best first
        filters = self._source.criteria_to_filter(criteria)
        found = self._db.search(text=text, filters=filters)

        # find in json db: the full listing by its id
        all_listings = {}
        for listing in self._store.read_all():
            all_listings[str(listing.id)] = listing

        result = []
        for listing_id, distance in found:
            if listing_id in all_listings:
                result.append(all_listings[listing_id])
        return result

    def _listing_to_text(self, listing: Listing) -> str:
        # only text with meaning: numbers go to metadata, not here
        return f"{listing.title}. {listing.description}"
