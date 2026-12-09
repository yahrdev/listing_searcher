from searcher.listing_source_register import get_listing_source
from interactor.interactor import request
from anylazer.llm_provider import get_provider
from anylazer.request_promt import build_request_message
from anylazer.listings_promt import build_user_message
from shared.models import ListingScores, ListingScore
from pipeline.run_storage import RunStorage
from shared.errors import LLMBadAnswer
from pydantic import BaseModel
import logging

logger = logging.getLogger(__name__)


def orchestrator(settings):
    user_text = request

    LLMProvider = get_provider(name=settings.llm.provider)
    llmprovider = LLMProvider(settings=settings)

    # the site we work with: it gives the criteria model, both prompts and load()
    ListingSource = get_listing_source(settings=settings)
    source = ListingSource(settings=settings)

    # one folder per request: its name is the ID made from the user's text
    storage = RunStorage(settings, user_text)

    # analyzing user request (the model is called only for a NEW request)
    criteria = storage.read_criteria(source.criteria_model)
    if criteria is None:
        criteria = parse_request(llmprovider, source, settings, user_text)
        storage.save_criteria(criteria)

    # taking listings (the site is visited only if the saved listings are old or missing)
    if storage.listings_are_fresh(settings.storage.listings_max_age_hours):
        listings = storage.read_listings()
    else:
        listings = source.load(criteria=criteria)
        storage.save_listings(listings)

    # analyzing listings (already scored ones are skipped inside)
    analyze_listings(provider=llmprovider,
                     source=source,
                     listings=listings,
                     criteria=criteria,
                     settings=settings,
                     storage=storage)


def parse_request(provider, source, settings, user_text) -> BaseModel:
    result = provider.request_to_LLM(content=build_request_message(user_text),
                                     model=settings.llm.simple_model,
                                     system=source.request_prompt,
                                     output_py_model=source.criteria_model,
                                     max_tokens=settings.llm.max_tokens)

    return result.parsed        # here we know it is source.criteria_model


def analyze_batch(provider, source, batch, criteria, settings) -> list[ListingScore]:
    """One request to the model: score one batch of listings."""
    result = provider.request_to_LLM(
        content=build_user_message(criteria=criteria, listings=batch),
        model=settings.llm.simple_model,
        system=source.scoring_prompt,
        output_py_model=ListingScores,
        max_tokens=settings.llm.max_tokens,
    )

    scores = result.parsed.scores

    # compare ids we sent with ids the model returned
    sent_ids = {listing.id for listing in batch}
    got_ids = {score.id for score in scores}
    missing = sent_ids - got_ids    # sent, but no score came back
    unknown = got_ids - sent_ids    # came back, but we never sent it

    if missing or unknown:
        logger.warning("Batch mismatch: missing %s, unknown %s", missing, unknown)

    # keep only scores for listings that were really in the batch
    valid_scores = [score for score in scores if score.id in sent_ids]

    if not valid_scores:
        raise LLMBadAnswer("No valid scores in the batch")

    return valid_scores


def analyze_listings(provider, source, listings, criteria, settings, storage) -> None:
    """Score listings that have no score yet, batch by batch. Save after every batch."""
    done_ids = set()
    for score in storage.read_scores():
        done_ids.add(score.id)

    todo = []
    for listing in listings:
        if listing.id not in done_ids:
            todo.append(listing)

    # SAFETY LIMIT: never send more than max_listings to the model in one run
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
        except LLMBadAnswer as e:
            logger.warning("Skipping batch with ids %s because of error %s", [l.id for l in batch], e)
            continue




def split_into_batches(items: list, batch_size: int) -> list[list]:
    """Cut a list into pieces of batch_size. The last piece may be smaller."""
    batches = []
    for start in range(0, len(items), batch_size):
        batches.append(items[start:start + batch_size])
    return batches