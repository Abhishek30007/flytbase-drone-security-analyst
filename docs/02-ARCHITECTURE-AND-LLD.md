# FlytBase Agentic AI Assignment — Architecture & Small-AI Vertical Slices

## 1. System Architecture

```mermaid
flowchart LR
  Sim["Telemetry + Frame Stream Simulator"] --> Guard["Schema & Untrusted Payload Guard"]
  Guard --> Engine["Hybrid Analyst Agent (Rules + LLM Summary)"]
  Engine --> DB[("SQLite + FTS5 Frame Index")]
  Engine --> Alerts["Severity Alert & Recommendation Store"]
  API["FastAPI Service (/ingest, /frames, /alerts, /summary, /ask)"] --> DB
  API --> Alerts
  UI["React / Lightweight Dashboard (Live Deploy)"] --> API
```

---

## 2. Small-AI Vertical Slices (Autonomous Build Plan)

| Slice | Scope & Files | Verification Criteria | Owner |
|---|---|---|---|
| **SLICE-1** | Domain schemas (`TelemetryEvent`, `VideoFrame`, `AlertEvent`), SQLite + FTS5 frame indexer (`backend/app/index.py`, `backend/app/models.py`) | Tests verify time-range & object queries (`"show all truck events"`) cleanly (`BR-1`, `BR-4`) | **Agent AI** |
| **SLICE-2** | Hybrid Security Analyst Agent (`backend/app/agent.py`): repeat vehicle counter, midnight loitering rules, capped `max_steps` Q&A + 1-sentence video summary (`BR-2`, `BR-3`, `BR-5`) | Tests verify `"Blue Ford F150 spotted twice"`, `"Person loitering at main gate, 00:01"`, loop cap, and Q&A follow-ups | **Agent AI** |
| **SLICE-3** | FastAPI endpoints + 3 realistic drone patrol presets + custom frame/telemetry ingest (`backend/app/main.py`) | Live `uvicorn` smoke tests for `/api/simulate`, `/api/frames?q=truck`, `/api/alerts`, `/api/ask` | **Agent AI** |
| **SLICE-4** | Clean responsive Security Analyst Dashboard UI (Timeline, Alert Feed, Frame Search, Summary & Q&A chat) + public hosting config (`Dockerfile` / Vercel / Render) | Playwright smoke check on `1280px` & `375px`, zero console errors, interactive playback verified (`BR-6`) | **Agent AI** |
| **SLICE-5** | Technical Report draft (`REPORT.md` -> Drive Doc/PDF link with Mermaid diagrams, assumptions, prompts/AI usage) + 6-min voiceover script | All 8 report rubric bullets covered (`50%` weight across Innovation + Documentation) | **Agent AI** |
| **SLICE-6** | **Human Final Gates**: Approve live deployment URL, record 5–8 min own-voice video walkthrough using the prepared script, paste 3 links into `eval.lifeatflytbase.com` before `Dec 20 01:58 AM IST` | Deployed link accessible publicly + report shared publicly + voiced video submitted | **Abhishek Kumar** |
