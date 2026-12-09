# searcher/bon/bon_source.py
import html
import logging
import os
import re
import time
from abc import abstractmethod
from shared.errors import SourceError

import httpx
from pydantic import ValidationError

from pipeline.file_manager import read_json, write_json
from searcher.base import ListingSource
from searcher.bon.bon_filters import matches_criteria
from searcher.bon.bon_metadata import criteria_filter, listing_metadata
from searcher.bon.bon_models import BonCriteria, BonOffer, BonParam
from searcher.bon.bon_prompts import BON_REQUEST_PROMPT, BON_SCORING_PROMPT
from searcher.bon.bon_url import (CITIES_URL, build_headers, build_offer_url, build_page_url,
                                  build_search_url, build_section_url)
from shared.models import Listing, Param, Price

logger = logging.getLogger(__name__)

# Ukrainian labels on the page -> our technical keys (bon_filters.py looks for "size", "color")
PARAM_KEYS = {"Розмір": "size", "Колір": "color", "Стан": "state", "Виробник": "brand",
              "Кількість кімнат": "rooms", "Район": "district"}
CONDITIONS = {"новий": "new", "нове": "new", "нова": "new",
              "вживаний": "used", "вживане": "used", "вживана": "used", "б/в": "used", "б/у": "used"}
CURRENCIES = {"грн.": "UAH", "грн": "UAH", "$": "USD", "€": "EUR"}


