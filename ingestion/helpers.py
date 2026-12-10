"""Small steps of ingestion: read targets, compare ids, write listings."""
from shared.file_manager import read_json
from shared.listing_store import ListingStore
from shared.models import Listing, StoredListing


def read_targets(settings, source_name, criteria_model):
    """Targets of one source from targets.json, as criteria of this source."""
    data = read_json(settings.ingestion.target_file_name)
    result = []
    for item in data[source_name]:
        result.append(criteria_model.model_validate(item))
    return result


def read_db(settings, source, criteria) -> list[StoredListing]:
    """Listings from the json store that belong to this target (criteria).
    source: the site object, it knows how to check its own criteria."""
    all_stored = ListingStore(settings).read_all_stored()
    result = []
    for item in all_stored:
        if source.matches_target(item.listing, criteria):
            result.append(item)
    return result


def write_db(settings, listings: list[Listing]) -> None:
    ListingStore(settings).add(listings)


def new_ids(source_ids: list[int], db_ids: list[int]) -> list[int]:
    """Ids that are on the site, but not in our store yet: they must be loaded.
    db_ids: all ids of the store, not only of this target. Targets can overlap,
    and a listing found by another target must not be loaded again."""
    db_ids = set(db_ids)
    result = []
    for si in source_ids:
        if si not in db_ids:
            result.append(si)
    return result


def delete_ids(source_ids: list[int], db_ids: list[int]) -> list[int]:
    """Ids that are in our store, but not on the site any more: they are gone.
    db_ids: ids of this target only (read_db), otherwise listings of other
    targets would look gone too."""
    source_ids = set(source_ids)
    result = []
    for di in db_ids:
        if di not in source_ids:
            result.append(di)
    return result
