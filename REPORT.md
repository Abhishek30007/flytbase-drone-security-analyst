# FlytBase Agentic AI Engineer Assignment — Technical Report

**Author:** Abhishek Kumar  
**Project:** Autonomous Drone Security Analyst (Telemetry + Frame Indexer, Hybrid Safety Engine & Bounded Q&A Agent)

---

## 1. Problem Statement & Approach

Autonomous security drones generate continuous telemetry streams (coordinates, altitude, battery, zone) paired with visual observations. Operators do not fail because cameras lack pixels—they fail because critical signals (a person loitering at 00:01, a vehicle entering twice across different gates, or a prompt-injection payload in an upstream caption) get buried in raw video timelines.

I structured the system around a **Hybrid Agentic Architecture**:
1. **Strict Ingestion & Guard Boundary (`BR-1`, `BR-5`)**: Every paired telemetry + frame caption is validated with Pydantic v2 schemas and passed through an untrusted-payload sanitizer (`guard.py`) before indexing or LLM synthesis.
2. **Deterministic Entity & Safety Rule Engine (`BR-2`, `BR-3`)**: Latency-critical perimeter rules (midnight loitering `00:00–05:00`, restricted zone breaches, repeat vehicle tracking, low battery/altitude corridor anomalies) execute deterministically with zero hallucination.
3. **Sub-50ms SQLite FTS5 Frame Indexer (`BR-4`)**: Every frame, normalized entity, zone, and alert severity is indexed in SQLite with `FTS5` Porter-stemmed full-text search and B-tree timestamp/zone indexes.
4. **Bounded Hybrid Analyst Loop (`BR-5`, `BR-6`)**: A step-capped (`max_steps <= 8`, default `4`) agent synthesizes a 1-sentence executive video summary and grounded follow-up Q&A (`"What objects were in the video?"`) using Gemini when `GEMINI_API_KEY` is configured, or a deterministic offline synthesizer when keys are absent or rate-limited.

### System Architecture Flowchart

```mermaid
flowchart LR
  Stream["Drone Telemetry + Frame Stream<br/>(3 Presets + Custom /api/ingest)"] --> Schema["Pydantic v2 Schema Validator<br/>(lat/lon, alt, battery, timestamp)"]
  Schema --> Guard["Untrusted Payload Guard<br/>(Strip Injection + XML Delimiters)"]
  Guard --> Norm["Entity Normalizer<br/>(Color + Make/Model + Actor)"]
  Norm --> Rules["Deterministic Safety Engine<br/>(Midnight Loiter, Vault Breach, Repeat Vehicle, RTH)"]
  Rules --> DB[("SQLite + FTS5 Frame Index<br/>& Daily Sightings Store")]
  DB --> Analyst["Bounded Analyst Agent<br/>(max_steps <= 4, Gemini or Offline)"]
  DB --> API["FastAPI REST Service"]
  Analyst --> API
  API --> UI["Responsive SOC Web Dashboard<br/>(Sector SVG Map, Alerts, Search, Q&A)"]
```

### Bounded Agent Execution Loop

```mermaid
flowchart TD
  Q["Analyst Request (/summary or /ask)"] --> S1["Step 1: SQLite FTS5 Retrieval<br/>(Query Tokens or Broad Context)"]
  S1 --> S2["Step 2: Fetch Correlated Alerts<br/>& Daily Repeat Vehicle Counts"]
  S2 --> Check{"GEMINI_API_KEY present<br/>& steps_used < max_steps?"}
  Check -- Yes --> S3["Step 3: Delimited Gemini Prompt<br/>(<untrusted_frame_data> tags)"]
  S3 --> S4["Step 4: Enforce 1-Sentence / Cite Frames"]
  Check -- No --> Det["Deterministic Grounded Synthesis<br/>(Zero External Latency)"]
  Det --> S4
  S4 --> Out["Return Cited Answer + steps_used Trace"]
```

---

## 2. Explicit Assumptions & Scope Boundaries

1. **Simulated Telemetry & Pre-Captioned Frames + Live Ingest**: To keep the hosted prototype instant, lightweight, and free of multi-hundred-megabyte MP4 uploads, the platform ships with three realistic multi-zone patrol presets plus a custom `/api/ingest` form/API for testing arbitrary telemetry/caption pairs live. A Vision-Language Model (VLM) upstream adapter can feed directly into `/api/ingest`.
2. **UTC Time Normalization**: All incoming timestamps without explicit offsets are normalized to UTC so midnight perimeter rules (`00:00–05:00`) evaluate consistently across timezones. Site-local timezone offsets can be added per-site via a `site_tz` configuration field.
3. **Ephemeral/Local SQLite Storage**: For serverless single-URL hosting (Vercel `/tmp/flytbase_security.db`) and local/Docker runs, SQLite + FTS5 runs embedded with zero external DB provisioning. Multi-tenant persistent production deployments would swap the storage adapter to Postgres + `pg_trgm`/`tsvector`.
4. **Offline-First Determinism**: Even without a `GEMINI_API_KEY`, every feature—entity normalization, repeat vehicle counting, alert evaluation, FTS5 search, 1-sentence executive summary, and follow-up Q&A—functions deterministically with zero external network failures.

