# FlytBase Drone Security Analyst Console

Autonomous Drone Security Analyst built with **FastAPI**, **OpenCV (`cv2`)**, **LangGraph `StateGraph`**, **LangChain `@tool`s**, **SQLite `FTS5`**, and a **FlytBase-inspired anti-slop technical console** (`Lora` + `Geist` + `Geist Mono`, obsidian `#0D0D0D`, burnt orange `#D85A26`).

## Core Capabilities

- **Real OpenCV Computer Vision & MP4 Pipeline (`backend/app/vision.py`)**:
  - `POST /api/demo-video-ingest` — synthesizes a 5-frame drone patrol MP4 via `cv2.VideoWriter`, decodes it via `cv2.VideoCapture`, runs `absdiff` motion scoring + `Canny` contour bounding boxes + chromatic-priority HSV color detection, and indexes annotated JPEG frames.
  - `POST /api/ingest-video` & `POST /api/ingest-frame-image` — multipart upload endpoints for real `.mp4`/`.jpg`/`.png` files.
  - `GET /api/frames/{frame_id}/image` — serves OpenCV-annotated JPEG frames.
- **Multimodal Vision Adapter**: Supports **Gemini 2.5 Flash Vision** (`GEMINI_API_KEY`), **Hugging Face Inference API (`Salesforce/blip-image-captioning-large`)** (`HF_TOKEN`), and deterministic **OpenCV hybrid** captions offline.
- **LangGraph + LangChain Bounded Agent (`backend/app/agent.py`)**:
  - **Ingest Graph** (`5` nodes): `guard_node -> vision_node -> entity_memory_node -> safety_rules_node -> persist_index_node` with real `duration_ms` trace logs.
  - **Q&A Graph** (`3` nodes, capped at `max_steps <= 4`): invokes real LangChain `@tool`s (`search_frames_fts5`, `list_security_alerts`, `get_entity_daily_history`) and returns cited frame IDs + tool trace.
- **Sub-50ms SQLite `FTS5` Frame Index (`backend/app/index.py`)**: Natural-language stop-word tokenization + Porter stemming + UTC time-window filtering (`0.31–0.61 ms` observed).
- **Prompt-Injection Guard (`backend/app/guard.py`)**: Strips adversarial instructions, wraps captions in `<untrusted_frame_data>` XML delimiters, raises `PROMPT_INJECTION_ATTEMPT` alerts, and displays raw-vs-sanitized payloads in the `GUARD DIFF` tab.
- **Interactive Technical Console (`backend/static/`)**: Real OpenCV annotated feed beside a monochrome CAD perimeter map, 4-column telemetry strip, hairline alert feed, and 4-tab code inspector (`LANGGRAPH TRACE`, `OPENCV VISION JSON`, `TELEMETRY JSON`, `GUARD DIFF`).

## Quick Local Run

```bash
cd flytbase_assignment
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8099
```

Open `http://127.0.0.1:8099`. Optional environment variables (see `.env.example`): `GEMINI_API_KEY`, `HF_TOKEN`, `FLYTBASE_DB_PATH`.

## Verification

```bash
node --check backend/static/app.js
.venv/bin/pytest -q
.venv/bin/ruff check backend api tests
.venv/bin/mypy backend/app
```

Current status: **`18 passed`**, **`0` ruff errors**, **`0` mypy strict errors (`8` source files)**, **`0` console errors** across `1280x900` and `375x812` viewports.

## Deployment

- **Vercel**: `api/index.py` + `vercel.json` (`includeFiles: "backend/**"`) — run `npx vercel login && npx vercel --prod`.
- **Render**: `render.yaml` Blueprint.
- **Docker**: `Dockerfile`.

## Documentation & Submission Artifacts

- Technical report: `REPORT.md`
- 6-minute narration script: `docs/VOICEOVER-SCRIPT-6MIN.md`
- Verification & submission checklist: `docs/03-VERIFICATION-AND-SUBMISSION.md`
- Verified console screenshots: `docs/screenshots/01-midnight-dashboard.png` .. `04-mobile-responsive.png`
- Session transcript: `prompts/SESSION-TRANSCRIPT.md`

## My AI Usage

Built iteratively with Antigravity AI across TDD vertical slices (`SLICE-1..SLICE-5`), audited live against `https://flytbase.com/` for visual minimalism, hardened with real `OpenCV` + `LangGraph`/`LangChain` tests, and archived in `prompts/SESSION-TRANSCRIPT.md`.
