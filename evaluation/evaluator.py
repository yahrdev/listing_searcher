import random

from retriever.hybrid_search.hybrid_search import HybridSearch
from retriever.hybrid_search.keyword_search import KeywordSearch
from retriever.listing_index import ListingIndex
from searcher.listing_source_register import get_listing_source
from shared.errors import DatasetError
from shared.file_manager import read_json

SHUFFLES = 500          # filters only: how many random orders to average


class Evaluator():

    def __init__(self, settings):
        self.eval_settings = settings.model_copy(deep=True)
        self.eval_settings.storage.store_path = settings.evaluation.store_path
        self.eval_settings.embedding.db_path = settings.evaluation.db_path
        self.source_class = get_listing_source(settings=self.eval_settings)
        self.source = self.source_class(settings=self.eval_settings)
        self.listing_index = ListingIndex(self.eval_settings, self.source)
        self.keyword_search = KeywordSearch()
        self.hybrid_search = HybridSearch(self.eval_settings, self.source)
        self._dataset = read_json(settings.evaluation.dataset_file)
        if not self._dataset:
            raise DatasetError(
                f"The dataset is empty or not found: {settings.evaluation.dataset_file}")


    def evaluate_result(self):
        """The average of every metric for every search mode."""
        modes = {
            "filters only": self.filters_evaluate(),     # baseline: no search, a random order
            "keyword": self.key_evaluate(),
            "embeddings": self.embed_evaluate(),
            "hybrid": self.hybrid_evaluate(),
        }
        result = {}
        for mode, metrics in modes.items():
            result[mode] = {
                "recall5": mean(metrics["recall5"]),
                "recall15": mean(metrics["recall15"]),
                "mrr": mean(metrics["rr"]),
                "requests": metrics["requests"],      # every request, to see where it fails
            }
        return result


    def filters_evaluate(self):
        """Baseline: the listings that pass the filters, in a random order.
        What the filters give without any search: a search is good only if it is better."""
        filters_metrics = new_metrics()
        shuffler = random.Random(0)                  # the same "random" orders in every run
        for request in self._dataset:
            criteria = self.source.criteria_model.model_validate(request["criteria"])
            candidate_ids = list(self.listing_index.get_texts(criteria=criteria).keys())
            relevant_ids = request["relevant_ids"]
            relevant_count = len(relevant_ids)
            if relevant_count == 0:
                add_values(filters_metrics, relevant_ids, None, None, None)
                continue

            recall5_sum = 0
            recall15_sum = 0
            rr_sum = 0
            for _ in range(SHUFFLES):
                shuffler.shuffle(candidate_ids)
                places = find_places(candidate_ids, relevant_ids)
                recall5_sum += recall_at_k(places, relevant_count, 5)
                recall15_sum += recall_at_k(places, relevant_count, 15)
                rr_sum += reciprocal_rank(places, relevant_count)

            add_values(filters_metrics, relevant_ids,
                       recall5_sum / SHUFFLES, recall15_sum / SHUFFLES, rr_sum / SHUFFLES)
        return filters_metrics


    def key_evaluate(self):
        key_metrics = new_metrics()
        for request in self._dataset:
            criteria = self.source.criteria_model.model_validate(request["criteria"])
            search_text = request["query"]
            texts = self.listing_index.get_texts(criteria=criteria)
            keyword_ids = self.keyword_search.search_by_words(text=search_text, texts=texts)
            add_request_metrics(key_metrics, keyword_ids, request["relevant_ids"])

        return key_metrics



    def embed_evaluate(self):
        embedding_metrics = new_metrics()
        for request in self._dataset:
            criteria = self.source.criteria_model.model_validate(request["criteria"])
            search_text = request["query"]
            embedding_ids = self.listing_index.search_by_meaning(text=search_text,
                                                                 criteria=criteria)
            add_request_metrics(embedding_metrics, embedding_ids, request["relevant_ids"])
        return embedding_metrics


    def hybrid_evaluate(self):
        hybrid_metrics = new_metrics()
        for request in self._dataset:
            criteria = self.source.criteria_model.model_validate(request["criteria"])
            search_text = request["query"]
            hybrid_ids = self.hybrid_search.search_and_merge(search_text=search_text,
                                                             criteria=criteria)

            add_request_metrics(hybrid_metrics, hybrid_ids, request["relevant_ids"])
        return hybrid_metrics


def find_places(found_ids: list[int], relevant_ids: list[int]) -> list[int]:
    """Places (from 1) of the right listings in the search result.
    A right listing that was not found has no place."""
    relevant = set(relevant_ids)
    places = []
    for place, listing_id in enumerate(found_ids, start=1):
        if listing_id in relevant:
            places.append(place)
    return places


def recall_at_k(places: list[int], relevant_count: int, k: int) -> float | None:
    """Part of the right listings that are in the first k places.
    Divided by min(relevant_count, k): if there are more right listings than places,
    a perfect search fills all k places and gets 1 (capped recall).
    None if the request has no right listings: there is nothing to find."""
    if relevant_count == 0:
        return None
    found = 0
    for place in places:
        if place <= k:
            found += 1
    return found / min(relevant_count, k)


def reciprocal_rank(places: list[int], relevant_count: int) -> float | None:
    """1 / place of the first right listing. 0 if no right listing was found.
    None if the request has no right listings: there is nothing to find."""
    if relevant_count == 0:
        return None
    if not places:
        return 0.0
    return 1 / places[0]


def mean(values: list[float | None]) -> float | None:
    """Average without None: requests with nothing to find are skipped."""
    numbers = [value for value in values if value is not None]
    if not numbers:
        return None
    return sum(numbers) / len(numbers)


def new_metrics() -> dict[str, list]:
    """Empty lists for the metrics: one value per request goes to every list."""
    return {"recall5": [], "recall15": [], "rr": [], "requests": []}


def add_request_metrics(metrics, got_ids, relevant_ids):
    """Count the metrics of one request and add them to the lists.
    "requests" keeps the details of every request: what was found and on which places."""
    relevant_count = len(relevant_ids)
    places = find_places(got_ids, relevant_ids)
    recall5 = recall_at_k(places, relevant_count, 5)
    recall15 = recall_at_k(places, relevant_count, 15)
    rr = reciprocal_rank(places, relevant_count)

    metrics["recall5"].append(recall5)
    metrics["recall15"].append(recall15)
    metrics["rr"].append(rr)
    metrics["requests"].append({
        "request": len(metrics["requests"]) + 1,     # number in dataset.json, from 1
        "relevant_ids": relevant_ids,
        "found_ids": got_ids[:15],                   # keyword finds more, 15 is enough to see
        "places": places,
        "recall5": recall5,
        "recall15": recall15,
        "rr": rr,
    })


def add_values(metrics, relevant_ids, recall5, recall15, rr):
    """Add metrics that are already counted (the mean of the random orders in filters only)."""
    metrics["recall5"].append(recall5)
    metrics["recall15"].append(recall15)
    metrics["rr"].append(rr)
    metrics["requests"].append({
        "request": len(metrics["requests"]) + 1,     # number in dataset.json, from 1
        "relevant_ids": relevant_ids,
        "recall5": recall5,
        "recall15": recall15,
        "rr": rr,
    })