class BonLoader(ListingSource):
    """Base class for bon.ua. get_* methods receive one BonOffer and return one field.
    Subclasses decide how to read the pages."""

    # what bon.ua gives to the rest of the project (see searcher/base.py)
    criteria_model = BonCriteria
    request_prompt = BON_REQUEST_PROMPT
    scoring_prompt = BON_SCORING_PROMPT

    def __init__(self, settings):
        super().__init__(settings)
        self._requests_made = 0          # to pause between requests

    def get_main_page(self, url: str) -> httpx.Response:
        """One request to the site (same for every subclass).
        bon.ua needs one request per listing, so there is a pause before each one but the first."""
        if self._requests_made > 0:
            time.sleep(self._settings.source.pause_seconds)   # be polite to the site
        self._requests_made += 1
        try:
            r = httpx.get(url, headers=build_headers("bon"), timeout=15, follow_redirects=True)
            r.raise_for_status()
        except httpx.ConnectError as e:
            raise SourceError("Cannot connect to bon.ua", source="bon") from e
        except httpx.TimeoutException as e:
            raise SourceError("bon.ua did not answer in time", source="bon") from e
        except httpx.HTTPStatusError as e:             # this one comes from raise_for_status
            # 403 / 429 mean the site does not want us: we stop, we do NOT try to get around it
            raise SourceError(f"bon.ua returned HTTP {e.response.status_code}",
                              source="bon", status_code=e.response.status_code) from e
        except httpx.RequestError as e:                # ConnectError and other network problems
            raise SourceError(f"Request to bon.ua failed: {e}", source="bon") from e
        return r

    # --- reading the pages: depends on the format, so subclasses implement it ---
    #
    # WHY get_links + get_offer, and not one get_offers like in OLX:
    # bon.ua has no API. The search page shows only short cards; the full description,
    # characteristics and all photos are on the page of each listing. So:
    #     https://bon.ua/all/q-lego              -> links to 30 listings
    #     https://bon.ua/obyavlenie/lego-...     -> title, price, description, params, photos
    # 10 listings = 1 search request + 10 listing requests. load() stops after
    # settings.source.max_details listings.
    @abstractmethod
    def get_city_slug(self, city: str | None) -> str | None:
        """Turn a city name into its name in the address: "Київ" -> "kiev"."""
    @abstractmethod
    def get_start_url(self, criteria: BonCriteria, city_slug: str | None) -> str:
        """Address of the first page of results, with all filters the site supports."""
    @abstractmethod
    def get_links(self, url: str) -> list[str]:
        """Return links to listings from one page of results."""
    @abstractmethod
    def get_offer(self, path: str) -> BonOffer | None:
        """Return one listing by its link, None if it cannot be read."""

    # --- offer fields ---
    @abstractmethod
    def get_id(self, offer: BonOffer) -> int: ...
    @abstractmethod
    def get_url(self, offer: BonOffer) -> str: ...
    @abstractmethod
    def get_title(self, offer: BonOffer) -> str: ...
    @abstractmethod
    def get_description(self, offer: BonOffer) -> str: ...
    @abstractmethod
    def get_price(self, offer: BonOffer) -> Price: ...
    @abstractmethod
    def get_condition(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_city(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_district(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_region(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_category_id(self, offer: BonOffer) -> int | None: ...
    @abstractmethod
    def get_seller_id(self, offer: BonOffer) -> int | None: ...
    @abstractmethod
    def get_seller_name(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_created_at(self, offer: BonOffer) -> str | None: ...
    @abstractmethod
    def get_photos(self, offer: BonOffer) -> list[str]: ...
    @abstractmethod
    def get_params(self, offer: BonOffer) -> list[Param]: ...

    # --- shared logic ---
    def to_listing(self, offer: BonOffer) -> Listing:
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

    def load(self, criteria: BonCriteria) -> list[Listing]:
        """ENTRY POINT. The ONLY method you call from outside.
        IN : criteria (criteria.query is the search text, the other fields
             are used by the code-only filters)
        OUT: list[Listing]  (this goes to the next step of the project)
        Limits come from config: settings.source.max_pages, settings.source.max_details,
        settings.source.pause_seconds.
        """
        max_pages = self._settings.source.max_pages
        max_details = self._settings.source.max_details

        city_slug = self.get_city_slug(criteria.city)           # search only in this city
        start_url = self.get_start_url(criteria, city_slug)     # + rooms, district, ...
        logger.info("bon.ua search: %s", start_url)

        result: list[Listing] = []
        seen_links: set[str] = set()

        for page in range(max_pages):
            links = self.get_links(build_page_url(start_url, page))
            if not links:                       # no more results
                break

            for path in links:
                if len(seen_links) >= max_details:
                    logger.info("Stopped after %s listings (source.max_details)", max_details)
                    return result
                if path in seen_links:          # duplicate
                    continue
                seen_links.add(path)

                offer = self.get_offer(path)
                if offer is None:
                    continue

                try:
                    listing = self.to_listing(offer)
                except (ValidationError, AttributeError, TypeError) as e:
                    logger.warning("Skipping offer %s: %s", path, e)
                    continue

                if not matches_criteria(listing, criteria):
                    continue                    # does not pass the filters

                result.append(listing)

        return result

    # --- vector database (see searcher/base.py) ---
    def listing_to_metadata(self, listing):
        return listing_metadata(listing)

    def criteria_to_filter(self, criteria):
        return criteria_filter(criteria)


class BonHTMLLoader(BonLoader):
    """Loads listings from bon.ua HTML pages."""

    def get_city_slug(self, city):
        if not city:
            return None                         # search in the whole country
        cities = self._get_cities()
        slug = cities.get(city.strip().lower())
        if slug is None:
            logger.warning("City not found on bon.ua: %s, searching in the whole country", city)
        return slug

    def _get_cities(self) -> dict:
        """{"київ": "kiev", "львів": "lviv", ...} from a file.
        If the file is missing, read https://bon.ua/sitemap/regions once and save it."""
        folder = os.path.join(self._settings.storage.references_path, "bon")
        path = os.path.join(folder, "cities.json")

        cities = read_json(path)                # None if there is no file yet
        if cities is not None:
            return cities

        r = self.get_main_page(CITIES_URL)
        cities = {}
        for slug, name in re.findall(
                r'<a[^>]*href="(?:https://bon\.ua)?/([a-z0-9-]+)"[^>]*>\s*([^<]{2,40}?)\s*</a>', r.text):
            cities.setdefault(name.strip().lower(), slug)
        os.makedirs(folder, exist_ok=True)
        write_json(path, cities)
        logger.info("Saved bon.ua reference %s", path)
        return cities

    def get_start_url(self, criteria, city_slug):
        """Without a real estate section: plain text search (bon.ua/all/kiev/q-lego).
        With a section: open it and click the filters, like a person does:
            bon.ua/nedvizhimost/arenda-kvartiry/kiev
            -> click "3 кімнати"          -> .../arenda-kvartiry/3-komnatnye/kiev
            -> click "Шевченківський р-н" -> .../arenda-kvartiry/3-komnatnye/shevchenkovskii-r-n/kiev
        Every click is one request. A filter that is not on the page is skipped with a warning:
        then the code filters and the LLM still check it."""
        if not criteria.section:
            return build_search_url(criteria.query, city_slug)

        url = build_section_url(criteria.section, city_slug)
        wanted = []                                     # (what we look for, how to compare)
        if criteria.rooms:
            wanted.append((f"{criteria.rooms} кімн.", lambda name: self._rooms_match(name, criteria.rooms)))
        if criteria.district:
            wanted.append((criteria.district, lambda name: self._district_match(name, criteria.district)))

        for label, matches in wanted:
            r = self.get_main_page(url)
            # filter links look like: <a class="feed-in-filter-block__item" href="..." data-name="3 кімнати">
            found = None
            for href, name in re.findall(
                    r'class="feed-in-filter-block__item[^"]*" href="([^"]+)" data-name="([^"]+)"', r.text):
                if matches(html.unescape(name)):
                    found = href
                    break
            if found is None:
                logger.warning("bon.ua has no filter for %s on %s", label, url)
                continue
            url = found
        return url

    @staticmethod
    def _rooms_match(name: str, rooms: int) -> bool:
        """"3 кімнати" matches 3; "6+ кімнат" matches 6 and more."""
        number = re.match(r"(\d+)(\+?)", name)
        if number is None:
            return False
        if number.group(2):
            return rooms >= int(number.group(1))
        return rooms == int(number.group(1))

    @staticmethod
    def _district_match(name: str, district: str) -> bool:
        """"Шевченківський р-н" matches "Шевченківський" and "шевченківський район"."""
        def clean(text):
            text = text.lower().replace("’", "'").replace("ʼ", "'")
            return text.replace("район", "").replace("р-н", "").strip()
        return clean(name) == clean(district)

    def get_links(self, url):
        r = self.get_main_page(url)
        # every card has the link twice (photo and title): keep the order, drop repeats
        return list(dict.fromkeys(re.findall(r'href="(/obyavlenie/[^"]+)"', r.text)))

    def get_offer(self, path):
        try:
            r = self.get_main_page(build_offer_url(path))
        except SourceError as e:
            if e.status_code in (404, 410):     # the listing was removed after the search
                logger.warning("Skipping offer %s: not found", path)
                return None
            raise
        try:
            return self._parse_offer(r.text, build_offer_url(path))
        except (ValidationError, ValueError) as e:
            # one broken page must not kill the whole run
            logger.warning("Skipping offer %s: %s", path, e)
            return None

    # ---------- reading one page ----------
    def _parse_offer(self, page: str, url: str) -> BonOffer:
        offer_id = self._find(r'data-message-id="(\d+)"', page)
        if offer_id is None:
            raise ValueError("no listing number on the page")

        amount = self._find(r'class="card-current-price">\s*<span>([^<]*)</span>', page)
        currency = self._find(r'class="card-current-price">.*?<span class="currency">([^<]*)</span>', page)
        label = " ".join(part for part in (amount, currency) if part)

        params = []
        for name, value in re.findall(
                r'<div class="key">(.*?)</div>\s*<div class="value"[^>]*>(.*?)</div>', page, re.S):
            params.append(BonParam(name=self._text(name), value=self._text(value)))

        seller_id = self._find(r'data-receiver-id="(\d+)"', page)
        # toys: "Київ"; apartments: "Київ, Білоруська вулиця, 28" -> keep only the city
        location = self._find(r'class="ms-location-card__primary">([^<]*)<', page)
        city = self._city_from_location(location)
        return BonOffer(
            id=int(offer_id),
            url=url,
            title=self._text(self._find(r'<h1 class="card-title">(.*?)</h1>', page) or ""),
            description=self._find(r'<div class="card-description">(.*?)</div>', page) or "",
            price_amount=amount,
            price_currency=currency,
            price_label=label,
            city=city,
            region=self._find(r'class="ms-location-card__secondary">([^<]*)<', page),
            created=self._find(r'розміщено\s*</span>\s*([\d.]+)', page),
            seller_id=int(seller_id) if seller_id else None,
            seller_name=self._find(r'<div class="user-name">\s*<strong[^>]*>([^<]*)<', page),
            photos=self._own_photos(page, offer_id),
            params=params,
        )

    def _city_from_location(self, location: str | None) -> str | None:
        """The page has no separate city field, only one line of text:
            "Київ"  or  "Київ, Білоруська вулиця, 28"  or maybe  "Білоруська вулиця, 28, Київ".
        The city is the part that is in the bon.ua city list (cities.json), wherever it stands."""
        if not location:
            return None
        parts = [part.strip() for part in location.split(",")]
        cities = self._get_cities()
        for part in parts:
            if part.lower() in cities:
                return part
        logger.warning("No known city in location %r", location)
        return None                             # unknown -> the city filter keeps the listing

    @staticmethod
    def _own_photos(page: str, offer_id: str) -> list[str]:
        """Photos of THIS listing only. The page also shows photos of similar listings;
        ours are in a folder made from the listing number: 101906791 -> /1/01/90/67/91/."""
        urls = []
        for url, folder in re.findall(
                r'(https://bon\.ua/files/files/images/messages/([\d/]+)/1280x/[^"\s]+?\.webp)', page):
            if folder.replace("/", "") == offer_id and url not in urls:
                urls.append(url)
        return urls

    # ---------- helpers ----------
    @staticmethod
    def _find(pattern: str, page: str) -> str | None:
        """First match of the pattern, stripped; None if not found."""
        match = re.search(pattern, page, re.S)
        if match is None:
            return None
        return match.group(1).strip()

    @staticmethod
    def _text(fragment: str) -> str:
        """HTML fragment -> plain text: drop tags, decode &quot; and friends."""
        text = re.sub(r"<[^>]+>", "", fragment)
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

    @staticmethod
    def _strip_html(text: str) -> str:
        """Description contains <br> tags: turn them into newlines, drop other tags."""
        text = re.sub(r"<br\s*/?>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        text = html.unescape(text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def _param(self, offer: BonOffer, name: str) -> str | None:
        for param in offer.params:
            if param.name == name:
                return param.value
        return None

    # ---------- fields ----------
    def get_id(self, offer): return offer.id
    def get_url(self, offer): return offer.url
    def get_title(self, offer): return offer.title
    def get_city(self, offer): return offer.city
    def get_district(self, offer): return self._param(offer, "Район")   # only real estate has it
    def get_region(self, offer): return offer.region
    def get_category_id(self, offer): return None        # categories have names, not numbers
    def get_seller_id(self, offer): return offer.seller_id
    def get_seller_name(self, offer): return offer.seller_name
    def get_created_at(self, offer): return offer.created
    def get_photos(self, offer): return offer.photos

    def get_description(self, offer):
        return self._strip_html(offer.description)

    def get_price(self, offer) -> Price:
        if not offer.price_amount:
            # no number: "Безкоштовно", "Договірна" or nothing at all
            return Price(is_free=offer.price_label.lower() == "безкоштовно", label=offer.price_label)
        digits = re.sub(r"[^\d.,]", "", offer.price_amount).replace(",", ".")
        try:
            amount = float(digits)
        except ValueError:
            amount = None
        return Price(amount=amount,
                     currency=CURRENCIES.get((offer.price_currency or "").strip()),
                     label=offer.price_label)

    def get_condition(self, offer):
        """Technical value: "used" or "new" (not the Ukrainian label)."""
        value = self._param(offer, "Стан")
        if value is None:
            return None
        return CONDITIONS.get(value.strip().lower())

    def get_params(self, offer) -> list[Param]:
        """All characteristics of the offer (size, color, brand, ...)."""
        result = []
        for param in offer.params:
            key = PARAM_KEYS.get(param.name, param.name)
            value_key = "multicolor" if param.value.lower().startswith("різнокольор") else None
            result.append(Param(key=key, name=param.name, value=param.value, value_key=value_key))
        return result
