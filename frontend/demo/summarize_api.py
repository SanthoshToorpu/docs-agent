"""Local chat-history summarizer for Flo :1313 / CORS proxy.

POST body: { "messages": [...], "limit"?: int, "used"?: int, "keep_last"?: int }
Response: {
  "summary": "PRIOR CONTEXT SUMMARY\\n- ...",
  "messages": [ {role, content}, ... ],  # summary + last keep_last turns
  "mode": "llm" | "truncate",
  "attempts": int
}

Calls local Gemma/vLLM (OpenAI-compatible). Validates exact schema, retries once,
strips preamble, falls back to deterministic truncate — never returns gibberish
into the decision / orch path.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

SUMMARY_HEADER = "PRIOR CONTEXT SUMMARY"
VLLM_URL = os.environ.get("FLO_SUMMARIZE_VLLM_URL", "http://127.0.0.1:18110/v1").rstrip("/")
MODEL = os.environ.get("FLO_SUMMARIZE_MODEL", "flo-llm")
MAX_TOKENS = int(os.environ.get("FLO_SUMMARIZE_MAX_TOKENS", "512"))
TIMEOUT_S = float(os.environ.get("FLO_SUMMARIZE_TIMEOUT", "45"))
KEEP_LAST_DEFAULT = 2
MIN_BULLETS = 2
MAX_SUMMARY_CHARS = 3500
MAX_HISTORY_CHARS_FOR_LLM = 24000

SYSTEM_PROMPT = f"""You compress Flo chat history into a short handoff for the next model turn.

Output EXACTLY this schema — nothing else:
{SUMMARY_HEADER}
- <fact, decision, or open question>
- <fact, decision, or open question>
- ...

