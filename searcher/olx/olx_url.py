PAGE_URLS = {"olx": "https://www.olx.ua/api/v1/offers/"}
USER_AGENTS = {"olx": "Mozilla/5.0 (listing-searcher)"}
ACCEPTS = {"olx": "application/json"}

def build_params(query: str, page: int, page_size: int) -> dict:
    """page_size comes from config (settings.source.page_size)."""
    return {
        "query": query,
        "offset": page * page_size,
        "limit": page_size,
    }

def build_headers(source: str):
    user_agent = USER_AGENTS.get(source)
    accept = ACCEPTS.get(source)
    return {"User-Agent": user_agent, "accept": accept}

def build_api_url(source: str):
    return PAGE_URLS.get(source)
   
