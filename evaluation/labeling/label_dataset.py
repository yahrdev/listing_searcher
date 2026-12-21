"""Draft labels for the dataset: python -m evaluation.labeling.label_dataset

For every request the LLM reads ALL listings that pass the filters (not the search
results, so the labels do not depend on the search) and says which ones fit.

Writes two files next to this script, dataset.json is not changed:
    labels_draft.json   for the program
    review.md           for a person: check it and confirm the ids
"""
import logging
import os
from typing import Literal

from pydantic import BaseModel, Field

from analyzer.listings_analyzer import clean_text, split_into_batches
from analyzer.listings_prompt import format_listing
from analyzer.llm_provider import get_provider
from config import settings
from retriever.listing_index import ListingIndex
from searcher.listing_source_register import get_listing_source
from shared.file_manager import read_json, write_json
from shared.listing_store import ListingStore

logger = logging.getLogger(__name__)

LABELING_DIR = os.path.dirname(os.path.abspath(__file__))
DRAFT_FILE = os.path.join(LABELING_DIR, "labels_draft.json")
REVIEW_FILE = os.path.join(LABELING_DIR, "review.md")

LABEL_MODEL = "claude-sonnet-5-5"      # stronger than the scoring model: it labels for it
NO_CUT = 100_000                       # the labeler reads the whole description

LABEL_PROMPT = """You label a test dataset for a search of flats for rent in Kyiv.
You get a request and some listings. For every listing decide:
- "fits": the listing text says directly that it has what the request asks for.
  A synonym is fine: "водонагрівач" is a boiler, "котел" is individual heating.
- "close": the listing mentions something similar, but it does not fit:
  "газова колонка" for a boiler, "центральне опалення" for individual heating,
  the right thing in another district.
- "no": nothing similar.

Rules:
- Wishes about the renter ("без шкідливих звичок", "тиха жінка") are not checked.
- The "district" line is the micro-district from the site, it is always right.
  A listing with "district: Шулявка" is in Шулявка, even if the description does not say it.
- A district or a metro station fits if the district line or the text names it, or names
  its micro-district ("Шулявка" is in "Шевченківський").
- Numbers (price, rooms, floor) are already checked by filters, do not check them.
- A wish with "бажано", "переважно", "по можливості" is nice to have: "fits" does not need it.
- Other wishes are required, especially with "обов'язково", "очікую", "виключно", "важливо".
  "fits" needs all required wishes. "або" means one of the options is enough.
- Pets and children: if the user has pets (a cat, a dog, any) or children and the listing
  forbids them ("без тварин", "без дітей" or similar), it is "no".
  If the listing says nothing about pets or children, they do not stop "fits".
- No realtors: if the user wants only an owner or no realtors, a listing that shows an agency
  or a commission for a realtor ("комісія агентства", "комісія 50%") is "no".
  "від власника", "без рієлтора", "без комісії" or nothing said about it does not stop "fits".
- Shelter: a metro station near the house works as a shelter (укриття), but only if it is
  a few minutes on foot. 15 minutes or more, or by bus, is too far to be a shelter.
  If the user wants a shelter and the metro is that near, the shelter wish is met.
- Return only "fits" and "close" listings. Skip "no".
- quote: an exact short quote from the listing, not translated, that shows your decision.
- reason: a few words in Ukrainian."""


class Label(BaseModel):
    id: int
    decision: Literal["fits", "close"]
    quote: str = Field(description="Exact quote from the listing, not translated")
    reason: str = Field(description="A few words in Ukrainian")


class Labels(BaseModel):
    labels: list[Label]


def listing_text(listing) -> str:
    """format_listing() has no district, but the labeler needs it."""
    return f"district: {listing.district}\n" + format_listing(listing, NO_CUT)


def label_batch(provider, request, batch) -> list[Label]:
    """One request to the model: labels for one batch of listings."""
    parts = [f"<request>\n{request['query']}\n</request>"]
    for listing in batch:
        parts.append(listing_text(listing))
    content = [{"type": "text", "text": "\n\n".join(parts)}]

    result = provider.request_to_llm(
        content=content,
        model=LABEL_MODEL,
        system=LABEL_PROMPT,
        output_py_model=Labels,
        max_tokens=settings.llm.max_tokens,
    )

    listings_by_id = {listing.id: listing for listing in batch}
    labels = []
    for label in result.parsed.labels:
        listing = listings_by_id.get(label.id)
        if not listing:
            logger.warning("Unknown id from the model: %s", label.id)
            continue
        if clean_text(label.quote) not in clean_text(listing_text(listing)):
            label.reason = "(цитати немає в тексті) " + label.reason
        labels.append(label)
    return labels


def label_request(provider, listing_index, store, source, request) -> dict:
    """All labels for one request of the dataset."""
    criteria = source.criteria_model.model_validate(request["criteria"])
    candidate_ids = list(listing_index.get_texts(criteria=criteria).keys())
    candidates = store.read_by_ids(candidate_ids)

    labels = []
    for batch in split_into_batches(candidates, settings.llm.batch_size):
        labels.extend(label_batch(provider, request, batch))

    return {
        "query": request["query"],
        "candidates": len(candidates),
        "fits": [label.model_dump() for label in labels if label.decision == "fits"],
        "close": [label.model_dump() for label in labels if label.decision == "close"],
    }


def write_review(drafts: list[dict], listings_by_id: dict) -> None:
    """A short file for a person: easy to read on a phone."""
    lines = ["# Чернетка розмітки", "",
             "Відповідь у чат: «12 ок» або «14: прибери 35238777, додай 35150253».", ""]

    for number, draft in enumerate(drafts, start=1):
        rest = draft["candidates"] - len(draft["fits"]) - len(draft["close"])
        lines.append(f"## {number}. {draft['query']}")
        lines.append(f"{draft['candidates']} кандидатів, підходить {len(draft['fits'])}")
        lines.append("")
        for sign, group in (("✅", draft["fits"]), ("⚠️", draft["close"])):
            for label in group:
                listing = listings_by_id[label["id"]]
                lines.append(f"{sign} [{label['id']}]({listing.url}) · {listing.district}"
                             f" · {listing.price.label} · {label['reason']}")
                lines.append(f"> {label['quote']}")
                lines.append("")
        lines.append(f"Ще {rest} без нічого схожого.")
        lines.append("")

    with open(REVIEW_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    # read only the frozen copy, not the working data
    settings.storage.store_path = settings.evaluation.store_path
    settings.embedding.db_path = settings.evaluation.db_path

    source = get_listing_source(settings)(settings)
    listing_index = ListingIndex(settings, source)
    store = ListingStore(settings)
    provider = get_provider(settings.llm.provider)(settings=settings)

    dataset = read_json(settings.evaluation.dataset_file)

    drafts = []
    for number, request in enumerate(dataset, start=1):
        logger.info("Request %s of %s", number, len(dataset))
        drafts.append(label_request(provider, listing_index, store, source, request))

    write_json(DRAFT_FILE, drafts)

    listings_by_id = {listing.id: listing for listing in store.read_all()}
    write_review(drafts, listings_by_id)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
