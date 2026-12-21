# Evaluation of the search

Checks how well the search finds the right listings. It does not call the LLM,
so it is free.

## Structure

```
evaluate.py               run it: python evaluate.py (in the project root)
evaluation/
  evaluator.py            runs the three search modes and counts the metrics
  dataset.json            the dataset: requests and the right listing ids
  results/                one file per run: the metrics and every request
  labeling/               making the dataset
    label_dataset.py      the LLM drafts the labels: python -m evaluation.labeling.label_dataset
    labels_draft.json     its answer for the program
    review.md             its answer for a person, who confirms the ids
```

Paths are in `config.py`, `settings.evaluation`.

## dataset.json

A list of test requests. One request:

```json
{
  "query": "можна з котом",
  "criteria": {"rooms": {"min": 2, "max": 2}},
  "relevant_ids": [35218724, 35159280],
  "note": "pets are allowed only in these two"
}
```

| Field | Meaning |
|---|---|
| `query` | the original text of the request, without greetings, thanks, names and phones. |
| `criteria` | filters in the same format as `ingestion/targets.json`. `{}` means no filters. |
| `relevant_ids` | the listings that fit, chosen by a person who read them. `[]` means nothing fits. |
| `note` | why these ids, or what the request checks. Optional. |

Rules for `relevant_ids`:

- A listing fits only if its text says so directly.
- Read all listings, not only the ones that the search found.
- If two listings are copies of one flat, put both.

## Listings

If ingestion deletes a listing, its id cannot be found any more and the result goes down,
though the search did not change. So the evaluation uses a frozen copy of the data
from 2026-12-21, not the working one:

| What | Path |
|---|---|
| listings | `data/evaluation/listings/dim_ria.json` (61 listings) |
| vectors | `data/evaluation/chroma` (61 listings) |

`data/` is not in git. Do not run ingestion into this folder.

The listings are not in git on purpose: they have the names of the people who rent out
the flats and their texts. The repository has only `dataset.json` (the requests and
the ids). To run the evaluation on another computer, put your own frozen copy of the
listings into `data/evaluation/` and label the requests again for it.

## What is in the dataset

17 requests. Most are real requests from rent chats, the name, phone and city
were removed or changed. Some were made up to cover the missing cases.

| Case | Requests |
|---|---|
| a district or metro only in the text | 1, 4, 5, 7, 11, 15, 16 |
| many wishes in one request | 3, 7, 10 |
| pets | 1, 2, 3, 8 |
| a negation ("без рієлторів", "без тварин") | 6, 8 |
| other words, same meaning (котел = індивідуальне опалення) | 12 |
| a Russian word (шкаф = шафа) | 13 |
| one thing, the same word (бойлер, паркінг) | 14, 15 |
| a typo (бойлерсом) | 16 |
| a vague request | 17 |
| nothing fits (empty, skipped in the metrics) | 4, 5 |

## Metrics

- **recall@k**: the part of the right listings found in the first k places. If there
  are more right listings than k, it is divided by k (capped recall), so a perfect
  search always gets 1.
- **MRR**: 1 / place of the first right listing, the mean over the requests.

Requests with no right listings (4, 5) are skipped.

## Results

2026-12-21, 61 listings, 15 requests, `multilingual-e5-base`, top_k = 15, rrf_k = 60.
The file is `results/2026-12-21_17-46.json`.

| Mode | recall@5 | recall@15 | MRR |
|---|---|---|---|
| keyword (BM25) | 0.66 | 0.83 | 0.65 |
| embeddings | 0.52 | 0.72 | 0.65 |
| hybrid (RRF) | 0.55 | 0.72 | 0.65 |

Keyword search is the best here: the requests often name one exact thing (бойлер,
паркінг, шафа, a district). Hybrid is a bit better than embeddings at recall@5, but
worse than keyword alone: RRF gives the same weight to both lists. Next step: a bigger
weight for BM25 in RRF, then compare again.

The dataset is small (15 requests, 61 listings), so a difference of a few points
is not reliable.
