#!/usr/bin/env python3
"""Flo mandate proxy: JEV decides scout lanes; Gemma (think-on) fills params and answers.

Sits on the `flo-llm-orch-jev` ModelConfig baseUrl in front of the Gemma endpoint. kagent/ADK
replays the whole session on every model call and always streams, so the mandate is re-applied
on every call of a turn from a cache keyed by the turn prefix. Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

sys.path.insert(0, os.environ.get("FLO_DECISION_PATH", "/app"))

from flo_decision.client import DecisionsClient  # noqa: E402
from flo_decision.compose import build_mandate, parse_answers  # noqa: E402
from flo_decision.hints import lane_hints  # noqa: E402
from flo_decision.strip import SourceStripper, strip_sources  # noqa: E402
from flo_decision.questions import LANES, build_questions  # noqa: E402
from flo_decision.turn import deterministic_request, entities, render, split_web_chip, synth_pins  # noqa: E402

UPSTREAM = os.environ.get("UPSTREAM", "http://llm-stable.ml-infra.svc.cluster.local").rstrip("/")
PORT = int(os.environ.get("PORT", "8080"))
MODE = os.environ.get("MANDATE_MODE", "enforce")  # enforce | shadow | off
LEGACY_PROMPT_FILE = os.environ.get("LEGACY_PROMPT_FILE", "/app/legacy-orch-system-message.txt")
OTLP_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "")
MAX_ACT_ROUNDS = int(os.environ.get("MAX_ACT_ROUNDS", "3"))
ACT_TOOL_CHOICE = os.environ.get("ACT_TOOL_CHOICE", "auto")
# strip: drop tools on answer rounds; none: keep tools with tool_choice "none" (template-safe).
SYNTH_TOOLS = os.environ.get("SYNTH_TOOLS", "strip")
REQUEST_MAX = 512
CACHE_MAX = 512

LANE_FN_RE = re.compile(r"flo_(docs|issues|code|web)_worker$")
FORBIDDEN_IN_REQUEST = re.compile(r"\[/?(USER_PROMPT|JEV_DECISION|DO|MANDATED_TOOLS)\]|__NS__", re.I)
CHITCHAT_RE = re.compile(r"^\s*(hi+|hello|hey|thanks|thank you|thx|bye|ok|okay|cool)\b[\s!.?]*$", re.I)

QUESTIONS = build_questions(include_tool=False)
_cache: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_cache_lock = threading.Lock()
_jev: DecisionsClient | None = None


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"ts": round(time.time(), 3), "event": event, **fields}), flush=True)


# --------------------------------------------------------------------------- tracing (OTLP JSON)


class Tracer:
    """Minimal OTLP/HTTP JSON exporter so proxy spans land in the same Langfuse trace as ADK."""

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint

    @staticmethod
    def parent(traceparent: str | None) -> tuple[str, str | None]:
        m = re.match(r"^[0-9a-f]{2}-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$", traceparent or "")
        if m:
            return m.group(1), m.group(2)
        return secrets.token_hex(16), None

    def export(self, spans: list[dict[str, Any]]) -> None:
        if not self.endpoint or not spans:
            return
        body = {
            "resourceSpans": [
                {
                    "resource": {"attributes": [_attr("service.name", "flo-mandate-proxy")]},
                    "scopeSpans": [{"scope": {"name": "flo-mandate-proxy"}, "spans": spans}],
                }
            ]
        }
        data = json.dumps(body).encode()

        def _send() -> None:
            try:
                req = urllib.request.Request(
                    self.endpoint, data=data, headers={"Content-Type": "application/json"}
                )
                urllib.request.urlopen(req, timeout=5).read()
            except Exception as exc:  # noqa: BLE001
                log("otlp_error", error=type(exc).__name__)

        threading.Thread(target=_send, daemon=True).start()


def _attr(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if not isinstance(value, str):
        value = json.dumps(value, separators=(",", ":"))
    return {"key": key, "value": {"stringValue": value}}


def make_span(
    trace_id: str,
    parent_id: str | None,
    name: str,
    start_ns: int,
    end_ns: int,
    attrs: dict[str, Any],
    error: bool = False,
    span_id: str | None = None,
) -> dict[str, Any]:
    span = {
        "traceId": trace_id,
        "spanId": span_id or secrets.token_hex(8),
        "name": name,
        "kind": 1,
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(end_ns),
        "attributes": [_attr(k, v) for k, v in attrs.items() if v is not None],
        "status": {"code": 2 if error else 1},
    }
    if parent_id:
        span["parentSpanId"] = parent_id
    return span


TRACER = Tracer(OTLP_ENDPOINT)

# --------------------------------------------------------------------------- message helpers


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def last_user_index(messages: list[dict[str, Any]]) -> int:
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].get("role") == "user":
            return i
    return -1


def lane_fn_map(tools: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in tools or []:
        name = (t.get("function") or {}).get("name", "")
        m = LANE_FN_RE.search(name)
        if m:
            out[m.group(1)] = name
    return out


def called_lanes(messages: list[dict[str, Any]], start: int) -> list[str]:
    lanes: list[str] = []
    for msg in messages[start + 1 :]:
        if msg.get("role") != "assistant":
            continue
        for tc in msg.get("tool_calls") or []:
            m = LANE_FN_RE.search((tc.get("function") or {}).get("name", ""))
            if m and m.group(1) not in lanes:
                lanes.append(m.group(1))
    return lanes


def act_rounds(messages: list[dict[str, Any]], start: int) -> int:
    return sum(1 for m in messages[start + 1 :] if m.get("role") == "assistant" and m.get("tool_calls"))


ESCALATE_WEB = os.environ.get("ESCALATE_WEB", "1") == "1"


def find_packet(v: Any, depth: int = 0) -> dict[str, Any] | None:
    """Scout packet ({findings, confidence, ...}) inside a kagent Agent-as-tool result."""
    if depth > 4:
        return None
    if isinstance(v, list):
        v = text_of(v)
    if isinstance(v, str):
        s = v.strip()
        if not s.startswith("{"):
            return None
        try:
            return find_packet(json.loads(s), depth + 1)
        except json.JSONDecodeError:
            return None
    if isinstance(v, dict):
        if "findings" in v and "confidence" in v:
            return v
        for k in ("result", "response", "content", "output"):
            if k in v:
                found = find_packet(v[k], depth + 1)
                if found is not None:
                    return found
    return None


def lane_packets(messages: list[dict[str, Any]], start: int) -> dict[str, dict[str, Any]]:
    """lane -> scout packet for tool results after the last user message."""
    ids: dict[str, str] = {}
    for msg in messages[start + 1 :]:
        for tc in (msg.get("tool_calls") or []) if msg.get("role") == "assistant" else []:
            m = LANE_FN_RE.search((tc.get("function") or {}).get("name", ""))
            if m:
                ids[tc.get("id")] = m.group(1)
    out: dict[str, dict[str, Any]] = {}
    for msg in messages[start + 1 :]:
        if msg.get("role") == "tool" and msg.get("tool_call_id") in ids:
            pk = find_packet(msg.get("content"))
            if pk is not None:
                out[ids[msg["tool_call_id"]]] = pk
    return out


def is_weak(packet: dict[str, Any]) -> bool:
    conf = str(packet.get("confidence", "")).lower()
    return not packet.get("findings") or conf == "low" or (conf != "high" and bool(packet.get("gaps")))


def should_escalate_web(messages: list[dict[str, Any]], uidx: int, fn: dict[str, str], called: list[str],
                        rounds: int, mandate: dict[str, Any]) -> bool:
    """Every local lane came back weak and web has not run: one web round before answering."""
    if not ESCALATE_WEB or "web" not in fn or "web" in called or rounds >= MAX_ACT_ROUNDS:
        return False
    if not mandate.get("required"):
        return False
    packets = lane_packets(messages, uidx)
    return bool(packets) and all(is_weak(pk) for pk in packets.values())


def previous_turn(messages: list[dict[str, Any]], user_idx: int) -> tuple[str | None, list[str]]:
    prev_idx = last_user_index(messages[:user_idx])
    if prev_idx < 0:
        return None, []
    prev_text, _ = split_web_chip(text_of(messages[prev_idx].get("content")))
    return prev_text[:300], called_lanes(messages[:user_idx], prev_idx)


def turn_key(messages: list[dict[str, Any]], user_idx: int) -> str:
    prefix = [
        {"role": m.get("role"), "content": text_of(m.get("content"))}
        for m in messages[: user_idx + 1]
        if m.get("role") in ("system", "user", "assistant")
    ]
    return hashlib.sha256(json.dumps(prefix, sort_keys=True).encode()).hexdigest()[:32]


# --------------------------------------------------------------------------- decision


def decide(user_text: str, chip: bool, prev_q: str | None, prev_lanes: list[str], trace: tuple[str, str | None]) -> dict[str, Any]:
    state: dict[str, Any] = {"user_query": user_text}
    if prev_q:
        state["previous_user_query"] = prev_q
    if prev_lanes:
        state["previous_lanes"] = prev_lanes
    t0 = time.time_ns()
    if _jev is None:
        res_ok, ms, status, body, err = False, 0.0, None, None, "no_client"
    else:
        r = _jev.decide(state, QUESTIONS)
        res_ok, ms, status, body, err = r.ok, r.latency_ms, r.status, r.body, r.error
    t1 = time.time_ns()
    hints = lane_hints(user_text, web_chip=chip)
    if res_ok and body:
        parsed = parse_answers(body)
        mandate = build_mandate(parsed, hints, source=_jev.model if _jev else "jev")
    else:
        mandate = {"required": [], "optional": [], "primary": "none", "web_reason": None,
                   "signals": {}, "source": "fallback", "error": err}
        parsed = None
    TRACER.export([
        make_span(
            trace[0], trace[1], "flo.jev.decide", t0, t1,
            {
                "langfuse.observation.input": state,
                "langfuse.observation.output": mandate,
                "flo.jev.latency_ms": round(ms, 1),
                "flo.jev.status": status if status is not None else -1,
                "flo.jev.model": _jev.model if _jev else None,
                "flo.jev.category": (parsed or {}).get("pred_category"),
                "flo.jev.composed": (parsed or {}).get("pred_cats_noul"),
                "flo.mandate.required": mandate["required"],
                "flo.mandate.optional": mandate["optional"],
                "flo.mandate.source": mandate["source"],
                "flo.mandate.hints": hints,
                "flo.jev.signals": (parsed or {}).get("noul_raw"),
            },
            error=not res_ok,
        )
    ])
    log("jev_decide", ok=res_ok, latency_ms=round(ms, 1), status=status, error=err,
        required=mandate["required"], optional=mandate["optional"], source=mandate["source"])
    return mandate


def get_mandate(key: str, user_text: str, chip: bool, prev_q: str | None, prev_lanes: list[str],
                called: list[str], trace: tuple[str, str | None]) -> dict[str, Any]:
    with _cache_lock:
        m = _cache.get(key)
        if m is not None:
            _cache.move_to_end(key)
            return m
    m = decide(user_text, chip, prev_q, prev_lanes, trace)
    if called and m["source"] != "fallback":
        # Cache miss mid-turn (restart / other replica): never re-call or drop lanes already run.
        m = dict(m, required=list(dict.fromkeys(called + m["required"])))
    with _cache_lock:
        _cache[key] = m
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return m


# --------------------------------------------------------------------------- upstream + SSE


def upstream_call(path: str, body: dict[str, Any], headers: dict[str, str]) -> urllib.request.addinfourl:
    req = urllib.request.Request(
        UPSTREAM + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=300)


def collect_stream(resp: Any) -> dict[str, Any]:
    """Parse an OpenAI SSE stream into chunks + assembled message."""
    chunks: list[dict[str, Any]] = []
    content, reasoning = "", ""
    calls: dict[int, dict[str, Any]] = {}
    usage = None
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            continue
        chunks.append(chunk)
        if chunk.get("usage"):
            usage = chunk["usage"]
        for ch in chunk.get("choices") or []:
            delta = ch.get("delta") or {}
            content += delta.get("content") or ""
            reasoning += delta.get("reasoning_content") or delta.get("reasoning") or ""
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", 0), {"id": None, "name": "", "arguments": ""})
                slot["id"] = tc.get("id") or slot["id"]
                fn = tc.get("function") or {}
                slot["name"] += fn.get("name") or ""
                slot["arguments"] += fn.get("arguments") or ""
    return {
        "chunks": chunks,
        "content": content,
        "reasoning": reasoning,
        "calls": [calls[i] for i in sorted(calls)],
        "usage": usage,
    }


def collect_json(resp: Any) -> dict[str, Any]:
    body = json.loads(resp.read())
    msg = ((body.get("choices") or [{}])[0]).get("message") or {}
    calls = [
        {"id": tc.get("id"), "name": (tc.get("function") or {}).get("name", ""),
         "arguments": (tc.get("function") or {}).get("arguments", "")}
        for tc in msg.get("tool_calls") or []
    ]
    return {"chunks": [], "content": msg.get("content") or "",
            "reasoning": msg.get("reasoning_content") or msg.get("reasoning") or "",
            "calls": calls, "usage": body.get("usage"), "raw": body}


def no_tools(body: dict[str, Any]) -> None:
    body.pop("parallel_tool_calls", None)
    if SYNTH_TOOLS == "none" and body.get("tools"):
        body["tool_choice"] = "none"
    else:
        body.pop("tools", None)
        body.pop("tool_choice", None)


# --------------------------------------------------------------------------- validation


def validate_calls(
    calls: list[dict[str, Any]], allowed: dict[str, str], already: list[str], user_text: str = ""
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (kept, problems). `allowed` maps lane -> function name for this round."""
    user_entities = entities(user_text)
    kept: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    seen = set(already)
    fn_to_lane = {v: k for k, v in allowed.items()}
    for c in calls:
        lane = fn_to_lane.get(c["name"])
        if lane is None:
            m = LANE_FN_RE.search(c["name"])
            lane_alias = m.group(1) if m else None
            if lane_alias in allowed:
                lane = lane_alias
                c = dict(c, name=allowed[lane])
            else:
                problems.append({"call": c["name"], "issue": "not_allowed"})
                continue
        if lane in seen:
            problems.append({"call": c["name"], "issue": "duplicate"})
            continue
        try:
            args = json.loads(c["arguments"] or "{}")
        except json.JSONDecodeError:
            problems.append({"call": c["name"], "issue": "args_not_json"})
            continue
        req = args.get("request") if isinstance(args, dict) else None
        if isinstance(req, str) and req.lstrip().startswith("{"):
            try:
                inner = json.loads(req)
                if isinstance(inner, dict) and isinstance(inner.get("request"), str):
                    req = inner["request"]
                    problems.append({"call": c["name"], "issue": "unwrapped_json"})
            except json.JSONDecodeError:
                pass
        if not isinstance(req, str) or not req.strip():
            problems.append({"call": c["name"], "issue": "request_missing"})
            continue
        req = FORBIDDEN_IN_REQUEST.sub(" ", req)
        req = " ".join(req.split())
        suffix = ""
        if lane in ("issues", "code", "web"):
            missing = [e for e in user_entities if e.lower() not in req.lower()]
            if missing:
                suffix = " ".join(missing)[: REQUEST_MAX // 2]
                problems.append({"call": c["name"], "issue": "entities_appended", "entities": missing})
        budget = REQUEST_MAX - (len(suffix) + 1 if suffix else 0)
        if len(req) > budget:
            req = req[:budget].rsplit(" ", 1)[0]
            problems.append({"call": c["name"], "issue": "truncated"})
        if suffix:
            req = f"{req} {suffix}".strip()
        if not req:
            problems.append({"call": c["name"], "issue": "request_empty"})
            continue
        seen.add(lane)
        kept.append({"id": c["id"] or f"call_{secrets.token_hex(6)}", "name": c["name"],
                     "arguments": json.dumps({"request": req}), "lane": lane})
    return kept, problems


# --------------------------------------------------------------------------- response writers


def sse_tool_calls(handler: "Handler", meta: dict[str, Any], collected: dict[str, Any], kept: list[dict[str, Any]]) -> None:
    """Re-emit a buffered act round: reasoning chunks, one tool_calls delta, finish, usage, DONE."""
    base = {"id": meta.get("id") or f"chatcmpl-{secrets.token_hex(8)}", "object": "chat.completion.chunk",
            "created": meta.get("created") or int(time.time()), "model": meta.get("model") or "flo-llm"}
    out = [dict(base, choices=[{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}])]
    if collected["reasoning"]:
        out.append(dict(base, choices=[{"index": 0, "delta": {"reasoning_content": collected["reasoning"]},
                                        "finish_reason": None}]))
    out.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [
        {"index": i, "id": k["id"], "type": "function", "function": {"name": k["name"], "arguments": k["arguments"]}}
        for i, k in enumerate(kept)
    ]}, "finish_reason": None}]))
    out.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]))
    if collected.get("usage"):
        out.append(dict(base, choices=[], usage=collected["usage"]))
    handler.start_sse()
    for c in out:
        handler.wfile.write(b"data: " + json.dumps(c).encode() + b"\n\n")
    handler.wfile.write(b"data: [DONE]\n\n")
    handler.wfile.flush()


