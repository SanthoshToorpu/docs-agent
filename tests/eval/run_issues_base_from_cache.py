#!/usr/bin/env python3
"""Resume issues_rag base ingest from a cached issues.jsonl (skip GitHub fetch).

Uses the TEI 413-safe chunk_and_embed path (MAX_TEI_INPUT_CHARS + adaptive shrink).
Loads secrets from tests/eval/.reindex_env.json when present (gitignored).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ENV_PATH = EVAL / ".reindex_env.json"
DEFAULT_CACHE = Path(
    r"C:\Users\T SHIVANI\AppData\Local\Temp\reidx-issues-utqg9ry8\issues.jsonl"
)


def load_env() -> None:
    if not ENV_PATH.is_file():
        return
    data = json.loads(ENV_PATH.read_text(encoding="utf-8"))
    for k, v in data.items():
        if v is None:
            continue
        os.environ.setdefault(str(k), str(v))


def main() -> None:
    load_env()
    cache = Path(os.getenv("ISSUES_JSONL", str(DEFAULT_CACHE)))
    if not cache.is_file():
        raise SystemExit(f"missing cache: {cache}")
    os.environ["ISSUES_JSONL"] = str(cache)
    os.environ.setdefault("MAX_TEI_INPUT_CHARS", "500")
    os.environ.setdefault("EMBEDDING_BATCH_SIZE", "16")
    os.environ["REINDEX_PHASE"] = "issues"
    # Import after env is set so run_local_reindex_p1 picks up values.
    sys.path.insert(0, str(EVAL))
    import run_local_reindex_p1 as reidx  # noqa: WPS433

    reidx.progress(
        f"CACHE_RESUME issues_jsonl={cache} "
        f"max_tei={os.environ['MAX_TEI_INPUT_CHARS']} "
        f"batch={os.environ['EMBEDDING_BATCH_SIZE']}"
    )
    reidx.main()


if __name__ == "__main__":
    main()
