"""Build a persisted vector index (RAG database) over the scraped PICO-8 carts.

Each game becomes two kinds of records:

``overview``   name + author + description + tags (what the game *is*), with the
               full cart source attached so retrieval can hand it back
``code``       the cart source split into overlapping line windows, so that
               queries can match on specific implementation patterns

Embeddings come from a local sentence-transformers model and are stored
normalised, so search is a plain dot product.

Usage::

    python build_index.py
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).resolve().parent
DEFAULT_CSV = HERE.parent / "task2-lexaloffle-scraper" / "output" / "games.csv"
DEFAULT_INDEX = HERE / "index"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_LINES = 40
CHUNK_OVERLAP = 8


def load_games(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def chunk_code(code: str, lines: int = CHUNK_LINES, overlap: int = CHUNK_OVERLAP):
    """Yield overlapping windows of ``lines`` source lines."""
    source = code.splitlines()
    if not source:
        return
    step = max(1, lines - overlap)
    for start in range(0, len(source), step):
        window = source[start : start + lines]
        chunk = "\n".join(window).strip()
        if chunk:
            yield chunk
        if start + lines >= len(source):
            break


def build_documents(games: list[dict[str, str]]) -> list[dict[str, object]]:
    documents: list[dict[str, object]] = []
    for game in games:
        overview = (
            f"{game['name']} by {game['author']}. "
            f"{game.get('description', '')} Tags: {game.get('tags', '')}"
        ).strip()
        documents.append(
            {
                "kind": "overview",
                "tid": game["tid"],
                "name": game["name"],
                "author": game["author"],
                "chunk": 0,
                "text": overview,
                "code": game.get("code", ""),
            }
        )
        for index, chunk in enumerate(chunk_code(game.get("code", ""))):
            documents.append(
                {
                    "kind": "code",
                    "tid": game["tid"],
                    "name": game["name"],
                    "author": game["author"],
                    "chunk": index,
                    "text": chunk,
                    "code": "",
                }
            )
    return documents


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--model", default=MODEL_NAME)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    games = load_games(args.csv)
    documents = build_documents(games)
    print(f"{len(games)} games -> {len(documents)} indexed records")

    device = "cuda" if _cuda_available() else "cpu"
    model = SentenceTransformer(args.model, device=device)
    embeddings = model.encode(
        [str(doc["text"]) for doc in documents],
        batch_size=64,
        normalize_embeddings=True,
        show_progress_bar=True,
        convert_to_numpy=True,
    ).astype(np.float32)

    args.index.mkdir(parents=True, exist_ok=True)
    np.save(args.index / "embeddings.npy", embeddings)
    with (args.index / "documents.jsonl").open("w", encoding="utf-8") as handle:
        for doc in documents:
            handle.write(json.dumps(doc, ensure_ascii=False) + "\n")
    (args.index / "meta.json").write_text(
        json.dumps(
            {
                "model": args.model,
                "records": len(documents),
                "games": len(games),
                "dim": int(embeddings.shape[1]),
                "source_csv": str(args.csv),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"wrote index -> {args.index}")
    return 0


def _cuda_available() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except ImportError:  # pragma: no cover
        return False


if __name__ == "__main__":
    raise SystemExit(main())