def json_tool_calls(handler: "Handler", meta: dict[str, Any], collected: dict[str, Any], kept: list[dict[str, Any]]) -> None:
    body = {
        "id": meta.get("id") or f"chatcmpl-{secrets.token_hex(8)}", "object": "chat.completion",
        "created": meta.get("created") or int(time.time()), "model": meta.get("model") or "flo-llm",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": k["id"], "type": "function",
                            "function": {"name": k["name"], "arguments": k["arguments"]}} for k in kept]}}],
        "usage": collected.get("usage"),
    }
    handler.send_json(200, body)


# --------------------------------------------------------------------------- handler


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
        return

    def start_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def send_json(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in ("/healthz", "/readyz"):
            self.send_json(200, {"ok": True, "mode": MODE, "jev": _jev is not None})
            return
        self.passthrough_raw("GET", None)

    def do_POST(self) -> None:  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        if not self.path.endswith("/chat/completions"):
            self.passthrough_raw("POST", raw)
            return
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            self.passthrough_raw("POST", raw)
            return
        try:
            self.handle_chat(body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001
            log("proxy_error", error=type(exc).__name__, detail=str(exc)[:200])
            try:
                self.send_json(502, {"error": {"message": f"flo-mandate-proxy: {type(exc).__name__}"}})
            except Exception:  # noqa: BLE001
                pass

    # -- plain forwarding --------------------------------------------------

    def fwd_headers(self) -> dict[str, str]:
        out = {}
        for h in ("Authorization", "traceparent", "tracestate"):
            if self.headers.get(h):
                out[h] = self.headers[h]
        return out

    def passthrough_raw(self, method: str, raw: bytes | None) -> None:
        req = urllib.request.Request(UPSTREAM + self.path, data=raw, method=method,
                                     headers={"Content-Type": self.headers.get("Content-Type", "application/json"),
                                              **self.fwd_headers()})
        try:
            resp = urllib.request.urlopen(req, timeout=300)
            status = resp.status
        except urllib.error.HTTPError as e:
            resp, status = e, e.code
        self.stream_back(resp, status)

    def stream_back(self, resp: Any, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        while True:
            chunk = resp.read1(8192) if hasattr(resp, "read1") else resp.read(8192)
            if not chunk:
                break
            self.wfile.write(chunk)
            self.wfile.flush()

    def forward_body(self, body: dict[str, Any]) -> None:
        try:
            resp = upstream_call(self.path, body, self.fwd_headers())
            status = resp.status
        except urllib.error.HTTPError as e:
            resp, status = e, e.code
        self.stream_back(resp, status)

    def forward_answer(self, body: dict[str, Any]) -> None:
        """Forward a text-producing round with source/citation markup removed from content."""
        try:
            resp = upstream_call(self.path, body, self.fwd_headers())
        except urllib.error.HTTPError as e:
            self.stream_back(e, e.code)
            return
        if "text/event-stream" not in (resp.headers.get("Content-Type") or ""):
            data = json.loads(resp.read())
            for ch in data.get("choices") or []:
                msg = ch.get("message") or {}
                if isinstance(msg.get("content"), str):
                    msg["content"] = strip_sources(msg["content"])
            self.send_json(resp.status, data)
            return
        stripper = SourceStripper()
        meta: dict[str, Any] = {}
        self.start_sse()

        def emit(chunk: dict[str, Any]) -> None:
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()

        def emit_tail() -> None:
            tail = stripper.flush()
            if tail:
                emit(dict(meta, object="chat.completion.chunk",
                          choices=[{"index": 0, "delta": {"content": tail}, "finish_reason": None}]))

        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            meta = {k: chunk[k] for k in ("id", "created", "model") if k in chunk} or meta
            for ch in chunk.get("choices") or []:
                delta = ch.get("delta") or {}
                if isinstance(delta.get("content"), str) and delta["content"]:
                    delta["content"] = stripper.feed(delta["content"])
                if ch.get("finish_reason"):
                    emit_tail()
            emit(chunk)
        emit_tail()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        if stripper.removed:
            log("sources_stripped", cut_block=stripper.cut)

    # -- mandate logic -----------------------------------------------------

    def handle_chat(self, body: dict[str, Any]) -> None:
        messages = body.get("messages") or []
        tools = body.get("tools") or []
        fn = lane_fn_map(tools)
        uidx = last_user_index(messages)
        if MODE == "off" or not fn or uidx < 0:
            self.forward_body(body)
            return

        trace = Tracer.parent(self.headers.get("traceparent"))
        t_start = time.time_ns()
        raw_user = text_of(messages[uidx].get("content"))
        user_text, chip = split_web_chip(raw_user)
        called = called_lanes(messages, uidx)
        prev_q, prev_lanes = previous_turn(messages, uidx)
        key = turn_key(messages, uidx)

        if CHITCHAT_RE.match(user_text) and not chip:
            mandate = {"required": [], "optional": [], "primary": "none", "web_reason": None,
                       "signals": {}, "source": "chitchat_rule"}
        else:
            mandate = get_mandate(key, user_text, chip, prev_q, prev_lanes, called, trace)

        if MODE == "shadow" or mandate["source"] == "fallback":
            self.legacy(body, messages, mandate, trace, t_start, key)
            return

        rounds = act_rounds(messages, uidx)
        remaining = [l for l in mandate["required"] if l not in called and l in fn]
        if not mandate["required"]:
            phase = "none" if not called else "synth"
        elif remaining and rounds < MAX_ACT_ROUNDS:
            phase = "act"
        else:
            phase = "synth"
        escalated = False
        if phase == "synth" and should_escalate_web(messages, uidx, fn, called, rounds, mandate):
            mandate = dict(mandate, required=list(called) + ["web"], optional=[], web_reason="weak_evidence")
            remaining, phase, escalated = ["web"], "act", True

        pins = synth_pins(lane_packets(messages, uidx)) if phase == "synth" else ""
        new_messages = list(messages)
        new_messages[uidx] = dict(messages[uidx], content=render(user_text, mandate, fn, called, phase, pins))
        out = dict(body, messages=new_messages)

        span_attrs = {
            "langfuse.observation.input": {"user_query": user_text, "phase": phase, "called": called},
            "flo.mandate.phase": phase, "flo.mandate.turn_key": key,
            "flo.mandate.required": mandate["required"], "flo.mandate.optional": mandate["optional"],
            "flo.mandate.called": called, "flo.mandate.web_chip": chip, "flo.mandate.source": mandate["source"],
            "flo.mandate.escalated_web": escalated,
        }

        if phase in ("none", "synth"):
            no_tools(out)
            TRACER.export([make_span(trace[0], trace[1], f"flo.mandate.{phase}", t_start, time.time_ns(), span_attrs)])
            log("mandate_phase", phase=phase, key=key, called=called, required=mandate["required"])
            self.forward_answer(out)
            return

        allowed_lanes = remaining + [l for l in mandate["optional"] if l not in called and l in fn]
        allowed = {l: fn[l] for l in allowed_lanes}
        out["tools"] = [t for t in tools if (t.get("function") or {}).get("name") in allowed.values()]
        out["tool_choice"] = ACT_TOOL_CHOICE
        want_stream = bool(body.get("stream"))

        resp = upstream_call(self.path, out, self.fwd_headers())
        collected = collect_stream(resp) if want_stream else collect_json(resp)
        meta: dict[str, Any] = {}
        if collected.get("chunks"):
            first = collected["chunks"][0]
            meta = {"id": first.get("id"), "created": first.get("created"), "model": first.get("model")}
        elif collected.get("raw"):
            meta = {k: collected["raw"].get(k) for k in ("id", "created", "model")}
        kept, problems = validate_calls(collected["calls"], allowed, called, user_text)

        # A required lane the model skipped is filled by the proxy (no extra think-on round,
        # no escape hatch to the legacy all-tools path).
        got = {k["lane"] for k in kept}
        filled = []
        for lane in remaining:
            if lane not in got:
                req = deterministic_request(user_text)
                kept.append({"id": f"call_flo_{secrets.token_hex(6)}", "name": fn[lane], "lane": lane,
                             "arguments": json.dumps({"request": req})})
                filled.append(lane)

        model_lanes = [k["lane"] for k in kept if k["lane"] not in filled]
        optional_taken = [l for l in model_lanes if l in mandate["optional"]]
        span_attrs.update({
            "langfuse.observation.output": {"calls": [{"tool": k["name"], "args": json.loads(k["arguments"])} for k in kept],
                                            "problems": problems, "proxy_filled": filled},
            "flo.mandate.problems": problems,
            "flo.mandate.proxy_filled": filled,
            "flo.mandate.model_lanes": model_lanes,
            "flo.mandate.optional_taken": optional_taken,
            "flo.mandate.text_before_calls": bool((collected.get("content") or "").strip()),
        })
        TRACER.export([make_span(trace[0], trace[1], "flo.mandate.act", t_start, time.time_ns(), span_attrs,
                                 error=bool(filled))])
        log("mandate_act", key=key, kept=[k["lane"] for k in kept], filled=filled,
            optional_taken=optional_taken, problems=problems, escalated=escalated)
        if want_stream:
            sse_tool_calls(self, meta, collected, kept)
        else:
            json_tool_calls(self, meta, collected, kept)

    def legacy(self, body: dict[str, Any], messages: list[dict[str, Any]], mandate: dict[str, Any],
               trace: tuple[str, str | None], t_start: int, key: str) -> None:
        """Today's flo-orch-poc behaviour: all tools, legacy routing prompt, original user text."""
        try:
            legacy_prompt = open(LEGACY_PROMPT_FILE, encoding="utf-8").read()
        except OSError:
            legacy_prompt = None
        out = dict(body)
        if legacy_prompt:
            msgs = [m for m in messages if m.get("role") != "system"]
            out["messages"] = [{"role": "system", "content": legacy_prompt}] + msgs
        TRACER.export([make_span(trace[0], trace[1], "flo.mandate.legacy", t_start, time.time_ns(), {
            "flo.mandate.source": mandate["source"], "flo.mandate.turn_key": key,
            "flo.mandate.mode": MODE, "flo.mandate.shadow_required": mandate.get("required"),
        })])
        log("mandate_legacy", source=mandate["source"], mode=MODE, key=key, shadow_required=mandate.get("required"))
        self.forward_answer(out)


def main() -> None:
    global _jev
    try:
        _jev = DecisionsClient.from_env()
        w = _jev.warm()
        log("jev_warm", ok=w.ok, latency_ms=round(w.latency_ms, 1), status=w.status, model=_jev.model)
    except ValueError as exc:
        log("jev_disabled", error=str(exc))
        _jev = None
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    log("start", port=PORT, upstream=UPSTREAM, mode=MODE, lanes=list(LANES))
    server.serve_forever()


if __name__ == "__main__":
    main()
