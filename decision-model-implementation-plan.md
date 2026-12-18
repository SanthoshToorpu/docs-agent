# Decision Model Implementation Plan (Phases 1–5)

> **For agentic workers:** Research / eval / wiring plan only. Do **not** change live agent Helm charts, Agent CRDs, or MCP server code until a later phase explicitly authorizes product PRs. Prefer `superpowers:subagent-driven-development` or `superpowers:executing-plans` when implementing checkboxes.

**Goal:** Land a RouterPlus decision hop that picks Flo tool/scout categories correctly, keeps SLM param-fill + answer synthesis, meets ≤300 ms routing-hop budget on the orch path, and chooses Decider-2B vs KEV-4B with evidence.

**Architecture:** Decision model ranks a **fixed** allowlist (MCP tools and/or Agent-as-tool scouts) via `POST /v1/decisions` (System One `choice`). Hop sits **above** MCP (orch adapter or thin HTTP client) — never a new `decide_tools` MCP tool. Flo SLM fills tool parameters and synthesizes the answer.

**Tech stack:** RouterPlus Decisions API · Flo Research WIP surface (2 MCP / 5 tools / orch + 4 scouts) · `eval_jev_decision.py` harness · golden union in `tests/eval/` · secrets via `.env.routerplus` (template: `.env.routerplus.example`).

## Global constraints

- **Docs / eval first:** Phases 1–2 and most of Phase 5 are harness + metrics only. No live agent / Helm / MCP product changes in those phases.
- **No new MCP tool** for routing; hop is orch adapter or Decisions client above MCP.
- **Secrets:** API key only via local `.env.routerplus` copied from `.env.routerplus.example`. **Never commit** filled env files, keys in chat, Helm `value:`, or eval logs.
- **Baseline surface:** Local Flo Research WIP (not committed tip of 1 MCP / 3 tools / 3 agents).
- **Latency:** Decision hop p50 ≤ **300 ms** (local / warm target for orch wire-in); hosted warm ≤ **800 ms** acceptable as interim; cold 15–20 s must be warmed before demos.
- **Non-goals (Phases 1–5):** Substrate / kagent-native chooser CRD; citation quality as a routing gate; replacing scout Agents with MCP-only or MCP with scouts-only.

---

## Current baseline (as of 2026-12-18 Asia/Calcutta)

| Item | State |
|---|---|
| Gold union | **140** labeled (97 `flo_eval` + 3 showcase + 10 hard A + 10 hard B + 20 hard C web) |
| Harness | `eval_jev_decision.py` · `typesafe/jev-1.13` · surface = 5 MCP + 4 scouts + `none` |
| Soft prompt | **100/140 (71.4%)** → `tests/eval/jev_decision_results.json` |
| Hard mandates | **102/140 (72.9%)** → `tests/eval/jev_decision_results_hard.json` |
| Best-practices prompt | **112/140 (80.0%)** |
| Web FALLBACK + strong docs | **113/140 (80.7%)** → `tests/eval/jev_decision_results_fallback.json` |
| `docs_routing` (best FALLBACK) | **15/15** (≈ canvas Gemma **45/45**) |
| Exclusive web (hard / best) | Still weak (~1–3/17 exclusive; hard C ~4/20) — primary remaining failure bucket |
| Latency (JEV) | p50 ~0.34–0.40 s; wall ~9–11 s for 140; 140/140 API OK |
| Orch e2e today | ~**28.5 s** p50 (SLM + scouts + MCP dominate) |
| POC model order | (1) `routerplus/decider-2b` free · (2) `routerplus/kev-4b` free A/B · (3) `typesafe/jev-1.13` paid ceiling |
| Secret template | `D:\docs-agent\.env.routerplus.example` → copy to `.env.routerplus` (do not commit filled file) |

Companion research (Project store): `docs/jev-tool-selection-eval-results.md`, `docs/decision-model-poc-routerplus-pick.md`, `docs/decision-model-phase1-plan.md`, `internal/tool-decision-layer.md`.

---

## Phase 1 — JEV eval done (metrics lock)

**Status:** Complete for research purposes. This phase **locks numbers** and exit criteria; do not re-litigate the harness shape unless a later phase fails a gate.

### Done metrics (authoritative)

