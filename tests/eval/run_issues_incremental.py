#!/usr/bin/env python3
"""Generic local incremental issues ingest (GitHub `since` + watermark).

No org/repo/ArtifactHub hardcodes — set ISSUES_REPOS (comma-separated
owner/name list). Default interval K=6h via ISSUES_INCREMENTAL_INTERVAL_HOURS
or --interval-hours. Local loop only; not a cluster CronJob.

One-shot:  python -u tests/eval/run_issues_incremental.py
Loop:      python -u tests/eval/run_issues_incremental.py --loop

Required env: Github_Pat|GITHUB_TOKEN, MILVUS_USER, MILVUS_PASSWORD, ISSUES_REPOS
Optional: MILVUS_HOST, MILVUS_PORT, EMBEDDINGS_URL, ISSUES_SINCE, MAX_ISSUES,
ISSUES_COLLECTION, ISSUES_WATERMARK_PATH, ISSUES_INCREMENTAL_INTERVAL_HOURS
Never reads tests/eval/token.txt. No ArtifactHub / publisher policy.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

PIPE = Path(__file__).resolve().parents[2] / "docs-agent-mcp" / "pipelines"
EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
sys.path.insert(0, str(PIPE / "utils"))

DEFAULT_INTERVAL_HOURS = 6
WATERMARK_PATH = Path(
    os.getenv("ISSUES_WATERMARK_PATH", str(EVAL / "issues_rag_watermark.json"))
)
PROGRESS_LOG = Path(
    os.getenv("ISSUES_INCREMENTAL_LOG", str(EVAL / "issues_incremental.log"))
)

MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
TEI = os.getenv("EMBEDDINGS_URL", "http://localhost:18080/embed")
COLLECTION = os.getenv("ISSUES_COLLECTION", "issues_rag")


def progress(msg: str) -> None:
    # Local wall clock with offset (no fixed city TZ hardcode).
    stamp = datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
    line = f"[{stamp}] {msg}\n"
    sys.stdout.write(line)
    sys.stdout.flush()
    PROGRESS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with PROGRESS_LOG.open("a", encoding="utf-8", buffering=1) as f:
        f.write(line)
        f.flush()


def require_repos() -> str:
    repos = (os.getenv("ISSUES_REPOS") or "").strip()
    if not repos:
        raise SystemExit(
            "Set ISSUES_REPOS to a comma-separated owner/name list "
            "(no default org/repo hardcode)"
        )
    return repos


def load_pipeline():
    spec = importlib.util.spec_from_file_location(
        "issues_pipeline", str(PIPE / "issues-pipeline.py")
    )
    m = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(m)
    return m


def need_env() -> None:
    tok = os.getenv("Github_Pat") or os.getenv("GITHUB_TOKEN")
    if not tok:
        raise SystemExit("Set Github_Pat or GITHUB_TOKEN (not token.txt)")
    if not os.getenv("MILVUS_USER") or not os.getenv("MILVUS_PASSWORD"):
        raise SystemExit("Set MILVUS_USER and MILVUS_PASSWORD")
    require_repos()
    progress(f"auth ok token_len={len(tok)} collection={COLLECTION}")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_watermark() -> dict:
    if WATERMARK_PATH.exists():
        data = json.loads(WATERMARK_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("since"):
            return data
    return {}


def save_watermark(since: str, meta: dict | None = None) -> None:
    payload = {
        "since": since,
        "collection": COLLECTION,
        "updated_at": utc_now_iso(),
        "tz_note": "since is GitHub-updated-after watermark (UTC Z)",
    }
    if meta:
        payload.update(meta)
    WATERMARK_PATH.parent.mkdir(parents=True, exist_ok=True)
    WATERMARK_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    progress(f"watermark saved path={WATERMARK_PATH} since={since}")


def resolve_since(interval_hours: float) -> str:
    """Prefer watermark, then ISSUES_SINCE, else now-K bootstrap."""
    env_since = (os.getenv("ISSUES_SINCE") or "").strip()
    wm = load_watermark()
    if wm.get("since"):
        progress(f"since source=watermark value={wm['since']}")
        return str(wm["since"])
    if env_since:
        progress(f"since source=ISSUES_SINCE value={env_since}")
        return env_since
    bootstrap = datetime.now(timezone.utc) - timedelta(hours=interval_hours)
    value = bootstrap.strftime("%Y-%m-%dT%H:%M:%SZ")
    progress(f"since source=bootstrap_now_minus_K K_h={interval_hours} value={value}")
    return value


def count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def max_updated_at_iso(issues_path: Path) -> str:
    best = ""
    if not issues_path.exists():
        return best
    with issues_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            iso = (row.get("updated_at_iso") or "").strip()
            if iso and iso > best:
                best = iso
    return best


def run_once(interval_hours: float) -> int:
    need_env()
    run_started = utc_now_iso()
    since = resolve_since(interval_hours)
    repos = require_repos()
    max_per = int(os.getenv("MAX_ISSUES", "500"))

    m = load_pipeline()
    td = Path(tempfile.mkdtemp(prefix="issues-incr-"))
    issues, emb = td / "issues.jsonl", td / "emb.jsonl"
    progress(
        f"[issues-incr] START collection={COLLECTION} since={since} "
        f"repos={repos} max={max_per} interval_h={interval_hours} out={td}"
    )

    m.download_github_issues.python_func(
        repos=repos,
        labels="",
        state="all",
        max_issues_per_repo=max_per,
        github_token="",
        issues_data=SimpleNamespace(path=str(issues)),
        since=since,
    )
    n_issues = count_jsonl(issues)
    progress(f"[issues-incr] downloaded issues={n_issues}")

    if n_issues <= 0:
        # Advance watermark to run start so empty deltas still move forward.
        save_watermark(
            run_started,
            meta={"last_run_issues": 0, "last_run_chunks": 0, "mode": "incremental"},
        )
        progress("[issues-incr] DONE empty delta; watermark advanced to run_start")
        return 0

    # Dense issue bodies can exceed TEI token limits; reuse docs-safe ceiling.
    prev_tei = os.environ.get("MAX_TEI_INPUT_CHARS")
    os.environ["MAX_TEI_INPUT_CHARS"] = os.getenv("MAX_TEI_INPUT_CHARS", "500")
    try:
        m.chunk_and_embed_issues.python_func(
            issues_data=SimpleNamespace(path=str(issues)),
            chunk_size=1500,
            chunk_overlap=150,
            embeddings_service_url=TEI,
            embedding_batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "16")),
            embedded_data=SimpleNamespace(path=str(emb)),
        )
    finally:
        if prev_tei is None:
            os.environ.pop("MAX_TEI_INPUT_CHARS", None)
        else:
            os.environ["MAX_TEI_INPUT_CHARS"] = prev_tei

    n_emb = count_jsonl(emb)
    progress(f"[issues-incr] embedded chunks={n_emb}")

    m.store_issues_milvus.python_func(
        embedded_data=SimpleNamespace(path=str(emb)),
        milvus_host=MILVUS_HOST,
        milvus_port=MILVUS_PORT,
        collection_name=COLLECTION,
    )
    progress(f"[issues-incr] stored chunks={n_emb} collection={COLLECTION}")

    candidate = max_updated_at_iso(issues)
    # Prefer max issue updated_at; fall back to run start (overlap-safe).
    new_since = candidate or run_started
    save_watermark(
        new_since,
        meta={
            "last_run_issues": n_issues,
            "last_run_chunks": n_emb,
            "last_run_started": run_started,
            "mode": "incremental",
        },
    )
    progress(f"[issues-incr] DONE issues={n_issues} chunks={n_emb} since_next={new_since}")
    return n_emb


def main() -> None:
    parser = argparse.ArgumentParser(description="Incremental issues_rag ingest")
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Repeat forever sleeping K hours between successful/failed attempts",
    )
    parser.add_argument(
        "--interval-hours",
        type=float,
        default=float(
            os.getenv("ISSUES_INCREMENTAL_INTERVAL_HOURS", str(DEFAULT_INTERVAL_HOURS))
        ),
        help=f"K hours between runs (default {DEFAULT_INTERVAL_HOURS})",
    )
    parser.add_argument(
        "--run-immediately",
        action="store_true",
        default=True,
        help="Run one ingest before the first sleep (default true)",
    )
    parser.add_argument(
        "--no-run-immediately",
        action="store_false",
        dest="run_immediately",
        help="When looping, sleep K first then run",
    )
    args = parser.parse_args()
    k = args.interval_hours
    progress(f"CONFIG collection={COLLECTION} K_hours={k} loop={args.loop}")

    if not args.loop:
        run_once(k)
        return

    first = True
    while True:
        if first and not args.run_immediately:
            progress(f"sleep_first K_hours={k}")
            time.sleep(max(k, 0.01) * 3600)
        elif not first:
            progress(f"sleep K_hours={k}")
            time.sleep(max(k, 0.01) * 3600)
        first = False
        try:
            run_once(k)
        except Exception as e:  # noqa: BLE001
            progress(f"ERROR run failed: {e}")


if __name__ == "__main__":
    main()
