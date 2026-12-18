#!/usr/bin/env python3
"""Local (non-KFP) scoped reindex into cluster Milvus via port-forwards.

Order: kubeflow_docs first, then issues_rag.
Env: Github_Pat|GITHUB_TOKEN, MILVUS_USER, MILVUS_PASSWORD
Never reads tests/eval/token.txt.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

PIPE = Path(__file__).resolve().parents[2] / "docs-agent-mcp" / "pipelines"
EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
sys.path.insert(0, str(PIPE / "utils"))

MILVUS_HOST = os.getenv("MILVUS_HOST", "localhost")
MILVUS_PORT = os.getenv("MILVUS_PORT", "19530")
TEI = os.getenv("EMBEDDINGS_URL", "http://localhost:18080/embed")
PROGRESS_LOG = Path(os.getenv("REINDEX_PROGRESS_LOG", str(EVAL / "reindex_progress.log")))
IST = ZoneInfo("Asia/Calcutta")


def progress(msg: str) -> None:
    """Line-buffered milestone log (stdout + progress file). Never prints secrets."""
    stamp = datetime.now(IST).strftime("%Y-%m-%dT%H:%M:%S%z")
    line = f"[{stamp}] {msg}"
    if not line.endswith("\n"):
        line += "\n"
    sys.stdout.write(line)
    sys.stdout.flush()
    PROGRESS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with PROGRESS_LOG.open("a", encoding="utf-8", buffering=1) as f:
        f.write(line)
        f.flush()


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, str(PIPE / file))
    m = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(m)
    return m


def need_env():
    tok = os.getenv("Github_Pat") or os.getenv("GITHUB_TOKEN")
    if not tok:
        raise SystemExit("Set Github_Pat or GITHUB_TOKEN from cluster secret (not token.txt)")
    if not os.getenv("MILVUS_USER") or not os.getenv("MILVUS_PASSWORD"):
        raise SystemExit("Set MILVUS_USER and MILVUS_PASSWORD from milvus-auth secret")
    progress(f"auth ok token_len={len(tok)}")


def count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def run_docs(directory_path: str):
    # Dense YAML/docs tokenize past TEI's 384-token ceiling at 1000 chars → HTTP 413.
    # Use the docs-safe ceiling already defined in pipelines/utils (600); restore after.
    prev_tei = os.environ.get("MAX_TEI_INPUT_CHARS")
    os.environ["MAX_TEI_INPUT_CHARS"] = "600"
    try:
        m = load("docs", "kubeflow-pipeline.py")
        td = Path(tempfile.mkdtemp(prefix="reidx-docs-"))
        raw, emb = td / "raw.jsonl", td / "emb.jsonl"
        progress(f"[docs] START dir={directory_path} out={td} max_tei_chars=600")
        m.download_github_directory.python_func(
            repo_owner="kubeflow",
            repo_name="website",
            directory_path=directory_path,
            github_token="",
            github_data=SimpleNamespace(path=str(raw)),
        )
        n_raw = count_jsonl(raw)
        progress(f"[docs] downloaded files={n_raw} dir={directory_path}")
        if n_raw <= 0:
            progress(f"[docs] ERROR SKIP {directory_path}: downloaded 0 files")
            return 0
        m.chunk_and_embed.python_func(
            github_data=SimpleNamespace(path=str(raw)),
            repo_name="website",
            base_url="https://www.kubeflow.org/docs",
            target_tokens=600,
            overlap_tokens=60,
            embeddings_service_url=TEI,
            embedding_batch_size=4,
            embedded_data=SimpleNamespace(path=str(emb)),
        )
        n_emb = count_jsonl(emb)
        progress(f"[docs] embedded chunks={n_emb} dir={directory_path}")
        m.store_milvus.python_func(
            embedded_data=SimpleNamespace(path=str(emb)),
            milvus_host=MILVUS_HOST,
            milvus_port=MILVUS_PORT,
            collection_name="kubeflow_docs",
            clean_rebuild=False,
            clean_rebuild_confirmation="",
            maintenance_lock_token="",
        )
        progress(f"[docs] DONE written_chunks={n_emb} dir={directory_path}")
        return n_emb
    finally:
        if prev_tei is None:
            os.environ.pop("MAX_TEI_INPUT_CHARS", None)
        else:
            os.environ["MAX_TEI_INPUT_CHARS"] = prev_tei


def run_issues(repos: str, max_per: int = 600):
    # Dense issue bodies (logs/YAML) exceed TEI's 384-token ceiling at 1000 chars
    # → HTTP 413. Cap + adaptive retry live in issues-pipeline; set safe defaults.
    prev_tei = os.environ.get("MAX_TEI_INPUT_CHARS")
    os.environ["MAX_TEI_INPUT_CHARS"] = os.getenv("MAX_TEI_INPUT_CHARS", "500")
    batch = int(os.getenv("EMBEDDING_BATCH_SIZE", "16"))
    try:
        m = load("issues", "issues-pipeline.py")
        cached = (os.getenv("ISSUES_JSONL") or "").strip()
        if cached:
            issues = Path(cached)
            if not issues.is_file():
                raise SystemExit(f"ISSUES_JSONL not found: {issues}")
            td = Path(tempfile.mkdtemp(prefix="reidx-issues-cache-"))
            emb = td / "emb.jsonl"
            progress(
                f"[issues] START reuse_jsonl={issues} out={td} "
                f"max_tei_chars={os.environ['MAX_TEI_INPUT_CHARS']} batch={batch}"
            )
            n_issues = count_jsonl(issues)
            progress(f"[issues] reused issues={n_issues}")
        else:
            td = Path(tempfile.mkdtemp(prefix="reidx-issues-"))
            issues, emb = td / "issues.jsonl", td / "emb.jsonl"
            progress(
                f"[issues] START repos={repos} max={max_per} out={td} "
                f"max_tei_chars={os.environ['MAX_TEI_INPUT_CHARS']} batch={batch}"
            )
            m.download_github_issues.python_func(
                repos=repos,
                labels="",
                state="all",
                max_issues_per_repo=max_per,
                github_token="",
                issues_data=SimpleNamespace(path=str(issues)),
            )
            n_issues = count_jsonl(issues)
            progress(f"[issues] downloaded issues={n_issues}")
        m.chunk_and_embed_issues.python_func(
            issues_data=SimpleNamespace(path=str(issues)),
            chunk_size=1500,
            chunk_overlap=150,
            embeddings_service_url=TEI,
            embedding_batch_size=batch,
            embedded_data=SimpleNamespace(path=str(emb)),
        )
        n_emb = count_jsonl(emb)
        progress(f"[issues] embedded chunks={n_emb}")
        m.store_issues_milvus.python_func(
            embedded_data=SimpleNamespace(path=str(emb)),
            milvus_host=MILVUS_HOST,
            milvus_port=MILVUS_PORT,
            collection_name="issues_rag",
        )
        progress(f"[issues] DONE written_chunks={n_emb}")
        return n_emb
    finally:
        if prev_tei is None:
            os.environ.pop("MAX_TEI_INPUT_CHARS", None)
        else:
            os.environ["MAX_TEI_INPUT_CHARS"] = prev_tei


def main():
    need_env()
    phase = os.getenv("REINDEX_PHASE", "all")
    progress(f"STATE phase={phase} order=docs_then_issues")

    docs_written = 0
    docs_ok = 0
    docs_skip = 0
    if phase in ("all", "docs"):
        progress("MILESTONE docs_phase_begin collection=kubeflow_docs")
        for d in (
            "content/en/docs/components/katib",
            "content/en/docs/components/pipelines",
            "content/en/docs/components/kserve",
            "content/en/docs/components/trainer",
            "content/en/docs/components/notebooks",
            "content/en/docs/components/central-dash",
            "content/en/docs/kubeflow-distribution/releases",
        ):
            try:
                docs_written += run_docs(d)
                docs_ok += 1
            except Exception as e:  # noqa: BLE001
                docs_skip += 1
                progress(f"[docs] ERROR SKIP {d}: {e}")
        progress(
            f"MILESTONE docs_phase_end ok={docs_ok} skip={docs_skip} "
            f"written_chunks={docs_written}"
        )

    issues_written = 0
    if phase in ("all", "issues"):
        progress("MILESTONE issues_phase_begin collection=issues_rag")
        issues_written = run_issues(
            "kubeflow/pipelines,kubeflow/katib,kubeflow/manifests,kserve/kserve,"
            "kubeflow/trainer,kubeflow/training-operator,kubeflow/notebooks,kubeflow/model-registry",
            max_per=int(os.getenv("MAX_ISSUES", "500")),
        )
        progress(f"MILESTONE issues_phase_end written_chunks={issues_written}")

    progress(
        f"ALL_DONE docs_ok={docs_ok} docs_skip={docs_skip} "
        f"docs_chunks={docs_written} issues_chunks={issues_written}"
    )


if __name__ == "__main__":
    main()
