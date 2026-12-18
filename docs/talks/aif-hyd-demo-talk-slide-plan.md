# AIF Hyderabad demo talk — slide-by-slide PLAN

**Status:** PLAN ONLY · markdown · **NO HTML**  
**Confirmed cut:** Kubeflow booth material = **landscape + keywords + WG only (2–3 slides)** → **Flo immediately**. **No component deep dive.**  
**Narrative:** Chase · **AgentOps ⊃ MLOps** (AgentOps on MLOps on DevOps / K8s).  
**Theme source (tokens only):** `D:\docs-agent-kubecon\talks\flo-slides\kubecon-eu-2027-talk.html`  
**KF PNG source:** `C:\Users\T SHIVANI\Downloads\Kubecon 2026.pdf` → `D:\docs-agent\docs\talks\aif-hyd-kubecon-2026-pdf-pages\page-01.png` … `page-35.png` (+ 16 curated re-exports in Downloads, same night).  
**Talk title (LinkedIn, EXACT):** Are SLMs Ready to Run Your Documentation Agent? Self-Hosting, Agents and Evals, the Kubeflow Way  
**Event subtitle (EXACT):** AIF #2 CNCF Hyderabad Second Meetup

---

## Confirmed: Kubeflow section (locked)

| Rule | Detail |
|---|---|
| **In** | Landscape · Keywords (Simple / Portable / Scalable / Composable) · Working Groups (hit **Agent Experience**) |
| **Count** | **2–3 slides max** |
| **Out** | Trainer / Katib / Hub / Notebooks / Pipelines / Spark / Semantic Operator / Helm / Community Distro / stats walls / history deep dive |
| **Next** | **Flo immediately** after WG (no “Kubeflow Components” section header, no component cards) |

---

## Spoken outline (locked)

1. **Title** — LinkedIn title + event subtitle  
2. **About Me** — Santhosh Toorpu  
3. **KF keywords** — Simple · Portable · Scalable · Composable (+ mission lede)  
4. **KF landscape** — one hub diagram (pick one PNG)  
5. **KF Working Groups** — six WGs; speak **Agent Experience** as bridge  
6. **Flo — what we do** ← Flo starts here  
7. **Personas** (PNG)  
8. **Interactive demo + queries**  
9. **Arch flash** (10–15s)  
10. **Flo arch + more queries**  
11. **Boring:** trust SLMs · evals · LLM-judge  
12. **Langfuse UI**  
13. **Takeaways**  
14. **Thank-you PNG close** (+ Q&A / Questions PNG optional)

**If time-tight:** collapse KF to **2 slides** (keywords+landscape combined, then WG) — still Flo next.

### Docs-agent MCP one-liner (short)

> MCP `/mcp` → TEI → Milvus

Echo on Flo / arch slides only — **not** on the brief KF block.

---

## Theme tokens (copy later; no deck build now)

| Token | Value | Use |
|---|---|---|
| `--navy` | `#04044a` | Hero / header / footer chrome |
| `--navy-ink` | `#ffffff` | Text on navy |
| `--paper` | `#ffffff` | Default slide ground |
| `--paper-2` | `#f3f4f5` | Soft panels |
| `--ink` | `#111245` | Body text |
| `--muted` | `#4a5568` | Lede / secondary |
| `--faint` | `#718096` | Meta / captions |
| `--rule` | `#e5e5e5` | Hairlines |
| `--blue` | `#0086ff` | Accent bar / progress |
| `--blue-ink` | `#0068c9` | Eyebrow / links |
| `--teal` | `#0a8f9e` | Secondary accent |
| `--pink` | `#d62293` | Sparse emphasis only |
| `--wash` | `#e8f4ff` | Soft highlight wash |
| Display / H | **Manrope** 700–800 | Titles |
| Body | **Inter** 400–600 | Copy |
| Mono / eyebrow | **IBM Plex Mono** | Eyebrows, kbd, footer |

**Approx total runtime:** ~13–16 min talk + ~4–6 min live demo + Q&A.

---

## Slide map (spoken) + PNG → section

