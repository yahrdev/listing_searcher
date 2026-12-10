"""What every listing site must give to the rest of the project.

This file imports nothing from the site folders, so there is no circular import.
"""
from abc import ABC, abstractmethod

from pydantic import BaseModel

from shared.models import Listing, MetaValue, SearchFilter


class ListingSource(ABC):
    """One listing site. Everything site-specific comes from here."""

    criteria_model: type[BaseModel]   # what fields the model must fill from the user's text
    request_prompt: str               # how to turn the user's text into criteria
    scoring_prompt: str               # how to score listings of this site

    def __init__(self, settings):
        self._settings = settings

    @abstractmethod
    def load(self, criteria: BaseModel) -> list[Listing]:
        """Return listings. On any site problem raise SourceError."""

    # --- vector database: the site knows its fields, the database knows its syntax ---
    @abstractmethod
    def listing_to_metadata(self, listing: Listing) -> dict[str, MetaValue]:
        """Fields of one listing to filter by in a vector database.
        Unknown values are left out (databases do not accept None)."""

    @abstractmethod
    def criteria_to_filter(self, criteria: BaseModel) -> SearchFilter:
        """Criteria -> neutral filter. Keys are the same as in listing_to_metadata.
        Empty criteria fields are left out, so they are no limit."""

    # --- ingestion: only DIM.RIA has it now, other sites raise NotImplementedError ---
    def load_ids(self, criteria: BaseModel) -> list[int]:
        """Ids of the listings that fit the criteria (search only, no details)."""
        raise NotImplementedError(f"{type(self).__name__} does not support ingestion")

    def load_listings(self, ids: list[int]) -> list[Listing]:
        """Full listings by their ids."""
        raise NotImplementedError(f"{type(self).__name__} does not support ingestion")

    def matches_target(self, listing: Listing, criteria: BaseModel) -> bool:
        """Does a stored listing belong to this ingestion target?"""
        raise NotImplementedError(f"{type(self).__name__} does not support ingestion")
