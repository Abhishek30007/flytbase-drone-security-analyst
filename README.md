# FlytBase Drone Security Analyst

[![CI](https://github.com/Abhishek30007/flytbase-drone-security-analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/Abhishek30007/flytbase-drone-security-analyst/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-d85a26.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab.svg)](pyproject.toml)

Autonomous drone security analyst that processes telemetry and video streams using OpenCV, LangGraph, LangChain tools, FastAPI, and SQLite FTS5.

## Features

- **OpenCV video and frame pipeline:** Decodes uploaded MP4 clips via `cv2.VideoCapture`, synthesizes a 5-frame MP4 patrol demo via `cv2.VideoWriter`, calculates `absdiff` motion scores, filters `Canny` contours, detects dominant chromatic HSV colors, and serves annotated JPEG frames.
- **Multimodal caption adapter:** Uses Gemini 2.5 Flash Vision when `GEMINI_API_KEY` is set or Hugging Face `Salesforce/blip-image-captioning-large` when `HF_TOKEN` is set. Falls back to OpenCV hybrid captions offline.
- **LangGraph orchestration and LangChain tools:** Runs a 5-node ingest graph (`guard_node`, `vision_node`, `entity_memory_node`, `safety_rules_node`, `persist_index_node`) and a bounded 3-node Q&A graph (`max_steps <= 4`) calling `search_frames_fts5`, `list_security_alerts`, and `get_entity_daily_history`.
- **Sub-50 ms SQLite FTS5 frame search:** Strips natural-language stop words, applies Porter stemming, and supports UTC time-window filtering. Measured query latency is `0.31 ms` to `0.61 ms`.
- **Prompt-injection guard:** Removes adversarial instructions from untrusted captions, wraps frame text inside `<untrusted_frame_data>` tags, emits `PROMPT_INJECTION_ATTEMPT` alerts, and displays raw-to-sanitized diffs in the **GUARD DIFF** tab.
- **Technical web console:** Pairs the OpenCV camera feed with a monochrome CAD sector map, hairline alert feed, and a 4-tab inspector (**LANGGRAPH TRACE**, **OPENCV VISION JSON**, **TELEMETRY JSON**, **GUARD DIFF**).

## Repository layout

```text
.
├── api/index.py                 # Vercel serverless ASGI entrypoint
├── backend/
│   ├── README.md                # Module reference
│   ├── app/                     # FastAPI, OpenCV, LangGraph, SQLite FTS5
│   └── static/                  # HTML, CSS, and JavaScript console
├── docs/
│   ├── 01-REQUIREMENTS-AND-ASSUMPTIONS.md
│   ├── 02-ARCHITECTURE-AND-LLD.md
│   ├── 03-VERIFICATION-AND-SUBMISSION.md
│   ├── VOICEOVER-SCRIPT-6MIN.md
│   └── screenshots/             # Verified desktop and mobile captures
├── prompts/SESSION-TRANSCRIPT.md
├── tests/
│   ├── README.md                # Business rule traceability matrix
│   └── test_slice*.py           # 18 automated tests
├── .github/workflows/ci.yml     # Lint, mypy, JS, docstring, and pytest CI
├── Dockerfile
├── render.yaml
└── vercel.json
```

## Run locally

1. Create a virtual environment and install dependencies.
   ```bash
   uv venv .venv
   uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
   ```
2. Start the server.
   ```bash
   .venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8099
   ```
3. Open `http://127.0.0.1:8099`.

Optional environment variables are documented in `.env.example` (`GEMINI_API_KEY`, `GEMINI_MODEL`, `HF_TOKEN`, `FLYTBASE_DB_PATH`). Without API keys, every workflow runs deterministically offline.

## REST API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Serve the web console. |
| `GET` | `/api/health` | Report status, orchestrator, OpenCV version, and VLM provider. |
| `GET` | `/api/scenarios` | List built-in patrol scenarios. |
| `POST` | `/api/simulate` | Run a built-in patrol scenario through LangGraph. |
| `POST` | `/api/demo-video-ingest` | Synthesize a 5-frame MP4 via OpenCV, decode it, and ingest frames. |
| `POST` | `/api/ingest` | Ingest a single paired telemetry and frame JSON payload. |
| `POST` | `/api/ingest-frame-image` | Upload a JPEG or PNG frame for OpenCV and optional VLM analysis. |
| `POST` | `/api/ingest-video` | Upload an MP4 video for `cv2.VideoCapture` keyframe extraction. |
| `GET` | `/api/frames` | Query indexed frames by FTS5 text, zone, severity, or UTC range. |
| `GET` | `/api/frames/{frame_id}/image` | Serve the OpenCV-annotated JPEG for a frame. |
| `GET` | `/api/alerts` | List security and safety alerts chronologically. |
| `GET` | `/api/summary` | Return a bounded one-sentence executive patrol summary. |
| `POST` | `/api/ask` | Run the bounded LangGraph tool-calling Q&A workflow. |
| `POST` | `/api/reset` | Clear indexed frames, images, alerts, and entity counts. |

Interactive Swagger documentation is served at `/docs`.

## Verify changes

```bash
node --check backend/static/app.js
.venv/bin/ruff format --check backend api tests
.venv/bin/ruff check backend api tests
.venv/bin/mypy backend/app
.venv/bin/pytest -v
```

## Deploy

- **Vercel:** `api/index.py` and `vercel.json` include `backend/**` static assets. Run `npx vercel login` and `npx vercel --prod`.
- **Render:** Connect this repository using `render.yaml`.
- **Docker:** Build and run `Dockerfile`. It installs `libglib2.0-0` for `opencv-python-headless`.

## Documentation

- Technical report: `REPORT.md`
- 6-minute narration script: `docs/VOICEOVER-SCRIPT-6MIN.md`
- Verification and submission log: `docs/03-VERIFICATION-AND-SUBMISSION.md`
- Contribution guide: `CONTRIBUTING.md`
- Security policy: `SECURITY.md`

## My AI usage

I built this project iteratively with Antigravity AI across five test-first vertical slices. I directed the OpenCV video pipeline, LangGraph workflow graph, LangChain tool definitions, prompt-injection guard, and FlytBase-inspired console redesign. The unedited session trace (credentials and local paths redacted) is stored in `prompts/SESSION-TRANSCRIPT.md`.

## License

MIT. See [LICENSE](LICENSE).
