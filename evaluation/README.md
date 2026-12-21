# Evaluation of the search

Checks how well the search finds the right listings. It does not call the LLM,
so it is free.

## Structure

```
evaluate.py               run it: python evaluate.py (in the project root)
evaluation/
  evaluator.py            runs the baseline and the three search modes, counts the metrics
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

### Baseline: filters only

A metric alone says little: if the filters leave 6 listings and all 6 are right,
any order gets recall 1. So every run also counts **filters only**: the listings that
pass the filters, in a random order. It is shuffled 500 times with a fixed seed and the
metrics are averaged. A search helps only as much as it is better than this baseline.

## Results

61 listings, 15 requests, `multilingual-e5-base`. Every file in `results/` keeps the
settings of its run.

| File | What changed | hybrid recall@5 | recall@15 | MRR |
|---|---|---|---|---|
| `2026-12-21_17-46.json` | start | 0.55 | 0.72 | 0.65 |
| `2026-12-21_20-26.json` | districts in the filter, wished ones too | 0.57 | 0.72 | 0.65 |
| `2026-12-21_20-37.json` | only required districts in the filter | 0.59 | 0.81 | 0.66 |
| `2026-12-21_20-46.json` | `merge_depth = 50`: equally deep lists before RRF | 0.60 | 0.90 | 0.66 |
| `2026-12-21_20-56.json` | `keyword_weight = 2` | 0.66 | 0.91 | 0.69 |
| `2026-12-21_21-10.json` | the same + baseline | 0.66 | 0.91 | 0.69 |

The last run, all modes:

| Mode | recall@5 | recall@15 | MRR |
|---|---|---|---|
| filters only (baseline) | 0.60 | 0.80 | 0.66 |
| keyword (BM25) | 0.74 | 0.90 | 0.71 |
| embeddings | 0.56 | 0.81 | 0.66 |
| hybrid (weighted RRF) | 0.66 | 0.91 | 0.69 |

What the runs showed:

- **The graph of districts** helped every request with a district (1, 11, 15, 16).
  The run `20-26` broke requests 7 and 9: a wished district became a hard filter.
  Now only required districts go to the filter.
- **Hybrid had exactly the same recall@15 as embeddings.** Embeddings returned 15
  listings and keyword search all of them, so a listing found only by keywords got
  points from one list and could not reach the top. Equally deep lists fixed it.
- **Keyword search is the strongest here**: the requests often name one exact thing
  (бойлер, паркінг, шафа, стіл). With weight 2 hybrid is the best at recall@15.
- **Embeddings are not better than the baseline on average.** They help on short
  requests about one or two things (14, 15, 16) and are worse than a random order on
  long requests with many details (3, 9, 10). Next step: query rewriting.

The dataset is small (15 requests, 61 listings), so a difference of a few points
is not reliable, and the weight is tuned on the same requests.
