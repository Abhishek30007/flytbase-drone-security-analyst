"""FastAPI application serving the Drone Security Analyst API and Web Dashboard."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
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
)
from app.scenarios import SCENARIOS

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
    """Create and wire the FastAPI app with SQLite FTS5 index and Analyst Agent."""
    resolved_db = _resolve_db_path(db_path)
    index = FrameIndex(resolved_db)
    agent = SecurityAnalystAgent(index=index)

    application = FastAPI(
        title="FlytBase Drone Security Analyst",
        version="1.0.0",
        description=(
            "Agentic Drone Security Analyst indexing telemetry + video captions in SQLite FTS5 "
            "with deterministic perimeter alerts and bounded Q&A."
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
        return {
            "scenario_id": scenario.scenario_id,
            "title": scenario.title,
            "video_id": scenario.video_id,
            "frames_ingested": len(ingested),
            "alerts_triggered": len(all_alerts),
            "summary": summary.model_dump(),
        }

    if auto_seed and index.search_frames(limit=1).total == 0:
        _run_scenario("midnight_perimeter_intrusion", reset_existing=True)

    @application.get("/", response_class=HTMLResponse)
    def serve_dashboard() -> HTMLResponse:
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
        total_frames = index.search_frames(limit=1000).total
        return {
            "status": "ok",
            "service": "flytbase-drone-security-analyst",
            "mode": "gemini-hybrid" if agent.gemini_api_key else "deterministic",
            "indexed_frames": total_frames,
        }

    @application.get("/api/scenarios")
    def list_scenarios() -> dict[str, object]:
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
        return _run_scenario(request.scenario_id, reset_existing=request.reset_existing)

    @application.post("/api/reset")
    def reset_store() -> dict[str, str]:
        index.clear()
        return {"status": "cleared"}

    @application.post("/api/ingest", response_model=IngestResult)
    def ingest_frame(payload: IngestPayload) -> IngestResult:
        return agent.ingest(payload)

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
        alerts = index.list_alerts(severity=severity, video_id=video_id, limit=limit)
        return {"total": len(alerts), "alerts": [a.model_dump() for a in alerts]}

    @application.get("/api/summary", response_model=AnalystSummaryResponse)
    def get_summary(
        video_id: Annotated[str | None, Query()] = None,
        max_steps: Annotated[int, Query(ge=1, le=8)] = 4,
    ) -> AnalystSummaryResponse:
        return agent.generate_summary(video_id=video_id, max_steps=max_steps)

    @application.post("/api/ask", response_model=AnalystAnswerResponse)
    def ask_analyst(request: AnalystQuestionRequest) -> AnalystAnswerResponse:
        return agent.answer_question(
            question=request.question,
            video_id=request.video_id,
            max_steps=request.max_steps,
        )

    return application


app = create_app(auto_seed=True)
