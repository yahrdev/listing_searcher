from pydantic import BaseModel, Field
from typing import Any, Literal

class OlxNamed(BaseModel):
    """City / district / region."""
    id: int | None = None
    name: str | None = None


class OlxLocation(BaseModel):
    city: OlxNamed | None = None
    district: OlxNamed | None = None
    region: OlxNamed | None = None


class OlxParam(BaseModel):
    key: str | None = None                    # technical id, language independent: "price", "state"
    name: str | None = None         # label in the site language (Ukrainian)
    value: Any = None               # shape varies: plain string or an object


class OlxPhoto(BaseModel):
    link: str                       # contains {width}x{height} placeholders


class OlxUser(BaseModel):
    id: int | None = None
    name: str | None = None


class OlxCategory(BaseModel):
    id: int | None = None


class OlxOffer(BaseModel):
    id: int
    url: str
    title: str = ""
    description: str = ""
    created_time: str | None = None
    params: list[OlxParam] = Field(default_factory=list)
    location: OlxLocation = Field(default_factory=OlxLocation)
    photos: list[OlxPhoto] = Field(default_factory=list)
    user: OlxUser | None = None
    category: OlxCategory | None = None


# What the user is looking for on OLX. The field descriptions go to the LLM
# as part of the JSON schema, so they are a part of the prompt too.
class OlxCriteria(BaseModel):
    """What the user is looking for, extracted from the user's free text."""

    query: str = Field(
        description="ONE short search phrase for OLX in Ukrainian: only the item name, "
                    "1-2 words, without size, color, brand or price"
    )
    category: str | None = Field(
        default=None,
        description="General item category, e.g. 'взуття', 'іграшки'",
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
