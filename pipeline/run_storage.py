"""Files of one search run: criteria, found listings and their scores.

Folder: data/runs/<source>/<request id>/. The request id is made from the
request text, so the same text uses the same folder (and its saved results).
"""
import hashlib
import os
import time

from pydantic import BaseModel, ValidationError

from shared.errors import StorageError
from shared.file_manager import create_folder, read_json, write_json
from shared.models import Listing, ListingScore


class RunStorage:

    def __init__(self, settings, user_text: str):
        self._names = settings.storage
        self.folder_name = make_request_id(user_text)
        # the same text on another site is another run
        source_path = os.path.join(settings.storage.files_path, settings.current_source)
        self._folder = create_folder(source_path, self.folder_name)

    def listings_are_fresh(self, max_age_hours: int) -> bool:
        path = self._path(self._names.listings_file_name)
        if not os.path.exists(path):
            return False
        age_seconds = time.time() - os.path.getmtime(path)
        return age_seconds < max_age_hours * 3600

    def _path(self, file_name: str) -> str:
        return os.path.join(self._folder, file_name)

    # --- criteria ---
    def save_criteria(self, criteria: BaseModel) -> None:
        write_json(self._path(self._names.request_file_name),
                   criteria.model_dump(mode="json"))

    def read_criteria(self, criteria_model: type[BaseModel]) -> BaseModel | None:
        """criteria_model comes from the source (source.criteria_model)."""
        path = self._path(self._names.request_file_name)
        data = read_json(path)
        if data is None:
            return None
        try:
            return criteria_model.model_validate(data)
        except ValidationError as e:
            raise StorageError(f"Saved data does not match the current model: {path}") from e

    # --- listings ---
    def save_listings(self, listings: list[Listing]) -> None:
        data = []
        for listing in listings:
            data.append(listing.model_dump(mode="json"))
        write_json(self._path(self._names.listings_file_name), data)

    def read_listings(self) -> list[Listing]:
        path = self._path(self._names.listings_file_name)
        data = read_json(path)
        if data is None:
            return []
        listings = []
        for item in data:
            try:
                listings.append(Listing.model_validate(item))
            except ValidationError as e:
                raise StorageError(f"Saved data does not match the current model: {path}") from e
        return listings

    # --- scores ---
    def append_scores(self, new_scores: list[ListingScore]) -> None:
        path = self._path(self._names.scores_file_name)
        data = read_json(path)
        if data is None:
            data = []
        for score in new_scores:
            data.append(score.model_dump(mode="json"))
        write_json(path, data)

    def read_scores(self) -> list[ListingScore]:
        path = self._path(self._names.scores_file_name)
        data = read_json(path)
        if data is None:
            return []
        scores = []
        for item in data:
            try:
                scores.append(ListingScore.model_validate(item))
            except ValidationError as e:
                raise StorageError(f"Saved data does not match the current model: {path}") from e
        return scores


def make_request_id(user_text: str) -> str:
    """Short id of the request text. Case and spaces at the ends do not matter."""
    normalized = user_text.strip().lower()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:8]
