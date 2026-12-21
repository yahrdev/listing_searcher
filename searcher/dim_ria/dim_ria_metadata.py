"""Listing and DimRiaCriteria -> neutral metadata and filter (format: shared/models.py).

The keys must be the same in both functions: the filter is checked against the metadata.
Unlike dim_ria_filters.py, a database drops a listing with an unknown value
(no field = no match), and compares the price only in the same currency.
"""
from knowledge_graph.locations_graph import LocationGraph
from searcher.dim_ria.dim_ria_filters import param_number
from searcher.dim_ria.dim_ria_models import DimRiaCriteria, FloatRange, IntRange
from searcher.dim_ria.dim_ria_url import REALTY_TYPES
from shared.models import Listing, MetaValue, NumberRange, SearchFilter
from shared.text import normalize


def listing_metadata(listing: Listing) -> dict[str, MetaValue]:
    """One listing -> simple values to filter by. Unknown values are left out."""
    values = {
        "realty_type_id": listing.category_id,           # DIM.RIA realty_type_id, 2 = apartment
        "region": text(listing.region),
        "city": text(listing.city),
        "district": text(listing.district),
        "rooms": param_number(listing, "rooms"),
        "total_area": param_number(listing, "total_area"),
        "floor": param_number(listing, "floor"),
        "price": listing.price.amount,
        "currency": listing.price.currency,
    }
    return {key: value for key, value in values.items() if value is not None}


def criteria_filter(criteria: DimRiaCriteria, location_graph: LocationGraph) -> SearchFilter:
    """Criteria -> filter with the same keys as listing_metadata. Empty fields = no limit."""
    result: SearchFilter = {}

    if criteria.realty_type:
        result["realty_type_id"] = REALTY_TYPES[criteria.realty_type]

    # a listing keeps a micro-district ("Нивки"), the user may name an administrative
    # district ("Шевченківський"): the graph turns the names into all micro-districts
    if criteria.districts:
        result["district"] = [normalize(name) for name in location_graph.expand(criteria.districts)]

    for key, value in (("region", criteria.state),
                       ("city", criteria.city)):
        if value:
            result[key] = normalize(value)

    for key, value_range in (("rooms", criteria.rooms),
                             ("total_area", criteria.area),
                             ("floor", criteria.floor)):
        number_range = to_number_range(value_range)
        if number_range:
            result[key] = number_range

    price = to_number_range(criteria.price)
    if price:
        result["price"] = price
        result["currency"] = criteria.currency     # a price means nothing without its currency

    return result


def to_number_range(value_range: IntRange | FloatRange | None) -> NumberRange | None:
    """Site range -> neutral range. A range with both sides empty is no limit."""
    if value_range is None or (value_range.min is None and value_range.max is None):
        return None
    return NumberRange(min=value_range.min, max=value_range.max)


def text(value: str | None) -> str | None:
    """Same form as in criteria_filter, so "Київ" == "київ"."""
    return normalize(value) if value else None
