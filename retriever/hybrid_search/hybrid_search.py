"""Hybrid search: search by meaning + search by words, merged into one list."""
from retriever.hybrid_search.keyword_search import KeywordSearch
from retriever.listing_index import ListingIndex


class HybridSearch:

    def __init__(self, settings, source):
        self._settings = settings
        self._listing_index = ListingIndex(settings, source)
        self._keyword_search = KeywordSearch()

    def search_and_merge(self, search_text: str, criteria) -> list[int]:
        """Ids of the best listings that pass the criteria filters, best first."""
        embedding_ids = self._listing_index.search_by_meaning(text=search_text, criteria=criteria)

        # keyword search looks at all listings that pass the filters, not only at the top_k above
        texts = self._listing_index.get_texts(criteria=criteria)
        keyword_ids = self._keyword_search.search_by_words(text=search_text, texts=texts)

        merged_ids = self._merge_rankings([embedding_ids, keyword_ids],
                                          weights=[1.0, self._settings.embedding.keyword_weight])
        return merged_ids[:self._settings.embedding.top_k]

    def _merge_rankings(self, rankings: list[list[int]], weights: list[float]) -> list[int]:
        """Weighted Reciprocal Rank Fusion: several lists of ids (best first) -> one list,
        best first. Every list gives its ids weight / (rrf_k + place);
        the points of one id are summed."""
        rrf_k = self._settings.embedding.rrf_k

        points = {}
        for ranking, weight in zip(rankings, weights):
            for place, listing_id in enumerate(ranking, start=1):
                points[listing_id] = points.get(listing_id, 0) + weight / (rrf_k + place)

        return sorted(points, key=points.get, reverse=True)
