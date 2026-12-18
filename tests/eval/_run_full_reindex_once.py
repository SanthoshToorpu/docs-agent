#!/usr/bin/env python3
"""One-shot local full reindex launcher (docs → issues → code).

Loads secrets from tests/eval/.reindex_env.json, then:
1. run_local_reindex_p1.py (kubeflow_docs then issues_rag)
2. code_rag via code-pipeline.py components

Streams child output line-by-line into progress + background logs.
Does not invent a new ingest pipeline — only orchestrates existing ones.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
EVAL = Path(__file__).resolve().parent
PIPE = ROOT / "docs-agent-mcp" / "pipelines"
ENV_PATH = EVAL / ".reindex_env.json"
LOG_PATH = EVAL / "reindex_background.log"
PROGRESS_PATH = EVAL / "reindex_progress.log"
IST = ZoneInfo("Asia/Calcutta")


def _stamp() -> str:
    return datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S%z")


def log(msg: str) -> None:
    """Write to stdout, background log, and line-buffered progress log."""
    text = msg if msg.endswith("\n") else msg + "\n"
    if not text.startswith("["):
        text = f"[{_stamp()}] {text}"
    sys.stdout.write(text)
    sys.stdout.flush()
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(text)
        f.flush()
    with PROGRESS_PATH.open("a", encoding="utf-8", buffering=1) as f:
        f.write(text)
        f.flush()


def load_env() -> None:
    data = json.loads(ENV_PATH.read_text(encoding="utf-8"))
    for k, v in data.items():
        os.environ[k] = str(v)
    # Never read token.txt / never print secret values
    log(
        f"env loaded token_len={len(os.environ.get('Github_Pat',''))} "
        f"milvus_user_len={len(os.environ.get('MILVUS_USER',''))} "
        f"pw_set={bool(os.environ.get('MILVUS_PASSWORD'))}"
    )


def probe_embeddings() -> None:
    import urllib.request

    url = os.environ.get("EMBEDDINGS_URL", "http://localhost:18080/embed")
    body = json.dumps({"inputs": "ping"}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        _ = r.read()
        log(f"embeddings_reachable status={r.status} url={url}")


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, str(PIPE / file))
    m = importlib.util.module_from_spec(spec)
    assert spec.loader
    sys.path.insert(0, str(PIPE))
    sys.path.insert(0, str(PIPE / "utils"))
    spec.loader.exec_module(m)
    return m


def run_code() -> int:
    """Same local python_func pattern as run_local_reindex_p1 for code_rag."""
    milvus_host = os.getenv("MILVUS_HOST", "localhost")
    milvus_port = os.getenv("MILVUS_PORT", "19530")
    tei = os.getenv("EMBEDDINGS_URL", "http://localhost:18080/embed")
    m = load_module("code", "code-pipeline.py")
    td = Path(tempfile.mkdtemp(prefix="reidx-code-"))
    raw, emb = td / "code.jsonl", td / "emb.jsonl"
    repos = os.getenv("CODE_REPOS", "kubeflow/manifests")
    dirs = os.getenv(
        "CODE_DIRS",
        "apps/pipeline/upstream,apps/katib,common/istio,apps/jupyter,"
        "applications/notebooks-v1",
    )
    exts = os.getenv("CODE_EXTS", "yaml,yml,py,json")
    log(f"[code] START repos={repos} dirs={dirs} out={td}")
    m.download_github_code.python_func(
        repos=repos,
        directory_paths=dirs,
        file_extensions=exts,
        github_token="",
        code_data=SimpleNamespace(path=str(raw)),
    )
    n_files = 0
    if raw.exists():
        with raw.open(encoding="utf-8") as f:
            n_files = sum(1 for line in f if line.strip())
    log(f"[code] downloaded_files={n_files}")
    if n_files <= 0:
        log("[code] abort: no files downloaded")
        return 0
    log(f"[code] embedding begin files={n_files}")
    m.chunk_and_embed_code.python_func(
        code_data=SimpleNamespace(path=str(raw)),
        chunk_size=1000,
        chunk_overlap=100,
        embeddings_service_url=tei,
        embedding_batch_size=8,
        embedded_data=SimpleNamespace(path=str(emb)),
    )
    n_emb = 0
    if emb.exists():
        with emb.open(encoding="utf-8") as f:
            n_emb = sum(1 for line in f if line.strip())
    log(f"[code] embedded chunks={n_emb}")
    m.store_code_milvus.python_func(
        embedded_data=SimpleNamespace(path=str(emb)),
        milvus_host=milvus_host,
        milvus_port=milvus_port,
        collection_name="code_rag",
    )
    log(f"[code] DONE written_chunks={n_emb} files={n_files}")
    return n_files


def run_p1_streaming(env: dict) -> tuple[int, str]:
    """Run docs→issues script with live line streaming into progress log."""
    cmd = [sys.executable, "-u", str(EVAL / "run_local_reindex_p1.py")]
    log(
        "RUNNING command=python -u tests/eval/run_local_reindex_p1.py "
        f"order=docs_then_issues REINDEX_PHASE={env.get('REINDEX_PHASE', 'all')}"
    )
    env = dict(env)
    env["PYTHONUNBUFFERED"] = "1"
    env["REINDEX_PROGRESS_LOG"] = str(PROGRESS_PATH)
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    captured: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        captured.append(line)
        # Already timestamped by child progress(); mirror as-is to both logs
        sys.stdout.write(line)
        sys.stdout.flush()
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
        # Child already writes progress.log; still mirror if line lacks stamp
        if not line.startswith("["):
            with PROGRESS_PATH.open("a", encoding="utf-8", buffering=1) as f:
                f.write(f"[{_stamp()}] {line}" if not line.startswith("[") else line)
                f.flush()
    rc = proc.wait()
    return rc, "".join(captured)


def main() -> int:
    started = time.time()
    stamp = datetime.now(IST).isoformat()
    # Fresh logs for this run
    LOG_PATH.write_text("", encoding="utf-8")
    PROGRESS_PATH.write_text("", encoding="utf-8")
    log(f"starting full reindex {stamp}")
    log("ORDER docs(kubeflow_docs) -> issues(issues_rag) -> code(code_rag)")
    load_env()
    probe_embeddings()

    env = os.environ.copy()
    env["REINDEX_PHASE"] = env.get("REINDEX_PHASE", "all")
    log("MILESTONE p1_begin scope=kubeflow_docs+issues_rag")
    rc, out = run_p1_streaming(env)
    if rc != 0:
        log(f"FAIL run_local_reindex_p1 exit={rc}")
        log(f"COMPLETE fail duration_s={time.time()-started:.1f}")
        return rc

    # Guard against auth/empty ingest pretending success
    issues_empty = "Total issues fetched: 0" in out or "downloaded issues=0" in out
    docs_skips = out.count("[docs] ERROR SKIP") + out.count("[docs] SKIP")
    docs_attempts = out.count("[docs] START dir=")
    docs_done = out.count("[docs] DONE")
    if issues_empty or (docs_attempts and docs_done == 0):
        log(
            f"FAIL empty ingest issues_empty={issues_empty} "
            f"docs_done={docs_done}/{docs_attempts} skips={docs_skips} (likely GitHub auth)"
        )
        log(f"COMPLETE fail duration_s={time.time()-started:.1f}")
        return 2
    log(f"MILESTONE p1_ok docs_done={docs_done} docs_skips={docs_skips}")

    log("MILESTONE code_phase_begin collection=code_rag")
    try:
        n_files = run_code()
    except Exception as e:  # noqa: BLE001
        log(f"FAIL code phase: {e}")
        log(f"COMPLETE fail duration_s={time.time()-started:.1f}")
        return 1
    if n_files <= 0:
        log("FAIL code phase fetched 0 files")
        log(f"COMPLETE fail duration_s={time.time()-started:.1f}")
        return 3

    dur = time.time() - started
    log(
        f"COMPLETE success rebuilt=kubeflow_docs,issues_rag,code_rag "
        f"code_files={n_files} duration_s={dur:.1f} duration_min={dur/60:.1f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
