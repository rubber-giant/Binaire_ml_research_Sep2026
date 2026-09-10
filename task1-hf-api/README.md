# Task 1 — Download models with the Hugging Face Python API

Downloads two FreznelAI repositories using **only** the `huggingface_hub`
Python API. No `huggingface-cli` / `hf` command is invoked anywhere.

Following the download guide
(<https://huggingface.co/docs/huggingface_hub/guides/download>), the script uses
`HfApi.model_info` to inspect each repo and `snapshot_download` to fetch it.

## Run

```bash
../.venv/bin/python download_models.py
# or, for a gated/private repo:
HF_TOKEN=hf_xxx ../.venv/bin/python download_models.py --token "$HF_TOKEN"
```

## Models

| Repository | Size |
|---|---|
| `freznelai/FreznelAI_1.0_Face-Landmarker_500M_FZFP4_FRZm` | 3.76 MB |
| `freznelai/FreznelAI_1.0_Face-Detector_500M_FZFP4_FRZm` | 0.23 MB |

Both are public. Each contains a single `.frzm` weights file (a custom
quantised format, not standard `safetensors`), plus `README.md` and
`.gitattributes`.

## Output

```
models/
├── FreznelAI_1.0_Face-Landmarker_500M_FZFP4_FRZm/
│   └── FreznelAI_1.0_Face-Landmarker_500M_FZFP4.frzm
└── FreznelAI_1.0_Face-Detector_500M_FZFP4_FRZm/
    └── FreznelAI_1.0_Face-Detector_500M_FZFP4.frzm
```

## Design notes

- `snapshot_download(local_dir=...)` keeps plain files (no symlinks), so the
  checkout is self-contained and portable.
- `--dest` overrides the download root; `--token` defaults to `$HF_TOKEN`.
- The summary listing skips `huggingface_hub`'s internal `.cache/` bookkeeping
  so only real files are shown.
- To fetch a single file instead of the whole repo, `hf_hub_download` is a
  drop-in (the guide covers both).
