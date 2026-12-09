# searcher/dim_ria/dim_ria_filters.py
# Quick filters that need no LLM. They run BEFORE the analyzer.
# Rule for every filter: if the value is unknown, KEEP the listing.
# The site already filters by these values; this is a second check.
from searcher.dim_ria.dim_ria_models import DimRiaCriteria, FloatRange, IntRange
from shared.models import Listing, Param


def find_param(listing: Listing, key: str) -> Param | None:
    """Find one characteristic of the listing by its technical key."""
    for param in listing.params:
        if param.key == key:
            return param
    return None


def param_number(listing: Listing, key: str) -> float | None:
    """Value of a numeric characteristic, or None if it is missing."""
    param = find_param(listing, key)
    if param is None:
        return None
    try:
        return float(param.value)
    except ValueError:
        return None


def matches_criteria(listing: Listing, criteria: DimRiaCriteria) -> bool:
    """Return True if the listing passes all code-only filters."""
    if not price_ok(listing, criteria):
        return False
    if not in_range(param_number(listing, "rooms"), *bounds(criteria.rooms)):
        return False
    if not in_range(param_number(listing, "total_area"), *bounds(criteria.area)):
        return False
    if not in_range(param_number(listing, "floor"), *bounds(criteria.floor)):
        return False
    return True


def price_ok(listing: Listing, criteria: DimRiaCriteria) -> bool:
    price = listing.price
    if price.amount is None:
        return True                      # price unknown -> keep
    if price.currency and price.currency != criteria.currency:
        return True                      # different currency, cannot compare -> keep
    return in_range(price.amount, *bounds(criteria.price))


def bounds(value_range: IntRange | FloatRange | None) -> tuple:
    """Range -> (min, max). No range -> (None, None), i.e. no limit."""
    if value_range is None:
        return None, None
    return value_range.min, value_range.max


def in_range(value: float | None, value_from: float | None, value_to: float | None) -> bool:
    if value is None:
        return True                      # unknown -> keep
    if value_from is not None and value < value_from:
        return False
    if value_to is not None and value > value_to:
        return False
    return True