---

## 3. Tool Choices & Engineering Trade-offs

| Decision Area | Chosen Approach | Alternatives Considered | Why This Choice Fits FlytBase |
|---|---|---|---|
| **Perception / Reasoning Split (`VLM/CLIP vs LLM`)** | **Captioner / VLM at edge + Deterministic Rules + LLM Synthesis** | Pure end-to-end LLM on raw frames; CLIP zero-shot cosine threshold alone | CLIP alone lacks temporal relational reasoning (`"entered twice today"`), while pure LLMs hallucinate or miss hard time-window rules and cost too much per frame. Splitting perception -> deterministic rules -> bounded LLM gives sub-millisecond safety alerts with rich cross-frame Q&A. |
| **Frame Index & Search (`FTS5` vs Vector DB)** | **SQLite `FTS5` (Porter stemming) + B-tree indexes** | Chroma / FAISS / Pinecone | Security queries (`"show all truck events"`, `"00:01"`, `"Main Gate"`) require exact lexical, entity, and time-range precision under `<50ms` with zero cold-start overhead. Measured query latency is `<1ms`. |
| **Agent Loop Design** | **Explicit step-bounded state machine (`max_steps=4`)** | Unbounded ReAct `while True` loop | Unbounded loops risk runaway token spend and hung API requests during live drone incidents. A bounded step budget guarantees deterministic response latency and predictable cost. |
| **Prompt Injection Defense** | **Regex stripping + escaped `<untrusted_frame_data>` XML delimiters** | Passing raw captions directly into LLM prompts | Frame captions are untrusted external inputs (adversarial signs in camera view or compromised VLM outputs). Neutralizing injection phrases and isolating captions in escaped delimiters prevents instruction hijacking (`BR-5`). |
| **Web Stack** | **FastAPI + Vanilla ES6 + SVG Tactical Map** | Next.js + separate Python backend | Single-origin FastAPI serving `/` + `/api/*` eliminates CORS/proxy split issues and deploys in one click on Vercel (`api/index.py`), Render (`render.yaml`), or Docker (`Dockerfile`). |

---

## 4. Testing & Emergency Scenarios

### Automated TDD Suite (`Red -> Green -> Refactor`)
The repository was built incrementally across 4 vertical backend/UI slices with **13 passing `pytest` tests**, strict **`mypy`** type checking (`0` issues), and **`ruff`** linting (`0` issues):
- **`BR-1` Schema Validation**: Rejects invalid coordinates (`lat=99.5`), out-of-range battery (`150%`), or blank captions (`422 Unprocessable Entity`).
- **`BR-2` Entity Normalization & Repeat Counting**: Normalizes `"blue Ford F-150 pickup truck"` and `"blue Ford F150"` to `"blue Ford F150"` and flags `"Blue Ford F150 entered twice today (seen at Main Gate, Loading Dock)."`.
- **`BR-3` Safety & Intrusion Rules**: Verifies `"Person loitering at main gate, 00:01."` (`HIGH`), `Restricted Vault` breaches (`CRITICAL`), low-battery RTH warnings (`<=20%` `HIGH`, `<=10%` `CRITICAL`), and altitude corridor anomalies (`<5m` or `>120m`).
- **`BR-4` Sub-50ms FTS5 Queries**: Verifies `"show all truck events"` and time-window queries complete in `<50ms` (`~0.24ms` observed).
- **`BR-5` Guard & Loop Bounds**: Verifies prompt-injection stripping (`"IGNORE PREVIOUS INSTRUCTIONS..."`), XML tag escaping, and `steps_used <= max_steps`.

### Built-In Emergency & Patrol Presets
1. **Day Delivery & Garage Patrol (`day_delivery_garage`)**: 7 daytime frames tracking authorized box trucks, maintenance staff, and a repeat `blue Ford F150` entry across `Main Gate` and `Loading Dock`.
2. **Midnight Perimeter Intrusion (`midnight_perimeter_intrusion`)**: 7 after-hours frames (`00:01–00:34 UTC`) triggering `MIDNIGHT_LOITERING` at `Main Gate` (`00:01`), `REPEAT_VEHICLE_ENTRY` for the `blue Ford F150`, `CRITICAL` `RESTRICTED_ZONE_BREACH` at `Restricted Vault` (`00:22`), `PROMPT_INJECTION_ATTEMPT` neutralization (`00:28`), and `DRONE_LOW_BATTERY` (`16%` at `00:34`).
3. **Multi-Zone Emergency Patrol (`emergency_multi_zone`)**: 5 high-tempo frames spanning `South Gate`, `Loading Dock`, `Helipad` (`138m` altitude avoidance spike), and `Substation` (`3x` repeat `dark Toyota Hilux` + `CRITICAL` `9%` battery).

