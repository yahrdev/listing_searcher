# ListingSearcher

Finds listings (real estate, second-hand items) from a free-text request.

You write what you want in your own words, for example:

> Знайди мені квартиру в Києві на 2 кімнати з бойлером, поверх 1-4

The program turns the text into search criteria with an LLM, finds the closest
listings in its own database (metadata filters + embeddings) and asks the LLM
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
   |-- gone     -> delete                      + embeddings -> top_k ids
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
| Vector database (Chroma) | `data/chroma/` | a vector of the listing text + metadata for filters. Search returns only ids. |

The vector database can always be built again from the json store.

### Why filters and embeddings together

Numbers (rooms, floor, price, city) are exact, so they go to **metadata filters**.
Free wishes ("з бойлером", "тихий двір") have no field, so they go to
**embeddings**: the text of the request is compared with the text of every
listing by meaning. The model is `intfloat/multilingual-e5-base`.

## Project structure

```
main.py                 search: request -> criteria -> listings -> scores
ingest.py               ingestion: targets -> our database
config.py               all settings
interactor/             the request text
pipeline/               search pipeline and the files of one run
ingestion/              ingestion steps and targets.json
retriever/              embedder, vector database, search by meaning
analyzer/               LLM provider and user messages for the LLM
searcher/               listing sites: DIM.RIA, OLX, bon.ua
  base.py               what every site must give to the project
  <site>/               API/HTML reading, criteria model, prompts, filters
shared/                 models, json store, errors, small helpers
```

Every site has its own criteria model and prompts, because the sites have
different fields: DIM.RIA has rooms and floors, OLX has sizes and colors.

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
- `scores.json`: a score from 0 to 100, a short reason and the missing facts for every listing

Logs are in `data/app.log` and `data/ingestion.log`.

## Settings

Everything is in `config.py`. The most useful ones:

| Setting | Meaning |
|---|---|
| `current_source` | `dim_ria`, `olx` or `bon` |
| `source.dim_ria_operation` | DIM.RIA searches only this: `rent`, `sale` or `daily_rent` |
| `embedding.top_k` | how many listings search returns |
| `ingestion.api_calls_restriction` | new listings loaded for one target in one run |
| `llm.max_listings` | listings sent to the LLM in one run |

## Status

- **DIM.RIA**: full support (ingestion + search).
- **OLX, bon.ua**: the site readers, criteria, prompts and filters are ready,
  but they have no ingestion yet, so they are not connected to the new search.

## TODO

1. [ ] **Telegram bot.** The user sends a request in Telegram and gets the best
   listings back. The bot will live in `interactor/`; now the request is a
   string in `interactor/interactor.py`.
2. [ ] **Keyword search (hybrid search).** Add BM25 next to the embeddings and
   merge both rankings (for example, with Reciprocal Rank Fusion). Embeddings
   find the topic, but miss exact words: a short listing without "бойлер" can be
   closer to the request "бойлер" than a long listing that has it. Ukrainian
   word forms ("бойлер", "бойлером") need lemmatization first.
   See `retriever/embedding_process.py`.
3. [ ] **Tests (pytest).** Start with the logic that needs no network, LLM or
   embedding model: ingestion id comparison (`new_ids`, `delete_ids`), filters
   (`matches_target`, `matches_criteria`), `ChromaDatabase._to_where`,
   DIM.RIA `build_params` and `ListingStore` on a temporary folder.

## Code style

PEP 8, checked with [ruff](https://docs.astral.sh/ruff/) (settings in `pyproject.toml`):

```bash
pip install ruff
ruff check .
```