| # | Beat | Primary PNG(s) | Target time |
|---|---|---|---|
| 1 | Title — LinkedIn + event subtitle | *(theme navy hero; no KF PNG)* | ~45–60s |
| 2 | About Me — Santhosh Toorpu | *(photo placeholder; no KF PNG)* | ~30–45s |
| 3 | **KF keywords** | `page-06.png` · or Downloads `Kubecon 2026 (2)`-class keywords export | ~40–50s |
| 4 | **KF landscape** | `page-03.png` **or** `page-12.png` · Downloads `Kubecon 2026.png` / `(6).png` | ~45–60s |
| 5 | **KF Working Groups** | `page-08.png` | ~45–60s |
| 6 | Flo — what we do | *(theme slide; optional crib `page-27.png` later for arch)* | ~60–90s |
| 7 | Personas | `page-29.png` · Downloads `Kubecon 2026 (14).png` | ~45–60s |
| 8 | Interactive demo + queries | *(live widget; no booth PNG)* | ~2:30–3:30 |
| 9 | Arch flash | crib nodes from `page-27.png` (Docs Agent runtime) — flash only | **10–15s** |
| 10 | Flo arch + more queries | same crib / live UI | ~2:00–3:00 |
| 11 | Trust / evals / LLM-judge | *(theme; no booth PNG)* | ~75–90s |
| 12 | Langfuse UI | *(live / screenshot)* | ~60–75s |
| 13 | Takeaways | *(theme)* | ~60–75s |
| 14 | Thank-you close | `page-34.png` · Downloads `Kubecon 2026 (15).png` | ~20–30s |
| — | Q&A hold | `page-35.png` (Questions / Slack QR) | as needed |

**Hard skip for spoken path:** `page-15.png`…`page-26.png` (Kubeflow Components deep dive) · `page-13`/`page-14` (Community Distro / Helm) · optional skip `page-04`/`page-05` (2017 history / graduation stats).

---

## Inventory — ~40 Kubeflow PNGs (filename + 1-line)

### A. Full booth deck renders (35) — `D:\docs-agent\docs\talks\aif-hyd-kubecon-2026-pdf-pages\`

| File | 1-line description | Talk use |
|---|---|---|
| `page-01.png` | Title: *A Gentle Introduction to Kubeflow* · KubeCon NA 2026 booth | Skip / backup open |
| `page-02.png` | Section bumper: *What is Kubeflow!?* | Skip |
| `page-03.png` | **Landscape hub:** Cloud Native AI Platform + Trainer/Katib/Hub/Notebooks/Pipelines/Spark spokes | **KF landscape (pick)** |
| `page-04.png` | 2017 hot-dog / early KF history still | Skip (no deep dive) |
| `page-05.png` | CNCF graduation wall + community stats | Skip |
| `page-06.png` | **Keywords:** Simple · Portable · Scalable · Composable (+ mission bridge) | **KF keywords** |
| `page-07.png` | Roots remain — Batch WG / JobSet / TorchElastic bridge | Optional crib only |
| `page-08.png` | **Working Groups** six-up incl. **Agent Experience (new)** | **KF WG** |
| `page-09.png` | Architecture section bumper | Skip |
| `page-10.png` | Model Development Lifecycle diagram | Skip |
| `page-11.png` | Kubeflow’s Architecture (hub + frameworks + K8s targets) | Alt landscape |
| `page-12.png` | **Kubeflow Landscape** layers: AI ecosystem → KF subprojects → K8s → infra | **KF landscape (pick)** |
| `page-13.png` | Community Distribution (multi-cluster / manifests) | Skip |
| `page-14.png` | Now with a Helm Chart | Skip |
| `page-15.png` | Section bumper: *Kubeflow Components* | **SKIP — no component deep dive** |
| `page-16.png` | Spark Operator component card | SKIP |
| `page-17.png` | Spark History Server component card | SKIP |
| `page-18.png` | Semantic Operator component card | SKIP |
| `page-19.png` | Workspaces / Notebooks 2.0 component card | SKIP |
| `page-20.png` | Trainer component card | SKIP |
| `page-21.png` | Data Cache feature card | SKIP |
| `page-22.png` | Katib component card | SKIP |
| `page-23.png` | Hub / model registry card | SKIP |
| `page-24.png` | Pipelines component card | SKIP |
| `page-25.png` | Central Dashboard / multi-tenancy card | SKIP |
| `page-26.png` | (transition / residual component frame) | SKIP |
| `page-27.png` | **Use Case: Docs Agent** runtime architecture (edge → agent → MCP/TEI → Milvus) | Flo **arch crib** (not KF intro) |
| `page-28.png` | Docs-agent User Value (Accurate Discovery / Dev Efficiency / Reference Arch) | Optional Flo backup |
| `page-29.png` | **Personas** — DS/end users · MLOps · contributors · WG/maintainers | **Personas slide** |
| `page-30.png` | Learn More | Skip |
| `page-31.png` | Getting Involved | Skip |
| `page-32.png` | Learn More (Live Demos) | Skip / demo cue |
| `page-33.png` | Hop In! community CTA | Skip |
| `page-34.png` | Pixel-art cats stage — **Thank You! / See You Soon!** | **Thank-you PNG close** |
| `page-35.png` | Questions + Slack QR + kubeflow.org | Q&A hold |

