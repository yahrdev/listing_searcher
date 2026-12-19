"""Source class by its name in config (settings.current_source)."""
from searcher.dim_ria.dim_ria_source import DimRiaJSONLoader
from shared.errors import ConfigError

LISTING_SOURCES = {
    "dim_ria": DimRiaJSONLoader,
}


def get_listing_source(settings):
    source_class = LISTING_SOURCES.get(settings.current_source)
    if not source_class:
        raise ConfigError(f"The source {settings.current_source} is not implemented")
    return source_class
