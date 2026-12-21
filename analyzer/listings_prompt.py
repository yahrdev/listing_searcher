"""User message for scoring: the criteria and a batch of listings.

The system prompt is not here: every source has its own (source.scoring_prompt).
"""
from pydantic import BaseModel

from shared.models import Listing


def format_criteria(criteria: BaseModel) -> str:
    """Turn criteria of any source into lines like 'city: Київ'. Empty fields are skipped."""
    lines = []
    for field, value in criteria.model_dump().items():
        if field == "query":         # the search phrase is not needed for scoring
            continue
        if field == "notes":         # the model reads the wishes in the user's own words
            continue
        if value is None:
            continue
        lines.append(f"{field}: {value}")
    return "\n".join(lines)


def format_listing(listing: Listing, max_description_chars: int) -> str:
    """Turn one listing into a short text block with only what the model needs.

    description_is_cut tells the model that it does not see the whole description.
    """
    if listing.price.label:
        price = listing.price.label
    else:
        price = "not specified"

    # e.g. "Кімнат: 2; Поверх: 3"
    param_parts = []
    for param in listing.params:
        param_parts.append(f"{param.name}: {param.value}")
    params_text = "; ".join(param_parts)

    description = listing.description
    is_cut = len(description) > max_description_chars
    if is_cut:
        description = description[:max_description_chars] + "..."

    return (
        f'<listing id="{listing.id}">\n'
        f"title: {listing.title}\n"
        f"price: {price}\n"
        f"condition: {listing.condition}\n"
        f"city: {listing.city}\n"
        f"params: {params_text}\n"
        f"description_is_cut: {is_cut}\n"
        f"description: {description}\n"
        f"</listing>"
    )


def build_user_message(user_text: str, criteria: BaseModel, listings: list[Listing],
                       max_description_chars: int) -> list[dict]:
    """Content for request_to_llm: the user's text, the criteria, then all listings.

    The user's text goes as it is: words like "бажано" or "обов'язково" are lost
    if only the notes from the criteria are sent.
    """
    parts = ["<request>\n" + user_text + "\n</request>",
             "<criteria>\n" + format_criteria(criteria) + "\n</criteria>"]
    for listing in listings:
        parts.append(format_listing(listing, max_description_chars))

    text = "\n\n".join(parts)
    return [{"type": "text", "text": text}]
