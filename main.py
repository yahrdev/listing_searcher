import logging
import os

from config import settings, BASE_DIR
from pipeline.orchestrator import orchestrator
from shared.errors import AppError

LOG_FILE = os.path.join(BASE_DIR, "data", "app.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),                            # console
        logging.FileHandler(LOG_FILE, encoding="utf-8"),    # file
    ],
)

logger = logging.getLogger(__name__)


if __name__ == "__main__":
    try:
        orchestrator(settings=settings)
    except AppError as e:
        logger.error("Stopped: %s", e)             # expected problem
    except Exception:
        logger.exception("Unexpected error")        # bug: full traceback
        raise