"""Models shared by all modules. Every source turns its own data into Listing."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class Price(BaseModel):
    amount: float | None = None   # None if there is no price or it is not a number
    currency: str | None = None   # e.g. "UAH"
    is_free: bool = False         # listing is marked as free
    label: str = ""               # price as displayed on the site, e.g. "17000 грн"


class Param(BaseModel):
    """One characteristic of a listing (rooms, floor, area, ...)."""
    key: str                         # technical id, e.g. "rooms", "floor"
    name: str = ""                   # label for people, e.g. "Кімнат"
    value: str = ""                  # value for people, e.g. "2"
    value_key: str | None = None     # technical value, if the site has one


# --- metadata for a vector database ---
# A neutral format, so sites and databases do not know about each other:
# a site turns Listing and criteria into it, a database turns it into its own syntax.
MetaValue = str | int | float | bool          # vector databases keep only simple values


class NumberRange(BaseModel):
    """From-to for one numeric metadata field. Empty side = no limit."""
    min: float | None = None
    max: float | None = None


# field -> exact value, range or list (one of its values); a listing must match ALL of them
SearchFilter = dict[str, MetaValue | NumberRange | list[str]]


class Listing(BaseModel):
    """One listing of any source."""
    id: int
    url: str
    title: str
    description: str = ""
    price: Price = Field(default_factory=Price)
    condition: str | None = None       # technical value: "used" or "new"
    city: str | None = None
    district: str | None = None
    region: str | None = None
    category_id: int | None = None     # category of the site (DIM.RIA: realty type id)
    seller_id: int | None = None
    seller_name: str | None = None
    created_at: str | None = None      # as the site returns it
    photos: list[str] = Field(default_factory=list)
    params: list[Param] = Field(default_factory=list)  # all characteristics (rooms, floor, ...)


class LLMResponse(BaseModel):
    text: str = ""
    parsed: Any = None
    tool_calls: list[dict] = []
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


class ListingScore(BaseModel):
    """The model's opinion about one listing. Field descriptions are a part of the prompt."""
    id: int = Field(description="Listing id exactly as given in <listing id=...>")
    score: int = Field(description="0-100: how well the listing fits the buyer's criteria")
    reason: str = Field(description="Short reason in Ukrainian, up to 15 words")
    evidence: list[str] = Field(
        default_factory=list,
        description="Exact quotes from the listing that support the score, not translated",
    )
    missing: list[str] = Field(
        default_factory=list,
        description="Facts the buyer asked for that the listing does not tell, in Ukrainian",
    )


class StoredListing(BaseModel):
    """One record of the json store (shared/listing_store.py)."""
    first_seen: datetime
    last_seen: datetime
    listing: Listing


class ListingScores(BaseModel):
    """The model's answer for a whole batch of listings."""
    scores: list[ListingScore]
