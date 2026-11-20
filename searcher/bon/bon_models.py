from pydantic import BaseModel, Field
from typing import Literal


class BonParam(BaseModel):
    """One characteristic from the listing page, e.g. "Стан": "Новий"."""
    name: str                       # label in Ukrainian
    value: str


class BonOffer(BaseModel):
    """One listing, read from its HTML page (bon.ua has no API)."""
    id: int                         # "№ 101906791" on the page
    url: str
    title: str = ""
    description: str = ""           # HTML, cleaned later
    price_amount: str | None = None # as on the page: "19", "1 200"
    price_currency: str | None = None   # "грн.", "$", "€"
    price_label: str = ""           # what the page shows, e.g. "19 грн."
    city: str | None = None
    region: str | None = None       # "Київська обл."
    created: str | None = None      # "27.02.2025"
    seller_id: int | None = None
    seller_name: str | None = None
    photos: list[str] = Field(default_factory=list)
    params: list[BonParam] = Field(default_factory=list)


# What the user is looking for on bon.ua. The field descriptions go to the LLM
# as part of the JSON schema, so they are a part of the prompt too.
class BonCriteria(BaseModel):
    """What the user is looking for, extracted from the user's free text."""

    query: str = Field(
        description="ONE short search phrase for bon.ua in Ukrainian: only the item name, "
                    "1-2 words, without size, color, brand or price"
    )
    # NOTE: the API accepts at most 12 optional fields here ("Schema is too complex" with 13).
    # "category" from OlxCriteria was removed: the code never used it, "section" does its job.
    section: Literal["apartment_rent", "apartment_sale", "house_rent", "house_sale",
                     "room_rent"] | None = Field(
        default=None,
        description="Only for real estate: which section of the site to search. "
                    "Rent if the user wants to rent, sale if the user wants to buy. "
                    "If the user did not say, use rent",
    )
    rooms: int | None = Field(default=None, description="Number of rooms, only for real estate")
    district: str | None = Field(
        default=None,
        description="City district in Ukrainian, one word, e.g. 'Шевченківський'",
    )
    brand: str | None = Field(default=None, description="Brand if mentioned")
    size: str | None = Field(
        default=None,
        description="Size exactly as the user wrote it, e.g. '41', 'M'",
    )
    color: str | None = Field(
        default=None, description="Color in Ukrainian, e.g. 'синій'"
    )
    condition: Literal["new", "used"] | None = Field(
        default=None, description="new or used, only if the user said"
    )
    min_price: float | None = None
    max_price: float | None = None
    currency: str = "UAH"
    city: str | None = None
    age_months: int | None = Field(
        default=None, description="Child age in months, for kids items"
    )
    notes: str | None = Field(
        default=None,
        description="Any other wish that does not fit the fields above",
    )
