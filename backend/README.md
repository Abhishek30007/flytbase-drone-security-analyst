# Backend reference

This directory contains the FastAPI service, OpenCV vision pipeline, LangGraph agent, SQLite FTS5 index, and static technical console.

## Python modules (`backend/app/`)

| File | Responsibility | Key public symbols |
| --- | --- | --- |
| `models.py` | Pydantic v2 contracts for telemetry, frames, alerts, OpenCV metrics, and graph traces. | `AlertSeverity`, `TelemetryEvent`, `VideoFrame`, `IngestPayload`, `VisionMetrics`, `GraphStepTrace`, `IndexedFrameRecord` |
| `guard.py` | Untrusted caption sanitizer and XML prompt-boundary escaping. | `SanitizationResult`, `sanitize_caption`, `delimit_for_llm` |
| `vision.py` | OpenCV frame rendering, `absdiff` motion scoring, `Canny` contours, chromatic HSV color classification, MP4 keyframe extraction, and VLM adapters. | `analyze_frame_cv2`, `extract_video_keyframes_cv2`, `generate_demo_patrol_mp4`, `render_synthetic_drone_frame`, `describe_frame_vlm` |
| `index.py` | Thread-safe SQLite FTS5 store, daily entity sighting counts, JPEG blob storage, and additive schema migrations. | `extract_search_tokens`, `FrameIndex` |
| `agent.py` | Entity normalizer, deterministic safety rules, 5-node LangGraph ingest graph, and bounded 3-node Q&A graph with 3 LangChain `@tool` functions. | `normalize_entities`, `SecurityAnalystAgent` |
| `scenarios.py` | Built-in multi-zone drone patrol presets (`day_delivery_garage`, `midnight_perimeter_intrusion`, `emergency_multi_zone`). | `PatrolScenario`, `SCENARIOS` |
| `main.py` | FastAPI app factory, CORS, static mount, and 13 REST endpoints plus HTML root route. | `create_app`, `app` |

## Static frontend (`backend/static/`)

| File | Responsibility |
| --- | --- |
| `index.html` | Semantic layout with visible form labels, OpenCV media feed, monochrome CAD map, 4-tab inspector, and inline drawers. |
| `styles.css` | Matte obsidian (`#0D0D0D` / `#141414`) and burnt-orange (`#D85A26`) design tokens with responsive breakpoints at `1120px` and `720px`. |
| `app.js` | API client, frame playback controller, SVG reticle sync, syntax-tinted JSON inspector, and multipart upload handlers. |
