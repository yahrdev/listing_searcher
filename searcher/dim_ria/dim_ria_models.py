from typing import Any, Literal

from pydantic import BaseModel, Field


class DimRiaState(BaseModel):
    """One oblast from /dom/states."""
    stateID: int
    name: str = ""                  # oblast name, e.g. "Київська"
    region_name: str = ""           # oblast centre, e.g. "Київ"


class DimRiaCity(BaseModel):
    """One city from /dom/cities/{state_id}."""
    cityID: int
    stateID: int | None = None
    name: str = ""


class DimRiaDistrict(BaseModel):
    """One district from /dom/cities_districts/{city_id}: administrative ("Шевченківський")
    or a smaller area ("Кудрявець"). Search accepts both as district_id."""
    area_id: int
    name: str = ""
    isAdministrative: int = 0


class DimRiaSearchResult(BaseModel):
    """Answer of /dom/search: only ids, no listing data."""
    items: list[int] = Field(default_factory=list)
    count: int = 0


class DimRiaPhoto(BaseModel):
    id: int | None = None
    file: str | None = None         # path like "dom/photo/8070/.../80704539.jpg"


class DimRiaOffer(BaseModel):
    """One listing from /dom/info/{id}. Only the fields we use."""
    realty_id: int
    beautiful_url: str | None = None          # seo part of the link on dom.ria.com
    description: str | None = None            # Russian
    description_uk: str | None = None         # Ukrainian
    realty_type_id: int | None = None
    # names come in Russian; the same field with _uk is Ukrainian
    realty_type_name: str | None = None       # e.g. "Квартира"
    realty_type_name_uk: str | None = None
    advert_type_name: str | None = None       # sale / rent
    advert_type_name_uk: str | None = None
    rooms_count: int | None = None
    total_square_meters: float | None = None
    living_square_meters: float | None = None
    kitchen_square_meters: float | None = None
    floor: int | None = None
    floors_count: int | None = None
    wall_type: str | None = None
    wall_type_uk: str | None = None
    price: float | None = None
    price_total: float | None = None
    currency_type: str | None = None          # "$", "€", "грн"
    city_name: str | None = None              # "Киев"
    city_name_uk: str | None = None           # "Київ"
    district_name: str | None = None
    district_name_uk: str | None = None
    state_name: str | None = None
    state_name_uk: str | None = None
    street_name: str | None = None
    street_name_uk: str | None = None
    user_id: int | None = None
    user: Any = None                          # shape is not described in the docs
    created_at: str | None = None
    photos: Any = None                        # object {photo_id: {...}}, may be [] when empty


class IntRange(BaseModel):
    """From-to for whole numbers (rooms, floor). Empty side = no limit."""
    min: int | None = None
    max: int | None = None


class FloatRange(BaseModel):
    """From-to for numbers with a fraction (area, price). Empty side = no limit."""
    min: float | None = None
    max: float | None = None


# What the user is looking for on DIM.RIA. The field descriptions go to the LLM
# as part of the JSON schema, so they are a part of the prompt too.
# NOTE: the API rejects more than 12 optional fields ("Schema is too complex"),
# so every from/to pair is one range field: rooms_from + rooms_to -> rooms.
class DimRiaCriteria(BaseModel):
    """What the user is looking for, extracted from the user's free text."""

    # no "operation" here: it comes from config (settings.source.dim_ria_operation)
    realty_type: Literal["apartment", "room", "house", "part_of_house",
                         "townhouse", "office", "commercial"] | None = Field(
        default=None, description="Type of the property, only if the user said",
    )
    state: str | None = Field(
        default=None,
        description="Oblast in Ukrainian as one word, e.g. 'Київська', 'Львівська'. "
                    "Fill it also when the user names only the city",
    )
    city: str | None = Field(default=None, description="City in Ukrainian, e.g. 'Київ'")
    districts: list[str] | None = Field(
        default=None,
        description="City districts and micro-districts the user requires (not only wishes), "
                    "in Ukrainian in the nominative case, "
                    "e.g. ['Шевченківський'], ['Позняки', 'Осокорки']",
    )
    rooms: IntRange | None = Field(
        default=None, description="Number of rooms. '3 rooms' is min 3, max 3",
    )
    area: FloatRange | None = Field(default=None, description="Total area, m2")
    floor: IntRange | None = Field(
        default=None, description="Floor. 'not higher than 3' is max 3",
    )
    price: FloatRange | None = Field(
        default=None, description="Price. 'up to 500' is max 500",
    )
    currency: Literal["USD", "EUR", "UAH"] = Field(
        default="UAH",
        description="Currency of the price the user gave. If no currency was said: UAH",
    )
    notes: str | None = Field(
        default=None,
        description="The user's request text for the search: as close to the original "
                    "as possible, without greetings, thanks, names and contacts",
    )
