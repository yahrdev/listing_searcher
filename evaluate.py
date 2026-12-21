"""Evaluation of the search: python evaluate.py

Runs every request of evaluation/dataset.json through three search modes
(keyword, embeddings, hybrid) on the frozen data and prints recall@5, recall@15
and MRR. "filters only" is the baseline: the filtered listings in a random order.
No LLM calls. See evaluation/README.md.
"""
import logging
import os
from datetime import datetime

from config import BASE_DIR, settings
from evaluation.evaluator import Evaluator
from shared.errors import AppError
from shared.file_manager import create_folder, write_json
from shared.log_setup import setup_logging

setup_logging(os.path.join(BASE_DIR, "data", "evaluation.log"))
logger = logging.getLogger(__name__)


def print_table(result: dict) -> None:
    """The result as a table, for a person."""
    print(f"{'mode':<14}{'recall@5':>10}{'recall@15':>11}{'MRR':>8}")
    for mode, metrics in result.items():
        values = []
        for name in ("recall5", "recall15", "mrr"):
            value = metrics[name]
            values.append("-" if value is None else f"{value:.2f}")
        print(f"{mode:<14}{values[0]:>10}{values[1]:>11}{values[2]:>8}")


def save_result(result: dict) -> str:
    """Save the result with the settings of this run, so runs can be compared later."""
    folder = create_folder(BASE_DIR, os.path.join("evaluation", "results"))
    run_time = datetime.now().strftime("%Y-%m-%d_%H-%M")
    path = os.path.join(folder, f"{run_time}.json")
    write_json(path, {
        "time": run_time,
        "settings": {
            "embedding_model": settings.embedding.model_name,
            "top_k": settings.embedding.top_k,
            "merge_depth": settings.embedding.merge_depth,
            "rrf_k": settings.embedding.rrf_k,
            "keyword_weight": settings.embedding.keyword_weight,
        },
        "result": result,
    })
    return path


if __name__ == "__main__":
    try:
        evaluation_result = Evaluator(settings).evaluate_result()
        print_table(evaluation_result)
        result_path = save_result(evaluation_result)
        logger.info("Saved to %s", result_path)
    except AppError as e:
        logger.error("Stopped: %s", e)              # expected problem
    except Exception:
        logger.exception("Unexpected error")        # bug: full traceback
        raise