Rules:
- First line MUST be exactly `{SUMMARY_HEADER}` (no markdown, no bold).
- Then only `- ` bullets (2–12). Preserve concrete facts, decisions already made, and open questions.
- Do NOT invent tools, URLs, issue numbers, or conclusions not in the history.
- Do NOT answer the latest user question. Do NOT add a greeting, preamble, or closing.
- Prefer nouns and specifics over fluff. Skip chit-chat and UI chrome.
"""

FEW_SHOTS: list[tuple[str, str]] = [
    (
        "user: What is a Kubeflow PVC?\n"
        "assistant: A PersistentVolumeClaim requests storage for notebooks/pipelines.\n"
        "user: Does Qflow ship a Helm chart?\n"
        "assistant: Yes — charts live under manifests/helm; install via the Qflow docs.\n"
        "user: Any open issues about the Helm install failing on 1.9?",
        f"{SUMMARY_HEADER}\n"
        "- PVC = PersistentVolumeClaim for notebook/pipeline storage\n"
        "- Decision: Qflow has a Helm chart under manifests/helm\n"
        "- Open: user wants open issues about Helm install failures on KF 1.9",
    ),
    (
        "user: Compare Katib vs Optuna for HP tuning on Kubeflow.\n"
        "assistant: Katib is in-cluster; Optuna is often external. Prefer Katib when staying on KF.\n"
        "user: Stick with Katib. How do I set the trial template?",
        f"{SUMMARY_HEADER}\n"
        "- Topic: hyperparameter tuning on Kubeflow\n"
        "- Decision: use Katib (not Optuna) for in-cluster HP tuning\n"
        "- Open: how to configure the Katib trial template",
    ),
    (
        "user: hi\n"
        "assistant: Hello — ask about Kubeflow docs, code, or issues.\n"
        "user: Web chip on. What's the latest KServe release note URL?",
        f"{SUMMARY_HEADER}\n"
        "- Greeting only so far; no product decision yet\n"
        "- Web mandate active for this turn\n"
        "- Open: latest KServe release-note URL (needs live web)",
    ),
]


def _msg_text(m: dict[str, Any]) -> str:
    role = str(m.get("role") or "unknown")
    content = str(m.get("content") or "").strip()
    thinking = str(m.get("thinking") or "").strip()
    parts = [f"{role}: {content}"] if content else [f"{role}:"]
    if thinking:
        parts.append(f"(thinking): {thinking[:400]}")
    return "\n".join(parts)


def format_history(messages: list[dict[str, Any]], max_chars: int = MAX_HISTORY_CHARS_FOR_LLM) -> str:
    chunks: list[str] = []
    total = 0
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        t = _msg_text(m)
        if total + len(t) > max_chars:
            # Keep newest: drop from the front of what we already queued.
            while chunks and total + len(t) > max_chars:
                total -= len(chunks.pop(0)) + 2
            if total + len(t) > max_chars:
                t = t[-max_chars:]
        chunks.append(t)
        total += len(t) + 2
    return "\n\n".join(chunks)


def strip_preamble(text: str) -> str:
    """Remove model fluff before PRIOR CONTEXT SUMMARY; drop fences."""
    raw = (text or "").strip()
    if not raw:
        return ""
    # Drop markdown fences.
    raw = re.sub(r"^```(?:\w+)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw).strip()
    # If header appears mid-text, keep from there.
    idx = raw.upper().find(SUMMARY_HEADER.upper())
    if idx > 0:
        raw = raw[idx:]
    # Drop a leading "Sure," / "Here is" line if somehow still above header.
    lines = raw.splitlines()
    while lines and SUMMARY_HEADER.upper() not in lines[0].upper() and re.match(
        r"^(sure|here(?:'s| is)|okay|ok|below|summary)\b", lines[0].strip(), re.I
    ):
        lines.pop(0)
    return "\n".join(lines).strip()


def _bullet_lines(text: str) -> list[str]:
    out = []
    for line in text.splitlines()[1:]:
        s = line.strip()
        if s.startswith("- "):
            out.append(s[2:].strip())
        elif s.startswith("* "):
            out.append(s[2:].strip())
    return out


def _looks_gibberish(bullet: str) -> bool:
    if not bullet or len(bullet) < 3:
        return True
    letters = sum(ch.isalpha() for ch in bullet)
    if letters < 6:
        return True
    # High symbol / repeated-char ratio
    if re.search(r"(.)\1{8,}", bullet):
        return True
    if letters / max(len(bullet), 1) < 0.45:
        return True
    return False


def validate_summary(text: str) -> tuple[bool, str]:
    cleaned = strip_preamble(text)
    if not cleaned:
        return False, "empty"
    first = cleaned.splitlines()[0].strip()
    if first.upper() != SUMMARY_HEADER.upper():
        return False, "missing-header"
    # Normalize header casing
    body_lines = cleaned.splitlines()[1:]
    cleaned = SUMMARY_HEADER + ("\n" + "\n".join(body_lines) if body_lines else "")
    bullets = _bullet_lines(cleaned)
    if len(bullets) < MIN_BULLETS:
        return False, "too-few-bullets"
    if any(_looks_gibberish(b) for b in bullets):
        return False, "gibberish-bullet"
    if len(cleaned) > MAX_SUMMARY_CHARS:
        return False, "too-long"
    # Reject if model answered as a chat reply
    if re.search(
        r"\n(?:sure[,!]|here is (?:a |the )?summary|i (?:can|will) help)", cleaned, re.I
    ):
        return False, "chatty"
    if "```" in cleaned:
        return False, "fences"
    # Re-emit normalized form
    norm_bullets = [f"- {b}" for b in bullets if b]
    normalized = SUMMARY_HEADER + "\n" + "\n".join(norm_bullets)
    if len(normalized) > MAX_SUMMARY_CHARS:
        return False, "too-long"
    return True, normalized


def truncate_fallback(messages: list[dict[str, Any]], keep_last: int = KEEP_LAST_DEFAULT) -> str:
    """Deterministic PRIOR CONTEXT SUMMARY from head/tail excerpts — never gibberish."""
    bullets: list[str] = []
    usable = [m for m in (messages or []) if isinstance(m, dict) and str(m.get("content") or "").strip()]
    if not usable:
        return f"{SUMMARY_HEADER}\n- No prior messages\n- Open: await user query"

    # Older context (skip the keep_last tail — those stay as real turns)
    older = usable[:-keep_last] if len(usable) > keep_last else usable[:-1]
    for m in older[-8:]:
        role = str(m.get("role") or "?")
        content = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
        if len(content) > 160:
            content = content[:157] + "..."
        label = "User" if role == "user" else "Assistant" if role == "assistant" else role
        bullets.append(f"- {label}: {content}")

    decisions = [b for b in bullets if re.search(r"\b(decid|will use|prefer|stick with)\b", b, re.I)]
    opens = []
    if usable:
        last = usable[-1]
        if str(last.get("role")) == "user":
            q = re.sub(r"\s+", " ", str(last.get("content") or "")).strip()
            if len(q) > 120:
                q = q[:117] + "..."
            opens.append(f"- Open: latest user ask — {q}")

    # Prefer a compact set: up to 6 context + decisions + open
    chosen = bullets[:6]
    for d in decisions[:2]:
        if d not in chosen:
            chosen.append(d)
    for o in opens:
        if o not in chosen:
            chosen.append(o)
    if len(chosen) < MIN_BULLETS:
        chosen.append("- Facts retained via truncate fallback (LLM summary unavailable)")
    return SUMMARY_HEADER + "\n" + "\n".join(chosen[:12])


def build_chat_messages(history_text: str, retry_hint: str | None = None) -> list[dict[str, str]]:
    msgs: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    for hist, out in FEW_SHOTS:
        msgs.append({"role": "user", "content": "History:\n" + hist})
        msgs.append({"role": "assistant", "content": out})
    user_block = "History:\n" + history_text
    if retry_hint:
        user_block += (
            "\n\nRETRY: Previous output failed validation ("
            + retry_hint
            + f"). Emit ONLY `{SUMMARY_HEADER}` then `- ` bullets. No preamble."
        )
    msgs.append({"role": "user", "content": user_block})
    return msgs


def call_vllm(messages: list[dict[str, str]]) -> str:
    url = f"{VLLM_URL}/chat/completions"
    body = {
        "model": MODEL,
        "messages": messages,
        "max_tokens": MAX_TOKENS,
        "temperature": 0.2,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = msg.get("content") or ""
    # Prefer content; ignore reasoning for the summary payload
    return str(content)


def build_messages_payload(summary: str, history: list[dict[str, Any]], keep_last: int) -> list[dict[str, str]]:
    out: list[dict[str, str]] = [{"role": "assistant", "content": summary}]
    usable = [m for m in (history or []) if isinstance(m, dict)]
    tail = usable[-keep_last:] if keep_last > 0 else []
    for m in tail:
        role = str(m.get("role") or "user")
        if role not in ("user", "assistant", "system"):
            role = "user"
        content = str(m.get("content") or "").strip()
        if not content:
            continue
        out.append({"role": role, "content": content})
    return out


def summarize(messages: list[dict[str, Any]], keep_last: int = KEEP_LAST_DEFAULT) -> dict[str, Any]:
    keep_last = max(1, min(int(keep_last or KEEP_LAST_DEFAULT), 6))
    history_text = format_history(messages)
    attempts = 0
    last_reason = "untried"
    if history_text.strip():
        for attempt in range(2):
            attempts = attempt + 1
            hint = None if attempt == 0 else last_reason
            try:
                raw = call_vllm(build_chat_messages(history_text, hint))
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as e:
                last_reason = f"vllm:{type(e).__name__}"
                break
            ok, result = validate_summary(raw)
            if ok:
                return {
                    "summary": result,
                    "messages": build_messages_payload(result, messages, keep_last),
                    "mode": "llm",
                    "attempts": attempts,
                }
            last_reason = result  # validation reason

    summary = truncate_fallback(messages, keep_last=keep_last)
    # truncate_fallback is constructed to pass validation; still normalize
    ok, result = validate_summary(summary)
    final = result if ok else summary
    return {
        "summary": final,
        "messages": build_messages_payload(final, messages, keep_last),
        "mode": "truncate",
        "attempts": attempts,
        "fallback_reason": last_reason,
    }
