"""Ingestion: python ingest.py

Loads listings for the targets in ingestion/targets.json into our own
database (json store + vector database). Run it before main.py.
"""
import logging
import os

from config import BASE_DIR, settings
from ingestion.ingestor import load_data
from shared.errors import AppError
from shared.log_setup import setup_logging

setup_logging(os.path.join(BASE_DIR, "data", "ingestion.log"))
logger = logging.getLogger(__name__)


if __name__ == "__main__":
    try:
        load_data(settings=settings)
    except AppError as e:
        logger.error("Stopped: %s", e)              # expected problem
    except Exception:
        logger.exception("Unexpected error")        # bug: full traceback
        raise
