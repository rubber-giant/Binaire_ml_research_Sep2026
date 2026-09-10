# Task 3 — PICO-8 RAG database

Turns the Task 2 dataset into a **persisted vector index** that can be queried
to retrieve relevant carts and emit PICO-8 cart source.

```bash
../.venv/bin/python build_index.py                 # build the index (once)
../.venv/bin/python rag.py "flappy bird with gravity" --k 5
../.venv/bin/python rag.py "bouncing ball" --retrieve-only
```

Query it from Python:

```python
from rag import Pico8Rag
rag = Pico8Rag()
rag.search("a snake game that grows", k=5)   # -> list[Hit]
rag.generate("a snake game that grows")      # -> PICO-8 cart source (str)
```

## Index design (`build_index.py`)

Each game becomes two kinds of record:

- **`overview`** — `name + author + description + tags`, with the full cart
  source attached. Answers "what game is like this?"
- **`code`** — the source split into 40-line windows with 8-line overlap.
  Answers "where is this pattern implemented?"

Records: **2,793** (100 overviews + 2,693 code chunks).

Embeddings come from `sentence-transformers/all-MiniLM-L6-v2` (384-dim, run on
GPU when available) and are stored **normalised**, so retrieval is a single dot
product. Persisted as:

```
index/
├── embeddings.npy     float32 [2793, 384]
├── documents.jsonl    one JSON record per row, aligned with embeddings
└── meta.json          model, counts, dim, source CSV
```

## Retrieval (`rag.py`)

`search(query, k, kind=None)` encodes the query, scores it against every
record, and returns the top `k` hits (`kind` can be `"overview"` or `"code"`).

Example — `"flappy bird where a bird flaps against gravity"`:

```
1. [0.643] (overview) flappingbird — gogbone
2. [0.556] (overview) FlappyBird — NinjaLetter2160
3. [0.471] (code)     flappingbird — gogbone
4. [0.434] (code)     FlappyBird — NinjaLetter2160
```

## Code generation

`generate(query, k, llm=...)` supports three backends:

| `--llm` | Behaviour |
|---|---|
| `none` | offline: `_init`/`_update`/`_draw` scaffold + nearest retrieved cart as a reference implementation |
| `gemini` | synthesises a fresh cart with Google Gemini, using the retrieved carts as few-shot references |
| `auto` (default) | Gemini when a key is available, otherwise offline |

### Gemini setup

```bash
# key via the environment...
export GEMINI_API_KEY=...
../.venv/bin/python rag.py "a snake game that grows" --llm gemini

# ...or let the script prompt for it (input is hidden)
../.venv/bin/python rag.py "a snake game that grows"
```

The key is read from `GEMINI_API_KEY` or `GOOGLE_API_KEY`; if neither is set and
a terminal is attached, the script prompts with `getpass` (input not echoed).
`--api-key KEY` is also accepted. If the call fails (bad key, quota, network)
it degrades to the offline generator instead of erroring out.

Model defaults to `gemini-2.5-flash`; override with `--model` or `GEMINI_MODEL`.

> **Troubleshooting.** The API validates the key *before* the model name, so a
> wrong model id only surfaces once a real key is in use. If a valid key still
> errors, try `--model gemini-2.0-flash` (or list models with
> `client.models.list()`).

The prompt is a system instruction covering the PICO-8 API and the 8192-token
cart ceiling, plus the query and the top retrieved carts as exemplars.

Other backends (Claude `claude-sonnet-4-6` via the Anthropic API, or a local
Qwen2.5-Coder-7B) are a drop-in third branch in `rag.py:generate`.

## Caveats

- The embedding model is a general MiniLM, not a code model — retrieval is
  strong on descriptions and decent on code, but a code-tuned embedder would
  sharpen code-chunk matching.
- The index is built from `task2-lexaloffle-scraper/output/games.csv`; rebuild
  with `build_index.py --csv <path>` if the dataset changes.
