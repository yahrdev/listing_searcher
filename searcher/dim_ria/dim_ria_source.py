"""DIM.RIA (dom.ria.com): real estate listings from the official JSON API.

DIM.RIA search gives only listing ids, nothing else:
    /dom/search?...     -> {"items": [13336044, 14076392], "count": 2}
To see a listing, the API needs one more request for each id:
    /dom/info/13336044  -> price, description, rooms, photos
So 10 listings cost 11 requests, and the free key allows only 30 requests per hour.
That is why loading is split into steps: references, ids, listings.
"""
import html
import logging
import os
import re
import time
from abc import abstractmethod

import httpx
from pydantic import ValidationError

from knowledge_graph.locations_graph import LocationGraph
from searcher.base import ListingSource
from searcher.dim_ria.dim_ria_filters import matches_criteria, matches_target
from searcher.dim_ria.dim_ria_metadata import criteria_filter, listing_metadata
from searcher.dim_ria.dim_ria_models import (
    DimRiaCity,
    DimRiaCriteria,
    DimRiaDistrict,
    DimRiaOffer,
    DimRiaPhoto,
    DimRiaSearchResult,
    DimRiaState,
)
from searcher.dim_ria.dim_ria_prompts import DIM_RIA_REQUEST_PROMPT, DIM_RIA_SCORING_PROMPT
from searcher.dim_ria.dim_ria_url import (
    LANG_UK,
    PHOTO_SIZE,
    PHOTO_URL,
    SITE_URL,
    build_api_url,
    build_headers,
    build_params,
)
from shared.errors import ConfigError, SourceError
from shared.file_manager import read_json, write_json
from shared.models import Listing, Param, Price
from shared.text import normalize

logger = logging.getLogger(__name__)

LocationIds = tuple[int | None, int | None, int | None]     # (state_id, city_id, district_id)


