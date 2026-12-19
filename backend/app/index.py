"""SQLite + FTS5 frame-by-frame indexer, alert store, and daily entity sighting tracker (BR-4)."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from app.models import (
    AlertEvent,
    AlertSeverity,
    GraphStepTrace,
    IndexedFrameRecord,
    NormalizedEntity,
    SearchResult,
    TelemetryEvent,
    VideoFrame,
    VisionMetrics,
)

_STOP_WORDS = frozenset(
    {
        "show",
        "all",
        "find",
        "list",
        "get",
        "give",
        "me",
        "the",
        "a",
        "an",
        "in",
        "at",
        "on",
        "of",
        "for",
        "to",
        "from",
        "events",
        "event",
        "frames",
        "frame",
        "video",
        "what",
        "were",
        "was",
        "is",
        "are",
        "any",
        "there",
        "with",
        "during",
        "spotted",
        "detected",
    }
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")


def extract_search_tokens(raw_query: str) -> list[str]:
    """Extract clean alphanumeric search tokens while stripping natural-language stop words."""
    tokens = [t.lower() for t in _TOKEN_RE.findall(raw_query)]
    filtered = [t for t in tokens if t not in _STOP_WORDS and len(t) >= 2]
    return filtered if filtered else tokens


def _to_utc_iso(dt: datetime) -> str:
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware.isoformat()


class FrameIndex:
    """Thread-safe SQLite + FTS5 store for frame-by-frame indexing and sub-50ms search."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;

                CREATE TABLE IF NOT EXISTS frames (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frame_id TEXT NOT NULL UNIQUE,
                    video_id TEXT NOT NULL,
                    drone_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    date_key TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    altitude_m REAL NOT NULL,
                    battery_pct REAL NOT NULL,
                    raw_caption TEXT NOT NULL,
                    sanitized_caption TEXT NOT NULL,
                    entities_json TEXT NOT NULL,
                    entities_text TEXT NOT NULL,
                    alert_level TEXT NOT NULL,
                    contextual_notes_json TEXT NOT NULL DEFAULT '[]',
                    idempotency_key TEXT UNIQUE,
                    has_image INTEGER NOT NULL DEFAULT 0,
                    vision_metrics_json TEXT NOT NULL DEFAULT '',
                    graph_trace_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE INDEX IF NOT EXISTS idx_frames_timestamp ON frames(timestamp);
                CREATE INDEX IF NOT EXISTS idx_frames_date_key ON frames(date_key);
                CREATE INDEX IF NOT EXISTS idx_frames_zone ON frames(zone);
                CREATE INDEX IF NOT EXISTS idx_frames_alert_level ON frames(alert_level);
                CREATE INDEX IF NOT EXISTS idx_frames_video_id ON frames(video_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(
                    frame_id UNINDEXED,
                    zone,
                    entities_text,
                    sanitized_caption,
                    tokenize='porter unicode61'
                );

                CREATE TABLE IF NOT EXISTS frame_images (
                    frame_id TEXT PRIMARY KEY,
                    jpeg_bytes BLOB NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    alert_id TEXT PRIMARY KEY,
                    frame_id TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    rule_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    recommendation TEXT NOT NULL,
                    entities_json TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_alerts_timestamp ON alerts(timestamp);
                CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity);
                CREATE INDEX IF NOT EXISTS idx_alerts_video_id ON alerts(video_id);

                CREATE TABLE IF NOT EXISTS entity_sightings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frame_id TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    date_key TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    UNIQUE(frame_id, canonical_name)
                );

                CREATE INDEX IF NOT EXISTS idx_sightings_lookup
                    ON entity_sightings(canonical_name, date_key, video_id);
                """
            )
            # Safe additive migrations for pre-existing SQLite DB files on disk.
            existing_cols = {
                str(r["name"]) for r in self._conn.execute("PRAGMA table_info(frames)").fetchall()
            }
            if "has_image" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE frames ADD COLUMN has_image INTEGER NOT NULL DEFAULT 0"
                )
            if "vision_metrics_json" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE frames ADD COLUMN vision_metrics_json TEXT NOT NULL DEFAULT ''"
                )
            if "graph_trace_json" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE frames ADD COLUMN graph_trace_json TEXT NOT NULL DEFAULT '[]'"
                )

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def clear(self) -> None:
        """Reset all frames, FTS entries, images, alerts, and entity sightings."""
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM frames_fts")
            self._conn.execute("DELETE FROM frame_images")
            self._conn.execute("DELETE FROM entity_sightings")
            self._conn.execute("DELETE FROM alerts")
            self._conn.execute("DELETE FROM frames")

    def save_frame_image(self, frame_id: str, jpeg_bytes: bytes) -> None:
        """Persist an OpenCV-annotated JPEG thumbnail for a frame."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO frame_images (frame_id, jpeg_bytes) VALUES (?, ?)",
                (frame_id, jpeg_bytes),
            )
            self._conn.execute("UPDATE frames SET has_image = 1 WHERE frame_id = ?", (frame_id,))

    def get_frame_image(self, frame_id: str) -> bytes | None:
        """Fetch stored JPEG bytes for a frame ID, or None if unavailable."""
        with self._lock:
            row = self._conn.execute(
                "SELECT jpeg_bytes FROM frame_images WHERE frame_id = ?", (frame_id,)
            ).fetchone()
            return bytes(row["jpeg_bytes"]) if row is not None else None

    def has_idempotency_key(self, key: str) -> IndexedFrameRecord | None:
        """Return an already-indexed frame when an idempotency key is replayed."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM frames WHERE idempotency_key = ?", (key,)
            ).fetchone()
            return self._row_to_frame(row) if row is not None else None

    def upsert_frame(
        self,
        telemetry: TelemetryEvent,
        frame: VideoFrame,
        sanitized_caption: str,
        entities: list[NormalizedEntity],
        alert_level: AlertSeverity,
        contextual_notes: list[str] | None = None,
        idempotency_key: str | None = None,
        vision_metrics: VisionMetrics | None = None,
        graph_trace: list[GraphStepTrace] | None = None,
        has_image: bool | None = None,
    ) -> IndexedFrameRecord:
        """Insert or update a frame and sync its FTS5 document + entity sightings."""
        ts_iso = _to_utc_iso(frame.timestamp)
        date_key = ts_iso[:10]
        entities_text = " ".join(
            f"{e.canonical_name} {e.raw_text} {e.category} {e.vehicle_type or ''} {e.color or ''}"
            for e in entities
        ).strip()
        entities_json = json.dumps([e.model_dump() for e in entities])
        notes_json = json.dumps(contextual_notes or [])
        vision_json = vision_metrics.model_dump_json() if vision_metrics is not None else ""
        trace_json = json.dumps([t.model_dump() for t in (graph_trace or [])])

        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT id, has_image FROM frames WHERE frame_id = ?", (frame.frame_id,)
            ).fetchone()
            effective_has_image = (
                int(has_image)
                if has_image is not None
                else (int(existing["has_image"]) if existing is not None else 0)
            )
            if existing is not None:
                row_id = int(existing["id"])
                self._conn.execute(
                    """
                    UPDATE frames SET
                        video_id = ?, drone_id = ?, timestamp = ?, date_key = ?,
                        zone = ?, lat = ?, lon = ?, altitude_m = ?, battery_pct = ?,
                        raw_caption = ?, sanitized_caption = ?, entities_json = ?,
                        entities_text = ?, alert_level = ?, contextual_notes_json = ?,
                        idempotency_key = ?, has_image = ?, vision_metrics_json = ?,
                        graph_trace_json = ?
                    WHERE id = ?
                    """,
                    (
                        frame.video_id,
                        telemetry.drone_id,
                        ts_iso,
                        date_key,
                        frame.zone,
                        telemetry.lat,
                        telemetry.lon,
                        telemetry.altitude_m,
                        telemetry.battery_pct,
                        frame.caption,
                        sanitized_caption,
                        entities_json,
                        entities_text,
                        alert_level.value,
                        notes_json,
                        idempotency_key,
                        effective_has_image,
                        vision_json,
                        trace_json,
                        row_id,
                    ),
                )
                self._conn.execute("DELETE FROM frames_fts WHERE rowid = ?", (row_id,))
                self._conn.execute(
                    "DELETE FROM entity_sightings WHERE frame_id = ?", (frame.frame_id,)
                )
            else:
                cursor = self._conn.execute(
                    """
                    INSERT INTO frames (
                        frame_id, video_id, drone_id, timestamp, date_key, zone,
                        lat, lon, altitude_m, battery_pct, raw_caption, sanitized_caption,
                        entities_json, entities_text, alert_level, contextual_notes_json,
                        idempotency_key, has_image, vision_metrics_json, graph_trace_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        frame.frame_id,
                        frame.video_id,
                        telemetry.drone_id,
                        ts_iso,
                        date_key,
                        frame.zone,
                        telemetry.lat,
                        telemetry.lon,
                        telemetry.altitude_m,
                        telemetry.battery_pct,
                        frame.caption,
                        sanitized_caption,
                        entities_json,
                        entities_text,
                        alert_level.value,
                        notes_json,
                        idempotency_key,
                        effective_has_image,
                        vision_json,
                        trace_json,
                    ),
                )
                row_id = int(cursor.lastrowid or 0)

            self._conn.execute(
                """
                INSERT INTO frames_fts(rowid, frame_id, zone, entities_text, sanitized_caption)
                VALUES (?, ?, ?, ?, ?)
                """,
                (row_id, frame.frame_id, frame.zone, entities_text, sanitized_caption),
            )

            for entity in entities:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO entity_sightings (
                        frame_id, video_id, date_key, timestamp, zone, canonical_name, category
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        frame.frame_id,
                        frame.video_id,
                        date_key,
                        ts_iso,
                        frame.zone,
                        entity.canonical_name,
                        entity.category,
                    ),
                )

            saved = self._conn.execute("SELECT * FROM frames WHERE id = ?", (row_id,)).fetchone()
            assert saved is not None
            return self._row_to_frame(saved)

    def count_entity_on_date(
        self,
        canonical_name: str,
        date_key: str,
        video_id: str | None = None,
    ) -> int:
        """Count distinct frame sightings of a normalized entity on a calendar date (BR-2)."""
        with self._lock:
            if video_id:
                row = self._conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM entity_sightings
                    WHERE LOWER(canonical_name) = LOWER(?) AND date_key = ? AND video_id = ?
                    """,
                    (canonical_name, date_key, video_id),
                ).fetchone()
            else:
                row = self._conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM entity_sightings
                    WHERE LOWER(canonical_name) = LOWER(?) AND date_key = ?
                    """,
                    (canonical_name, date_key),
                ).fetchone()
            return int(row["cnt"]) if row is not None else 0

    def get_entity_sighting_zones(
        self,
        canonical_name: str,
        date_key: str,
        video_id: str | None = None,
    ) -> list[tuple[str, str]]:
        """Return chronological (timestamp, zone) pairs for a canonical entity on a date."""
        with self._lock:
            if video_id:
                rows = self._conn.execute(
                    """
                    SELECT timestamp, zone FROM entity_sightings
                    WHERE LOWER(canonical_name) = LOWER(?) AND date_key = ? AND video_id = ?
                    ORDER BY timestamp ASC
                    """,
                    (canonical_name, date_key, video_id),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT timestamp, zone FROM entity_sightings
                    WHERE LOWER(canonical_name) = LOWER(?) AND date_key = ?
                    ORDER BY timestamp ASC
                    """,
                    (canonical_name, date_key),
                ).fetchall()
            return [(str(r["timestamp"]), str(r["zone"])) for r in rows]

    def insert_alert(self, alert: AlertEvent) -> None:
        """Persist an alert event idempotently by alert_id."""
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO alerts (
                    alert_id, frame_id, video_id, timestamp, zone, severity,
                    rule_id, title, message, recommendation, entities_json, acknowledged
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.alert_id,
                    alert.frame_id,
                    alert.video_id,
                    _to_utc_iso(alert.timestamp),
                    alert.zone,
                    alert.severity.value,
                    alert.rule_id,
                    alert.title,
                    alert.message,
                    alert.recommendation,
                    json.dumps(alert.entities),
                    1 if alert.acknowledged else 0,
                ),
            )

    def list_alerts(
        self,
        severity: AlertSeverity | None = None,
        video_id: str | None = None,
        limit: int = 100,
    ) -> list[AlertEvent]:
        """List stored security alerts ordered chronologically."""
        clauses: list[str] = []
        params: list[object] = []
        if severity is not None:
            clauses.append("severity = ?")
            params.append(severity.value)
        if video_id is not None:
            clauses.append("video_id = ?")
            params.append(video_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM alerts {where_sql} ORDER BY timestamp ASC LIMIT ?",
                params,
            ).fetchall()
            return [
                AlertEvent(
                    alert_id=str(r["alert_id"]),
                    frame_id=str(r["frame_id"]),
                    video_id=str(r["video_id"]),
                    timestamp=datetime.fromisoformat(str(r["timestamp"])),
                    zone=str(r["zone"]),
                    severity=AlertSeverity(str(r["severity"])),
                    rule_id=str(r["rule_id"]),
                    title=str(r["title"]),
                    message=str(r["message"]),
                    recommendation=str(r["recommendation"]),
                    entities=json.loads(str(r["entities_json"])),
                    acknowledged=bool(r["acknowledged"]),
                )
                for r in rows
            ]

    def search_frames(
        self,
        q: str | None = None,
        zone: str | None = None,
        alert_level: AlertSeverity | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        video_id: str | None = None,
        limit: int = 100,
    ) -> SearchResult:
        """Query frames using FTS5 full-text search + indexed columns in <50ms (BR-4)."""
        started = time.perf_counter()
        clauses: list[str] = []
        params: list[object] = []
        join_fts = False

        if q and q.strip():
            tokens = extract_search_tokens(q)
            if tokens:
                join_fts = True
                # Quote each token with prefix wildcard so "truck" matches "trucks" safely.
                fts_expr = " OR ".join(f'"{tok}"*' for tok in tokens)
                clauses.append("frames_fts MATCH ?")
                params.append(fts_expr)

        if zone and zone.strip():
            clauses.append("LOWER(f.zone) LIKE LOWER(?)")
            params.append(f"%{zone.strip()}%")

        if alert_level is not None:
            clauses.append("f.alert_level = ?")
            params.append(alert_level.value)

        if start_time is not None:
            clauses.append("f.timestamp >= ?")
            params.append(_to_utc_iso(start_time))

        if end_time is not None:
            clauses.append("f.timestamp <= ?")
            params.append(_to_utc_iso(end_time))

        if video_id and video_id.strip():
            clauses.append("f.video_id = ?")
            params.append(video_id.strip())

        from_sql = (
            "FROM frames f JOIN frames_fts ON frames_fts.rowid = f.id"
            if join_fts
            else "FROM frames f"
        )
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT f.* {from_sql} {where_sql} ORDER BY f.timestamp ASC LIMIT ?"
        params.append(limit)

        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            frames = [self._row_to_frame(r) for r in rows]

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return SearchResult(
            query=q,
            total=len(frames),
            query_ms=elapsed_ms,
            frames=frames,
        )

    @staticmethod
    def _row_to_frame(row: sqlite3.Row) -> IndexedFrameRecord:
        entities_raw = json.loads(str(row["entities_json"]))
        notes_raw = json.loads(str(row["contextual_notes_json"]))
        keys = set(row.keys())
        has_image = bool(row["has_image"]) if "has_image" in keys else False
        vision_str = str(row["vision_metrics_json"]) if "vision_metrics_json" in keys else ""
        trace_str = str(row["graph_trace_json"]) if "graph_trace_json" in keys else "[]"
        vision_metrics = VisionMetrics.model_validate_json(vision_str) if vision_str else None
        trace_raw = json.loads(trace_str) if trace_str else []
        frame_id = str(row["frame_id"])
        return IndexedFrameRecord(
            frame_id=frame_id,
            video_id=str(row["video_id"]),
            drone_id=str(row["drone_id"]),
            timestamp=datetime.fromisoformat(str(row["timestamp"])),
            zone=str(row["zone"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            altitude_m=float(row["altitude_m"]),
            battery_pct=float(row["battery_pct"]),
            raw_caption=str(row["raw_caption"]),
            sanitized_caption=str(row["sanitized_caption"]),
            entities=[NormalizedEntity(**item) for item in entities_raw],
            alert_level=AlertSeverity(str(row["alert_level"])),
            contextual_notes=[str(n) for n in notes_raw],
            has_image=has_image,
            image_url=f"/api/frames/{frame_id}/image" if has_image else None,
            vision_metrics=vision_metrics,
            graph_trace=[GraphStepTrace(**t) for t in trace_raw],
        )
