# searcher/bon/bon_url.py
# bon.ua has no API: we read the same HTML pages a person sees.
from urllib.parse import quote

SITE_URL = "https://bon.ua"
CITIES_URL = "https://bon.ua/sitemap/regions"        # list of all cities with their address names
USER_AGENTS = {"bon": "Mozilla/5.0 (listing-searcher)"}
ACCEPTS = {"bon": "text/html"}

# Real estate sections (criteria.section -> part of the address).
# Only inside a section the site has filters like rooms and district.
SECTIONS = {
    "apartment_rent": "/nedvizhimost/arenda-kvartiry",
    "apartment_sale": "/nedvizhimost/prodazha-kvartir",
    "house_rent": "/nedvizhimost/arenda-domov",
    "house_sale": "/nedvizhimost/prodazha-domov",
    "room_rent": "/nedvizhimost/arenda-komnat",
}


def build_search_url(query: str, city_slug: str | None = None) -> str:
    """Text search works through the address, not through ?q=:
        whole Ukraine -> https://bon.ua/all/q-lego
        only Kyiv     -> https://bon.ua/all/kiev/q-lego      (city_slug="kiev")
    Without the city the site searches the whole country, and the first 10 results
    are from random cities, so the city filter later drops them all.
    Spaces become "-", like on the site."""
    slug = quote(query.strip().lower().replace(" ", "-"))
    url = f"{SITE_URL}/all/"
    if city_slug:
        url += f"{city_slug}/"
    return url + f"q-{slug}"


def build_section_url(section: str, city_slug: str | None = None) -> str:
    """Real estate section, e.g. https://bon.ua/nedvizhimost/arenda-kvartiry/kiev
    Filters (rooms, district) are added by clicking their links on this page, which gives:
        https://bon.ua/nedvizhimost/arenda-kvartiry/3-komnatnye/shevchenkovskii-r-n/kiev"""
    url = SITE_URL + SECTIONS[section]
    if city_slug:
        url += f"/{city_slug}"
    return url


def build_page_url(url: str, page: int) -> str:
    """page 0 -> the url itself, page 1 -> url + /page/2"""
    if page == 0:
        return url
    return url.rstrip("/") + f"/page/{page + 1}"


def build_offer_url(path: str) -> str:
    """/obyavlenie/lego-...-ca11ba -> https://bon.ua/obyavlenie/lego-...-ca11ba"""
    return SITE_URL + path


def build_headers(source: str):
    return {"User-Agent": USER_AGENTS.get(source), "accept": ACCEPTS.get(source)}