### B. Curated re-exports (16) — `C:\Users\T SHIVANI\Downloads\` (2026-12-18 ~23:19–23:21 Asia/Calcutta)

Same booth source; use when a cleaner crop is preferred. Map to sections, not as a second KF deep dive.

| File | 1-line description | Talk use |
|---|---|---|
| `Kubecon 2026.png` | Open Source AI Platform landscape hub (same family as `page-03`) | KF landscape alt |
| `Kubecon 2026 (1).png` | 2017 Hot Dog Detector history still | Skip |
| `Kubecon 2026 (2).png` | Keywords / mission pillars export | KF keywords alt |
| `Kubecon 2026 (3).png` | Our Roots Remain — K8s Batch WG ↔ PyTorch | Skip / optional |
| `Kubecon 2026 (4).png` | WG or architecture-family export | WG/landscape alt |
| `Kubecon 2026 (5).png` | Architecture / lifecycle export | Skip |
| `Kubecon 2026 (6).png` | Layered Kubeflow Landscape (ecosystem → KF → K8s → infra) | KF landscape alt |
| `Kubecon 2026 (7).png` | Architecture / hub export | Alt landscape |
| `Kubecon 2026 (8).png` | *Kubeflow Components* section bumper | **Do not show** |
| `Kubecon 2026 (9).png` | Component / use-case family export | Skip unless Flo crib |
| `Kubecon 2026 (10).png` | Short CTA / section export | Skip |
| `Kubecon 2026 (11).png` | Docs-agent / mid-deck export | Flo crib alt |
| `Kubecon 2026 (12).png` | User-value / mid-deck export | Optional |
| `Kubecon 2026 (13).png` | Short CTA export | Skip |
| `Kubecon 2026 (14).png` | **Personas** four-up (widget / Helm+Langfuse / MCP / WG) | **Personas** |
| `Kubecon 2026 (15).png` | **Thank You! / See You Soon!** pixel stage | **Thank-you close** |

**Count:** 35 page renders + 16 Downloads re-exports ≈ **51 files**; **~40 unique booth slides** when counting the PDF page set as the canonical inventory (35) plus the distinct close/persona/landscape picks from Downloads.

---

## Slide 1 — Title

**Title (LinkedIn, EXACT — keep `?`):** Are SLMs Ready to Run Your Documentation Agent? Self-Hosting, Agents and Evals, the Kubeflow Way  
**Subtitle / event (EXACT):** AIF #2 CNCF Hyderabad Second Meetup  
**(Do not paraphrase Title or Subtitle.)**

**Bullets:**
- Lede: **AgentOps ⊃ MLOps ⊃ DevOps** — same ops discipline, new workload shape
- Flo Research on the Kubeflow stack you already run
- Speaker: **Santhosh Toorpu** (About Me next)
- Meta: `kubeflow/docs-agent` · live widget host

**Speaker notes (~45–60s):** Navy hero; exact LinkedIn title; event under it. Promise: who I am → 2–3 KF slides → Flo → live proof → evals/Langfuse → takeaways. No component tour.

**Demo action:** None (Research persona pre-selected offline).

---

## Slide 2 — About Me

**Title:** Santhosh Toorpu  
**Eyebrow:** About Me · speaker

**Bullets:**
- **Santhosh Toorpu**
- Kubeflow (**KF**) maintainer
- **GSoC** contributor + mentor
- **CNCF** showcase (docs-agent / Flo dogfood)
- **Zenoti** — Software Engineer
- **5×** hackathon winner / finalist

**Layout:** photo placeholder `[ PHOTO — Santhosh Toorpu ]` + bio strip.

**Speaker notes (~30–45s):** One breath each; hand to brief KF keywords.

**Demo action:** None.

---

## Slide 3 — KF keywords (PNG)

