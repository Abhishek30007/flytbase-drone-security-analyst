"""Domain schemas for drone telemetry, video frames, entities, alerts, and queries (BR-1..BR-6)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AlertSeverity(StrEnum):
    """Severity levels for drone security and safety alerts."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class TelemetryEvent(BaseModel):
    """Validated drone telemetry packet paired with a captured video frame (BR-1)."""

    timestamp: datetime
    zone: str = Field(..., min_length=1, max_length=120)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    altitude_m: float = Field(..., ge=0.0, le=500.0)
    battery_pct: float = Field(..., ge=0.0, le=100.0)
    drone_id: str = Field(default="DRONE-01", min_length=1, max_length=64)
    speed_mps: float = Field(default=0.0, ge=0.0, le=60.0)
    heading_deg: float = Field(default=0.0, ge=0.0, le=360.0)

    @field_validator("zone", "drone_id")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank or whitespace.")
        return cleaned

    @field_validator("timestamp")
    @classmethod
    def _ensure_tz(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class VideoFrame(BaseModel):
    """Validated drone video frame metadata and caption description (BR-1)."""

    frame_id: str = Field(..., min_length=1, max_length=80)
    timestamp: datetime
    zone: str = Field(..., min_length=1, max_length=120)
    caption: str = Field(..., min_length=1, max_length=2000)
    video_id: str = Field(default="default-patrol", min_length=1, max_length=80)
    detected_objects: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.92, ge=0.0, le=1.0)
    image_url: str | None = Field(default=None, max_length=512)

    @field_validator("frame_id", "zone", "caption", "video_id")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank or whitespace.")
        return cleaned

    @field_validator("timestamp")
    @classmethod
    def _ensure_tz(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class NormalizedEntity(BaseModel):
    """Normalized object/actor extracted from a frame caption (BR-2)."""

    raw_text: str = Field(..., min_length=1, max_length=160)
    category: Literal["vehicle", "person", "animal", "drone", "package", "object"]
    canonical_name: str = Field(..., min_length=1, max_length=120)
    color: str | None = None
    make_model: str | None = None
    vehicle_type: str | None = None
    daily_sighting_count: int = Field(default=1, ge=1)


class IngestPayload(BaseModel):
    """Paired telemetry + video frame ingestion contract (BR-1)."""

    telemetry: TelemetryEvent
    frame: VideoFrame
    idempotency_key: str | None = Field(default=None, max_length=128)


class AlertEvent(BaseModel):
    """Security or safety alert emitted by the hybrid rule engine (BR-3)."""

    alert_id: str = Field(..., min_length=1, max_length=80)
    frame_id: str = Field(..., min_length=1, max_length=80)
    video_id: str = Field(..., min_length=1, max_length=80)
    timestamp: datetime
    zone: str = Field(..., min_length=1, max_length=120)
    severity: AlertSeverity
    rule_id: str = Field(..., min_length=1, max_length=80)
    title: str = Field(..., min_length=1, max_length=160)
    message: str = Field(..., min_length=1, max_length=600)
    recommendation: str = Field(..., min_length=1, max_length=600)
    entities: list[str] = Field(default_factory=list)
    acknowledged: bool = False


class GraphStepTrace(BaseModel):
    """Per-node execution trace entry emitted by LangGraph workflows."""

    node: str = Field(..., min_length=1, max_length=80)
    status: Literal["ok", "skipped", "fallback"] = "ok"
    duration_ms: float = Field(default=0.0, ge=0.0)
    detail: str = Field(default="", max_length=320)


class BoundingBox(BaseModel):
    """Detected foreground region returned by OpenCV contour analysis."""

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    w: int = Field(..., ge=1)
    h: int = Field(..., ge=1)
    label: str = Field(..., min_length=1, max_length=80)
    confidence: float = Field(..., ge=0.0, le=1.0)


class VisionMetrics(BaseModel):
    """Real OpenCV frame analysis metrics and caption provenance."""

    width: int = Field(..., ge=1)
    height: int = Field(..., ge=1)
    brightness_mean: float = Field(..., ge=0.0, le=255.0)
    lighting_mode: Literal["night-ir", "daylight"]
    motion_score_pct: float = Field(..., ge=0.0, le=100.0)
    dominant_hsv_color: str = Field(default="neutral", max_length=32)
    boxes: list[BoundingBox] = Field(default_factory=list)
    caption_source: Literal[
        "gemini-vision", "huggingface-blip", "opencv-hybrid", "telemetry-caption"
    ] = "opencv-hybrid"
    opencv_version: str = Field(default="", max_length=32)


class IndexedFrameRecord(BaseModel):
    """Hydrated frame + telemetry + alert record returned from SQLite FTS5 queries."""

    frame_id: str
    video_id: str
    drone_id: str
    timestamp: datetime
    zone: str
    lat: float
    lon: float
    altitude_m: float
    battery_pct: float
    raw_caption: str
    sanitized_caption: str
    entities: list[NormalizedEntity]
    alert_level: AlertSeverity
    contextual_notes: list[str] = Field(default_factory=list)
    has_image: bool = False
    image_url: str | None = None
    vision_metrics: VisionMetrics | None = None
    graph_trace: list[GraphStepTrace] = Field(default_factory=list)


class SearchResult(BaseModel):
    """Response wrapper for sub-50ms FTS5 frame search (BR-4)."""

    query: str | None = None
    total: int
    query_ms: float
    frames: list[IndexedFrameRecord]


class IngestResult(BaseModel):
    """Result of ingesting and analyzing a single telemetry + frame event."""

    frame: IndexedFrameRecord
    alerts: list[AlertEvent]
    contextual_notes: list[str]
    injection_detected: bool = False
    deduplicated: bool = False


class AnalystSummaryResponse(BaseModel):
    """One-sentence executive video summary and supporting metrics (BR-6)."""

    video_id: str
    executive_summary: str
    total_frames: int
    total_alerts: int
    highest_severity: AlertSeverity
    unique_entities: list[str]
    mode: Literal["deterministic", "gemini-hybrid"]
    steps_used: int
    recommendations: list[str]
    orchestrator: str = "langgraph"
    graph_trace: list[GraphStepTrace] = Field(default_factory=list)


class AnalystQuestionRequest(BaseModel):
    """Follow-up Q&A request scoped to indexed patrol context (BR-5, BR-6)."""

    question: str = Field(..., min_length=1, max_length=500)
    video_id: str | None = Field(default=None, max_length=80)
    max_steps: int = Field(default=4, ge=1, le=8)

    @field_validator("question")
    @classmethod
    def _strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be empty.")
        return cleaned


class AnalystAnswerResponse(BaseModel):
    """Grounded Q&A answer with citations, step trace, and loop bounds (BR-5, BR-6)."""

    question: str
    answer: str
    cited_frame_ids: list[str]
    steps_used: int
    max_steps: int
    mode: Literal["deterministic", "gemini-hybrid"]
    query_ms: float
    orchestrator: str = "langgraph"
    tool_calls: list[str] = Field(default_factory=list)
    graph_trace: list[GraphStepTrace] = Field(default_factory=list)


class SimulateRequest(BaseModel):
    """Request to run one of the built-in drone patrol presets."""

    scenario_id: str = Field(..., min_length=1, max_length=80)
    reset_existing: bool = True
