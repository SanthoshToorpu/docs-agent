"""One-shot: present/absent for code-pipeline.py directory_paths in code_rag."""
from __future__ import annotations

import os

from pymilvus import MilvusClient

col = "code_rag"
c = MilvusClient(
    uri=os.environ["MILVUS_URI"],
    user=os.environ.get("MILVUS_USER", ""),
    password=os.environ.get("MILVUS_PASSWORD", ""),
)
print("ROW_COUNT", c.get_collection_stats(col)["row_count"])

# Defaults from docs-agent-mcp/pipelines/code-pipeline.py code_rag_pipeline()
dirs = [
    "apps/pipeline/upstream",
    "apps/katib",
    "common/istio",
    "apps/jupyter",
    "applications/notebooks-v1",
]

for d in dirs:
    expr = f'file_path like "%{d}%"'
    rows = c.query(
        collection_name=col,
        filter=expr,
        output_fields=["file_path", "repo_name", "citation_url", "file_name"],
        limit=10,
    )
    status = "PRESENT" if rows else "ABSENT"
    print(f"PATH {d} {status} n_sample={len(rows)}")
    for r in rows:
        print(
            "  HIT",
            r.get("file_path"),
            "|",
            r.get("repo_name"),
            "|",
            r.get("citation_url"),
        )
