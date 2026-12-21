# ListingSearcher

Finds real estate listings from a free-text request.

You write what you want in your own words, for example:

> Знайди мені квартиру в Києві на 2 кімнати з бойлером, поверх 1-4

The program turns the text into search criteria with an LLM, finds the closest
listings in its own database (metadata filters + hybrid search) and asks the LLM
to score every found listing against the request.

## How it works

The project has two separate pipelines, like a RAG system.

```
Ingestion (ingest.py)                       Search (main.py)
---------------------                       ----------------
targets.json                                user's request (free text)
   |                                           |
   v                                           v
DIM.RIA API: ids of listings                LLM: text -> criteria
   |                                           |
   v                                           v
compare with our json store                 vector database: metadata filter
   |-- gone     -> delete                      + embeddings + keywords -> top_k ids
   |-- still on -> update last_seen            |
   '-- new      -> load details                v
   |                                        json store: full listings by id
   v                                           |
json store + vector database                   v
                                            LLM: score each listing (0-100)
```

- **Ingestion** keeps our own database in sync with the site. It loads only
  what is described in `ingestion/targets.json` (for example, 2-room flats for
  rent in one district), because the free DIM.RIA key allows only 30 requests
  per hour.
- **Search** does not call the site at all. It reads only our database, so it
  is fast and free; ingestion is responsible for fresh data.

### Two databases

| Database | File | What it keeps |
|---|---|---|
| Json store | `data/listings/<source>.json` | full listings, `first_seen`, `last_seen`. The source of truth. |
| Vector database (Chroma) | `data/chroma/` | the listing text, its vector and metadata for filters. Search returns only ids. |

The vector database can always be built again from the json store.

### Filters and hybrid search

Numbers (rooms, floor, price, city) are exact, so they go to **metadata filters**.
Free wishes ("з бойлером", "тихий двір") have no field, so two searches look for
them in the listing text:

- **Embeddings** compare the request and the listing by meaning. The model is
  `intfloat/multilingual-e5-base`.
- **Keyword search (BM25)** finds exact words, which embeddings can miss. Words
  are put in the base form first ("бойлером" -> "бойлер") with `pymorphy3`.

The two rankings are merged with Reciprocal Rank Fusion: it uses only the places
in the lists, because the scores of the two searches have different scales.

### Checking the LLM answer

The LLM gives every listing a score, a short reason, quotes from the listing that
support the score, and a list of missing facts. The code does not trust the answer:

- the answer must match a Pydantic model;
- scores for unknown listing ids are dropped;
- a quote that is not in the listing text is removed and written to the log;
- a listing with missing facts cannot get more than `llm.max_score_with_missing`.

## Project structure

```
main.py                 search: request -> criteria -> listings -> scores
ingest.py               ingestion: targets -> our database
evaluate.py             evaluation of the search on the test requests
config.py               all settings
interactor/             the request text
pipeline/               search pipeline and the files of one run
ingestion/              ingestion steps and targets.json
retriever/              embedder, vector database, index of listings
  hybrid_search/        keyword search, merging it with search by meaning
analyzer/               LLM steps: read the request, score listings, check the answer
searcher/               listing sites (now DIM.RIA)
  base.py               what every site must give to the project
  <site>/               API/HTML reading, criteria model, prompts, filters
shared/                 models, json store, errors, small helpers
evaluation/             test requests and the right listings for them
```

Every site has its own criteria model and prompts, because different sites
have different fields. A new site is a new folder in `searcher/` and one line
in `searcher/listing_source_register.py`.

## Setup

Python 3.12 or newer.

```bash
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux, macOS
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and put your keys there:

- `ANTHROPIC_API_KEY`: [Anthropic console](https://console.anthropic.com/)
- `RIA_API_KEY`: [developers.ria.com](https://developers.ria.com/)

The first run downloads the embedding model (about 1 GB) to the Hugging Face cache.

## Run

1. Describe what to collect in `ingestion/targets.json`, then run ingestion:

   ```bash
   python ingest.py
   ```

2. Write your request in `interactor/interactor.py`, then run the search:

   ```bash
   python main.py
   ```

The results are in `data/runs/<source>/<request id>/`:

- `request.json`: the criteria that the LLM found in the text
- `listings.json`: the found listings
- `scores.json`: a score from 0 to 100, a short reason, quotes and the missing facts for
  every listing

Logs are in `data/app.log` and `data/ingestion.log`.

3. Check the search on the test requests (no LLM, free):

   ```bash
   python evaluate.py
   ```

## Evaluation

17 test requests with the right listings for them, checked by a person. The search is
run in three modes and compared:

| Mode | recall@5 | recall@15 | MRR |
|---|---|---|---|
| keyword (BM25) | 0.66 | 0.83 | 0.65 |
| embeddings | 0.52 | 0.72 | 0.65 |
| hybrid (RRF) | 0.55 | 0.72 | 0.65 |

Details, the dataset and why the listings are not in git: [evaluation/README.md](evaluation/README.md).

## Settings

Everything is in `config.py`. The most useful ones:

| Setting | Meaning |
|---|---|
| `current_source` | the listing site; now only `dim_ria` |
| `source.dim_ria_operation` | DIM.RIA searches only this: `rent`, `sale` or `daily_rent` |
| `embedding.top_k` | how many listings search returns |
| `embedding.rrf_k` | constant of Reciprocal Rank Fusion: `1 / (rrf_k + place)` |
| `ingestion.api_calls_restriction` | new listings loaded for one target in one run |
| `llm.max_listings` | listings sent to the LLM in one run |
| `llm.max_description_chars` | longer descriptions are cut before they go to the LLM |
| `llm.max_score_with_missing` | the highest score for a listing with missing facts |

## Status

- **DIM.RIA**: ingestion, hybrid search and LLM scoring work.

## TODO

1. [ ] **Telegram bot.** The user sends a request in Telegram and gets the best
   listings back. The bot will live in `interactor/`; now the request is a
   string in `interactor/interactor.py`.
2. [ ] **Tests (pytest).** Start with the logic that needs no network, LLM or
   embedding model: ingestion id comparison (`new_ids`, `delete_ids`), filters
   (`matches_target`, `matches_criteria`), `ChromaDatabase._to_where`,
   DIM.RIA `build_params` and `ListingStore` on a temporary folder.
3. [ ] **Safe model changes (schema evolution).** If a field of a Pydantic model
   is renamed, old JSON files may not load or may silently lose the value, and
   the prompts keep the old name. Add a migration for saved data and a test
   that reads an old file and checks the field names used in the prompts.

## Code style

PEP 8, checked with [ruff](https://docs.astral.sh/ruff/) (settings in `pyproject.toml`):

```bash
pip install ruff
ruff check .
```
