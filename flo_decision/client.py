"""Keep-alive client for RouterPlus `POST /v1/decisions` (stdlib only). Never logs the key."""

from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

DEFAULT_URL = "https://api.routerplus.com/v1/decisions"
DEFAULT_MODEL = "typesafe/jev-1.13"


@dataclass
class DecisionResult:
    ok: bool
    latency_ms: float
    status: int | None
    body: dict[str, Any] | None
    error: str | None = None


class DecisionsClient:
    """One persistent HTTPS connection per thread; reconnects once on a stale socket."""

    def __init__(
        self,
        api_key: str,
        url: str = DEFAULT_URL,
        model: str = DEFAULT_MODEL,
        timeout_s: float = 0.8,
    ) -> None:
        if not api_key:
            raise ValueError("RouterPlus API key is empty")
        self._key = api_key
        parts = urlsplit(url)
        self._host = parts.hostname or ""
        self._port = parts.port or 443
        self._path = parts.path or "/v1/decisions"
        self.model = model
        self.timeout_s = timeout_s
        self._local = threading.local()
        self._ctx = ssl.create_default_context()

    @classmethod
    def from_env(cls) -> "DecisionsClient":
        base = os.environ.get("ROUTERPLUS_BASE_URL", "https://api.routerplus.com/v1").rstrip("/")
        path = os.environ.get("ROUTERPLUS_DECISIONS_PATH", "/decisions")
        return cls(
            api_key=os.environ.get("ROUTERPLUS_API_KEY", ""),
            url=base + path,
            model=os.environ.get("ROUTERPLUS_DECISION_MODEL", DEFAULT_MODEL),
            timeout_s=float(os.environ.get("JEV_TIMEOUT_S", "0.8")),
        )

    def _conn(self, fresh: bool = False) -> http.client.HTTPSConnection:
        conn = getattr(self._local, "conn", None)
        if conn is None or fresh:
            if conn is not None:
                conn.close()
            conn = http.client.HTTPSConnection(
                self._host, self._port, timeout=self.timeout_s, context=self._ctx
            )
            self._local.conn = conn
        return conn

    def decide(self, state: dict[str, Any], questions: dict[str, Any]) -> DecisionResult:
        payload = json.dumps({"model": self.model, "state": state, "questions": questions}).encode()
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Connection": "keep-alive",
        }
        t0 = time.perf_counter()
        for attempt in (0, 1):
            conn = self._conn(fresh=attempt == 1)
            try:
                conn.request("POST", self._path, body=payload, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                ms = (time.perf_counter() - t0) * 1000
                if resp.status != 200:
                    return DecisionResult(False, ms, resp.status, None, f"HTTP {resp.status}")
                return DecisionResult(True, ms, 200, json.loads(raw))
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
                if attempt == 0 and (time.perf_counter() - t0) < self.timeout_s:
                    continue
                return DecisionResult(False, (time.perf_counter() - t0) * 1000, None, None, "disconnected")
            except (socket.timeout, TimeoutError):
                self._conn(fresh=True)
                return DecisionResult(False, (time.perf_counter() - t0) * 1000, None, None, "timeout")
            except (OSError, ValueError, http.client.HTTPException) as exc:
                self._conn(fresh=True)
                return DecisionResult(False, (time.perf_counter() - t0) * 1000, None, None, type(exc).__name__)
        return DecisionResult(False, (time.perf_counter() - t0) * 1000, None, None, "unreachable")

    def warm(self) -> DecisionResult:
        return self.decide({"user_query": "hi"}, {"needs_retrieval": {
            "type": "noul",
            "instructions": "Does `user_query` need retrieval?",
            "criteria": {"true": "yes", "false": "no"},
        }})
