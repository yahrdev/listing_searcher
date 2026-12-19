"""Keyword search: finds listings by the words of the request (BM25)."""
import re

import pymorphy3
from rank_bm25 import BM25Okapi

from shared.text import normalize

# these words are in almost every text and say nothing about the listing
STOP_WORDS = {"з", "із", "в", "у", "на", "і", "й", "та", "до", "для", "від", "по", "або", "не"}


class KeywordSearch:

    def __init__(self):
        self._morph = pymorphy3.MorphAnalyzer(lang="uk")

    def text_to_words(self, text: str) -> list[str]:
        """Text -> its words in the base form: "з бойлером" -> ["бойлер"]."""
        words = re.findall(r"[\w']+", normalize(text))
        result = []
        for word in words:
            if word in STOP_WORDS:
                continue
            result.append(self._morph.parse(word)[0].normal_form)
        return result

    def search_by_words(self, text: str, texts: dict[int, str]) -> list[int]:
        """Ids of the listings that have the words of the request, best first.
        texts: {id: text} from ListingIndex.get_texts."""
        if not texts:                            # BM25 fails on an empty list
            return []

        request_words = self.text_to_words(text)
        ids = []
        words = []
        for listing_id, listing_text in texts.items():
            ids.append(listing_id)
            words.append(self.text_to_words(listing_text))

        bm25 = BM25Okapi(words)
        scores = bm25.get_scores(request_words)

        found = []
        for listing_id, score in zip(ids, scores):
            if score > 0:                        # 0 = no words of the request
                found.append((listing_id, score))

        found.sort(key=lambda pair: pair[1], reverse=True)
        return [listing_id for listing_id, score in found]
