from abc import ABC, abstractmethod
from sentence_transformers import SentenceTransformer

# first run downloads the model (~470 MB), next runs take it from the cache


from sentence_transformers import util
import numpy as np
from shared.errors import ConfigError




class Embedder(ABC):

    def __init__(self, settings):
        self._settings = settings

    @abstractmethod
    def model_request_encode(self, text):
        pass

    @abstractmethod
    def model_source_encode(self, text):
        pass

    @abstractmethod
    def get_score(self, query, vector):
        pass

class SentenceTransformerEmbedder(Embedder):

    def __init__(self, settings):
        super().__init__(settings)
        self._model = SentenceTransformer(settings.embedding.model_name)


    def model_request_encode(self, text):
        return self._model.encode(f"query: {text}", normalize_embeddings=True)


    def model_source_encode(self, text):
        return self._model.encode(f"passage: {text}", normalize_embeddings=True)

    def get_score(self, query, vector):
        return util.cos_sim(query, vector)



def get_embedder(settings):
    EMBEDDER_REGISTER = {"SentenceTransformer": SentenceTransformerEmbedder}
    embedder = EMBEDDER_REGISTER.get(settings.embedding.embedder)
    if embedder:
        return embedder
    else:
        raise ConfigError(f"The embedder {settings.embedding.embedder} is not implemented")
    


# query = model.encode("query: квартира з бойлером", normalize_embeddings=True)



# texts = [
#     "passage: Квартира з бойлером, гаряча вода завжди",
#     "passage: Квартира, де є водонагрівач, новий ремонт",
#     "passage: Будинок з гаражем і садом",
# ]


# vectors = model.encode(texts)

# scores = util.cos_sim(query, vectors)[0]   # tensor of shape (1, 3)


# scores = util.cos_sim(query, vectors)[0]      # take the first (only) row

# # pair every text with its score, best first
# ranked = sorted(zip(texts, scores.tolist()), key=lambda pair: pair[1], reverse=True)

# for text, score in ranked[:1]:                # top 2
#     print(round(score, 3), text)


# import os




# np.save("vectors.npy", vectors)       # save
# vectors = np.load("vectors.npy")      # load later
