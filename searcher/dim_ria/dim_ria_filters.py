"""Filters in code, without the LLM.

matches_criteria: a second check after the site search. An unknown value keeps the listing.
matches_target: used by ingestion. An unknown value drops the listing (see same_text).
"""
from searcher.dim_ria.dim_ria_models import DimRiaCriteria, FloatRange, IntRange
from searcher.dim_ria.dim_ria_url import REALTY_TYPES
from shared.models import Listing, Param
from shared.text import normalize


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


def matches_target(listing: Listing, criteria: DimRiaCriteria) -> bool:
    """Does a stored listing belong to this ingestion target?
    Ingestion compares only these listings with the ids that the site gives for the target."""
    if criteria.realty_type:
        if listing.category_id != REALTY_TYPES[criteria.realty_type]:
            return False
    if not same_text(listing.region, criteria.state):
        return False
    if not same_text(listing.city, criteria.city):
        return False
    # works for a micro-district ("Шулявка"): DIM.RIA keeps a micro-district in the listing,
    # so an administrative district ("Шевченківський") will not match
    if not in_list(listing.district, criteria.districts):
        return False
    # rooms, area, floor, price
    return matches_criteria(listing, criteria)


def same_text(listing_value: str | None, target_value: str | None) -> bool:
    # the opposite rule to matches_criteria: unknown -> not in the target,
    # so a listing that maybe is not from this target is never marked as gone
    if not target_value:
        return True                      # the target has no limit here
    if not listing_value:
        return False                     # unknown -> NOT in the target
    return normalize(listing_value) == normalize(target_value)


def in_list(listing_value: str | None, target_values: list[str] | None) -> bool:
    # the same rule as same_text, for a list: is the listing value one of the target values
    if not target_values:
        return True                      # the target has no limit here
    if not listing_value:
        return False                     # unknown -> NOT in the target
    return normalize(listing_value) in [normalize(value) for value in target_values]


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
