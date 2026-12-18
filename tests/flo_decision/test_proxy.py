"""flo_mandate_proxy against a fake streaming upstream and a fake JEV, via the OpenAI client.

Mirrors what kagent/ADK sends: full history every call, stream=True, tool_choice auto,
four Agent-as-tool scouts plus ask_user.
"""

from __future__ import annotations

import importlib
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

openai = pytest.importorskip("openai")

from flo_decision.client import DecisionResult  # noqa: E402

FN = {l: f"docs_agent__NS__flo_{l}_worker" for l in ("docs", "issues", "code", "web")}
TOOLS = [
    {"type": "function", "function": {"name": n, "description": "scout",
                                      "parameters": {"type": "object", "properties": {"request": {"type": "string"}},
                                                     "required": ["request"]}}}
    for n in FN.values()
] + [{"type": "function", "function": {"name": "ask_user", "parameters": {"type": "object", "properties": {}}}}]


class FakeUpstream:
    """Records request bodies; replies with the next scripted SSE turn."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.script: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: D401
                return

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                turn = outer.script.pop(0) if outer.script else {"content": "ok"}
                chunks = [{"choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]},
                          {"choices": [{"index": 0, "delta": {"reasoning_content": "thinking"}, "finish_reason": None}]}]
                if turn.get("content"):
                    chunks.append({"choices": [{"index": 0, "delta": {"content": turn["content"]}, "finish_reason": None}]})
                for i, (name, args) in enumerate(turn.get("calls", [])):
                    chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": i, "id": f"call_{i}", "type": "function", "function": {"name": name, "arguments": ""}}]},
                        "finish_reason": None}]})
                    chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": i, "function": {"arguments": args}}]}, "finish_reason": None}]})
                chunks.append({"choices": [{"index": 0, "delta": {},
                                            "finish_reason": "tool_calls" if turn.get("calls") else "stop"}]})
                chunks.append({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                for c in chunks:
                    base = {"id": "chatcmpl-x", "object": "chat.completion.chunk", "created": 1, "model": "flo-llm"}
                    self.wfile.write(b"data: " + json.dumps({**base, **c}).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


class FakeJev:
    model = "fake/jev"

    def __init__(self) -> None:
        self.calls = 0
        self.body: dict | None = None

    def decide(self, state, questions):
        self.calls += 1
        if self.body is None:
            return DecisionResult(False, 900.0, None, None, "timeout")
        return DecisionResult(True, 120.0, 200, self.body)


def jev_answers(category="docs", **noul):
    from flo_decision.questions import NOUL_KEYS
    base = {k: 0.1 for k in NOUL_KEYS}
    base.update({"needs_retrieval": 0.95, "docs_fully_answers": 0.8}, **noul)
    answers = {k: {"noul": v} for k, v in base.items()}
    answers["category"] = {"choice": category, "probabilities": {category: 0.9}}
    return {"answers": answers}


@pytest.fixture()
def env(tmp_path: Path):
    up = FakeUpstream()
    legacy = tmp_path / "legacy.txt"
    legacy.write_text("LEGACY ROUTING PROMPT", encoding="utf-8")
    os.environ.update({"UPSTREAM": up.url, "LEGACY_PROMPT_FILE": str(legacy), "MANDATE_MODE": "enforce",
                       "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": ""})
    proxy = importlib.reload(importlib.import_module("flo_mandate_proxy"))
    jev = FakeJev()
    proxy._jev = jev
    srv = ThreadingHTTPServer(("127.0.0.1", 0), proxy.Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    client = openai.OpenAI(base_url=f"http://127.0.0.1:{srv.server_port}/v1", api_key="x")
    yield proxy, up, jev, client
    srv.shutdown()
    up.server.shutdown()


def stream_call(client, messages):
    calls: dict[int, dict] = {}
    content, finish = "", None
    for chunk in client.chat.completions.create(model="flo-llm", messages=messages, tools=TOOLS,
                                                tool_choice="auto", stream=True,
                                                stream_options={"include_usage": True}):
        for ch in chunk.choices:
            content += ch.delta.content or ""
            finish = ch.finish_reason or finish
            for tc in ch.delta.tool_calls or []:
                slot = calls.setdefault(tc.index, {"id": None, "name": "", "arguments": ""})
                slot["id"] = tc.id or slot["id"]
                slot["name"] += tc.function.name or ""
                slot["arguments"] += tc.function.arguments or ""
    return content, [calls[i] for i in sorted(calls)], finish


SYSTEM = {"role": "system", "content": "short orch system"}


def test_act_round_fills_missing_required_and_filters_tools(env):
    proxy, up, jev, client = env
    jev.body = jev_answers("docs", need_docs=0.9, need_issues=0.8)
    up.script = [{"calls": [(FN["docs"], json.dumps({"request": "install kfp"}))]}]
    q = "How do I install KFP 2.3.0 and is kubeflow/pipelines#10234 related?"
    _, calls, finish = stream_call(client, [SYSTEM, {"role": "user", "content": q}])
    assert finish == "tool_calls"
    lanes = sorted(c["name"] for c in calls)
    assert lanes == sorted([FN["docs"], FN["issues"]])
    sent = up.requests[0]
    assert {t["function"]["name"] for t in sent["tools"]} <= set(FN.values())
    assert "ask_user" not in json.dumps(sent["tools"])
    assert sent["messages"][-1]["content"].startswith("[USER_PROMPT]")
    issues = next(c for c in calls if c["name"] == FN["issues"])
    assert "kubeflow/pipelines#10234" in json.loads(issues["arguments"])["request"]

def test_synth_round_strips_tools_and_uses_cache(env):
    proxy, up, jev, client = env
    jev.body = jev_answers("docs", need_docs=0.9)
    q = "How do I enable caching in KFP?"
    up.script = [{"calls": [(FN["docs"], json.dumps({"request": "kfp caching"}))]}, {"content": "Answer. Sources: x"}]
    _, calls, _ = stream_call(client, [SYSTEM, {"role": "user", "content": q}])
    history = [SYSTEM, {"role": "user", "content": q},
               {"role": "assistant", "content": None, "tool_calls": [
                   {"id": calls[0]["id"], "type": "function",
                    "function": {"name": calls[0]["name"], "arguments": calls[0]["arguments"]}}]},
               {"role": "tool", "tool_call_id": calls[0]["id"], "content": "packet"}]
    content, calls2, finish = stream_call(client, history)
    assert content == "Answer. Sources: x" and not calls2 and finish == "stop"
    assert "tools" not in up.requests[1]
    assert "Do not call tools" in up.requests[1]["messages"][1]["content"]
    assert jev.calls == 1


def test_synth_stream_strips_sources_and_scout_labels(env):
    proxy, up, jev, client = env
    jev.body = jev_answers("issues", need_issues=0.9)
    q = "Is Katib admission webhook denial a known GitHub issue after upgrade?"
    up.script = [{"calls": [(FN["issues"], json.dumps({"request": "katib webhook denial"}))]},
                 {"content": "Based on the scout results, issue #2631 matches.\n\nSources:\n- docs_agent__NS__flo_issues_worker\n"}]
    _, calls, _ = stream_call(client, [SYSTEM, {"role": "user", "content": q}])
    history = [SYSTEM, {"role": "user", "content": q},
               {"role": "assistant", "content": None, "tool_calls": [
                   {"id": calls[0]["id"], "type": "function",
                    "function": {"name": calls[0]["name"], "arguments": calls[0]["arguments"]}}]},
               {"role": "tool", "tool_call_id": calls[0]["id"], "content": "packet"}]
    content, _, finish = stream_call(client, history)
    assert content.strip() == "Issue #2631 matches." and finish == "stop"


def test_chitchat_skips_jev_and_tools(env):
    proxy, up, jev, client = env
    content, calls, _ = stream_call(client, [SYSTEM, {"role": "user", "content": "hi"}])
    assert jev.calls == 0 and not calls and "tools" not in up.requests[0]


def test_jev_failure_falls_back_to_legacy(env):
    proxy, up, jev, client = env
    jev.body = None
    up.script = [{"calls": [(FN["web"], json.dumps({"request": "x"}))]}]
    _, calls, _ = stream_call(client, [SYSTEM, {"role": "user", "content": "latest kserve release?"}])
    sent = up.requests[0]
    assert sent["messages"][0]["content"] == "LEGACY ROUTING PROMPT"
    assert len(sent["tools"]) == len(TOOLS)
    assert sent["messages"][-1]["content"] == "latest kserve release?"
    assert calls[0]["name"] == FN["web"]


def test_model_text_only_act_round_is_replaced_by_filled_calls(env):
    proxy, up, jev, client = env
    jev.body = jev_answers("code", need_code=0.9)
    up.script = [{"content": "I think the answer is..."}]
    content, calls, finish = stream_call(client, [SYSTEM, {"role": "user", "content": "show the katib CRD fields"}])
    assert content == "" and finish == "tool_calls"
    assert [c["name"] for c in calls] == [FN["code"]]


def test_validate_calls_unwrap_dup_not_allowed_truncate(env):
    proxy, *_ = env
    allowed = {"docs": FN["docs"], "issues": FN["issues"]}
    long = "kfp " * 300
    calls = [
        {"id": "a", "name": FN["docs"], "arguments": json.dumps({"request": json.dumps({"request": "inner"})})},
        {"id": "b", "name": FN["docs"], "arguments": json.dumps({"request": "dup"})},
        {"id": "c", "name": FN["web"], "arguments": json.dumps({"request": "x"})},
        {"id": "d", "name": "flo_issues_worker", "arguments": json.dumps({"request": long})},
    ]
    kept, problems = proxy.validate_calls(calls, allowed, [], "see #12345")
    assert [k["lane"] for k in kept] == ["docs", "issues"]
    assert json.loads(kept[0]["arguments"])["request"] == "inner"
    issues_req = json.loads(kept[1]["arguments"])["request"]
    assert len(issues_req) <= 512 and issues_req.endswith("#12345")
    kinds = {p["issue"] for p in problems}
    assert {"unwrapped_json", "duplicate", "not_allowed", "truncated", "entities_appended"} <= kinds
