"""Addresses and request parameters of the DIM.RIA API (docs-developers.ria.com/en/dim_ria)."""
from searcher.dim_ria.dim_ria_models import DimRiaCriteria

PAGE_URLS = {
    "search": "https://developers.ria.com/dom/search",
    "info": "https://developers.ria.com/dom/info/{realty_id}",
    "states": "https://developers.ria.com/dom/states",
    "cities": "https://developers.ria.com/dom/cities/{state_id}",
    "districts": "https://developers.ria.com/dom/cities_districts/{city_id}",
}
SITE_URL = "https://dom.ria.com/uk/"                 # + beautiful_url = link for people
PHOTO_URL = "https://cdn.riastatic.com/photos/"      # + photo file
PHOTO_SIZE = "fl"                    # ".../349619681.jpg" is 404, ".../349619681fl.jpg" works
USER_AGENT = "listing-searcher"
ACCEPT = "application/json"
LANG_UK = 4                                          # lang_id for Ukrainian names

# our words -> DIM.RIA numeric ids
OPERATIONS = {"sale": 1, "rent": 3, "daily_rent": 4}
REALTY_TYPES = {"apartment": 2, "room": 3, "house": 5, "part_of_house": 6,
                "townhouse": 9, "office": 11, "commercial": 21}
CATEGORIES = {"apartment": 1, "room": 40, "house": 4, "part_of_house": 4,
              "townhouse": 4, "office": 13, "commercial": 13}
CURRENCIES = {"USD": 1, "EUR": 2, "UAH": 3}

# characteristic ids used in search
ROOMS = 209
FLOOR = 227
AREA_BY_CATEGORY = {1: 214, 13: 214, 4: 215, 30: 215, 40: 215}   # total area has different ids


def build_params(criteria: DimRiaCriteria, operation: str, page: int, state_id: int | None,
                 city_id: int | None, district_id: int | None) -> dict:
    """Search parameters. Empty criteria fields are not sent. api_key is added in get_main_page.

    DIM.RIA has no text search: every wish of the user becomes a separate number.
    Example. The user writes:
        "I want to rent a 2-room apartment in Kyiv, Pecherskyi district, for up to 20 000 UAH"
    The LLM fills DimRiaCriteria:
        realty_type="apartment", state="Київська", city="Київ",
        districts=["Печерський"], rooms={min: 2, max: 2}, price={max: 20000}, currency="UAH"
    operation comes from config (settings.source.dim_ria_operation), the user cannot change it.
    This function turns it into numbers (see the dictionaries above):
        operation_type=3                  <- long-term rent (3 = rent)
        realty_type=2                     <- apartment
        category=1                        <- housing
        state_id=10                       <- Kyiv oblast  (found by get_location_ids)
        city_id=10                        <- Kyiv         (found by get_location_ids)
        district_id=15189                 <- Pecherskyi   (found by get_location_ids)
        characteristic[209][from]=2       <- rooms from 2
        characteristic[209][to]=2         <- rooms to 2
        price_cur=3                       <- hryvnias (3 = UAH)
        price_to=20000                    <- up to 20 000
    httpx then builds the final URL from these params:
        https://developers.ria.com/dom/search?operation_type=3&realty_type=2&category=1
            &state_id=10&city_id=10&district_id=15189
            &characteristic[209][from]=2&characteristic[209][to]=2
            &price_cur=3&price_to=20000&api_key=...
    Wishes that have no number (balcony, pets, renovation) go to criteria.notes:
    they are not sent to the site, the LLM checks them later in the description.
    """
    params = {"page": page, "sort": "created_at",
              "operation_type": OPERATIONS[operation]}     # from config, not from the user

    category = None
    if criteria.realty_type:
        params["realty_type"] = REALTY_TYPES[criteria.realty_type]
        category = CATEGORIES[criteria.realty_type]
        params["category"] = category

    if state_id is not None:
        params["state_id"] = state_id
    if city_id is not None:
        params["city_id"] = city_id
    if district_id is not None:
        params["district_id"] = district_id

    if criteria.rooms:
        add_range(params, ROOMS, criteria.rooms.min, criteria.rooms.max)
    if criteria.floor:
        add_range(params, FLOOR, criteria.floor.min, criteria.floor.max)
    if criteria.area and category is not None:   # area id depends on the category
        add_range(params, AREA_BY_CATEGORY[category], criteria.area.min, criteria.area.max)

    price = criteria.price
    if price and (price.min is not None or price.max is not None):
        params["price_cur"] = CURRENCIES[criteria.currency]   # price does not work without it
        if price.min is not None:
            params["price_from"] = price.min
        if price.max is not None:
            params["price_to"] = price.max
    return params


def add_range(params: dict, characteristic: int, value_from, value_to) -> None:
    """Adds characteristic[209][from]=1 style parameters."""
    if value_from is not None:
        params[f"characteristic[{characteristic}][from]"] = value_from
    if value_to is not None:
        params[f"characteristic[{characteristic}][to]"] = value_to


def build_headers():
    return {"User-Agent": USER_AGENT, "accept": ACCEPT}


def build_api_url(name: str, **ids) -> str:
    """build_api_url("info", realty_id=123) -> .../dom/info/123"""
    return PAGE_URLS[name].format(**ids)
