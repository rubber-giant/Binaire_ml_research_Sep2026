# Task 2 — Scrape the first 100 PICO-8 games to CSV

Scrapes the 100 most recent carts from the Lexaloffle BBS (*Cartridges*
sub-forum) and writes `output/games.csv`.

```bash
../.venv/bin/python scrape.py                  # first 100 -> output/games.csv
../.venv/bin/python scrape.py --limit 20 --no-cache
../.venv/bin/python scrape.py --workers 8 --delay 0.5
```

## Required fields

Every row carries the eight requested entries (plus a few provenance columns):

| Column | Source |
|---|---|
| `name` | cart title on the thread page |
| `author` / `author_uid` | "by …" link |
| `artwork_url` | `lexaloffle.com/bbs/thumbs/pico8_<cart>.png` |
| `code` | decoded from the `.p8.png` cartridge (see below) |
| `license` | the `License:` line, when the author set one |
| `likes` | like counter in the post header |
| `description` | the post body (`<p>` / `<ul>` blocks) |
| `top_comments` | first 5 comments as `@author: text` |
| `tid`, `cart_url`, `posted`, `tags`, `comment_count` | extra provenance |

## Result on the current dataset

| Metric | Value |
|---|---|
| Rows | 100 (unique `tid`) |
| Rows with code | **100 / 100** |
| Rows with license | 63 |
| Rows with description | 59 |
| Rows with ≥1 comment | 55 |

## How it works

### Scraping (`scrape.py`, `lexaloffle.py`)

- Listing: `GET /bbs/?sub=2&cat=7&mode=carts&page=N`, 30 threads/page; pages are
  walked until 100 unique ids are collected.
- Each thread page is parsed with BeautifulSoup against the **server-rendered**
  HTML (no JavaScript is executed).
- Fetching is concurrent (`ThreadPoolExecutor`, default 6 workers) with a
  per-thread pooled `requests.Session`, retry/backoff on transient errors, a
  per-worker delay, and an on-disk response cache under `cache/`.

### Code extraction (`pico8_cart.py`)

The BBS never serves cart source as text — only the `.p8.png` image. That image
carries the 32 KB ROM steganographically, so the decoder:

1. reads the ROM from the low 2 bits of each pixel's channels (order **ARGB**,
   A most-significant), then
2. recovers the Lua from the code region at `0x4300` in whichever encoding it
   uses — plaintext, legacy `:c:\x00`, or the modern `\x00pxa` compressed
   stream (move-to-front + LZ back-references), and
3. maps PICO-8's proprietary glyphs (button symbols, hearts, etc.) to Unicode so
   the code stays readable. Reference:
   <https://pico8wiki.com/index.php?title=P8PNGFileFormat>.

Sanity-check the decoder on one cart:

```bash
../.venv/bin/python pico8_cart.py cache/<cart-id>.p8.png
```

## Caveats

- **Ordering.** "First 100" = newest-first. The BBS also supports
  `popular=1`; change the URL in `lexaloffle.py:list_tids` if you want a
  different set.
- **Sparse comments.** Because the newest carts are fresh, few have more than
  one comment. `top_comments` still holds up to five when they exist.
- **Some fields are optional on the site** (license, description), so those
  columns are legitimately blank for some rows.
- The CSV is ~2 MB — cart source is stored inline, with embedded newlines
  correctly quoted.
