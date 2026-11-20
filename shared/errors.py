# shared/errors.py


class AppError(Exception):
    """Base for all errors of the app. main.py catches this one."""


class ConfigError(AppError):
    """Wrong settings: unknown provider/source, no API key, wrong model name."""


class StorageError(AppError):
    """Cannot read or write saved files in data/runs."""


class SourceError(AppError):
    """Listing site (OLX, Prom, ...) gave no data."""

    def __init__(self, message: str, source: str, status_code: int | None = None):
        super().__init__(message)          # Exception stores the text
        self.source = source               # "olx", "prom"
        self.status_code = status_code     # 403, 429, ... or None


class LLMError(AppError):
    """Any problem with the language model."""


class LLMUnavailable(LLMError):
    """Model is temporarily unavailable: no internet, rate limit, server down."""


class LLMBadAnswer(LLMError):
    """Model answered, but the answer is unusable."""