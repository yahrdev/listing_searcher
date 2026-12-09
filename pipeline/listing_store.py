# pipeline/listing_store.py
import os
from datetime import datetime

from pipeline.file_manager import read_json, write_json
from shared.models import Listing


class ListingStore:
    """One shared file per site with EVERY listing we have ever loaded,
    also the ones that did not pass the filters. Later it is the base for embeddings.

    File: data/listings/<source>.json
    {
      "349619681": {"first_seen": "...", "last_seen": "...", "listing": {...}},
      ...
    }
    A listing is stored once, under its id. If we see it again, the data and last_seen are updated.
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
