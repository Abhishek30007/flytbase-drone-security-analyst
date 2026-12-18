# FlytBase Agentic AI — Drone Security Analyst

An agentic drone security operations platform that ingests paired drone telemetry and video frame captions, normalizes entities across patrols, evaluates deterministic perimeter safety rules, indexes frames in **SQLite FTS5** for sub-50ms search, and provides a bounded hybrid Security Analyst Agent for 1-sentence executive summaries and grounded follow-up Q&A.

---

## Core Capabilities (`BR-1`..`BR-7`)

- **Strict Telemetry & Frame Validation (`BR-1`)**: Pydantic v2 validation for `timestamp`, `zone`, `lat`/`lon`, `altitude_m`, `battery_pct`, and `frame` captions.
- **Entity Normalization & Daily Repeat Context (`BR-2`)**: Normalizes vehicles (e.g., `"blue Ford F-150"` -> `"blue Ford F150"`), people, and notable objects, tracking repeat entries across the day (`"Blue Ford F150 entered twice today"`).
- **Deterministic Safety & Perimeter Alert Engine (`BR-3`)**: Fires zero-hallucination alerts with actionable recommendations for midnight loitering (`00:00–05:00`, e.g. `"Person loitering at main gate, 00:01."`), restricted zone breaches (`Restricted Vault`, `Substation`), repeat vehicle entries, low drone battery (`<=20%`), and altitude anomalies.
- **Sub-50ms SQLite FTS5 Frame Index (`BR-4`)**: Porter-stemmed full-text + B-tree indexed frame search supporting natural queries (`"show all truck events"`) and time-window/zone/severity filters in `<1ms` locally.
- **Prompt-Injection Defense & Bounded Agent Loop (`BR-5`)**: Neutralizes adversarial instructions in untrusted captions (`guard.py`), isolates captions in `<untrusted_frame_data>` delimiters, enforces `max_steps` bounds, and runs seamlessly offline or with optional `GEMINI_API_KEY`.
- **Responsive SOC Web Dashboard (`BR-6`)**: Served directly at `/` with interactive SVG sector map, live timeline playback, custom ingest + prompt-injection test form, alert feed, FTS5 search, 1-sentence executive summary, and grounded Q&A.

---

## Quickstart (Local Development)

```bash
# 1. Create and activate Python 3.11 virtual environment
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt

# 2. Run test suite, linter, and strict type checks
.venv/bin/pytest -v
.venv/bin/ruff check backend api tests
.venv/bin/mypy backend/app

# 3. Start the live dashboard + API server
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --port 8000
```

Open **http://127.0.0.1:8000** in your browser.  
*(Optional)* Copy `.env.example` to `.env` and set `GEMINI_API_KEY` to enable Gemini-hybrid phrasing alongside deterministic rules.

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Security Analyst Web Dashboard UI |
| `GET` | `/api/health` | Service status, active inference mode, indexed frame count |
| `GET` | `/api/scenarios` | List the 3 built-in drone patrol presets |
| `POST` | `/api/simulate` | Load & analyze a preset (`day_delivery_garage`, `midnight_perimeter_intrusion`, `emergency_multi_zone`) |
| `POST` | `/api/ingest` | Ingest and evaluate a custom paired telemetry + frame payload |
| `GET` | `/api/frames` | Sub-50ms FTS5 search (`q`, `zone`, `alert_level`, `start_time`, `end_time`, `video_id`) |
| `GET` | `/api/alerts` | List persisted security/safety alerts with recommendations |
| `GET` | `/api/summary` | 1-sentence executive video summary + recommendations |
| `POST` | `/api/ask` | Bounded follow-up Q&A (`question`, `max_steps`) with frame citations |

---

## 1-Click Cloud Deployment (Live Public URL)

- **Vercel (`vercel.json` + `api/index.py`)**:
  ```bash
  npx vercel --prod
  ```
- **Render (`render.yaml`)**: Push repo to GitHub and connect as a Render Blueprint or Python Web Service (`PYTHONPATH=backend uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
- **Docker (`Dockerfile`)**:
  ```bash
  docker build -t flytbase-analyst .
  docker run -p 8000:8000 flytbase-analyst
  ```

---

## My AI Usage

- **Workflow & Tooling**: Built iteratively using **Red -> Green -> Refactor** Test-Driven Development across 4 vertical slices (`SLICE-1` through `SLICE-4`), with Antigravity AI assisting on schema scaffolding, FTS5 query tuning, responsive SVG/CSS dashboard construction, and documentation synthesis.
- **Human Verification & Overrides**: Every business rule (`BR-1..BR-7`), prompt-injection delimiter boundary, and FTS5 query behavior was verified against automated `pytest` tests (`13/13` passing), `ruff`, `mypy --strict`, and live `uvicorn` HTTP smoke tests. All AI-assisted commits carry `Co-authored-by:` trailers, and key design prompts/revisions are archived in `prompts/SESSION-TRANSCRIPT.md`.
