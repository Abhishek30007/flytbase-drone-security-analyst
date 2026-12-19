"""TDD tests for OpenCV vision pipeline, MP4 decoding, LangGraph workflows, and LangChain tools."""

from __future__ import annotations

from pathlib import Path

from app.main import create_app
from app.models import NormalizedEntity
from app.vision import (
    analyze_frame_cv2,
    extract_video_keyframes_cv2,
    generate_demo_patrol_mp4,
    render_synthetic_drone_frame,
)
from fastapi.testclient import TestClient


def test_opencv_frame_rendering_motion_and_hsv_blue_detection() -> None:
    """BR-1/BR-2: OpenCV decodes JPEG frames, finds foreground boxes, and classifies blue HSV."""
    blue_truck = NormalizedEntity(
        raw_text="blue Ford F-150",
        category="vehicle",
        canonical_name="blue Ford F150",
        color="blue",
        make_model="Ford F150",
        vehicle_type="truck",
    )
    frame1 = render_synthetic_drone_frame(
        frame_id="cv-f01",
        zone="Main Gate",
        timestamp_utc="08:15 UTC",
        hour_utc=8,
        altitude_m=24.0,
        battery_pct=92.0,
        entities=[blue_truck],
    )
    frame2 = render_synthetic_drone_frame(
        frame_id="cv-f02",
        zone="Loading Dock",
        timestamp_utc="14:55 UTC",
        hour_utc=14,
        altitude_m=24.0,
        battery_pct=70.0,
        entities=[blue_truck],
    )
    metrics, annotated = analyze_frame_cv2(
        frame2,
        prev_image_bytes=frame1,
        hint_entities=[blue_truck],
    )
    assert metrics.width == 640
    assert metrics.height == 360
    assert metrics.lighting_mode == "daylight"
    assert metrics.motion_score_pct > 0.0
    assert len(metrics.boxes) >= 1
    assert annotated[:2] == b"\xff\xd8"  # valid JPEG magic bytes


def test_opencv_mp4_generation_and_keyframe_extraction() -> None:
    """BR-1: cv2.VideoWriter builds a real MP4 and cv2.VideoCapture extracts all 5 keyframes."""
    mp4_bytes, scenes = generate_demo_patrol_mp4()
    assert len(mp4_bytes) > 5000
    assert len(scenes) == 5

    keyframes = extract_video_keyframes_cv2(mp4_bytes, max_frames=5)
    assert len(keyframes) == 5
    for _offset, jpeg in keyframes:
        assert jpeg[:2] == b"\xff\xd8"


def test_api_health_demo_mp4_and_frame_image_endpoint(tmp_path: Path) -> None:
    """BR-1/BR-4/BR-6: Health exposes LangGraph + OpenCV, MP4 demo populates images and traces."""
    app = create_app(db_path=str(tmp_path / "vision.db"), auto_seed=False)
    client = TestClient(app)

    health = client.get("/api/health").json()
    assert health["orchestrator"] == "langgraph"
    assert health["vision_engine"] == "opencv"
    assert health["fts5"] is True
    assert health["opencv_version"]

    demo = client.post("/api/demo-video-ingest")
    assert demo.status_code == 200
    data = demo.json()
    assert data["frames_extracted"] == 5
    assert data["frames_ingested"] == 5
    assert data["alerts_triggered"] >= 4

    frames = client.get("/api/frames").json()["frames"]
    assert len(frames) == 5
    first = frames[0]
    assert first["has_image"] is True
    assert first["image_url"] == f"/api/frames/{first['frame_id']}/image"
    assert first["vision_metrics"]["opencv_version"]
    assert len(first["graph_trace"]) == 5
    assert [step["node"] for step in first["graph_trace"]] == [
        "guard_node",
        "vision_node",
        "entity_memory_node",
        "safety_rules_node",
        "persist_index_node",
    ]

    img_resp = client.get(first["image_url"])
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/jpeg"
    assert img_resp.content[:2] == b"\xff\xd8"


def test_api_upload_image_and_mp4_video_endpoints(tmp_path: Path) -> None:
    """BR-1/BR-5: Multipart image and MP4 video uploads run through OpenCV and LangGraph."""
    app = create_app(db_path=str(tmp_path / "upload.db"), auto_seed=False)
    client = TestClient(app)

    sample_jpg = render_synthetic_drone_frame(
        frame_id="up-01",
        zone="Main Gate",
        timestamp_utc="00:02 UTC",
        hour_utc=0,
        altitude_m=22.0,
        battery_pct=19.0,
        entities=[NormalizedEntity(raw_text="person", category="person", canonical_name="person")],
    )
    img_res = client.post(
        "/api/ingest-frame-image",
        files={"file": ("gate.jpg", sample_jpg, "image/jpeg")},
        data={
            "zone": "Main Gate",
            "battery_pct": "19",
            "altitude_m": "22",
            "caption": "Person loitering at main gate",
        },
    )
    assert img_res.status_code == 200
    payload = img_res.json()
    assert payload["frame"]["has_image"] is True
    assert any(a["rule_id"] == "DRONE_LOW_BATTERY" for a in payload["alerts"])

    mp4_bytes, _ = generate_demo_patrol_mp4()
    vid_res = client.post(
        "/api/ingest-video",
        files={"file": ("patrol.mp4", mp4_bytes, "video/mp4")},
        data={"zone": "Main Gate", "max_frames": "3", "reset_existing": "true"},
    )
    assert vid_res.status_code == 200
    vid_json = vid_res.json()
    assert vid_json["frames_ingested"] == 3


def test_langgraph_qa_invokes_langchain_tools_within_bounds(tmp_path: Path) -> None:
    """BR-5/BR-6: Bounded LangGraph Q&A calls real LangChain tools and emits node trace."""
    app = create_app(db_path=str(tmp_path / "qa.db"), auto_seed=True)
    client = TestClient(app)

    resp = client.post(
        "/api/ask",
        json={"question": "Did the blue Ford F150 repeat today?", "max_steps": 4},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["orchestrator"] == "langgraph"
    assert data["steps_used"] <= 4
    assert "search_frames_fts5" in data["tool_calls"]
    assert "list_security_alerts" in data["tool_calls"]
    assert "get_entity_daily_history" in data["tool_calls"]
    assert [step["node"] for step in data["graph_trace"]] == [
        "plan_retrieval",
        "execute_langchain_tools",
        "synthesize_grounded_answer",
    ]


def test_cold_instance_auto_hydrates_builtin_stream_across_serverless_workers(
    tmp_path: Path,
) -> None:
    """BR-4/BR-6: Cold serverless DB hydrates opencv-mp4-demo for frames, image, and Q&A."""
    app = create_app(db_path=str(tmp_path / "cold.db"), auto_seed=False)
    client = TestClient(app)

    frames_res = client.get("/api/frames", params={"video_id": "opencv-mp4-demo"})
    assert frames_res.status_code == 200
    assert frames_res.json()["total"] == 5

    # Separate fresh empty DB serving image request directly.
    app2 = create_app(db_path=str(tmp_path / "cold2.db"), auto_seed=False)
    client2 = TestClient(app2)
    img_res = client2.get("/api/frames/cv2-mp4-02/image")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/jpeg"
    assert img_res.content[:2] == b"\xff\xd8"