| Metric | Soft | Hard | Best-practices | FALLBACK (latest) |
|---|---:|---:|---:|---:|
| Overall primary category | 100/140 (71.4%) | 102/140 (72.9%) | 112/140 (80.0%) | **113/140 (80.7%)** |
| Exclusive docs | 38/47 | 35/47 | 35/47 | **45/47 (95.7%)** |
| Exclusive code | 12/13 | 12/13 | 13/13 | 9/13 |
| Exclusive web | 2/17 | 2/17 | 3/17 | 1/17 |
| Exclusive issues | 10/24 | 17/24 | 24/24 | 21/24 |
| `docs_routing` | 14/15 | 13/15 | — | **15/15** |

### Phase 1 checklist

- [x] Run JEV on 140-gold with hard mandates (`jev-prompt.txt` / harness questions).
- [x] Record soft / hard / best-practices / FALLBACK result JSONs under `tests/eval/`.
- [x] Publish user-facing summary (`docs/jev-tool-selection-eval-results.md` in Project store).
- [x] Confirm API key never logged; load from RouterPlus env template only.
- [ ] Treat **113/140** as current JEV ceiling reference until Decider/KEV A/B (Phase 5) or gold expansion (Phase 4) supersedes it.
- [ ] Keep Phase-1 **product** success bar separate from JEV-alone scores (see Success criteria): JEV is paid reference; free models must clear ≥95% category before enforce.

### Phase 1 exit

JEV baseline documented; known gap = **web** (and label-noise on some hard-C / PR-style queries). No live agent code changes.

---

## Phase 2 — Parameter validation (SLM owns args)

**Intent:** Prove that after the decision hop picks category/tool/scout, the **Flo SLM** still fills MCP parameters correctly and does not regress answer synthesis.

### Scope

- Decision model output = **category / tool / scout choice only** (System One `choice` + optional `need_*` flags).
- Param fidelity stays on worker / docs / debug SLM paths (`flo-*-worker`, docs/debug agents).
- Reuse existing Flo eval arms: `slm_tool_eval` call/arg checks, subagent ladder `must_use_tools`, findability proofs — **not** a new Decisions schema for free-form args in Phase 2.

### Checklist

- [ ] Define param-validation suite: right-tool cases from gold where expected MCP args / query strings are known (docs query, issues filters, code `resource_kind`, web query).
- [ ] Run **without** changing live Agents: offline or shadow — feed decision pick → existing scout/MCP path → score arg presence / shape.
- [ ] Gate: param score ≥ current Flo think-off baseline on the same cases (no regression vs Gemma worker path).
- [ ] Explicit fail modes to track: right category + empty/`*` query; issues without `state`/`repo` when gold requires them; web_fetch without URL when search should precede.
- [ ] Document that **args garbage** is mitigated by worker system messages, not by expanding the decision model’s job in Phases 1–5.

### Phase 2 exit

Written param-validation results + “no regression” verdict. Still **no** live orch/Helm edits.

---

## Phase 3 — Wire orch hop (&lt;300 ms)

**Intent:** Prototype the decision hop on `flo-orch-poc` so scout selection is driven by Decisions API (or shadow-compared), with hop latency ≤ **300 ms** p50 when warm.

### Architecture (preferred)

```text
Widget / A2A → gateway → kagent → flo-orch-poc
  → [NEW] Decisions hop: choose scout(s) / none   ≤300 ms warm
  → flo-{docs,issues,code,web}-worker (Agent-as-tool)
  → MCP retrieval
  → orch / primary SLM synthesizes
```

- Prefer **C3 orch scout adapter** (chart/adapter around existing Agent-as-tool).
- Optional later **C1** proxy for MCP-only docs/debug lanes — out of critical path for Phase 3 exit.
- Do **not** add MCP `decide_tools`.

### Latency budget

| Path | Budget | Notes |
|---|---|---|
| Decision hop p50 (warm) | **≤ 300 ms** | Phase 3 hard gate for “wire orch” |
| Hosted warm interim | ≤ 800 ms | Document if Decider/KEV pool sits ~310 ms |
| Cold start | 15–20 s | Warm pool before demos; not an excuse to miss warm gate |
| Orch e2e | Unchanged order (~20–36 s) | Hop must be noise vs workers+MCP |

### Checklist

