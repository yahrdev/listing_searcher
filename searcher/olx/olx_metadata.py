# searcher/olx/olx_metadata.py
# Listing and OlxCriteria -> neutral metadata and filter (format: shared/models.py).
# The keys must be the same in both functions: the filter is checked against the metadata.
# Not here: color (olx_filters.py finds "синій" inside "темно-синій", an exact filter cannot).
from searcher.olx.olx_filters import find_param
from searcher.olx.olx_models import OlxCriteria
from shared.models import Listing, MetaValue, NumberRange, SearchFilter
from shared.text import normalize


def listing_metadata(listing: Listing) -> dict[str, MetaValue]:
    """One listing -> simple values to filter by. Unknown values are left out."""
    price = listing.price
    size = find_param(listing, "size")
    values = {
        "city": text(listing.city),
        "size": text(size.value) if size else None,
        "condition": listing.condition,                  # "new" or "used"
        "price": 0.0 if price.is_free else price.amount,
        "currency": price.currency,
    }
    return {key: value for key, value in values.items() if value is not None}


def criteria_filter(criteria: OlxCriteria) -> SearchFilter:
    """Criteria -> filter with the same keys as listing_metadata. Empty fields = no limit."""
    result: SearchFilter = {}

    if criteria.city:
        result["city"] = normalize(criteria.city)
    if criteria.size:
        result["size"] = normalize(criteria.size)
    if criteria.condition:
        result["condition"] = criteria.condition

    if criteria.min_price is not None or criteria.max_price is not None:
        result["price"] = NumberRange(min=criteria.min_price, max=criteria.max_price)
        result["currency"] = criteria.currency     # a price means nothing without its currency

    return result


def text(value: str | None) -> str | None:
    return normalize(value) if value else None
