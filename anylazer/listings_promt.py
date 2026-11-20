# anylazer/listings_promt.py
# Builds the user message from the criteria and a list of Listing.
# The system prompt itself belongs to the source (source.scoring_prompt).
from pydantic import BaseModel

from shared.models import Listing

MAX_DESCRIPTION_CHARS = 500   # long descriptions cost tokens


def format_criteria(criteria: BaseModel) -> str:
    """Turn criteria of any source into lines like 'size: 41'. Empty fields are skipped."""
    lines = []
    for field, value in criteria.model_dump().items():
        if field == "query":         # the search phrase is not needed for the review
            continue
        if value is None:
            continue
        lines.append(f"{field}: {value}")
    return "\n".join(lines)


def format_listing(listing: Listing) -> str:
    """Turn one Listing into a short text block. Only what the model needs."""
    # price
    if listing.price.label:
        price = listing.price.label
    else:
        price = "not specified"

    # params: "Розмір: 41; Колір: Синій"
    param_parts = []
    for param in listing.params:
        param_parts.append(f"{param.name}: {param.value}")
    params_text = "; ".join(param_parts)

    # description: cut if too long
    description = listing.description
    if len(description) > MAX_DESCRIPTION_CHARS:
        description = description[:MAX_DESCRIPTION_CHARS] + "..."

    return (
        f'<listing id="{listing.id}">\n'
        f"title: {listing.title}\n"
        f"price: {price}\n"
        f"condition: {listing.condition}\n"
        f"city: {listing.city}\n"
        f"params: {params_text}\n"
        f"description: {description}\n"
        f"</listing>"
    )


def build_user_message(criteria: BaseModel, listings: list[Listing]) -> list[dict]:
    """Build the content for request_to_LLM: criteria first, then all listings."""
    parts = ["<criteria>\n" + format_criteria(criteria) + "\n</criteria>"]
    for listing in listings:
        parts.append(format_listing(listing))

    text = "\n\n".join(parts)
    return [{"type": "text", "text": text}]