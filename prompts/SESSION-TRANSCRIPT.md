# AI Session Transcript & Prompt Revisions Log

*Credentials, API keys, and local machine filesystem paths are redacted.*

---

## 1. Requirement Breakdown & Vertical Slice Decomposition

**Prompt Goal:** Decompose the FlytBase Agentic AI Drone Security Analyst assignment into strict numbered business rules (`BR-1..BR-7`) and vertical TDD slices (`SLICE-1..SLICE-5`) before writing application code.

**Key Outcomes:**
- Defined `BR-1` (Pydantic telemetry/frame validation), `BR-2` (entity normalization & daily repeat vehicle context), `BR-3` (deterministic midnight loitering & safety alerts), `BR-4` (sub-50ms SQLite FTS5 indexing), `BR-5` (prompt-injection guard & `max_steps` bounds), `BR-6` (dashboard, 1-sentence summary, Q&A), and `BR-7` (TDD verification).
- Split delivery into 5 incremental slices with Red -> Green -> Refactor commits.

---

## 2. SLICE-1: Schemas & SQLite FTS5 Search Tuning

**Design Prompt / Override:**
> "Ensure natural-language queries like `'show all truck events'` work reliably in SQLite FTS5 under 50ms without requiring every English stop word to match literally, and protect against FTS5 syntax injection from user punctuation."

**Revision Applied:**
- Added `extract_search_tokens()` in `backend/app/index.py` to strip common query stop words (`show`, `all`, `events`, `find`, `what`, etc.) and build safely quoted FTS5 prefix expressions (`"truck"*`).
- Measured query latency on live endpoints: `0.237 ms` (`< 50 ms` requirement).

---

## 3. SLICE-2: Prompt Guard, Hybrid Rules, and Bounded Agent Loop

**Design Prompt / Override:**
> "Never feed raw drone frame captions directly into an LLM prompt. Strip adversarial instruction patterns, wrap untrusted text in escaped `<untrusted_frame_data>` tags, and ensure both 1-sentence summary and Q&A work deterministically offline when `GEMINI_API_KEY` is absent."

**Revision Applied:**
- Created `backend/app/guard.py` (`sanitize_caption` + `delimit_for_llm`) and added a `PROMPT_INJECTION_ATTEMPT` alert rule so security analysts see neutralized tampering attempts in the alert feed.
- Enforced single-sentence output formatting (`_enforce_one_sentence`) and corrected singular/plural alert phrasing (`"1 alert"` vs `"8 alerts"`) during live smoke verification.

---

## 4. SLICE-3 & SLICE-4: Presets, API, Responsive Dashboard, and Cloud Deploy

**Design Prompt / Override:**
> "Serve a clean responsive single-page SOC dashboard directly from FastAPI `/` with 3 patrol presets, timeline playback, custom ingest (including a 1-click prompt-injection test sample), and deployment configs for Vercel (`api/index.py`, `vercel.json`), Render (`render.yaml`), and Docker (`Dockerfile`)."

**Revision Applied:**
- Configured `_resolve_db_path()` in `backend/app/main.py` to automatically use `/tmp/flytbase_security.db` under `VERCEL` or serverless environments so read-only root filesystems never fail on startup.
- Verified static bundle serving, schema validation (`422` on invalid coordinates), and `api/index.py` ASGI import via `pytest`.
