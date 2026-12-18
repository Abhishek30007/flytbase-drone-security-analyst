"""SLICE-1 tests: Pydantic domain schemas (BR-1) and SQLite FTS5 frame index (BR-4)."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.index import FrameIndex
from app.models import (
    AlertEvent,
    AlertSeverity,
    IngestPayload,
    NormalizedEntity,
    TelemetryEvent,
    VideoFrame,
)


def test_br1_telemetry_and_frame_schema_validation() -> None:
    """BR-1: Valid telemetry and frame payloads pass strict Pydantic validation."""
    telemetry = TelemetryEvent(
        timestamp=datetime(2026, 12, 19, 10, 15, 0, tzinfo=timezone.utc),
        zone="Main Gate",
        lat=37.421999,
        lon=-122.084057,
        altitude_m=24.5,
        battery_pct=82.0,
        drone_id="DRONE-ALPHA-1",
    )
    frame = VideoFrame(
        frame_id="frame-001",
        timestamp=telemetry.timestamp,
        zone="Main Gate",
        caption="Frame 1: blue Ford F150 truck parked at main gate",
        video_id="patrol-day-01",
    )
    payload = IngestPayload(telemetry=telemetry, frame=frame)
    assert payload.telemetry.zone == "Main Gate"
    assert payload.frame.frame_id == "frame-001"


def test_br1_invalid_telemetry_rejected() -> None:
    """BR-1: Out-of-bounds coordinates, battery, or empty captions raise ValidationError."""
    with pytest.raises(ValidationError):
        TelemetryEvent(
            timestamp=datetime(2026, 12, 19, 10, 15, 0, tzinfo=timezone.utc),
            zone="Main Gate",
            lat=99.5,  # invalid latitude > 90
            lon=-122.0,
            altitude_m=20.0,
            battery_pct=80.0,
        )

    with pytest.raises(ValidationError):
        TelemetryEvent(
            timestamp=datetime(2026, 12, 19, 10, 15, 0, tzinfo=timezone.utc),
            zone="Main Gate",
            lat=37.4,
            lon=-122.0,
            altitude_m=20.0,
            battery_pct=150.0,  # invalid > 100
        )

    with pytest.raises(ValidationError):
        VideoFrame(
            frame_id="frame-002",
            timestamp=datetime(2026, 12, 19, 10, 15, 0, tzinfo=timezone.utc),
            zone="",
            caption="   ",
        )


def test_br4_fts5_index_stores_and_queries_truck_events_under_50ms() -> None:
    """BR-4: Indexing frames in SQLite FTS5 answers object & time-window queries in <50ms."""
    index = FrameIndex(":memory:")

    samples = [
        (
            "frame-001",
            "2026-12-19T08:30:00Z",
            "Main Gate",
            "Frame 1: blue Ford F150 truck entering main gate",
            [
                NormalizedEntity(
                    raw_text="blue Ford F150 truck",
                    category="vehicle",
                    canonical_name="blue Ford F150",
                    color="blue",
                    make_model="Ford F150",
                    vehicle_type="truck",
                )
            ],
            AlertSeverity.LOW,
        ),
        (
            "frame-002",
            "2026-12-19T09:15:00Z",
            "East Courtyard",
            "Frame 2: maintenance worker inspecting solar array",
            [
                NormalizedEntity(
                    raw_text="maintenance worker",
                    category="person",
                    canonical_name="person",
                )
            ],
            AlertSeverity.LOW,
        ),
        (
            "frame-003",
            "2026-12-19T14:20:00Z",
            "Loading Dock",
            "Frame 3: white delivery box truck unloading cargo",
            [
                NormalizedEntity(
                    raw_text="white delivery box truck",
                    category="vehicle",
                    canonical_name="white box truck",
                    color="white",
                    vehicle_type="truck",
                )
            ],
            AlertSeverity.MEDIUM,
        ),
    ]

    for fid, ts_str, zone, caption, entities, level in samples:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        telemetry = TelemetryEvent(
            timestamp=ts,
            zone=zone,
            lat=37.422,
            lon=-122.084,
            altitude_m=30.0,
            battery_pct=75.0,
        )
        frame = VideoFrame(frame_id=fid, timestamp=ts, zone=zone, caption=caption, video_id="sim-1")
        index.upsert_frame(
            telemetry=telemetry,
            frame=frame,
            sanitized_caption=caption,
            entities=entities,
            alert_level=level,
        )

    # Natural-language object query: "show all truck events"
    result = index.search_frames(q="show all truck events")
    assert result.query_ms < 50.0
    assert [item.frame_id for item in result.frames] == ["frame-001", "frame-003"]

    # Time-window filter: only afternoon events
    afternoon = index.search_frames(
        start_time=datetime(2026, 12, 19, 12, 0, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 12, 19, 16, 0, 0, tzinfo=timezone.utc),
    )
    assert afternoon.query_ms < 50.0
    assert [item.frame_id for item in afternoon.frames] == ["frame-003"]

    # Alert-level + zone filter
    dock_medium = index.search_frames(zone="Loading Dock", alert_level=AlertSeverity.MEDIUM)
    assert len(dock_medium.frames) == 1
    assert dock_medium.frames[0].frame_id == "frame-003"


def test_br4_alert_persistence_and_repeat_entity_count() -> None:
    """BR-4/BR-2: Persisted alerts and daily entity sighting counts query accurately."""
    index = FrameIndex(":memory:")
    ts1 = datetime(2026, 12, 19, 8, 30, 0, tzinfo=timezone.utc)
    ts2 = datetime(2026, 12, 19, 14, 15, 0, tzinfo=timezone.utc)
    entity = NormalizedEntity(
        raw_text="blue Ford F150",
        category="vehicle",
        canonical_name="blue Ford F150",
        color="blue",
        make_model="Ford F150",
        vehicle_type="truck",
    )

    for idx, ts in enumerate([ts1, ts2], start=1):
        tel = TelemetryEvent(
            timestamp=ts, zone="Main Gate", lat=37.4, lon=-122.0, altitude_m=22.0, battery_pct=88.0
        )
        frm = VideoFrame(
            frame_id=f"f-{idx}",
            timestamp=ts,
            zone="Main Gate",
            caption=f"Frame {idx}: blue Ford F150 at main gate",
            video_id="day-patrol",
        )
        index.upsert_frame(tel, frm, frm.caption, [entity], AlertSeverity.LOW)

    count = index.count_entity_on_date("blue Ford F150", "2026-12-19", video_id="day-patrol")
    assert count == 2

    alert = AlertEvent(
        alert_id="alert-001",
        frame_id="f-2",
        video_id="day-patrol",
        timestamp=ts2,
        zone="Main Gate",
        severity=AlertSeverity.MEDIUM,
        rule_id="REPEAT_VEHICLE_ENTRY",
        title="Repeat vehicle entry detected",
        message="Blue Ford F150 entered twice today.",
        recommendation="Verify delivery manifest at Main Gate.",
        entities=["blue Ford F150"],
    )
    index.insert_alert(alert)
    alerts = index.list_alerts(severity=AlertSeverity.MEDIUM)
    assert len(alerts) == 1
    assert alerts[0].rule_id == "REPEAT_VEHICLE_ENTRY"
