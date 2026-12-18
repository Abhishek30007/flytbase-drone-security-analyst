"""SLICE-3 tests: FastAPI endpoints and 3 built-in drone patrol scenarios (BR-1..BR-7)."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_br1_to_br7_simulate_midnight_preset_and_query_endpoints() -> None:
    """BR-1..BR-7: Simulate midnight intrusion preset and verify search, alerts, summary, Q&A."""
    app = create_app(db_path=":memory:", auto_seed=False)
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    scenarios = client.get("/api/scenarios")
    assert scenarios.status_code == 200
    scenario_ids = {s["scenario_id"] for s in scenarios.json()["scenarios"]}
    assert {
        "day_delivery_garage",
        "midnight_perimeter_intrusion",
        "emergency_multi_zone",
    }.issubset(scenario_ids)

    sim = client.post(
        "/api/simulate",
        json={"scenario_id": "midnight_perimeter_intrusion", "reset_existing": True},
    )
    assert sim.status_code == 200
    sim_data = sim.json()
    assert sim_data["frames_ingested"] >= 6
    assert sim_data["alerts_triggered"] >= 3

    # BR-4: FTS5 frame search under 50ms
    frames_resp = client.get("/api/frames", params={"q": "loitering"})
    assert frames_resp.status_code == 200
    frames_json = frames_resp.json()
    assert frames_json["query_ms"] < 50.0
    assert frames_json["total"] >= 1

    # BR-3: Alerts feed includes midnight loitering
    alerts_resp = client.get("/api/alerts")
    assert alerts_resp.status_code == 200
    messages = [a["message"] for a in alerts_resp.json()["alerts"]]
    assert any("Person loitering at main gate, 00:01." in m for m in messages)

    # BR-6: 1-sentence summary & Q&A
    summary_resp = client.get("/api/summary")
    assert summary_resp.status_code == 200
    assert summary_resp.json()["executive_summary"].endswith(".")

    ask_resp = client.post(
        "/api/ask",
        json={"question": "What objects were in the video?", "max_steps": 4},
    )
    assert ask_resp.status_code == 200
    ask_json = ask_resp.json()
    assert ask_json["steps_used"] <= 4
    assert len(ask_json["cited_frame_ids"]) >= 1


def test_br1_br2_custom_ingest_and_truck_search() -> None:
    """BR-1/BR-2/BR-4: Custom telemetry+frame ingest tracks repeat Ford F150 & truck search."""
    app = create_app(db_path=":memory:", auto_seed=False)
    client = TestClient(app)

    first = client.post(
        "/api/ingest",
        json={
            "telemetry": {
                "timestamp": "2026-12-19T09:00:00Z",
                "zone": "Main Gate",
                "lat": 37.422,
                "lon": -122.084,
                "altitude_m": 25.0,
                "battery_pct": 90.0,
                "drone_id": "DRONE-01",
            },
            "frame": {
                "frame_id": "custom-1",
                "timestamp": "2026-12-19T09:00:00Z",
                "zone": "Main Gate",
                "caption": "Frame 1: blue Ford F150 truck entering gate",
                "video_id": "custom-run",
            },
        },
    )
    assert first.status_code == 200

    second = client.post(
        "/api/ingest",
        json={
            "telemetry": {
                "timestamp": "2026-12-19T14:30:00Z",
                "zone": "Loading Dock",
                "lat": 37.423,
                "lon": -122.085,
                "altitude_m": 22.0,
                "battery_pct": 76.0,
                "drone_id": "DRONE-01",
            },
            "frame": {
                "frame_id": "custom-2",
                "timestamp": "2026-12-19T14:30:00Z",
                "zone": "Loading Dock",
                "caption": "Frame 2: blue Ford F150 parked at dock",
                "video_id": "custom-run",
            },
        },
    )
    assert second.status_code == 200
    notes = second.json()["contextual_notes"]
    assert any("entered twice today" in n.lower() for n in notes)

    truck_search = client.get("/api/frames", params={"q": "show all truck events"})
    assert truck_search.status_code == 200
    assert truck_search.json()["total"] == 2
    assert truck_search.json()["query_ms"] < 50.0


def test_invalid_payload_returns_422_and_unknown_scenario_returns_404() -> None:
    """BR-1: Invalid telemetry coordinates return 422; unknown scenario returns 404."""
    app = create_app(db_path=":memory:", auto_seed=False)
    client = TestClient(app)

    bad = client.post(
        "/api/ingest",
        json={
            "telemetry": {
                "timestamp": "2026-12-19T09:00:00Z",
                "zone": "Main Gate",
                "lat": 200.0,
                "lon": -122.0,
                "altitude_m": 20.0,
                "battery_pct": 90.0,
            },
            "frame": {
                "frame_id": "bad-1",
                "timestamp": "2026-12-19T09:00:00Z",
                "zone": "Main Gate",
                "caption": "test",
            },
        },
    )
    assert bad.status_code == 422

    missing = client.post("/api/simulate", json={"scenario_id": "does_not_exist"})
    assert missing.status_code == 404
