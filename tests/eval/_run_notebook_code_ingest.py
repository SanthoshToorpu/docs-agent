#!/usr/bin/env python3
"""P0: ingest applications/notebooks-v1 + apps/jupyter only into code_rag."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parents[1]
PIPE = ROOT / "docs-agent-mcp" / "pipelines"
IST = ZoneInfo("Asia/Calcutta")
LOG = EVAL / "notebook_ingest.log"


def log(msg: str) -> None:
    stamp = datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S%z")
    line = f"[{stamp}] {msg}\n"
    sys.stdout.write(line)
    sys.stdout.flush()
    with LOG.open("a", encoding="utf-8", buffering=1) as f:
        f.write(line)
        f.flush()


def load_env() -> None:
    env_path = EVAL / ".reindex_env.json"
    if env_path.exists():
        data = json.loads(env_path.read_text(encoding="utf-8"))
        for k, v in data.items():
            if v and not os.environ.get(k):
                os.environ[k] = str(v)
    tok = os.getenv("Github_Pat") or os.getenv("GITHUB_TOKEN")
    if not tok:
        raise SystemExit("missing Github_Pat/GITHUB_TOKEN")
    if not os.getenv("MILVUS_PASSWORD"):
        raise SystemExit("missing MILVUS_PASSWORD")
    log(f"auth ok token_len={len(tok)} milvus_user={os.getenv('MILVUS_USER', '')}")


def load_module():
    import importlib.util

    sys.path.insert(0, str(PIPE))
    sys.path.insert(0, str(PIPE / "utils"))
    spec = importlib.util.spec_from_file_location("code", str(PIPE / "code-pipeline.py"))
    m = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(m)
    return m


def count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def main() -> int:
    load_env()
    milvus_host = os.getenv("MILVUS_HOST", "localhost")
    milvus_port = os.getenv("MILVUS_PORT", "19530")
    tei = os.getenv("EMBEDDINGS_URL", "http://localhost:18080/embed")
    # Keep kubeflow/manifests (redirects to community-distribution).
    repos = os.getenv("CODE_REPOS", "kubeflow/manifests")
    dirs = os.getenv("CODE_DIRS", "applications/notebooks-v1,apps/jupyter")
    exts = os.getenv("CODE_EXTS", "yaml,yml,py,json")
    cached_raw = os.getenv("CODE_RAW_JSONL", "").strip()

    m = load_module()
    td = Path(tempfile.mkdtemp(prefix="reidx-notebooks-"))
    raw, emb = td / "code.jsonl", td / "emb.jsonl"
    log(f"START repos={repos} dirs={dirs} out={td}")

    if cached_raw and Path(cached_raw).exists():
        shutil.copy2(cached_raw, raw)
        log(f"reusing_cached_raw={cached_raw}")
    else:
        m.download_github_code.python_func(
            repos=repos,
            directory_paths=dirs,
            file_extensions=exts,
            github_token="",
            code_data=SimpleNamespace(path=str(raw)),
        )
    n_files = count_jsonl(raw)
    log(f"downloaded_files={n_files}")
    if n_files <= 0:
        log("ABORT no files downloaded")
        return 1

    # Sample paths for evidence
    sample_paths = []
    with raw.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            sample_paths.append(rec.get("path") or rec.get("file_path") or "")
            if len(sample_paths) >= 15:
                break
    for p in sample_paths:
        log(f"SAMPLE_PATH {p}")

    # SVG path blobs in logos-configmap 413 near 600; default 500 + adaptive retry.
    os.environ["MAX_TEI_INPUT_CHARS"] = os.environ.get("MAX_TEI_INPUT_CHARS", "500")
    log(
        f"embedding begin files={n_files} tei={tei} "
        f"max_tei_chars={os.environ['MAX_TEI_INPUT_CHARS']}"
    )
    m.chunk_and_embed_code.python_func(
        code_data=SimpleNamespace(path=str(raw)),
        chunk_size=1000,
        chunk_overlap=100,
        embeddings_service_url=tei,
        embedding_batch_size=4,
        embedded_data=SimpleNamespace(path=str(emb)),
    )
    n_emb = count_jsonl(emb)
    log(f"embedded_chunks={n_emb}")

    m.store_code_milvus.python_func(
        embedded_data=SimpleNamespace(path=str(emb)),
        milvus_host=milvus_host,
        milvus_port=milvus_port,
        collection_name="code_rag",
    )
    log(f"DONE written_chunks={n_emb} files={n_files}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
