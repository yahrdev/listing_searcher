"""Errors of the app. main.py and ingest.py catch AppError and stop with a short message."""


class AppError(Exception):
    """Base for all errors of the app."""


class ConfigError(AppError):
    """Wrong settings: unknown provider/source, no API key, wrong model name."""


class StorageError(AppError):
    """Cannot read or write saved files in data/."""


class SourceError(AppError):
    """A listing site (DIM.RIA, OLX, bon.ua) gave no data."""

    def __init__(self, message: str, source: str, status_code: int | None = None):
        super().__init__(message)
        self.source = source               # "dim_ria", "olx", "bon"
        self.status_code = status_code     # 403, 429, ... or None


class LLMError(AppError):
    """Any problem with the language model."""


class LLMUnavailableError(LLMError):
    """Model is temporarily unavailable: no internet, rate limit, server down."""


class LLMBadAnswerError(LLMError):
    """Model answered, but the answer is unusable."""
