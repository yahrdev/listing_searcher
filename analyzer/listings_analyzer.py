"""Second LLM step: score the found listings against the criteria."""
import logging

from analyzer.listings_prompt import build_user_message, format_listing
from shared.errors import LLMBadAnswerError
from shared.models import Listing, ListingScore, ListingScores
from shared.text import normalize

logger = logging.getLogger(__name__)


def analyze_batch(provider, source, batch, user_text, criteria, settings) -> list[ListingScore]:
    """One request to the model: score one batch of listings."""
    result = provider.request_to_llm(
        content=build_user_message(user_text=user_text, criteria=criteria, listings=batch,
                                   max_description_chars=settings.llm.max_description_chars),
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

    listings_by_id = {listing.id: listing for listing in batch}
    for score in valid_scores:
        listing = listings_by_id[score.id]
        remove_fake_quotes(score, listing, settings.llm.max_description_chars)
        limit_score(score, settings.llm.max_score_with_missing)

    return valid_scores


def remove_fake_quotes(score: ListingScore, listing: Listing, max_description_chars: int) -> None:
    """Keep only the quotes that are really in the text the model has seen."""
    listing_text = clean_text(format_listing(listing, max_description_chars))
    real_quotes = []
    for quote in score.evidence:
        cleaned_quote = clean_text(quote)
        if cleaned_quote and cleaned_quote in listing_text:
            real_quotes.append(quote)
        else:
            logger.warning("Listing %s: the quote is not in the text: %s", score.id, quote)
    score.evidence = real_quotes


def limit_score(score: ListingScore, max_score: int) -> None:
    """A listing with missing facts cannot get a top score.
    The prompt has the same rule, but the model does not always follow it."""
    if score.missing and score.score > max_score:
        logger.info("Listing %s: score %s is lowered to %s, some facts are missing",
                    score.id, score.score, max_score)
        score.score = max_score


def clean_text(text: str) -> str:
    """One form for comparing quotes: normalize() and single spaces, no line breaks."""
    return " ".join(normalize(text).split())


def analyze_listings(provider, source, listings, user_text, criteria, settings, storage) -> None:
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
            scores = analyze_batch(provider, source, batch, user_text, criteria, settings)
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
