# searcher/dim_ria/dim_ria_url.py
# Addresses and request parameters of the DIM.RIA API (docs-developers.ria.com/en/dim_ria).
from searcher.dim_ria.dim_ria_models import DimRiaCriteria

PAGE_URLS = {
    "search": "https://developers.ria.com/dom/search",
    "info": "https://developers.ria.com/dom/info/{realty_id}",
    "states": "https://developers.ria.com/dom/states",
    "cities": "https://developers.ria.com/dom/cities/{state_id}",
}
SITE_URL = "https://dom.ria.com/uk/"                 # + beautiful_url = link for people
PHOTO_URL = "https://cdn.riastatic.com/photos/"      # + photo file
PHOTO_SIZE = "fl"                                    # ".../349619681.jpg" is 404, ".../349619681fl.jpg" works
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


def build_params(criteria: DimRiaCriteria, page: int,
                 state_id: int | None, city_id: int | None) -> dict:
    """Search parameters. Empty criteria fields are not sent. api_key is added in get_main_page.

    DIM.RIA has NO text search: every wish of the user becomes a separate number.
    Example. The user writes:
        "I want to buy a 2-room apartment in Kyiv for up to 70 000 dollars"
    The LLM fills DimRiaCriteria:
        operation="sale", realty_type="apartment", state="Київська", city="Київ",
        rooms_from=2, rooms_to=2, max_price=70000, currency="USD"
    This function turns it into numbers (see the dictionaries above):
        operation_type=1                  <- buy (1 = sale)
        realty_type=2                     <- apartment
        category=1                        <- housing
        state_id=10                       <- Kyiv oblast  (found by get_location_ids)
        city_id=10                        <- Kyiv         (found by get_location_ids)
        characteristic[209][from]=2       <- rooms from 2
        characteristic[209][to]=2         <- rooms to 2
        price_cur=1                       <- dollars (1 = USD)
        price_to=70000                    <- up to 70 000
    httpx then builds the final URL from these params:
        https://developers.ria.com/dom/search?operation_type=1&realty_type=2&category=1
            &state_id=10&city_id=10&characteristic[209][from]=2&characteristic[209][to]=2
            &price_cur=1&price_to=70000&api_key=...
    Wishes that have no number (balcony, pets, renovation) go to criteria.notes:
    they are not sent to the site, the LLM checks them later in the description.
    """
    params = {"page": page, "sort": "created_at",
              "operation_type": OPERATIONS[criteria.operation]}

    category = None
    if criteria.realty_type:
        params["realty_type"] = REALTY_TYPES[criteria.realty_type]
        category = CATEGORIES[criteria.realty_type]
        params["category"] = category

    if state_id is not None:
        params["state_id"] = state_id
    if city_id is not None:
        params["city_id"] = city_id

    add_range(params, ROOMS, criteria.rooms_from, criteria.rooms_to)
    add_range(params, FLOOR, criteria.floor_from, criteria.floor_to)
    if category is not None:            # area id depends on the category
        add_range(params, AREA_BY_CATEGORY[category], criteria.area_from, criteria.area_to)

    if criteria.min_price is not None or criteria.max_price is not None:
        params["price_cur"] = CURRENCIES[criteria.currency]   # price does not work without it
        if criteria.min_price is not None:
            params["price_from"] = criteria.min_price
        if criteria.max_price is not None:
            params["price_to"] = criteria.max_price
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