**PNG:** `page-06.png` (or Downloads keywords export)  
**Title on PNG:** New Mission / Simple · Portable · Scalable · Composable

**On-slide (point, don’t rewrite the PNG):**
- SIMPLE — adopt quickly  
- PORTABLE — laptop → cloud  
- SCALABLE — train + agents; scale down unused  
- COMPOSABLE — pick the pieces you need  

**Speaker notes (~40–50s):** Speak the four words. No Helm, no component list. Next: one landscape picture.

**Demo action:** None.

---

## Slide 4 — KF landscape (PNG)

**PNG (pick ONE):** `page-03.png` **or** `page-12.png` (Downloads: `Kubecon 2026.png` / `(6).png`)  
**Rule:** one diagram · **no** follow-on component cards.

**Speaker notes (~45–60s):** “This is the lab landscape — not today’s deep dive.” Point at hub + spokes once. Bridge: “Where agents show up next is Working Groups.”

**Demo action:** None.

---

## Slide 5 — KF Working Groups (PNG) → Flo next

**PNG:** `page-08.png`  
**Hit once:** **Agent Experience** (new) — autonomous / LLM orchestration on KF.

**Speaker notes (~45–60s):** Name the six WGs lightly; linger on Agent Experience. Spoken closer: “That’s the KF frame — now Flo, the docs-agent dogfood.” **Do not** advance into Components.

**Demo action:** None.

---

## Slide 6 — Flo: what we do *(Flo starts here)*

**Title:** Flo — tool-first research on Kubeflow knowledge  
**Eyebrow:** What we do · docs-agent dogfood

**Bullets:**
- Public/docs widget asks Kubeflow questions; answers from **tools**, not model memory
- **Scouts** (docs / issues / code / web) retrieve; orch plans; UI shows thoughts · agents · provenance
- Stack dogfood: KServe-hosted SLM · Docs-agent MCP (`/mcp` → TEI → Milvus) · Pipelines for index hygiene
- Promise: you will **see** decide → retrieve → cite

**Speaker notes (~60–90s):** “Flo is AgentOps on the MLOps lab you just saw.” Name Thinking / Flo’s research / Sources once for the demo checklist.

**Demo action:** Alt-tab readiness only.

---

## Slide 7 — Personas (PNG)

**PNG:** `page-29.png` · Downloads `Kubecon 2026 (14).png`

**Four boxes (as on PNG):**
1. Data Scientists / End Users — web widget today  
2. MLOps / Platform Engineers — Terraform + Helm; **Langfuse** traces  
3. Contributors / Developers — MCP exists; Thin Context partial  
4. WG Members & Maintainers — design / triage prototype  

**Speaker notes (~45–60s):** “Tonight’s demo is persona 1 live; Langfuse is how persona 2 operates the same hop.” Then demo.

**Demo action:** None yet.

---

## Slide 8 — Interactive demo + queries

**Title:** Live — watch decide, tool, prove  
**Eyebrow:** Interactive demo · Kubeflow site / Flo Research

**Checklist on slide:**
- Persona: **Flo Research**
- Surfaces: Thinking → Flo’s research → Sources chips

| Priority | Query (paste-ready) | Why |
|---|---|---|
| **Primary** | `Kubeflow Pipelines caching is on by default. From the docs: how do I disable caching for one task with set_caching_options, and globally with KFP_DISABLE_EXECUTION_CACHING_BY_DEFAULT? Then check the manifests — does the cache-server Deployment wire DEFAULT_CACHE_STALENESS from pipeline-install-config?` | Docs + code; gold `hard-B07` |
| **Backup** | `kubectl apply fails: InferenceService update rejected — deploymentMode cannot be changed from Knative to Serverless. Is this a known KServe bug, what’s the workaround, and which annotation should I set?` | Issues+docs+code; gold `hard-03` |
| **Short alt** | `How do I configure a Katib Experiment — goal, objectiveMetricName, and trial template?` | Fast docs hit |
| **Avoid live** | Broad “latest news” web prompts | Latency / flake |

**Speaker notes (~2:30–3:30):** Paste primary; open Thinking + agents + one source. Hard stop when sources visible.

**Demo action:** Full live turn.

---

## Slide 9 — Arch flash (10–15s)

**Title:** Architecture at a glance  
**Crib PNG (optional freeze):** `page-27.png` nodes only — do not read the booth essay.

**Huge type (max 4):**
- Widget → gateway → orch / SLM  
- Scouts → MCP `search_*`  
- TEI → Milvus (docs / issues / code)  
- Traces → Langfuse  

