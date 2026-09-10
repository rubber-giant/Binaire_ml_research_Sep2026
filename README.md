# Data structures & scraping assessment

Three independent tasks, one directory each. Everything is Python; the shared
virtualenv lives at `./.venv`.

| Directory | Task | Entry point | Output |
|---|---|---|---|
| `task1-hf-api/` | Download two HF models via the Python API only | `download_models.py` | `models/<repo>/` |
| `task2-lexaloffle-scraper/` | Scrape 100 PICO-8 carts to CSV | `scrape.py` | `output/games.csv` |
| `task3-pico8-rag/` | Turn that CSV into a queryable RAG database | `build_index.py`, `rag.py` | `index/` |

## Environment

The tasks share one virtualenv, created from an existing conda interpreter with
site packages exposed (so the pre-installed CUDA build of PyTorch is reused):

```bash
cd ~/assessment
python -m venv --system-site-packages .venv
.venv/bin/python -m pip install \
    -r task1-hf-api/requirements.txt \
    -r task2-lexaloffle-scraper/requirements.txt \
    -r task3-pico8-rag/requirements.txt
```

## Quickstart

```bash
# Task 1 — download the models (public repos, no token needed)
cd task1-hf-api && ../.venv/bin/python download_models.py

# Task 2 — scrape the first 100 games (~1 min; responses are cached)
cd task2-lexaloffle-scraper && ../.venv/bin/python scrape.py

# Task 3 — build the index once, then query it
cd task3-pico8-rag
../.venv/bin/python build_index.py
../.venv/bin/python rag.py "flappy bird with gravity" --k 5
# with Gemini code generation (prompts for a key if none is in the env):
../.venv/bin/python rag.py "a snake game that grows" --llm gemini
```

## Cross-cutting decisions

- **"First 100 games"** means the 100 most recently posted carts in the
  Lexaloffle *Cartridges* sub-forum. Change the listing URL in
  `lexaloffle.py:list_tids` to order differently (e.g. `popular=1`).
- **Cart source is not on the page.** It is recovered from the `.p8.png`
  cartridge, so Task 2 ships a full cart decode + Lua decompressor
  (`pico8_cart.py`). 100/100 carts decoded.
- **Only public endpoints are used**, with a browser User-Agent, retries and
  per-worker delays. Responses are cached under `task2-lexaloffle-scraper/cache/`
  so re-runs do not re-hit the site.
- **Task 3 has two generation backends.** Retrieval is always a real vector
  search. Code synthesis defaults to `--llm auto`: Google Gemini when a key is
  available (env var or an interactive prompt), otherwise a compositional
  offline generator. See that task's README.
