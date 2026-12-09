# searcher/olx/olx_source.py
import logging
import re
import time
from abc import abstractmethod
from shared.errors import SourceError

import httpx
from pydantic import ValidationError

from searcher.base import ListingSource
from searcher.olx.olx_filters import matches_criteria
from searcher.olx.olx_metadata import criteria_filter, listing_metadata
from searcher.olx.olx_models import OlxCriteria, OlxNamed, OlxOffer, OlxParam
from searcher.olx.olx_prompts import OLX_REQUEST_PROMPT, OLX_SCORING_PROMPT
from searcher.olx.olx_url import build_api_url, build_params, build_headers
from shared.models import Listing, Param, Price

logger = logging.getLogger(__name__)


class OlxLoader(ListingSource):
    """Base class for OLX. get_* methods receive one OlxOffer and return one field.
    Subclasses (JSON now, maybe HTML later) decide how to read each field."""

    # what OLX gives to the rest of the project (see searcher/base.py)
    criteria_model = OlxCriteria
    request_prompt = OLX_REQUEST_PROMPT
    scoring_prompt = OLX_SCORING_PROMPT

    def get_main_page(self, query: str, page: int) -> httpx.Response:
        """Request one page of search results (same for every subclass)."""
        api_url = build_api_url(self._settings.current_source)
        try:
            r = httpx.get(api_url,
                        params=build_params(query=query,
                                            page=page,
                                            page_size=self._settings.source.page_size),
                        headers=build_headers(self._settings.current_source),
                        timeout=15)
            r.raise_for_status()
        except httpx.ConnectError as e:
            raise SourceError("Cannot connect to OLX", source="olx") from e
        except httpx.TimeoutException as e:
            raise SourceError("OLX did not answer in time", source="olx") from e
        except httpx.HTTPStatusError as e:             # this one comes from raise_for_status
            raise SourceError(f"OLX returned HTTP {e.response.status_code}",
                            source="olx", status_code=e.response.status_code) from e
        except httpx.RequestError as e:                # ConnectError and other network problems
            raise SourceError(f"Request to OLX failed: {e}", source="olx") from e
        return r

    # --- reading the response: depends on the format, so subclasses implement it ---
    @abstractmethod
    def get_offers(self, query: str, page: int) -> list[OlxOffer]:
        """Return the offers from one page of results."""

    # --- offer fields ---
    @abstractmethod
    def get_id(self, offer: OlxOffer) -> int: ...
    @abstractmethod
    def get_url(self, offer: OlxOffer) -> str: ...
    @abstractmethod
    def get_title(self, offer: OlxOffer) -> str: ...
    @abstractmethod
    def get_description(self, offer: OlxOffer) -> str: ...
    @abstractmethod
    def get_price(self, offer: OlxOffer) -> Price: ...
    @abstractmethod
    def get_condition(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_city(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_district(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_region(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_category_id(self, offer: OlxOffer) -> int | None: ...
    @abstractmethod
    def get_seller_id(self, offer: OlxOffer) -> int | None: ...
    @abstractmethod
    def get_seller_name(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_created_at(self, offer: OlxOffer) -> str | None: ...
    @abstractmethod
    def get_photos(self, offer: OlxOffer, width: int = 800, height: int = 600) -> list[str]: ...
    @abstractmethod
    def get_params(self, offer: OlxOffer) -> list[Param]: ...

    # --- shared logic ---
    def to_listing(self, offer: OlxOffer) -> Listing:
        """Assemble all fields of one offer into a Listing."""
        return Listing(
            id=self.get_id(offer),
            url=self.get_url(offer),
            title=self.get_title(offer),
            description=self.get_description(offer),
            price=self.get_price(offer),
            condition=self.get_condition(offer),
            city=self.get_city(offer),
            district=self.get_district(offer),
            region=self.get_region(offer),
            category_id=self.get_category_id(offer),
            seller_id=self.get_seller_id(offer),
            seller_name=self.get_seller_name(offer),
            created_at=self.get_created_at(offer),
            photos=self.get_photos(offer),
            params=self.get_params(offer),
        )

    def load(self, criteria: OlxCriteria) -> list[Listing]:
        """ENTRY POINT. The ONLY method you call from outside.
        IN : criteria (criteria.query is the search text, the other fields
             are used by the code-only filters)
        OUT: list[Listing]  (this goes to the next step of the project)
        How many pages to request and the pause between them come from
        config (settings.source.max_pages, settings.source.pause_seconds).
        """
        max_pages = self._settings.source.max_pages
        pause_seconds = self._settings.source.pause_seconds

        result: list[Listing] = []
        seen_ids: set[int] = set()

        for page in range(max_pages):
            if page > 0:
                time.sleep(pause_seconds)       # pause between requests, be polite to the site

            offers = self.get_offers(criteria.query, page)
            if not offers:                      # no more results
                break

            for offer in offers:
                try:
                    listing = self.to_listing(offer)
                except (ValidationError, AttributeError, TypeError) as e:
                    logger.warning("Skipping offer %s: %s", offer.id, e)
                    continue

                if listing.id in seen_ids:      # duplicate
                    continue
                seen_ids.add(listing.id)

                if not matches_criteria(listing, criteria):
                    continue                    # does not pass the filters

                result.append(listing)

        return result

    # --- vector database (see searcher/base.py) ---
    def listing_to_metadata(self, listing):
        return listing_metadata(listing)

    def criteria_to_filter(self, criteria):
        return criteria_filter(criteria)


class OlxJSONLoader(OlxLoader):
    """Loads listings from olx JSON (/api/v1/offers/)."""

    def get_offers(self, query: str, page: int) -> list[OlxOffer]:
        r = self.get_main_page(query, page)
        try:
            r_json = r.json()
        except ValueError as e:
            raise SourceError("OLX response is not JSON (maybe captcha)", source="olx") from e

        offers: list[OlxOffer] = []
        for raw in r_json.get("data", []):
            try:
                offers.append(OlxOffer.model_validate(raw))
            except ValidationError as e:
                # one broken offer must not kill the whole page
                logger.warning("Skipping offer %s: %s", raw.get("id"), e)
        return offers

    # ---------- helpers ----------
    @staticmethod
    def _find_param(offer: OlxOffer, key: str) -> OlxParam | None:
        """Find a param by its technical key (e.g. "price", "state")."""
        for param in offer.params:
            if param.key == key:
                return param
        return None

    @staticmethod
    def _name(named: OlxNamed | None) -> str | None:
        if named is None:
            return None
        return named.name

    @staticmethod
    def _strip_html(text: str) -> str:
        """Description contains <br> tags: turn them into newlines, drop other tags."""
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    # ---------- fields ----------
    def get_id(self, offer): return offer.id
    def get_url(self, offer): return offer.url
    def get_title(self, offer): return offer.title
    def get_created_at(self, offer): return offer.created_time

    def get_description(self, offer):
        return self._strip_html(offer.description)

    def get_price(self, offer) -> Price:
        param = self._find_param(offer, "price")
        if param is None:
            return Price()

        value = param.value
        if isinstance(value, dict):
            label = value.get("label", "")
            return Price(
                amount=value.get("value"),
                currency=value.get("currency"),
                # "Безкоштовно" is the Ukrainian "Free" label shown by OLX
                is_free=bool(value.get("free")) or label.lower() == "безкоштовно",
                label=label,
            )
        # value is a plain string (e.g. "Безкоштовно")
        label = str(value or "")
        return Price(is_free=label.lower() == "безкоштовно", label=label)

    def get_condition(self, offer):
        """Technical value: "used" or "new" (not the Ukrainian label)."""
        param = self._find_param(offer, "state")
        if param is None:
            return None
        if isinstance(param.value, dict):
            return param.value.get("key")
        return None

    def get_city(self, offer):     return self._name(offer.location.city)
    def get_district(self, offer): return self._name(offer.location.district)
    def get_region(self, offer):   return self._name(offer.location.region)

    def get_category_id(self, offer):
        if offer.category is None:
            return None
        return offer.category.id

    def get_seller_id(self, offer):
        if offer.user is None:
            return None
        return offer.user.id

    def get_seller_name(self, offer):
        if offer.user is None:
            return None
        return offer.user.name

    def get_photos(self, offer, width=800, height=600):
        """Photo links contain {width}x{height} placeholders: fill them in."""
        urls = []
        for photo in offer.photos:
            if not photo.link:
                continue
            link = photo.link.replace("{width}", str(width))
            link = link.replace("{height}", str(height))
            urls.append(link)
        return urls

    def get_params(self, offer) -> list[Param]:
        """All characteristics of the offer (size, color, brand, ...)."""
        result = []
        for param in offer.params:
            if not param.key:
                continue

            value_key = None
            if isinstance(param.value, dict):
                label = param.value.get("label")
                if label is None:
                    label = param.value.get("value")
                if param.value.get("key") is not None:
                    value_key = str(param.value.get("key"))
            else:
                label = param.value

            if label is None:
                continue

            result.append(Param(
                key=param.key,
                name=param.name or "",
                value=str(label),
                value_key=value_key,
            ))
        return result
