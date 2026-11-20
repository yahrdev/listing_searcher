# searcher/bon/bon_filters.py
# Quick filters that need no LLM. They run BEFORE the analyzer.
# Rule for every filter: if the value is unknown, KEEP the listing.
from searcher.bon.bon_models import BonCriteria
from shared.models import Listing, Param


def find_param(listing: Listing, key: str) -> Param | None:
    """Find one characteristic of the listing by its technical key."""
    for param in listing.params:
        if param.key == key:
            return param
    return None


def matches_criteria(listing: Listing, criteria: BonCriteria) -> bool:
    """Return True if the listing passes all code-only filters."""
    if not price_ok(listing, criteria):
        return False
    if not condition_ok(listing, criteria):
        return False
    if not size_ok(listing, criteria):
        return False
    if not color_ok(listing, criteria):
        return False
    if not city_ok(listing, criteria):
        return False
    if not rooms_ok(listing, criteria):
        return False
    if not district_ok(listing, criteria):
        return False
    return True


def rooms_ok(listing: Listing, criteria: BonCriteria) -> bool:
    if not criteria.rooms:
        return True
    param = find_param(listing, "rooms")         # value like "3 кімнати"
    if param is None:
        return True                              # unknown -> keep
    number = "".join(ch for ch in param.value if ch.isdigit())
    if not number:
        return True
    return int(number) == criteria.rooms


def district_ok(listing: Listing, criteria: BonCriteria) -> bool:
    if not criteria.district or not listing.district:
        return True                              # unknown -> keep
    wanted = criteria.district.strip().lower().replace("район", "").strip()
    return wanted in listing.district.lower()    # "шевченківський" in "шевченківський р-н"


def price_ok(listing: Listing, criteria: BonCriteria) -> bool:
    price = listing.price

    if price.is_free:
        amount = 0
    else:
        amount = price.amount
    if amount is None:
        return True                      # price unknown -> keep

    if price.currency and criteria.currency and price.currency != criteria.currency:
        return True                      # different currency, cannot compare -> keep

    if criteria.min_price is not None and amount < criteria.min_price:
        return False
    if criteria.max_price is not None and amount > criteria.max_price:
        return False
    return True


def condition_ok(listing: Listing, criteria: BonCriteria) -> bool:
    """Both values are technical: "new" or "used"."""
    if not criteria.condition:
        return True
    if listing.condition not in ("new", "used"):
        return True                      # unknown -> keep
    return listing.condition == criteria.condition


def size_ok(listing: Listing, criteria: BonCriteria) -> bool:
    if not criteria.size:
        return True
    param = find_param(listing, "size")
    if param is None:
        return True                      # seller did not fill the size -> keep
    wanted = criteria.size.strip().lower()
    actual = param.value.strip().lower() # sellers sometimes add spaces: "36 "
    return actual == wanted


def color_ok(listing: Listing, criteria: BonCriteria) -> bool:
    if not criteria.color:
        return True
    param = find_param(listing, "color")
    if param is None:
        return True                      # seller did not fill the color -> keep
    if param.value_key == "multicolor":
        return True                      # a multicolor item may contain our color -> keep
    wanted = criteria.color.strip().lower()
    actual = param.value.strip().lower()
    return wanted in actual              # "синій" is found in "темно-синій"


def city_ok(listing: Listing, criteria: BonCriteria) -> bool:
    if not criteria.city or not listing.city:
        return True
    return criteria.city.strip().lower() == listing.city.strip().lower()
