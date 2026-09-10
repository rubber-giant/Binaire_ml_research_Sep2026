"""Download the FreznelAI model repositories using only the Hugging Face API.

This follows https://huggingface.co/docs/huggingface_hub/guides/download and
deliberately shells out to nothing: there is no ``huggingface-cli`` / ``hf``
invocation anywhere.  Everything goes through the ``huggingface_hub`` Python
package (``HfApi`` + ``snapshot_download``).

Usage::

    python download_models.py                 # -> ./models/<repo-name>/
    python download_models.py --token $HF_TOKEN
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download

MODELS = [
    "freznelai/FreznelAI_1.0_Face-Landmarker_500M_FZFP4_FRZm",
    "freznelai/FreznelAI_1.0_Face-Detector_500M_FZFP4_FRZm",
]

DEFAULT_DEST = Path(__file__).resolve().parent / "models"


def download_model(repo_id: str, dest: Path, token: str | None) -> Path:
    """Snapshot a whole repository into ``dest`` and return the local path."""
    target = dest / repo_id.split("/")[-1]
    local_path = snapshot_download(repo_id=repo_id, local_dir=target, token=token)
    return Path(local_path)


def summarise(local_path: Path) -> None:
    files = sorted(
        path
        for path in local_path.rglob("*")
        if path.is_file() and ".cache" not in path.parts
    )
    total = sum(path.stat().st_size for path in files)
    for path in files:
        print(f"    {path.relative_to(local_path)}  ({path.stat().st_size / 1e6:.2f} MB)")
    print(f"    total: {total / 1e6:.2f} MB in {len(files)} files")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--token", default=os.environ.get("HF_TOKEN"),
                        help="HF access token (only needed for gated repos)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    api = HfApi()

    for repo_id in MODELS:
        info = api.model_info(repo_id)
        print(f"\n{repo_id}")
        print(f"  gated={info.gated}  private={info.private}")
        local_path = download_model(repo_id, args.dest, args.token)
        summarise(local_path)

    print(f"\nDone. Models are under {args.dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
