# searcher/dim_ria/dim_ria_source.py
import html
import logging
import os
import re
import time
from abc import abstractmethod
from shared.errors import ConfigError, SourceError

import httpx
from pydantic import ValidationError

from pipeline.file_manager import read_json, write_json
from pipeline.listing_store import ListingStore
from searcher.base import ListingSource
from searcher.dim_ria.dim_ria_filters import matches_criteria
from searcher.dim_ria.dim_ria_metadata import criteria_filter, listing_metadata
from searcher.dim_ria.dim_ria_models import (DimRiaCity, DimRiaCriteria, DimRiaDistrict, DimRiaOffer,
                                            DimRiaPhoto, DimRiaSearchResult, DimRiaState)
from searcher.dim_ria.dim_ria_prompts import DIM_RIA_REQUEST_PROMPT, DIM_RIA_SCORING_PROMPT
from searcher.dim_ria.dim_ria_url import (LANG_UK, PHOTO_SIZE, PHOTO_URL, SITE_URL,
                                          build_api_url, build_headers, build_params)
from shared.models import Listing, Param, Price

logger = logging.getLogger(__name__)


class DimRiaLoader(ListingSource):
    """Base class for DIM.RIA. get_* methods receive one DimRiaOffer and return one field.
    Subclasses decide how to read each field."""

    # what DIM.RIA gives to the rest of the project (see searcher/base.py)
    criteria_model = DimRiaCriteria
    request_prompt = DIM_RIA_REQUEST_PROMPT
    scoring_prompt = DIM_RIA_SCORING_PROMPT

    def __init__(self, settings):
        super().__init__(settings)
        self._requests_made = 0          # to pause between requests

    def get_main_page(self, url: str, params: dict) -> httpx.Response:
        """One request to the API (same for every subclass).
        DIM.RIA needs several requests per run, so there is a pause before each one but the first."""
        if self._requests_made > 0:
            time.sleep(self._settings.source.pause_seconds)   # be polite, the key has a limit per hour
        self._requests_made += 1

        params = {**params, "api_key": self._api_key()}
        try:
            r = httpx.get(url, params=params, headers=build_headers(), timeout=15)
            r.raise_for_status()
        except httpx.ConnectError as e:
            raise SourceError("Cannot connect to DIM.RIA", source="dim_ria") from e
        except httpx.TimeoutException as e:
            raise SourceError("DIM.RIA did not answer in time", source="dim_ria") from e
        except httpx.HTTPStatusError as e:             # this one comes from raise_for_status
            raise SourceError(f"DIM.RIA returned HTTP {e.response.status_code}",
                              source="dim_ria", status_code=e.response.status_code) from e
        except httpx.RequestError as e:                # ConnectError and other network problems
            raise SourceError(f"Request to DIM.RIA failed: {e}", source="dim_ria") from e
        return r

    def _api_key(self) -> str:
        api_key = self._settings.ria_api_key
        if not api_key:
            raise ConfigError("RIA_API_KEY is not set in .env")
        return api_key

    # --- reading the response: depends on the format, so subclasses implement it ---
    #
    # WHY get_ids + get_offer, and not one get_offers like in OLX:
    # OLX search gives full listings at once (title, price, description, photos):
    #     one request -> 40 ready listings.
    # DIM.RIA search gives ONLY listing numbers, nothing else:
    #     /dom/search?...           -> {"items": [13336044, 14076392, 13814523], "count": 3}
    # To see a listing, ask about EACH number separately:
    #     /dom/info/13336044        -> price, description, rooms, photos
    #     /dom/info/14076392        -> price, description, rooms, photos
    # So 10 listings = 1 search request + 10 info requests = 11 requests.
    # The free key allows only 30 requests per hour, so load() stops after
    # settings.source.max_details listings.
    #     get_ids()   -> the list of numbers from one search page
    #     get_offer() -> full data of one listing by its number
    @abstractmethod
    def get_location_ids(self, criteria: DimRiaCriteria) -> tuple[int | None, int | None, int | None]:
        """Turn oblast, city and district names into DIM.RIA ids: (state_id, city_id, district_id)."""
    @abstractmethod
    def get_ids(self, criteria: DimRiaCriteria, page: int, state_id: int | None,
                city_id: int | None, district_id: int | None) -> list[int]:
        """Return listing ids from one page of results (search gives only ids)."""
    @abstractmethod
    def get_offer(self, realty_id: int) -> DimRiaOffer | None:
        """Return one listing by its id, None if it cannot be read."""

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
        """ENTRY POINT. The ONLY method you call from outside.
        IN : criteria (sent to the site as numeric filters, also used by the code-only filters)
        OUT: list[Listing]  (this goes to the next step of the project)
        Search returns only ids, so every listing costs one more request.
        Limits come from config: settings.source.max_pages, settings.source.max_details,
        settings.source.pause_seconds.
        """
        max_pages = self._settings.source.max_pages
        max_details = self._settings.source.max_details

        state_id, city_id, district_id = self.get_location_ids(criteria)

        result: list[Listing] = []
        fetched: list[Listing] = []             # every loaded listing, also the ones the filters drop
        seen_ids: set[int] = set()

        for page in range(max_pages):
            ids = self.get_ids(criteria, page, state_id, city_id, district_id)
            if not ids:                         # no more results
                break

            for realty_id in ids:
                if len(seen_ids) >= max_details:
                    break
                if realty_id in seen_ids:       # duplicate
                    continue
                seen_ids.add(realty_id)

                offer = self.get_offer(realty_id)
                if offer is None:
                    continue

                try:
                    listing = self.to_listing(offer)
                except (ValidationError, AttributeError, TypeError) as e:
                    logger.warning("Skipping offer %s: %s", realty_id, e)
                    continue

                fetched.append(listing)         # we paid a request for it, so keep it
                if matches_criteria(listing, criteria):
                    result.append(listing)

            if len(seen_ids) >= max_details:
                logger.info("Stopped after %s listings (source.max_details)", max_details)
                break

        ListingStore(self._settings).add(fetched)
        return result

    # --- vector database (see searcher/base.py) ---
    def listing_to_metadata(self, listing):
        return listing_metadata(listing)

    def criteria_to_filter(self, criteria):
        return criteria_filter(criteria)


