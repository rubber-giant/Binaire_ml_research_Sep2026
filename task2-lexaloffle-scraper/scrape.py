"""Scrape the first N PICO-8 games from the Lexaloffle BBS into a CSV.

Collects thread ids from the Cartridges listing, parses each thread page and
recovers the Lua source from the cart's ``.p8.png`` cartridge.  Raw responses
are cached on disk so re-runs are cheap.

Usage::

    python scrape.py                       # first 100 games -> output/games.csv
    python scrape.py --limit 20 --no-cache  # quick fresh run
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lexaloffle import BBSClient, Game, parse_thread  # noqa: E402
from pico8_cart import extract_code, extract_rom  # noqa: E402

HERE = Path(__file__).resolve().parent
CACHE_DIR = HERE / "cache"
MAX_COMMENTS = 5

CSV_FIELDS = [
    "tid",
    "name",
    "author",
    "author_uid",
    "artwork_url",
    "cart_url",
    "license",
    "likes",
    "description",
    "posted",
    "tags",
    "comment_count",
    "top_comments",
    "code",
]


def collect_tids(client: BBSClient, limit: int) -> list[int]:
    """Return the first ``limit`` unique thread ids, newest first."""
    tids: list[int] = []
    seen: set[int] = set()
    page = 1
    while len(tids) < limit:
        page_tids = client.list_tids(page)
        if not page_tids:
            break
        for tid in page_tids:
            if tid not in seen:
                seen.add(tid)
                tids.append(tid)
        page += 1
    return tids[:limit]


def _read_cache(path: Path, produce, *, binary: bool):
    if path.exists():
        return path.read_bytes() if binary else path.read_text(encoding="utf-8")
    data = produce()
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return data


def build_game(client: BBSClient, tid: int, use_cache: bool) -> Game:
    """Fetch and parse one thread, recovering the cart's Lua code."""
    if use_cache:
        html = _read_cache(
            CACHE_DIR / f"thread_{tid}.html",
            lambda: client.thread_html(tid),
            binary=False,
        )
    else:
        html = client.thread_html(tid)

    game = parse_thread(html, tid)

    if game.cart_url:
        try:
            if use_cache:
                png = _read_cache(
                    CACHE_DIR / f"{game.cart_id}.p8.png",
                    lambda: client.cart_png(game.cart_url),
                    binary=True,
                )
            else:
                png = client.cart_png(game.cart_url)
            game.code = extract_code(extract_rom(png))
        except Exception as error:  # decoding or network problem: keep the row
            print(f"  ! {tid} ({game.cart_id}): code unavailable ({error})",
                  file=sys.stderr)
    return game


def to_row(game: Game) -> dict[str, object]:
    return {
        "tid": game.tid,
        "name": game.name,
        "author": game.author,
        "author_uid": game.author_uid,
        "artwork_url": game.artwork_url,
        "cart_url": game.cart_url,
        "license": game.license,
        "likes": game.likes,
        "description": game.description,
        "posted": game.posted,
        "tags": ", ".join(game.tags),
        "comment_count": len(game.comments),
        "top_comments": "\n".join(
            f"@{comment.author}: {comment.text}"
            for comment in game.comments[:MAX_COMMENTS]
        ),
        "code": game.code,
    }


def write_csv(games: list[Game], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for game in games:
            writer.writerow(to_row(game))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100, help="number of games")
    parser.add_argument("--workers", type=int, default=6, help="parallel fetches")
    parser.add_argument("--delay", type=float, default=0.3,
                        help="seconds to sleep between requests, per worker")
    parser.add_argument("--out", type=Path, default=HERE / "output" / "games.csv")
    parser.add_argument("--no-cache", dest="cache", action="store_false",
                        help="ignore the on-disk response cache")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    client = BBSClient(delay=args.delay)

    tids = collect_tids(client, args.limit)
    print(f"collected {len(tids)} thread ids")

    games_by_tid: dict[int, Game] = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(build_game, client, tid, args.cache): tid for tid in tids
        }
        for done, future in enumerate(as_completed(futures), start=1):
            tid = futures[future]
            try:
                games_by_tid[tid] = future.result()
            except Exception as error:
                print(f"  ! {tid} failed: {error}", file=sys.stderr)
            if done % 10 == 0 or done == len(tids):
                print(f"  {done}/{len(tids)}")

    games = [games_by_tid[tid] for tid in tids if tid in games_by_tid]
    write_csv(games, args.out)

    with_code = sum(1 for game in games if game.code)
    print(f"wrote {len(games)} games ({with_code} with code) -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
