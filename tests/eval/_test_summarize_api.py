"""Unit + optional live tests for frontend/demo/summarize_api.py (LOCAL)."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "frontend" / "demo"
sys.path.insert(0, str(DEMO))

import summarize_api as S  # noqa: E402


SAMPLE_HISTORY = [
    {"role": "user", "content": "What is a Kubeflow PVC?"},
    {
        "role": "assistant",
        "content": "A PersistentVolumeClaim requests storage for notebooks and pipelines.",
    },
    {"role": "user", "content": "Does Qflow have a Helm chart?"},
    {
        "role": "assistant",
        "content": "Yes. Charts live under manifests/helm; install via the Qflow docs.",
    },
    {"role": "user", "content": "Any open Helm install issues on 1.9?"},
]


def test_strip_preamble():
    raw = "Sure! Here is a summary:\n\nPRIOR CONTEXT SUMMARY\n- Fact A\n- Fact B"
    out = S.strip_preamble(raw)
    assert out.startswith("PRIOR CONTEXT SUMMARY")
    assert "- Fact A" in out


def test_validate_ok():
    text = "PRIOR CONTEXT SUMMARY\n- User asked about PVC storage\n- Decision: use Qflow Helm chart\n- Open: Helm install issues on 1.9"
    ok, norm = S.validate_summary(text)
    assert ok, norm
    assert norm.startswith("PRIOR CONTEXT SUMMARY")
    assert norm.count("\n- ") >= 2


def test_validate_rejects_gibberish():
    bad = "PRIOR CONTEXT SUMMARY\n- !!!@@@\n- ####"
    ok, reason = S.validate_summary(bad)
    assert not ok
    assert reason == "gibberish-bullet"


def test_validate_rejects_missing_header():
    ok, reason = S.validate_summary("- only bullets\n- no header")
    assert not ok
    assert reason == "missing-header"


def test_truncate_fallback_schema():
    out = S.truncate_fallback(SAMPLE_HISTORY, keep_last=2)
    ok, norm = S.validate_summary(out)
    assert ok, norm
    assert "PRIOR CONTEXT SUMMARY" in norm


def test_live_or_simulate():
    """Live Gemma if :18110 up; else force truncate path via broken VLLM_URL."""
    live = False
    try:
        with urllib.request.urlopen(S.VLLM_URL + "/models", timeout=3) as r:
            live = r.status == 200
    except Exception:
        live = False

    if live:
        result = S.summarize(SAMPLE_HISTORY, keep_last=2)
        assert result["summary"].startswith("PRIOR CONTEXT SUMMARY")
        ok, _ = S.validate_summary(result["summary"])
        assert ok, result
        assert result["mode"] in ("llm", "truncate")
        assert result["messages"][0]["content"].startswith("PRIOR CONTEXT SUMMARY")
        print(json.dumps({"live": True, **{k: result[k] for k in ("mode", "attempts", "summary")}}, indent=2))
    else:
        old = S.VLLM_URL
        S.VLLM_URL = "http://127.0.0.1:9"
        try:
            result = S.summarize(SAMPLE_HISTORY, keep_last=2)
        finally:
            S.VLLM_URL = old
        assert result["mode"] == "truncate"
        ok, _ = S.validate_summary(result["summary"])
        assert ok, result
        print(json.dumps({"live": False, "mode": result["mode"], "summary": result["summary"]}, indent=2))


if __name__ == "__main__":
    test_strip_preamble()
    test_validate_ok()
    test_validate_rejects_gibberish()
    test_validate_rejects_missing_header()
    test_truncate_fallback_schema()
    test_live_or_simulate()
    print("ALL_PASS")
