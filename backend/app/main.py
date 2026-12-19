"""FastAPI application serving the Drone Security Analyst API and Web Dashboard."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from app.agent import SecurityAnalystAgent
from app.index import FrameIndex
from app.models import (
    AlertSeverity,
    AnalystAnswerResponse,
    AnalystQuestionRequest,
    AnalystSummaryResponse,
    IngestPayload,
    IngestResult,
    SearchResult,
    SimulateRequest,
    TelemetryEvent,
    VideoFrame,
)
from app.scenarios import SCENARIOS
from app.vision import (
    active_vlm_provider,
    extract_video_keyframes_cv2,
    generate_demo_patrol_mp4,
    get_opencv_version,
)

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_STATIC_DIR = _BACKEND_DIR / "static"


def _resolve_db_path(explicit_path: str | None = None) -> str:
    if explicit_path:
        return explicit_path
    env_path = os.getenv("FLYTBASE_DB_PATH", "").strip()
    if env_path:
        return env_path
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return "/tmp/flytbase_security.db"
    return str(_BACKEND_DIR.parent / "data" / "security_analyst.db")


def create_app(db_path: str | None = None, auto_seed: bool = False) -> FastAPI:
    """Create and wire FastAPI with SQLite FTS5, OpenCV pipeline, and LangGraph Agent."""
    resolved_db = _resolve_db_path(db_path)
    index = FrameIndex(resolved_db)
    agent = SecurityAnalystAgent(index=index)

    application = FastAPI(
        title="FlytBase Drone Security Analyst",
        version="2.0.0",
        description=(
            "LangGraph + OpenCV + SQLite FTS5 Drone Security Analyst with multimodal "
            "frame ingestion, deterministic perimeter alerts, and bounded tool-calling Q&A."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if _STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    def _run_scenario(scenario_id: str, reset_existing: bool = True) -> dict[str, object]:
        scenario = SCENARIOS.get(scenario_id)
        if scenario is None:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown scenario '{scenario_id}'.",
            )
        if reset_existing:
            index.clear()

        ingested = [agent.ingest(event) for event in scenario.events]
        all_alerts = [a for res in ingested for a in res.alerts]
        summary = agent.generate_summary(video_id=scenario.video_id)
        search_res = index.search_frames(video_id=scenario.video_id, limit=250)
        return {
            "scenario_id": scenario.scenario_id,
            "title": scenario.title,
            "video_id": scenario.video_id,
            "frames_ingested": len(ingested),
            "alerts_triggered": len(all_alerts),
            "query_ms": search_res.query_ms,
            "frames": [f.model_dump() for f in search_res.frames],
            "alerts": [a.model_dump() for a in index.list_alerts(video_id=scenario.video_id)],
            "summary": summary.model_dump(),
        }

    def _run_demo_mp4() -> dict[str, object]:
        mp4_bytes, scenes = generate_demo_patrol_mp4()
        keyframes = extract_video_keyframes_cv2(mp4_bytes, max_frames=len(scenes))
        index.clear()

        video_id = "opencv-mp4-demo"
        prev_bytes: bytes | None = None
        results: list[IngestResult] = []
        for idx, ((_offset_sec, frame_jpeg), sc) in enumerate(
            zip(keyframes, scenes, strict=False), start=1
        ):
            hh = int(str(sc["hour"]))
            mm = int(str(sc["minute"]))
            ts = datetime(2026, 12, 19, hh, mm, 0, tzinfo=UTC)
            payload = IngestPayload(
                telemetry=TelemetryEvent(
                    timestamp=ts,
                    zone=str(sc["zone"]),
                    lat=37.4218 + idx * 0.0002,
                    lon=-122.0842 + idx * 0.0001,
                    altitude_m=float(str(sc["altitude_m"])),
                    battery_pct=float(str(sc["battery_pct"])),
                    drone_id="DRONE-CV-MP4",
                ),
                frame=VideoFrame(
                    frame_id=str(sc["frame_id"]),
                    timestamp=ts,
                    zone=str(sc["zone"]),
                    caption=str(sc["caption"]),
                    video_id=video_id,
                ),
            )
            results.append(
                agent.ingest(payload, image_bytes=frame_jpeg, prev_image_bytes=prev_bytes)
            )
            prev_bytes = frame_jpeg

        summary = agent.generate_summary(video_id=video_id)
        search_res = index.search_frames(video_id=video_id, limit=250)
        return {
            "video_id": video_id,
            "mp4_bytes": len(mp4_bytes),
            "frames_extracted": len(keyframes),
            "frames_ingested": len(results),
            "alerts_triggered": sum(len(r.alerts) for r in results),
            "opencv_version": get_opencv_version(),
            "orchestrator": "langgraph",
            "query_ms": search_res.query_ms,
            "frames": [f.model_dump() for f in search_res.frames],
            "alerts": [a.model_dump() for a in index.list_alerts(video_id=video_id)],
            "summary": summary.model_dump(),
        }

    def _ensure_stream_loaded(video_id: str | None) -> None:
        if not video_id:
            return
        if index.search_frames(video_id=video_id, limit=1).total > 0:
            return
        if video_id == "opencv-mp4-demo":
            _run_demo_mp4()
            return
        for sc in SCENARIOS.values():
            if sc.video_id == video_id:
                _run_scenario(sc.scenario_id, reset_existing=True)
                return

    # Re-seed if DB is empty OR if older pre-OpenCV rows lack rendered frame images.
    if auto_seed:
        existing = index.search_frames(limit=10)
        if existing.total == 0 or not any(f.has_image for f in existing.frames):
            _run_scenario("midnight_perimeter_intrusion", reset_existing=True)

    @application.get("/", response_class=HTMLResponse)
    def serve_dashboard() -> HTMLResponse:
        """Serve the FlytBase-inspired technical console HTML shell."""
        index_html = _STATIC_DIR / "index.html"
        if index_html.exists():
            return HTMLResponse(index_html.read_text(encoding="utf-8"))
        return HTMLResponse(
            "<html><body><h1>FlytBase Drone Security Analyst API</h1>"
            "<p>Dashboard static bundle pending. API docs at <a href='/docs'>/docs</a>.</p>"
            "</body></html>"
        )

    @application.get("/api/health")
    def health() -> dict[str, object]:
        """Return runtime status, orchestrator, OpenCV version, and active VLM provider."""
        total_frames = index.search_frames(limit=1000).total
        return {
            "status": "ok",
            "service": "flytbase-drone-security-analyst",
            "mode": "gemini-hybrid" if agent.gemini_api_key else "deterministic",
            "orchestrator": "langgraph",
            "vision_engine": "opencv",
            "opencv_version": get_opencv_version(),
            "vlm_provider": active_vlm_provider(),
            "fts5": True,
            "indexed_frames": total_frames,
        }

    @application.get("/api/scenarios")
    def list_scenarios() -> dict[str, object]:
        """List built-in multi-zone drone patrol scenarios and highlights."""
        return {
            "scenarios": [
                {
                    "scenario_id": sc.scenario_id,
                    "title": sc.title,
                    "description": sc.description,
                    "video_id": sc.video_id,
                    "frame_count": len(sc.events),
                    "highlights": list(sc.highlights),
                }
                for sc in SCENARIOS.values()
            ]
        }

    @application.post("/api/simulate")
    def simulate_patrol(request: SimulateRequest) -> dict[str, object]:
        """Run a built-in patrol scenario through the LangGraph ingest pipeline."""
        return _run_scenario(request.scenario_id, reset_existing=request.reset_existing)

    @application.post("/api/reset")
    def reset_store() -> dict[str, str]:
        """Clear all indexed frames, JPEG blobs, alerts, and entity sightings."""
        index.clear()
        return {"status": "cleared"}

    @application.post("/api/ingest", response_model=IngestResult)
    def ingest_frame(payload: IngestPayload) -> IngestResult:
        """Ingest and analyze a single paired telemetry and frame caption payload."""
        return agent.ingest(payload)

    @application.get("/api/frames/{frame_id}/image")
    def get_frame_image(
        frame_id: str,
        video_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """Return the OpenCV-annotated JPEG image for a stored frame ID."""
        img_bytes = index.get_frame_image(frame_id)
        if img_bytes is None:
            inferred_video = video_id
            if not inferred_video:
                if frame_id.startswith("cv2-mp4-"):
                    inferred_video = "opencv-mp4-demo"
                elif frame_id.startswith("day-"):
                    inferred_video = "day-delivery-garage"
                elif frame_id.startswith("night-"):
                    inferred_video = "midnight-perimeter-intrusion"
                elif frame_id.startswith("emg-"):
                    inferred_video = "emergency-multi-zone"
            _ensure_stream_loaded(inferred_video)
            img_bytes = index.get_frame_image(frame_id)
        if img_bytes is None:
            raise HTTPException(status_code=404, detail=f"No image stored for '{frame_id}'.")
        return Response(content=img_bytes, media_type="image/jpeg")

    @application.post("/api/ingest-frame-image", response_model=IngestResult)
    async def ingest_frame_image(
        file: Annotated[UploadFile, File(...)],
        zone: Annotated[str, Form()] = "Main Gate",
        drone_id: Annotated[str, Form()] = "DRONE-CV-01",
        altitude_m: Annotated[float, Form()] = 24.0,
        battery_pct: Annotated[float, Form()] = 78.0,
        timestamp: Annotated[str | None, Form()] = None,
        caption: Annotated[str | None, Form()] = None,
        video_id: Annotated[str, Form()] = "uploaded-image-stream",
    ) -> IngestResult:
        """Analyze an uploaded JPEG or PNG frame via OpenCV, optional VLM, and LangGraph."""
        image_bytes = await file.read()
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
        ts = (
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if timestamp and timestamp.strip()
            else datetime.now(UTC)
        )
        frame_id = f"img-{int(ts.timestamp())}-{abs(hash(file.filename or 'frame')) % 1000}"
        payload = IngestPayload(
            telemetry=TelemetryEvent(
                timestamp=ts,
                zone=zone,
                lat=37.4220,
                lon=-122.0840,
                altitude_m=altitude_m,
                battery_pct=battery_pct,
                drone_id=drone_id,
            ),
            frame=VideoFrame(
                frame_id=frame_id,
                timestamp=ts,
                zone=zone,
                caption=(caption or "").strip() or "Uploaded OpenCV frame pending analysis",
                video_id=video_id,
            ),
        )
        try:
            return agent.ingest(payload, image_bytes=image_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/ingest-video")
    async def ingest_video(
        file: Annotated[UploadFile, File(...)],
        zone: Annotated[str, Form()] = "Main Gate",
        drone_id: Annotated[str, Form()] = "DRONE-VIDEO-01",
        max_frames: Annotated[int, Form(ge=1, le=12)] = 6,
        reset_existing: Annotated[bool, Form()] = True,
        video_id: Annotated[str, Form()] = "uploaded-mp4-patrol",
    ) -> dict[str, object]:
        """Extract keyframes from an uploaded video via cv2.VideoCapture and ingest them."""
        video_bytes = await file.read()
        if not video_bytes:
            raise HTTPException(status_code=400, detail="Uploaded video file is empty.")
        try:
            keyframes = extract_video_keyframes_cv2(video_bytes, max_frames=max_frames)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if reset_existing:
            index.clear()

        base_ts = datetime(2026, 12, 19, 0, 1, 0, tzinfo=UTC)
        prev_bytes: bytes | None = None
        results: list[IngestResult] = []
        for idx, (offset_sec, frame_jpeg) in enumerate(keyframes, start=1):
            ts = base_ts + timedelta(seconds=offset_sec)
            payload = IngestPayload(
                telemetry=TelemetryEvent(
                    timestamp=ts,
                    zone=zone,
                    lat=37.4218 + idx * 0.0002,
                    lon=-122.0841 + idx * 0.0002,
                    altitude_m=24.0,
                    battery_pct=max(12.0, 92.0 - idx * 8.0),
                    drone_id=drone_id,
                ),
                frame=VideoFrame(
                    frame_id=f"vid-f{idx:02d}",
                    timestamp=ts,
                    zone=zone,
                    caption=f"Uploaded OpenCV frame {idx} at {offset_sec:.1f}s",
                    video_id=video_id,
                ),
            )
            results.append(
                agent.ingest(payload, image_bytes=frame_jpeg, prev_image_bytes=prev_bytes)
            )
            prev_bytes = frame_jpeg

        summary = agent.generate_summary(video_id=video_id)
        return {
            "video_id": video_id,
            "filename": file.filename or "upload.mp4",
            "video_bytes": len(video_bytes),
            "frames_ingested": len(results),
            "alerts_triggered": sum(len(r.alerts) for r in results),
            "opencv_version": get_opencv_version(),
            "summary": summary.model_dump(),
        }

    @application.post("/api/demo-video-ingest")
    def demo_video_ingest() -> dict[str, object]:
        """Build an MP4 via cv2.VideoWriter, decode via VideoCapture, and run LangGraph."""
        return _run_demo_mp4()

    @application.get("/api/frames", response_model=SearchResult)
    def query_frames(
        q: Annotated[str | None, Query(description="Object or text search query")] = None,
        zone: Annotated[str | None, Query(description="Filter by patrol zone")] = None,
        alert_level: Annotated[
            AlertSeverity | None, Query(description="Filter alert level")
        ] = None,
        start_time: Annotated[datetime | None, Query(description="ISO start timestamp")] = None,
        end_time: Annotated[datetime | None, Query(description="ISO end timestamp")] = None,
        video_id: Annotated[str | None, Query(description="Filter by patrol video_id")] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> SearchResult:
        """Query indexed frames by FTS5 keywords, zone, severity, or UTC time window."""
        _ensure_stream_loaded(video_id)
        return index.search_frames(
            q=q,
            zone=zone,
            alert_level=alert_level,
            start_time=start_time,
            end_time=end_time,
            video_id=video_id,
            limit=limit,
        )

    @application.get("/api/alerts")
    def list_alerts(
        severity: Annotated[AlertSeverity | None, Query()] = None,
        video_id: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> dict[str, object]:
        """List stored security and safety alerts ordered chronologically."""
        _ensure_stream_loaded(video_id)
        alerts = index.list_alerts(severity=severity, video_id=video_id, limit=limit)
        return {"total": len(alerts), "alerts": [a.model_dump() for a in alerts]}

    @application.get("/api/summary", response_model=AnalystSummaryResponse)
    def get_summary(
        video_id: Annotated[str | None, Query()] = None,
        max_steps: Annotated[int, Query(ge=1, le=8)] = 4,
    ) -> AnalystSummaryResponse:
        """Generate a bounded one-sentence executive summary for the active patrol."""
        _ensure_stream_loaded(video_id)
        return agent.generate_summary(video_id=video_id, max_steps=max_steps)

    @application.post("/api/ask", response_model=AnalystAnswerResponse)
    def ask_analyst(request: AnalystQuestionRequest) -> AnalystAnswerResponse:
        """Answer a follow-up question using bounded LangGraph tool-calling retrieval."""
        _ensure_stream_loaded(request.video_id)
        return agent.answer_question(
            question=request.question,
            video_id=request.video_id,
            max_steps=request.max_steps,
        )

    return application


app = create_app(auto_seed=True)
