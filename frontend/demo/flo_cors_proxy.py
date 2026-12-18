#!/usr/bin/env python3
"""Local reverse proxy so Hugo on :1313 can talk to Flo.

- Browser CORS allowed for local Hugo.
- A2A (/a2a/...) → local kagent port-forward :18083 (public gateway often 503).
- /api/session + /api/feedback → public agent host (session issuer).
- /api/summarize → local Gemma/vLLM context compress (PRIOR CONTEXT SUMMARY schema).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

# Local import: summarize_api.py sits next to this file.
_DEMO_DIR = Path(__file__).resolve().parent
if str(_DEMO_DIR) not in sys.path:
    sys.path.insert(0, str(_DEMO_DIR))
import summarize_api  # noqa: E402

PUBLIC_UPSTREAM = "https://agent.santhoshtoorpu.com"
# kubectl port-forward -n docs-agent svc/kagent-controller 18083:8083
LOCAL_A2A_UPSTREAM = "http://127.0.0.1:18083/api"
SPOOF_ORIGIN = "https://kubeflowdemochatbot.netlify.app"
# Read-only scout sub-session (tool results, URLs, provenance / trace) for the widget trail.
SUBSESSION_PATH = re.compile(r"/kagent/sessions/([0-9a-f-]{36})")
KAGENT_USER = "admin@kagent.dev"
ALLOW_BROWSER_ORIGINS = {
    "http://127.0.0.1:1313",
    "http://localhost:1313",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print(f"[flo-proxy] {self.address_string()} - {fmt % args}", flush=True)

    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOW_BROWSER_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "content-type, authorization, accept",
        )
        self.send_header("Access-Control-Max-Age", "86400")

    def _send_json(self, status: int, body: dict):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path.rstrip("/") in ("/api/summarize", "/healthz/summarize"):
            self._send_json(
                200,
                {
                    "ok": True,
                    "summarize": True,
                    "vllm": summarize_api.VLLM_URL,
                    "model": summarize_api.MODEL,
                },
            )
            return
        self._proxy()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path.rstrip("/") == "/api/summarize":
            self._handle_summarize()
            return
        self._proxy()

    def _handle_summarize(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8", "replace") or "{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid_json"})
            return
        messages = payload.get("messages")
        if not isinstance(messages, list):
            self._send_json(400, {"error": "messages_required"})
            return
        keep_last = payload.get("keep_last", summarize_api.KEEP_LAST_DEFAULT)
        try:
            result = summarize_api.summarize(messages, keep_last=keep_last)
        except Exception as e:  # noqa: BLE001 — always fall back; never 500 gibberish upstream
            print(f"[flo-proxy] summarize error: {type(e).__name__}: {e}", flush=True)
            summary = summarize_api.truncate_fallback(messages, keep_last=keep_last)
            result = {
                "summary": summary,
                "messages": summarize_api.build_messages_payload(summary, messages, keep_last),
                "mode": "truncate",
                "attempts": 0,
                "fallback_reason": f"handler:{type(e).__name__}",
            }
        # Schema-safe payload only — summary always PRIOR CONTEXT SUMMARY + bullets
        self._send_json(200, result)

    def _upstream_url(self) -> str:
        path = self.path
        # A2A: prefer in-cluster kagent (public GW currently "no healthy upstream")
        if path.startswith("/a2a/"):
            return LOCAL_A2A_UPSTREAM + path
        m = SUBSESSION_PATH.fullmatch(path.split("?", 1)[0])
        if m and self.command == "GET":
            return f"{LOCAL_A2A_UPSTREAM}/sessions/{m.group(1)}?user_id={KAGENT_USER}"
        return PUBLIC_UPSTREAM + path

    def _proxy(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else None
        url = self._upstream_url()
        headers = {
            "Content-Type": self.headers.get("Content-Type", "application/json"),
            "Accept": self.headers.get("Accept", "*/*"),
            "User-Agent": self.headers.get("User-Agent", "flo-cors-proxy"),
        }
        # Only spoof Origin when talking to the public gateway
        if url.startswith(PUBLIC_UPSTREAM):
            headers["Origin"] = SPOOF_ORIGIN
            headers["Referer"] = SPOOF_ORIGIN + "/"
        auth = self.headers.get("Authorization")
        if auth:
            headers["Authorization"] = auth

        try:
            upstream = requests.request(
                self.command,
                url,
                data=body,
                headers=headers,
                stream=True,
                timeout=(30, 600),
            )
        except requests.RequestException as e:
            msg = f"upstream error: {e}".encode()
            self.send_response(502)
            self._cors()
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(msg)
            return

        try:
            self.send_response(upstream.status_code)
            self._cors()
            ctype = upstream.headers.get("Content-Type")
            if ctype:
                self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()

            for chunk in upstream.iter_content(chunk_size=256):
                if not chunk:
                    continue
                self.wfile.write(chunk)
                self.wfile.flush()
        finally:
            upstream.close()


def main():
    global LOCAL_A2A_UPSTREAM
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18090)
    ap.add_argument("--a2a", default=LOCAL_A2A_UPSTREAM)
    args = ap.parse_args()
    LOCAL_A2A_UPSTREAM = args.a2a.rstrip("/")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Flo CORS proxy on http://127.0.0.1:{args.port}", flush=True)
    print(f"  A2A  -> {LOCAL_A2A_UPSTREAM}/a2a/...", flush=True)
    print(f"  APIs -> {PUBLIC_UPSTREAM}/api/...", flush=True)
    print(
        f"  Summarize -> POST /api/summarize -> {summarize_api.VLLM_URL} ({summarize_api.MODEL})",
        flush=True,
    )
    print("  (needs: kubectl port-forward -n docs-agent svc/kagent-controller 18083:8083)", flush=True)
    print("  (needs: kubectl port-forward -n ml-infra svc/llm-stable 18110:80)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