class DimRiaLoader(ListingSource):
    """Base class for DIM.RIA. The get_* methods read one field of a DimRiaOffer;
    subclasses decide how (today only the JSON API)."""

    criteria_model = DimRiaCriteria
    request_prompt = DIM_RIA_REQUEST_PROMPT

    def __init__(self, settings):
        super().__init__(settings)
        self._requests_made = 0
        # districts -> micro-districts for the filter
        self._location_graph = LocationGraph(settings)

        # the same limit is checked in code after the answer (analyzer/listings_analyzer.py)
        max_score = settings.llm.max_score_with_missing
        self.scoring_prompt = DIM_RIA_SCORING_PROMPT.format(max_score_with_missing=max_score,
                                                            full_match_from=max_score + 1)

    def get_main_page(self, url: str, params: dict) -> httpx.Response:
        """One request to the API, with a pause before every request but the first."""
        if self._requests_made > 0:
            time.sleep(self._settings.source.pause_seconds)
        self._requests_made += 1

        params = {**params, "api_key": self._api_key()}
        try:
            r = httpx.get(url, params=params, headers=build_headers(), timeout=15)
            r.raise_for_status()
        except httpx.ConnectError as e:
            raise SourceError("Cannot connect to DIM.RIA", source="dim_ria") from e
        except httpx.TimeoutException as e:
            raise SourceError("DIM.RIA did not answer in time", source="dim_ria") from e
        except httpx.HTTPStatusError as e:
            raise SourceError(f"DIM.RIA returned HTTP {e.response.status_code}",
                              source="dim_ria", status_code=e.response.status_code) from e
        except httpx.RequestError as e:
            raise SourceError(f"Request to DIM.RIA failed: {e}", source="dim_ria") from e
        return r

    def _api_key(self) -> str:
        api_key = self._settings.ria_api_key
        if not api_key:
            raise ConfigError("RIA_API_KEY is not set in .env")
        return api_key

    # --- reading the API: subclasses implement it ---
    @abstractmethod
    def get_location_ids(self, criteria: DimRiaCriteria) -> LocationIds:
        """Oblast, city and district names -> DIM.RIA ids: (state_id, city_id, district_id)."""

    @abstractmethod
    def get_ids(self, criteria: DimRiaCriteria, page: int, state_id: int | None,
                city_id: int | None, district_id: int | None) -> list[int]:
        """Listing ids from one page of search results."""

    @abstractmethod
    def get_offer(self, realty_id: int) -> DimRiaOffer | None:
        """One listing by its id, or None if it cannot be read."""

    # --- offer fields ---
    @abstractmethod
    def get_id(self, offer: DimRiaOffer) -> int: ...

    @abstractmethod
    def get_url(self, offer: DimRiaOffer) -> str: ...

    @abstractmethod
    def get_title(self, offer: DimRiaOffer) -> str: ...

    @abstractmethod
    def get_description(self, offer: DimRiaOffer) -> str: ...

    @abstractmethod
    def get_price(self, offer: DimRiaOffer) -> Price: ...

    @abstractmethod
    def get_condition(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_city(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_district(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_region(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_category_id(self, offer: DimRiaOffer) -> int | None: ...

    @abstractmethod
    def get_seller_id(self, offer: DimRiaOffer) -> int | None: ...

    @abstractmethod
    def get_seller_name(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_created_at(self, offer: DimRiaOffer) -> str | None: ...

    @abstractmethod
    def get_photos(self, offer: DimRiaOffer) -> list[str]: ...

    @abstractmethod
    def get_params(self, offer: DimRiaOffer) -> list[Param]: ...

    # --- shared logic ---
    def to_listing(self, offer: DimRiaOffer) -> Listing:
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

    def load(self, criteria: DimRiaCriteria) -> list[Listing]:
        """Listings straight from the site, without our database:
            1. load_references() -> ids of oblast, city, district  (usually 0 requests)
            2. load_ids()        -> listing ids                    (1 request per 100 ids)
            3. load_listings()   -> full listings                  (1 request per listing)
        Then only the listings that pass the filters are kept.
        """
        ids = self.load_ids(criteria)

        max_details = self._settings.source.max_details
        if len(ids) > max_details:
            logger.info("Only %s of %s listings will be loaded (source.max_details)",
                        max_details, len(ids))
            ids = ids[:max_details]

        result = []
        for listing in self.load_listings(ids):
            if matches_criteria(listing, criteria):
                result.append(listing)
        return result

    def load_references(self, criteria: DimRiaCriteria) -> LocationIds:
        """Names from the criteria -> DIM.RIA ids: (state_id, city_id, district_id).
        Only the lists we need are loaded: all oblasts, the cities of one oblast,
        the districts of one city. Each list is saved to data/references/dim_ria/
        and downloaded only once."""
        return self.get_location_ids(criteria)

    def load_ids(self, criteria: DimRiaCriteria) -> list[int]:
        """Ids of the listings that fit the criteria, 100 per page.
        Pages limit: settings.source.max_pages."""
        state_id, city_id, district_id = self.load_references(criteria)

        all_ids = []
        for page in range(self._settings.source.max_pages):
            ids = self.get_ids(criteria, page, state_id, city_id, district_id)
            if not ids:
                break
            for realty_id in ids:
                if realty_id not in all_ids:    # the same listing can come on two pages
                    all_ids.append(realty_id)
        return all_ids

    def load_listings(self, ids: list[int]) -> list[Listing]:
        """Full listings by their ids, one request per listing.
        There is no limit here: the caller decides how many ids to give.
        A listing that cannot be read is skipped."""
        listings = []
        for realty_id in ids:
            offer = self.get_offer(realty_id)
            if offer is None:
                continue
            try:
                listing = self.to_listing(offer)
            except (ValidationError, AttributeError, TypeError) as e:
                logger.warning("Skipping offer %s: %s", realty_id, e)
                continue
            listings.append(listing)
        return listings

    # --- vector database (see searcher/base.py) ---
    def listing_to_metadata(self, listing):
        return listing_metadata(listing)

    def criteria_to_filter(self, criteria):
        return criteria_filter(criteria, self._location_graph)

    # --- ingestion ---
    def matches_target(self, listing, criteria):
        return matches_target(listing, criteria)


class DimRiaJSONLoader(DimRiaLoader):
    """Reads the DIM.RIA JSON API (developers.ria.com/dom/...)."""

    def _json(self, r: httpx.Response):
        try:
            return r.json()
        except ValueError as e:
            raise SourceError("DIM.RIA response is not JSON", source="dim_ria") from e

    def _get_reference(self, file_name: str, url: str) -> list:
        """A reference list (oblasts, cities, districts) from a file.
        If there is no file yet, download the list once and save it."""
        folder = os.path.join(self._settings.storage.references_path, "dim_ria")
        path = os.path.join(folder, file_name)

        data = read_json(path)
        if data is not None:
            return data

        r = self.get_main_page(url, {"lang_id": LANG_UK})
        data = self._json(r)
        os.makedirs(folder, exist_ok=True)
        write_json(path, data)
        logger.info("Saved DIM.RIA reference %s", path)
        return data

    def get_location_ids(self, criteria):
        if not criteria.state and not criteria.city:
            return None, None, None             # search in the whole country

        raw_states = self._get_reference("states.json", build_api_url("states"))
        states = [DimRiaState.model_validate(raw) for raw in raw_states]

        state = None
        for item in states:
            if criteria.state and self._same(item.name, criteria.state):
                state = item
            elif criteria.city and self._same(item.region_name, criteria.city):
                state = item                    # the city is the oblast centre
            if state:
                break
        if state is None:
            logger.warning("Oblast not found on DIM.RIA: %s / %s", criteria.state, criteria.city)
            return None, None, None
        if not criteria.city:
            return state.stateID, None, None

        raw_cities = self._get_reference(f"cities_{state.stateID}.json",
                                         build_api_url("cities", state_id=state.stateID))
        for raw in raw_cities:
            city = DimRiaCity.model_validate(raw)
            if self._same(city.name, criteria.city):
                district_id = self._get_district_id(city.cityID, criteria.districts)
                return state.stateID, city.cityID, district_id

        logger.warning("City not found on DIM.RIA: %s, searching in the whole oblast",
                       criteria.city)
        return state.stateID, None, None

    def _get_district_id(self, city_id: int, districts: list[str] | None) -> int | None:
        """District name -> DIM.RIA id. None means the whole city.
        The API takes only one district, so with several districts we search in the whole city."""
        if not districts:
            return None
        if len(districts) > 1:
            logger.info("Several districts %s: searching in the whole city", districts)
            return None
        district = districts[0]
        raw = self._get_reference(f"districts_{city_id}.json",
                                  build_api_url("districts", city_id=city_id))
        # the answer is a list inside a list: [[{...}, {...}]]
        items = raw[0] if raw and isinstance(raw[0], list) else raw
        for item in items:
            found = DimRiaDistrict.model_validate(item)
            if self._same(found.name, district):
                return found.area_id
        logger.warning("District not found on DIM.RIA: %s, searching in the whole city", district)
        return None

    def get_ids(self, criteria, page, state_id, city_id, district_id):
        operation = self._settings.source.dim_ria_operation
        params = build_params(criteria, operation, page, state_id, city_id, district_id)
        r = self.get_main_page(build_api_url("search"), params)
        try:
            return DimRiaSearchResult.model_validate(self._json(r)).items
        except ValidationError as e:
            raise SourceError("DIM.RIA search answer has an unknown shape",
                              source="dim_ria") from e

    def get_offer(self, realty_id):
        try:
            r = self.get_main_page(build_api_url("info", realty_id=realty_id), {})
        except SourceError as e:
            if e.status_code == 404:            # the listing was removed after the search
                logger.warning("Skipping offer %s: not found", realty_id)
                return None
            raise
        try:
            return DimRiaOffer.model_validate(self._json(r))
        except ValidationError as e:
            # one broken offer must not stop the whole run
            logger.warning("Skipping offer %s: %s", realty_id, e)
            return None

    # --- helpers ---
    @staticmethod
    def _same(a: str | None, b: str | None) -> bool:
        if not a or not b:
            return False
        return normalize(a) == normalize(b)

    @staticmethod
    def _strip_html(text: str) -> str:
        """The description has &quot; and sometimes tags: decode and drop them."""
        text = html.unescape(text)
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    @staticmethod
    def _number(value: float | None) -> str:
        """93.0 -> "93", 45.5 -> "45.5"."""
        return f"{value:g}"

    # --- fields. Names: Ukrainian if the API gave them, otherwise Russian ---
    def get_id(self, offer):
        return offer.realty_id

    def get_url(self, offer):
        return SITE_URL + (offer.beautiful_url or "")

    def get_created_at(self, offer):
        return offer.created_at

    def get_condition(self, offer):
        return None                             # DIM.RIA has no new/used field

    def get_city(self, offer):
        return offer.city_name_uk or offer.city_name

    def get_district(self, offer):
        return offer.district_name_uk or offer.district_name

    def get_region(self, offer):
        return offer.state_name_uk or offer.state_name

    def get_category_id(self, offer):
        return offer.realty_type_id

    def get_seller_id(self, offer):
        return offer.user_id

    def get_title(self, offer):
        """DIM.RIA has no title: build it from the main facts."""
        parts = [offer.realty_type_name_uk or offer.realty_type_name or "Нерухомість"]
        if offer.rooms_count:
            parts.append(f"{offer.rooms_count} кімн.")
        if offer.total_square_meters:
            parts.append(f"{self._number(offer.total_square_meters)} м²")
        street = offer.street_name_uk or offer.street_name
        if street:
            parts.append(street)
        return ", ".join(parts)

    def get_description(self, offer):
        return self._strip_html(offer.description_uk or offer.description or "")

    def get_price(self, offer) -> Price:
        amount = offer.price_total if offer.price_total is not None else offer.price
        if amount is None:
            return Price()
        currencies = {"$": "USD", "€": "EUR", "грн": "UAH"}
        sign = (offer.currency_type or "").strip()
        return Price(amount=amount,
                     currency=currencies.get(sign),
                     label=f"{self._number(amount)} {sign}".strip())

    def get_seller_name(self, offer):
        if isinstance(offer.user, dict):
            return offer.user.get("name")
        return None

    def get_photos(self, offer):
        """photos is an object {photo_id: {...}}; an empty one can come as []."""
        raw_photos = offer.photos
        if isinstance(raw_photos, dict):
            raw_photos = list(raw_photos.values())
        if not isinstance(raw_photos, list):
            return []
        urls = []
        for raw in raw_photos:
            photo = DimRiaPhoto.model_validate(raw)
            if photo.file:
                name, ext = os.path.splitext(photo.file)      # "dom/.../349619681", ".jpg"
                urls.append(PHOTO_URL + name + PHOTO_SIZE + ext)
        return urls

    def get_params(self, offer) -> list[Param]:
        """Main characteristics. The keys are used by dim_ria_filters.py and dim_ria_metadata.py."""
        fields = [
            ("realty_type", "Тип", offer.realty_type_name_uk or offer.realty_type_name),
            ("operation", "Операція", offer.advert_type_name_uk or offer.advert_type_name),
            ("rooms", "Кімнат", offer.rooms_count),
            ("total_area", "Загальна площа, м²", offer.total_square_meters),
            ("living_area", "Житлова площа, м²", offer.living_square_meters),
            ("kitchen_area", "Кухня, м²", offer.kitchen_square_meters),
            ("floor", "Поверх", offer.floor),
            ("floors_count", "Поверхів у будинку", offer.floors_count),
            ("wall_type", "Тип стін", offer.wall_type_uk or offer.wall_type),
        ]
        result = []
        for key, name, value in fields:
            if value is None or value == "":
                continue
            if isinstance(value, float):
                value = self._number(value)
            result.append(Param(key=key, name=name, value=str(value)))
        return result
