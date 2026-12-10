import logging
import os


def setup_logging(log_file: str) -> None:
    """Write logs to the console and to log_file."""
    os.makedirs(os.path.dirname(log_file), exist_ok=True)     # data/ is not in git
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    # httpx logs every full URL, and DIM.RIA wants the API key in the URL
    logging.getLogger("httpx").setLevel(logging.WARNING)
