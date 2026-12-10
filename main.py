"""Search: python main.py

Turns the request from interactor/interactor.py into criteria, finds listings
in our own database and scores them with the LLM.
"""
import logging
import os

from config import BASE_DIR, settings
from pipeline.orchestrator import orchestrator
from shared.errors import AppError
from shared.log_setup import setup_logging

setup_logging(os.path.join(BASE_DIR, "data", "app.log"))
logger = logging.getLogger(__name__)


if __name__ == "__main__":
    try:
        orchestrator(settings=settings)
    except AppError as e:
        logger.error("Stopped: %s", e)              # expected problem
    except Exception:
        logger.exception("Unexpected error")        # bug: full traceback
        raise