class DimRiaJSONLoader(DimRiaLoader):
    """Loads listings from the DIM.RIA JSON API (developers.ria.com/dom/...)."""

    def _json(self, r: httpx.Response):
        try:
            return r.json()
        except ValueError as e:
            raise SourceError("DIM.RIA response is not JSON", source="dim_ria") from e

    def _get_reference(self, file_name: str, url: str) -> list:
        """Read a reference list (oblasts, cities) from a file.
        If the file is missing, download it once and save it."""
        folder = os.path.join(self._settings.storage.references_path, "dim_ria")
        path = os.path.join(folder, file_name)

        data = read_json(path)                 # None if there is no file yet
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
                return state.stateID, city.cityID, self._get_district_id(city.cityID, criteria.district)

        logger.warning("City not found on DIM.RIA: %s, searching in the whole oblast", criteria.city)
        return state.stateID, None, None

    def _get_district_id(self, city_id: int, district: str | None) -> int | None:
        """District name -> DIM.RIA id. None = search in the whole city."""
        if not district:
            return None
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
        params = build_params(criteria, page, state_id, city_id, district_id)
        r = self.get_main_page(build_api_url("search"), params)
        try:
            return DimRiaSearchResult.model_validate(self._json(r)).items
        except ValidationError as e:
            raise SourceError("DIM.RIA search answer has an unknown shape", source="dim_ria") from e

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
            # one broken offer must not kill the whole run
            logger.warning("Skipping offer %s: %s", realty_id, e)
            return None

    # ---------- helpers ----------
    @staticmethod
    def _same(a: str | None, b: str | None) -> bool:
        if not a or not b:
            return False
        return DimRiaJSONLoader._clean(a) == DimRiaJSONLoader._clean(b)

    @staticmethod
    def _clean(name: str) -> str:
        """Lower case, one kind of apostrophe: "Солом’янський" == "солом'янський"."""
        for sign in ("’", "ʼ", "`"):
            name = name.replace(sign, "'")
        return name.strip().lower()

    @staticmethod
    def _strip_html(text: str) -> str:
        """Description contains &quot; and sometimes tags: decode and drop them."""
        text = html.unescape(text)
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    @staticmethod
    def _number(value: float | None) -> str:
        """93.0 -> "93", 45.5 -> "45.5"."""
        return f"{value:g}"

    # ---------- fields ----------
    def get_id(self, offer): return offer.realty_id
    def get_url(self, offer): return SITE_URL + (offer.beautiful_url or "")
    def get_created_at(self, offer): return offer.created_at
    def get_condition(self, offer): return None          # DIM.RIA has no new/used field
    # names: Ukrainian if the API gave it, otherwise Russian
    def get_city(self, offer): return offer.city_name_uk or offer.city_name
    def get_district(self, offer): return offer.district_name_uk or offer.district_name
    def get_region(self, offer): return offer.state_name_uk or offer.state_name
    def get_category_id(self, offer): return offer.realty_type_id
    def get_seller_id(self, offer): return offer.user_id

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
        """photos is an object {photo_id: {...}}; an empty one may come as []."""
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
        """Main characteristics. Keys are used by dim_ria_filters.py."""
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
