"""Live probe: POST /api/summarize on flo_cors_proxy (:18090) with over-threshold history."""
from __future__ import annotations

import json
import urllib.request

URL = "http://127.0.0.1:18090/api/summarize"

# ~17k+ tokens via chars/4 estimate → over 16384 threshold
pad = ("Kubeflow PVC notebook pipeline volume claim details. " * 200)
messages = []
for i in range(12):
    messages.append({"role": "user", "content": f"Turn {i}: explain PVC vs PV. {pad}"})
    messages.append(
        {
            "role": "assistant",
            "content": f"Turn {i} answer: PVC requests storage; PV is the provisioned volume. {pad[:800]}",
        }
    )
messages.append({"role": "user", "content": "Open: does Qflow Helm install fail on 1.9?"})

used = sum(len(m["content"]) for m in messages) // 4
body = json.dumps({"messages": messages, "limit": 16384, "used": used, "keep_last": 2}).encode()
req = urllib.request.Request(
    URL, data=body, method="POST", headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:1313"}
)
with urllib.request.urlopen(req, timeout=90) as resp:
    data = json.loads(resp.read().decode())

summary = data.get("summary") or ""
ok = summary.startswith("PRIOR CONTEXT SUMMARY") and summary.count("\n- ") >= 2
out = {
    "http": 200,
    "used_est": used,
    "mode": data.get("mode"),
    "attempts": data.get("attempts"),
    "fallback_reason": data.get("fallback_reason"),
    "schema_ok": ok,
    "messages_len": len(data.get("messages") or []),
    "summary_head": summary[:400],
}
print(json.dumps(out, indent=2))
assert ok, out
print("PROXY_SUMMARIZE_PASS")
