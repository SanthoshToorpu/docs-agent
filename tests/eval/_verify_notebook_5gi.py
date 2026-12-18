#!/usr/bin/env python3
"""Verify code_rag: storage:5Gi returns notebook PVC (spawner_ui_config)."""
from __future__ import annotations

import json
import urllib.request

from pymilvus import MilvusClient

COL = "code_rag"
c = MilvusClient(uri="http://localhost:19530", user="root", password="Milvus")
OUT = [
    "file_path",
    "file_name",
    "repo_name",
    "citation_url",
    "content_text",
    "resource_kind",
    "resource_name",
    "chunk_index",
]


def embed(q: str) -> list[float]:
    req = urllib.request.Request(
        "http://localhost:18080/embed",
        data=json.dumps({"inputs": q}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    if isinstance(data, list) and data and isinstance(data[0], list):
        return data[0]
    if isinstance(data, dict) and "embeddings" in data:
        return data["embeddings"][0]
    return data[0] if isinstance(data, list) else data


stats = c.get_collection_stats(COL)
print("ROW_COUNT", stats)

print("=== PATH PRESENCE ===")
for d in [
    "applications/notebooks-v1",
    "apps/jupyter",
    "spawner_ui_config",
    "jupyter-web-app",
]:
    rows = c.query(
        collection_name=COL,
        filter=f'file_path like "%{d}%"',
        output_fields=["file_path"],
        limit=50,
    )
    paths = sorted({r.get("file_path") for r in rows if r.get("file_path")})
    print(f"PATH {d!r} n_rows={len(rows)} n_unique={len(paths)}")
    for p in paths[:20]:
        print("  ", p)

print("=== FILTER content storage: 5Gi in notebooks paths ===")
rows = c.query(
    collection_name=COL,
    filter='file_path like "%notebooks-v1%" and content_text like "%5Gi%"',
    output_fields=OUT,
    limit=20,
)
print(f"FILTER notebooks-v1+5Gi n={len(rows)}")
for r in rows:
    text = r.get("content_text") or ""
    print(
        json.dumps(
            {
                "file_path": r.get("file_path"),
                "has_storage_5Gi": "storage: 5Gi" in text or "storage:5Gi" in text,
                "has_workspaceVolume": "workspaceVolume" in text,
                "has_newPvc": "newPvc" in text,
                "snippet": text[:350],
            },
            ensure_ascii=False,
        )
    )

print("=== FILTER spawner_ui_config + 5Gi ===")
rows = c.query(
    collection_name=COL,
    filter='file_path like "%spawner_ui_config%" and content_text like "%5Gi%"',
    output_fields=OUT,
    limit=10,
)
print(f"FILTER spawner+5Gi n={len(rows)}")
notebook_pvc_hits = 0
for r in rows:
    text = r.get("content_text") or ""
    is_pvc = (
        ("storage: 5Gi" in text or "storage:5Gi" in text)
        and ("workspaceVolume" in text or "newPvc" in text or "PersistentVolumeClaim" in text or "ReadWriteOnce" in text)
    )
    if is_pvc:
        notebook_pvc_hits += 1
    print(
        json.dumps(
            {
                "file_path": r.get("file_path"),
                "notebook_pvc": is_pvc,
                "snippet": text[:400],
            },
            ensure_ascii=False,
        )
    )

print("=== DENSE SEARCH: notebook workspace PVC storage 5Gi ===")
vec = embed("notebook workspace PVC storage: 5Gi spawner_ui_config")
hits = c.search(
    collection_name=COL,
    data=[vec],
    limit=8,
    output_fields=OUT,
    search_params={"metric_type": "COSINE", "params": {}},
)
dense_pvc = 0
for h in hits[0]:
    ent = h["entity"]
    text = ent.get("content_text") or ""
    path = ent.get("file_path") or ""
    is_nb = "notebooks-v1" in path or "spawner_ui_config" in path or "jupyter-web-app" in path
    is_pvc = ("5Gi" in text) and (
        "workspaceVolume" in text or "newPvc" in text or "storage: 5Gi" in text
    )
    if is_nb and is_pvc:
        dense_pvc += 1
    print(
        json.dumps(
            {
                "score": h.get("distance"),
                "file_path": path,
                "notebook_path": is_nb,
                "notebook_pvc_5Gi": is_nb and is_pvc,
                "snippet": text[:300],
            },
            ensure_ascii=False,
        )
    )

print("=== VERDICT ===")
print(
    json.dumps(
        {
            "spawner_5Gi_filter_hits": len(rows),
            "notebook_pvc_filter_hits": notebook_pvc_hits,
            "dense_notebook_pvc_hits": dense_pvc,
            "pass": notebook_pvc_hits > 0 or dense_pvc > 0,
        }
    )
)
