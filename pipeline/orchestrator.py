"""Search pipeline for one user request.

1. The LLM turns the free text into criteria (the site's own criteria model).
2. The retriever finds the closest listings in our own database:
   metadata filters + hybrid search. No requests to the site here:
   ingestion (ingest.py) keeps the database fresh.
3. The LLM scores the found listings against the criteria.

Results of every step are saved in data/runs/<source>/<request id>/.
"""
import logging

from analyzer.listings_analyzer import analyze_listings
from analyzer.llm_provider import get_provider
from analyzer.request_parser import parse_request
from interactor.interactor import request
from pipeline.run_storage import RunStorage
from retriever.hybrid_search.hybrid_search import HybridSearch
from searcher.listing_source_register import get_listing_source
from shared.listing_store import ListingStore

logger = logging.getLogger(__name__)


def orchestrator(settings):
    user_text = request

    provider_class = get_provider(name=settings.llm.provider)
    llmprovider = provider_class(settings=settings)

    # the site gives the criteria model, both prompts, metadata and filters
    source_class = get_listing_source(settings=settings)
    source = source_class(settings=settings)

    storage = RunStorage(settings, user_text)

    # the model is called only for a new request text
    criteria = storage.read_criteria(source.criteria_model)
    if criteria is None:
        criteria = parse_request(llmprovider, source, settings, user_text)
        storage.save_criteria(criteria)

    if storage.listings_are_fresh(settings.storage.listings_max_age_hours):
        listings = storage.read_listings()
    else:
        # numbers (rooms, price, ...) go to the metadata filters,
        # so the text search uses only the free wishes ("з бойлером, тихий двір")
        search_text = criteria.notes or user_text
        hybrid_search = HybridSearch(settings, source)
        hybrid_ids = hybrid_search.search_and_merge(search_text=search_text, criteria=criteria)

        # the vector database gives only ids, full listings are in the json store
        listings = ListingStore(settings).read_by_ids(hybrid_ids)

        # an empty result is not cached: the next run must search again
        if listings:
            storage.save_listings(listings)
        else:
            logger.warning("No listings found, nothing is saved to the cache")

    analyze_listings(provider=llmprovider,
                     source=source,
                     listings=listings,
                     user_text=user_text,
                     criteria=criteria,
                     settings=settings,
                     storage=storage)
