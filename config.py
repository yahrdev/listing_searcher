"""All settings of the project. API keys are read from .env (see .env.example)."""
import os

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class LLMSettings(BaseModel):
    provider: str = "Anthropic"              # see analyzer/llm_provider.py
    simple_model: str = "claude-haiku-5-5"
    max_tokens: int = 4000                   # enough for the scores of one batch
    batch_size: int = 15                     # listings in one request to the model
    max_listings: int = 40                   # limit: listings sent to the model in one run


class SourceSettings(BaseModel):
    """Limits for the listing sites, so they do not block us."""
    max_pages: int = 1                       # search result pages in one run
    page_size: int = 40                      # OLX: listings on one page
    pause_seconds: float = 1.0               # pause between two requests to a site
    max_details: int = 10                    # one request per listing (DIM.RIA key: 30 per hour)
    # DIM.RIA searches only this operation: "sale", "rent" or "daily_rent".
    # For "sale", check the default currency in searcher/dim_ria/dim_ria_models.py
    dim_ria_operation: str = "rent"


class StorageSettings(BaseModel):
    files_path: str = os.path.join(BASE_DIR, "data", "runs")    # one folder per request
    request_file_name: str = "request.json"
    listings_file_name: str = "listings.json"
    scores_file_name: str = "scores.json"
    references_path: str = os.path.join(BASE_DIR, "data", "references")    # cities, districts
    listings_max_age_hours: int = 1          # after this time a request searches again
    store_path: str = os.path.join(BASE_DIR, "data", "listings")   # all loaded listings


class EmbeddingSettings(BaseModel):
    embedder: str = "SentenceTransformer"                     # see retriever/embedder.py
    model_name: str = "intfloat/multilingual-e5-base"         # downloaded on the first run
    vector_db: str = "chroma"                                 # see retriever/vector_db.py
    db_path: str = os.path.join(BASE_DIR, "data", "chroma")
    top_k: int = 15                                           # listings returned by search


class IngestionSettings(BaseModel):
    target_file_name: str = os.path.join(BASE_DIR, "ingestion", "targets.json")
    api_calls_restriction: int = 25          # new listings loaded for one target in one run


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=os.path.join(BASE_DIR, ".env"), extra="allow")

    anthropic_api_key: str | None = None      # ANTHROPIC_API_KEY in .env
    ria_api_key: str | None = None            # RIA_API_KEY in .env (DIM.RIA)
    current_source: str = "dim_ria"           # "dim_ria", "olx" or "bon"
    source: SourceSettings = SourceSettings()
    llm: LLMSettings = LLMSettings()
    storage: StorageSettings = StorageSettings()
    embedding: EmbeddingSettings = EmbeddingSettings()
    ingestion: IngestionSettings = IngestionSettings()


settings = Settings()