**Path one-liner:**  
`Widget → Gateway → Decision model → Mandate → Orch/SLM → Scouts → MCP → TEI/Milvus → UI · Langfuse`

**Speaker notes (10–15s):** One breath. Depth is slide 10.

---

## Slide 10 — Flo architecture + more queries

**Title:** Flo path — decision model / mandate · orch · scouts · MCP · UI  

**Bullets:**
- **Control:** decision model + mandate allowlist → kagent orch → SLM fill/synthesize  
- **Scouts:** docs · issues · code · web  
- **Index:** MCP over Milvus; Pipelines refresh — live turns only search  
- **UI proof:** thoughts · agents · provenance  

| Pick | Query | Show |
|---|---|---|
| A | `Where is the Katib Experiment CRD example for random algorithm and how is metricsCollector configured?` | Docs + citation |
| B | `Find the Helm values or manifests that set KServe deploymentMode / annotations for InferenceService.` | Code scout |
| C | Reuse slide-8 backup | Continuity |

**Speaker notes (~2:00–3:00):** Path 45–60s; second query for repeatability.

---

## Slide 11 — Boring: trust SLMs, evals, LLM-judge

**Title:** The boring part is the product  

**Bullets:**
- **Trust SLMs:** tools + contracts do the heavy lift  
- **Evals:** golden routing / frozen scout sets / evidence@N  
- **LLM-judge:** separate judge path — actor doesn’t grade itself  
- **Mandate / allowlist:** 4B/7B cannot spray every tool  

**Speaker notes (~75–90s):** AgentOps inherits MLOps eval→ship→watch. Bridge to Langfuse.

---

## Slide 12 — Langfuse UI

**Title:** AgentOps lens — Langfuse session shape  

**Bullets:**
- Session view: chat vs tool-using turns  
- Tokens + tool latency visible  
- Same hop as Flo UI, operator lens  

**Speaker notes (~60–75s):** Prefer the **same** demo session. Avoid FinOps rabbit holes.

**Demo action:** Open Langfuse → tool spans + tokens → return.

---

## Slide 13 — Takeaways

**Title:** Takeaways — operate small models on your stack  

**Bullets:**
- Local **4B/7B-class** + tools — not Grok-class weights for docs/ops agents  
- **Privacy / control** when you self-host  
- **Track tokens & tool turns** (Langfuse / AgentOps)  
- **AgentOps ⊃ MLOps** on the Kubeflow lab  
- CTA: widget · `kubeflow/docs-agent` · Agent Experience / community  

**Speaker notes (~60–75s):** Close Chase frame; hand to thank-you PNG.

---

## Slide 14 — Thank-you PNG close

**PNG:** `page-34.png` · Downloads `Kubecon 2026 (15).png`  
**On PNG:** Thank You! · See You Soon! (pixel stage / Flo cats)

**Optional hold after:** `page-35.png` — Questions · Slack QR · kubeflow.org

**Speaker notes (~20–30s):** Thank mentors/community; open Q&A.

**Demo action:** Optional URL/QR; no new query unless asked.

---

## Demo ops checklist

- [ ] Flo widget: Research persona · trail on · gateway healthy  
- [ ] Primary + backup queries in a notepad  
- [ ] Langfuse login + demo session filter ready  
- [ ] KF block rehearsed as **≤3 PNGs** then Flo — no Components  
- [ ] Personas PNG + Thank-you PNG queued  
- [ ] About Me photo swapped before any deck build  
- [ ] **No HTML / PPT build** in this pass  

---

## Explicit non-goals

- No HTML slide deck / PPTX in this pass  
- No Kubeflow **component deep dive** (pages 15–26 / Components bumper)  
- No substrate-delivery roadmap as a talk promise  
- No GPU-upgrade / RouterPlus sales narrative  

---

## Revision log

| When (Asia/Calcutta) | Change |
|---|---|
| 2026-12-18 ~23:10–23:25 | Earlier 12-slide plan iterations (title lock, About Me, short KF keywords, etc.) |
| 2026-12-18 ~23:30 | **Rebuild:** inventory 35 `page-*.png` + 16 Downloads re-exports; **confirm KF = landscape + keywords + WG only (2–3) → Flo immediately**; Personas + Thank-you PNG close; PNG→section map; **NO HTML**; Components deep dive hard-skipped |
