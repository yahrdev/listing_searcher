# config.py
import os
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class LLMSettings(BaseModel):
    provider: str = "Anthropic"
    simple_model: str = "claude-haiku-5-5"   # cheap steps: parse request, read text
    strong_model: str = "claude-haiku-5-5"    # hard steps: photos, unclear cases
    api_key: str | None = None               # if None, the SDK reads ANTHROPIC_API_KEY
    max_tokens: int = 4000                   # room for the answer about one batch of listings
    batch_size: int = 15                     # listings per one request to the model
    max_listings: int = 40                   # SAFETY LIMIT: max listings sent to the model in one run


class SourceSettings(BaseModel):
    """SAFETY LIMITS for the listing site, so it does not block us."""
    max_pages: int = 1                       # result pages requested from the site in one run
    page_size: int = 40                      # listings on one page
    pause_seconds: float = 1.0               # pause between two requests to the site
    max_details: int = 10                    # DIM.RIA, bon.ua: one request per listing (DIM.RIA key: 30 per hour)


class StorageSettings(BaseModel):
    files_path: str = os.path.join(BASE_DIR, "data", "runs")
    request_file_name: str = "request.json"
    listings_file_name: str = "listings.json"
    scores_file_name: str = "scores.json"
    references_path: str = os.path.join(BASE_DIR, "data", "references")   # saved lists of cities: <source>/...
    listings_max_age_hours: int = 6          # older saved listings are loaded from the site again
    store_path: str = os.path.join(BASE_DIR, "data", "listings")   # all listings ever loaded: <source>.json


class EmbeddingSettings(BaseModel):
    embedder: str = "SentenceTransformer"                     # see retriever/embedder.py
    model_name: str = "intfloat/multilingual-e5-base"         # downloaded once to the Hugging Face cache
    vector_db: str = "chroma"                                 # see retriever/vector_db.py
    db_path: str = os.path.join(BASE_DIR, "data", "chroma")  # the database is a folder on disk
    top_k: int = 5                                            # how many listings search returns


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=os.path.join(BASE_DIR, ".env"), extra="allow")

    anthropic_api_key: str | None = None      # read from ANTHROPIC_API_KEY in .env
    ria_api_key: str | None = None            # read from RIA_API_KEY in .env (DIM.RIA)
    current_source: str = "dim_ria"               # "olx", "dim_ria" or "bon"
    source: SourceSettings = SourceSettings()
    llm: LLMSettings = LLMSettings()
    storage: StorageSettings = StorageSettings()
    embedding: EmbeddingSettings = EmbeddingSettings()


settings = Settings()