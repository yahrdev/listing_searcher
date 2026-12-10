"""Search pipeline for one user request.

1. The LLM turns the free text into criteria (the site's own criteria model).
2. The retriever finds the closest listings in our own database:
   metadata filters + embeddings. No requests to the site here:
   ingestion (ingest.py) keeps the database fresh.
3. The LLM scores the found listings against the criteria.

Results of every step are saved in data/runs/<source>/<request id>/.
"""
import logging

from pydantic import BaseModel

from analyzer.listings_prompt import build_user_message
from analyzer.llm_provider import get_provider
from analyzer.request_prompt import build_request_message
from interactor.interactor import request
from pipeline.run_storage import RunStorage
from retriever.embedding_process import EmbeddingProcess
from searcher.listing_source_register import get_listing_source
from shared.errors import LLMBadAnswerError
from shared.listing_store import ListingStore
from shared.models import ListingScore, ListingScores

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
        embedding_process = EmbeddingProcess(settings, source)
        embedding_ids = embedding_process.search_ids(text=search_text, criteria=criteria)

        # the vector database gives only ids, full listings are in the json store
        listings = ListingStore(settings).read_by_ids(embedding_ids)

        # an empty result is not cached: the next run must search again
        if listings:
            storage.save_listings(listings)
        else:
            logger.warning("No listings found, nothing is saved to the cache")

    analyze_listings(provider=llmprovider,
                     source=source,
                     listings=listings,
                     criteria=criteria,
                     settings=settings,
                     storage=storage)


def parse_request(provider, source, settings, user_text) -> BaseModel:
    """Free text -> criteria of the current source (source.criteria_model)."""
    result = provider.request_to_llm(content=build_request_message(user_text),
                                     model=settings.llm.simple_model,
                                     system=source.request_prompt,
                                     output_py_model=source.criteria_model,
                                     max_tokens=settings.llm.max_tokens)
    return result.parsed


def analyze_batch(provider, source, batch, criteria, settings) -> list[ListingScore]:
    """One request to the model: score one batch of listings."""
    result = provider.request_to_llm(
        content=build_user_message(criteria=criteria, listings=batch),
        model=settings.llm.simple_model,
        system=source.scoring_prompt,
        output_py_model=ListingScores,
        max_tokens=settings.llm.max_tokens,
    )

    scores = result.parsed.scores

    # the model can skip a listing or invent an id
    sent_ids = {listing.id for listing in batch}
    got_ids = {score.id for score in scores}
    missing = sent_ids - got_ids
    unknown = got_ids - sent_ids
    if missing or unknown:
        logger.warning("Batch mismatch: missing %s, unknown %s", missing, unknown)

    valid_scores = [score for score in scores if score.id in sent_ids]
    if not valid_scores:
        raise LLMBadAnswerError("No valid scores in the batch")

    return valid_scores


def analyze_listings(provider, source, listings, criteria, settings, storage) -> None:
    """Score listings that have no score yet, batch by batch. Save after every batch,
    so a failed batch does not lose the scores of the others."""
    done_ids = set()
    for score in storage.read_scores():
        done_ids.add(score.id)

    todo = []
    for listing in listings:
        if listing.id not in done_ids:
            todo.append(listing)

    max_listings = settings.llm.max_listings
    if len(todo) > max_listings:
        logger.info("Only %s of %s listings will be scored in this run (llm.max_listings)",
                    max_listings, len(todo))
        todo = todo[:max_listings]

    batches = split_into_batches(todo, settings.llm.batch_size)
    for batch in batches:
        try:
            scores = analyze_batch(provider, source, batch, criteria, settings)
            storage.append_scores(scores)
        except LLMBadAnswerError as e:
            batch_ids = [listing.id for listing in batch]
            logger.warning("Skipping batch with ids %s because of error %s", batch_ids, e)
            continue


def split_into_batches(items: list, batch_size: int) -> list[list]:
    """Cut a list into pieces of batch_size. The last piece may be smaller."""
    batches = []
    for start in range(0, len(items), batch_size):
        batches.append(items[start:start + batch_size])
    return batches