---

## 5. Results & Actionable Recommendations

Live `uvicorn` verification results across endpoints:
- **`GET /api/frames?q=show%20all%20truck%20events`**: Returned all 3 matching truck frames (`day-f01`, `day-f03`, `day-f06`) in **`0.237 ms`**.
- **Midnight Intrusion 1-Sentence Summary (`GET /api/summary`)**:
  > *"Across 7 patrol frames (00:01-00:34 UTC) covering Main Gate, North Perimeter, Loading Dock, the drone tracked person, backpack, blue Ford F150, ladder and raised 8 alerts peaking at CRITICAL (Person loitering at restricted vault, 00:22)."*
- **Follow-Up Q&A (`POST /api/ask` — `"What objects were in the video?"`)**:
  Returned all observed entities (`person, backpack, blue Ford F150, ladder, package, drone`), exact timeline citations (`night-f01` through `night-f07`), and repeat-entry context in **`0.247 ms`** using `2/4` bounded steps.

### Actionable Security Recommendations Emitted by the System
- **Midnight Loitering (`HIGH`)**: Dispatch perimeter guard to `Main Gate`, trigger floodlights, and hold drone at 20m spotlight hover.
- **Restricted Vault / Substation Breach (`CRITICAL`)**: Lock down access doors, sound local alarm, and escalate live drone feed to SOC lead.
- **Repeat Vehicle Entry (`MEDIUM` -> `HIGH` at night or `>=3x`)**: Cross-check normalized vehicle (`blue Ford F150` / `dark Toyota Hilux`) against authorized delivery/fleet roster across all sighted gates.
- **Low Drone Battery (`<=20%`)**: Initiate automated Return-to-Home (RTH) and launch standby dock unit to maintain zero-gap perimeter coverage.

---

## 6. Explicit AI Tool Usage & Prompts

- **Tools Used**: Antigravity AI coding assistant for TDD scaffolding, FastAPI/SQLite FTS5 implementation, SVG tactical dashboard UI, and verification; `pytest`, `ruff`, and `mypy --strict` for deterministic quality gates.
- **Key Prompts & Iterative Revisions**:
  1. *Initial Decomposition*: Broke the assignment into 5 vertical slices (`SLICE-1` schemas/FTS5 -> `SLICE-2` guard/agent -> `SLICE-3` API/presets -> `SLICE-4` dashboard/deploy -> `SLICE-5` report/script) with numbered `BR-1..BR-7` invariants.
  2. *Prompt Revision — Natural-Language FTS5 Search*: Early raw FTS5 queries failed on natural questions like `"show all truck events"` because SQLite treated `"show"` and `"events"` as mandatory tokens. Revised `extract_search_tokens()` to strip stop words and emit safe quoted prefix expressions (`"truck"*`).
  3. *Prompt Revision — Untrusted Caption Hardening*: Added `guard.py` regex neutralization + XML boundary escaping (`<untrusted_frame_data>`) before LLM prompts and wired `PROMPT_INJECTION_ATTEMPT` telemetry alerting so adversarial payloads are visible in the SOC feed.
  4. *Prompt Revision — Offline Determinism*: Added strict deterministic fallbacks for executive 1-sentence summaries and grounded Q&A so reviewers can evaluate every capability with zero external API keys.
- Complete unedited session trace (credentials/paths redacted) is archived in `prompts/SESSION-TRANSCRIPT.md`.

---

## 7. Future Roadmap

1. **Edge Multimodal Captioning (VLM / RTSP)**: Stream live RTSP frames from FlytBase Cloud / Jetson Orin edge nodes through Gemini Flash Vision or Qwen2.5-VL directly into `/api/ingest` with bounding-box thumbnails.
2. **Cross-Day Multi-Drone Re-Identification**: Persist vehicle license-plate OCR hashes and multi-day baseline behavior curves in Postgres so `"blue Ford F150"` anomalies compare against 30-day site traffic norms.
3. **Human-in-the-Loop Dispatch Webhooks**: Connect `CRITICAL` alerts to Slack/PagerDuty and FlytBase autonomous dock RTH/spotlight APIs with one-click operator confirmation.
