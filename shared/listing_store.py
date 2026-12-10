"""Json store: all listings we have, one file per source."""
import os
from datetime import datetime

from shared.file_manager import read_json, write_json
from shared.models import Listing, StoredListing


class ListingStore:
    """One file per source with every listing that ingestion has loaded.
    It is the source of truth: the vector database keeps only vectors and
    metadata, and the full listings are read from here by id.

    File: data/listings/<source>.json
    {
      "349619681": {"first_seen": "...", "last_seen": "...", "listing": {...}},
      ...
    }
    A listing is stored once, under its id. Adding it again updates the data and last_seen.
    """

    def __init__(self, settings):
        os.makedirs(settings.storage.store_path, exist_ok=True)
        self._path = os.path.join(settings.storage.store_path, f"{settings.current_source}.json")

    def add(self, listings: list[Listing]) -> None:
        if not listings:
            return
        data = read_json(self._path) or {}
        now = datetime.now().isoformat(timespec="seconds")
        for listing in listings:
            key = str(listing.id)
            old = data.get(key)
            data[key] = {
                "first_seen": old["first_seen"] if old else now,
                "last_seen": now,
                "listing": listing.model_dump(mode="json"),
            }
        write_json(self._path, data)

    def read_all(self) -> list[Listing]:
        data = read_json(self._path) or {}
        return [Listing.model_validate(item["listing"]) for item in data.values()]

    def update_last_seen(self, ids: list[int]) -> None:
        """The site still has these listings: set last_seen to now.
        Only the date changes. An id that is not in the file is skipped."""
        if not ids:
            return
        data = read_json(self._path) or {}
        now = datetime.now().isoformat(timespec="seconds")
        for listing_id in ids:
            item = data.get(str(listing_id))        # keys in json are always str
            if item is not None:
                item["last_seen"] = now
        write_json(self._path, data)

    def delete(self, ids: list[int]) -> None:
        """Remove these listings from the file (for example, they are gone from the site).
        An id that is not in the file is skipped."""
        if not ids:
            return
        data = read_json(self._path) or {}
        for listing_id in ids:
            data.pop(str(listing_id), None)        # keys in json are always str
        write_json(self._path, data)

    def read_ids(self) -> list[int]:
        """Only the ids of all listings in the file."""
        data = read_json(self._path) or {}
        result = []
        for key in data.keys():
            result.append(int(key))                # keys in json are always str
        return result

    def read_all_stored(self) -> list[StoredListing]:
        """Every record of the file: listing + first_seen + last_seen."""
        data = read_json(self._path) or {}
        result = []
        for item in data.values():
            result.append(StoredListing.model_validate(item))
        return result

    def read_by_ids(self, ids: list[int]) -> list[Listing]:
        """Only the listings with these ids, in the same order as ids.
        An id that is not in the file is skipped."""
        data = read_json(self._path) or {}
        result = []
        for listing_id in ids:
            item = data.get(str(listing_id))       # keys in json are always str
            if item is not None:
                result.append(Listing.model_validate(item["listing"]))
        return result
