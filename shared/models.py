# models.py
# Shared models: produced by `searcher`, consumed by `anylazer` and the rest of the project.
from pydantic import BaseModel, Field
from typing import Any


class Price(BaseModel):
    amount: float | None = None   # None if there is no price or it is not a number
    currency: str | None = None   # e.g. "UAH"
    is_free: bool = False         # listing is marked as free
    label: str = ""               # price as displayed on the site, e.g. "370 грн."


class Param(BaseModel):
    """One characteristic of a listing (size, color, brand, ...)."""
    key: str                         # technical id, e.g. "size", "color"
    name: str = ""                   # label for people, e.g. "Розмір"
    value: str = ""                  # value for people, e.g. "43", "Синій"
    value_key: str | None = None     # technical value, e.g. "used", "multicolor"


# --- metadata for a vector database ---
# Neutral format: no site and no database knows about the other.
# The site turns Listing and criteria into it; the database turns it into its own syntax.
MetaValue = str | int | float | bool          # vector databases keep only simple values


class NumberRange(BaseModel):
    """From-to for one numeric metadata field. Empty side = no limit."""
    min: float | None = None
    max: float | None = None


# field -> exact value or range; a listing must match ALL of them
SearchFilter = dict[str, MetaValue | NumberRange]


class Listing(BaseModel):
    """A single listing. Shared across searcher, anylazer and other modules."""
    id: int
    url: str
    title: str
    description: str = ""
    price: Price = Field(default_factory=Price)
    condition: str | None = None       # technical value: "used" or "new"
    city: str | None = None
    district: str | None = None
    region: str | None = None
    category_id: int | None = None     # OLX numeric category id (optional, useful for filtering)
    seller_id: int | None = None
    seller_name: str | None = None
    created_at: str | None = None      # ISO timestamp as returned by OLX
    photos: list[str] = Field(default_factory=list)
    params: list[Param] = Field(default_factory=list)  # all characteristics (size, color, ...)


class LLMResponse(BaseModel):
    text: str = ""
    parsed: Any = None
    tool_calls: list[dict] = []
    stop_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None



class ListingScore(BaseModel):
    """The model's opinion about ONE listing."""
    id: int = Field(description="Listing id exactly as given in <listing id=...>")
    score: int = Field(description="0-100: how well the listing fits the buyer's criteria")
    reason: str = Field(description="Short reason in Ukrainian, up to 15 words")
    missing: list[str] = Field(
        default_factory=list,
        description="Facts the buyer asked for that the listing does not tell, in Ukrainian",
    )


class ListingScores(BaseModel):
    """The model's answer for a whole batch of listings."""
    scores: list[ListingScore]