- [ ] Design thin Decisions client (base URL + `/decisions`, Bearer / `x-api-key` from env/Secret).
- [ ] Shadow mode first: decision proposes scouts; Gemma orch still decides; log agreement on frozen-11.
- [ ] Enforce mode **only on `flo-orch-poc`** (public widget unchanged).
- [ ] Measure hop p50/p95 separately from e2e; fail Phase 3 if warm p50 &gt; 300 ms after warm-up.
- [ ] Cluster secret pattern (when authorized): `kagent.apiKeySecret` with `create: false`; never chart `value:` with a real key.
- [ ] Roll back path: feature flag / env to disable hop and restore prompt-only orch.

### Phase 3 exit

Shadow agreement ≥ bar on frozen-11 **or** enforce scout-set ≥ **10/11**, and warm hop p50 ≤ **300 ms**. Product PR allowed **only** for the PoC orch path + Secret wiring — still no Substrate.

---

## Phase 4 — Golden set 200–300

**Intent:** Grow trainable / eval gold from ~140 to **200–300** labeled queries so free-model bakeoffs and any future 1–3B SFT are not starved.

### Sources to mine / synthesize

| Source | Today | Action |
|---|---:|---|
| `flo_eval_dataset.json` | 97 | Keep as primary |
| Hard A / B / C | 40 | Keep; fix label noise (web vs issues PR/#) |
| Showcase `queries.json` | 3 | Keep |
| Synth / aug | 0 | Add none/chitchat, code, wrong-tool traps, “MCP has it → don’t web” negatives |
| **Target total** | 140 | **200–300** unique labeled routes |

### Checklist

- [ ] Freeze a v1 gold schema: `query`, primary category, optional multi-scout set, `must_use_tools`, source id.
- [ ] Resolve known label noise (see label-noise / web-miss notes) before synth so errors are not amplified.
- [ ] Add under-represented slices: **none/chitchat**, **code**, multi-scout pairs, web vs docs traps.
- [ ] Cap: stop at **200** minimum for Phase 5 A/B; stretch to **300** if synth quality holds human spot-check (≥95% label agree on sample of 40).
- [ ] Re-score JEV (optional) and Decider/KEV on the expanded set with the **same** System One body.

### Phase 4 exit

Checked-in gold file(s) with **N ∈ [200, 300]**, changelog of sources, and a short noise audit. No requirement to change live agents.

---

## Phase 5 — A/B Decider-2B vs KEV-4B

**Intent:** Pick the free RouterPlus decision model for PoC with identical prompts/body; keep JEV as paid latency/quality ceiling.

### Models

| Role | Id | Price | Expected warm latency |
|---|---|---|---|
| POC default | `routerplus/decider-2b` | $0 | ~0.31 s |
| A/B challenger | `routerplus/kev-4b` | $0 | ~0.31 s (same pool); 8K hard refuse |
| Ceiling ref | `typesafe/jev-1.13` | paid | TTFB ~58 ms; use Phase 1 metrics |

Exclude `parallel/decisions` (web-grounds; wrong for fixed local tool set).

### Checklist

- [ ] Same harness body as best JEV run (hard mandates + agreed web policy); only `model` id changes.
- [ ] Score on locked 140 **and** on Phase-4 200–300 set when ready.
- [ ] Report: overall primary, exclusive category table, `docs_routing`, hard-C web, hop latency p50/p95, refuse/ truncation rate (KEV 8K).
- [ ] Winner rule: highest category accuracy subject to warm hop ≤300 ms (or ≤800 ms hosted with documented waiver); ties → prefer Decider-2B (smaller / 25.6K context).
- [ ] If both free models &lt; **95%** category on held-out gold: keep shadow-only; do not enforce on orch; optionally keep JEV for research only.
- [ ] Record pick in `.env.routerplus.example` as `ROUTERPLUS_DECISION_MODEL=` **id only** (no key).

### Phase 5 exit

Written bakeoff table + chosen model id for PoC. Enforce (Phase 3) only if winner clears Success criteria below.

---

## Success criteria (Phases 1–5)

| Gate | Metric | Bar |
|---|---|---|
| Category accuracy | docs/issues/code/web/none held-out | ≥ **95%** single-label; no systematic swap pattern |
| `docs_routing` | slm_tool_eval / harness docs group | ≥ **45/45** (or 15/15 ×3-equivalent) |
| `no_tool` | slm_tool_eval | ≥ **32/36** |
| Orch frozen-11 | Scout-set match | ≥ **10/11** (citations out of scope) |
| Param validation | Phase 2 suite | No regression vs Flo worker baseline |
| Latency | Decision hop p50 | ≤ **300 ms** warm (orch wire-in) |
| Gold size | Labeled union | **200–300** before train/harden claims |
| Secrets | Git / charts / logs | **Zero** committed or logged API keys |
| Non-goals | Answer quality, citations, Substrate | Not Phase 1–5 exit gates |

**JEV alone does not pass the product bar today** (best ~80.7% &lt; 95%). Phases 4–5 exist to close that gap with free models + cleaner/larger gold — or to document an accepted interim limit (shadow-only).

---

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Web category stuck low | Miss ≥95% overall | Prompt/policy A/B, label-noise fix, multi-select scoring; accept shadow-only if unpaid models fail |
| Label noise amplified by synth | Fake gains on 200–300 set | Human audit sample; fix hard-C / PR→issues before mass synth |
| Hosted cold start 15–20 s | Demo / first-request miss | Warm pool; health ping; measure warm-only for gates |
| KEV 8K refuse | Truncated tool criteria | Keep criteria short; prefer Decider 25.6K if refuse rate &gt;0 on Flo body |
| Param regression after hop | Right tool, empty retrieval | Phase 2 gates; keep worker prompts authoritative for args |
| Key leakage via example/env | Security incident | Template-only in git; `.gitignore` `.env.routerplus*`; never Helm `value:`; redact eval logs |
| Scope creep into Substrate / MCP router tool | Delayed PoC | Explicit DEFERRED; C3 only |
| Orch e2e still ~28 s | “Routing feels slow” | Separate hop metrics from e2e; optimize workers later |
| Free models &lt; JEV quality | No enforce candidate | Stay on shadow; optional paid JEV research-only |

---

## Secrets & config (RouterPlus)

| Surface | Rule |
|---|---|
| **Template (may be committed)** | `D:\docs-agent\.env.routerplus.example` — placeholders only (`ROUTERPLUS_API_KEY=` empty or clearly fake; model id; base URL) |
| **Filled local file** | Copy to `.env.routerplus` (or load via secret manager). **Never commit.** Ensure `.gitignore` covers `.env.routerplus` / `.env.routerplus.*` (today `.env` is ignored; add explicit pattern before pasting a real key) |
| **Chat / PRs / eval JSON** | Redact keys; harness must not write Authorization headers to results |
| **Cluster (Phase 3+ only)** | External Secret → `kagent.apiKeySecret` (`create: false`); never chart `value:` |
| **API** | `POST https://api.routerplus.com/v1/decisions` with `Authorization: Bearer …` or `x-api-key` |

---

## Out of scope for this document

- Editing live Agent system messages, Helm values for product agents, or MCP `server.py`.
- Committing real RouterPlus keys or filled `.env.routerplus`.
- Substrate / kagent-native external chooser.
- Replacing scouts with MCP-only (or deleting MCP backends).

---

## Suggested execution order

1. **Phase 1** — lock (done).  
2. **Phase 5 smoke on 140** — Decider vs KEV with current body (cheap signal before synth).  
3. **Phase 4** — grow gold to 200–300 + noise cleanup.  
4. **Phase 5 full** — re-A/B on expanded gold; pick model.  
5. **Phase 2** — param validation against winner’s picks.  
6. **Phase 3** — shadow then enforce on `flo-orch-poc` if ≥95% + ≤300 ms.

(Phase numbers stay as specified above; execution may interleave 5-smoke before 4.)

---

## Key local paths

| Path | Role |
|---|---|
| `D:\docs-agent\decision-model-implementation-plan.md` | This plan |
| `D:\docs-agent\eval_jev_decision.py` | Decisions eval harness |
| `D:\docs-agent\jev-prompt.txt` | Hard-mandate prompt extract |
| `D:\docs-agent\tests\eval\jev_decision_results*.json` | Soft / hard / best / FALLBACK |
| `D:\docs-agent\.env.routerplus.example` | Key template — never commit secrets |
| `D:\docs-agent\routerplus-curl.txt` | curl shape for Decisions |
| `D:\docs-agent\session-context-2026-12-18.md` | Session handoff snapshot |
