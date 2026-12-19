"""OpenCV computer-vision pipeline, MP4 keyframe sampler, and VLM/HuggingFace caption adapter."""

from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

import cv2
import httpx
import numpy as np

from app.models import BoundingBox, NormalizedEntity, VisionMetrics

_ACCENT_BGR = (38, 90, 216)  # #D85A26 industrial burnt orange
_MUTED_BGR = (128, 128, 128)
_HUD_TEXT_BGR = (232, 232, 232)
_DARK_PANEL_BGR = (14, 14, 14)

_FRAME_W = 640
_FRAME_H = 360

_COLOR_BGR_MAP: dict[str, tuple[int, int, int]] = {
    "blue": (195, 110, 40),
    "red": (48, 52, 198),
    "white": (222, 224, 226),
    "black": (34, 34, 36),
    "dark": (48, 50, 56),
    "silver": (175, 178, 182),
    "gray": (132, 134, 138),
    "green": (70, 145, 78),
    "yellow": (52, 198, 226),
    "orange": (42, 120, 224),
}


def get_opencv_version() -> str:
    """Return installed OpenCV version string."""
    return str(cv2.__version__)


def active_vlm_provider() -> Literal["gemini-vision", "huggingface-blip", "opencv-hybrid"]:
    """Report which multimodal vision captioner is active from environment keys."""
    if os.getenv("GEMINI_API_KEY", "").strip():
        return "gemini-vision"
    if os.getenv("HF_TOKEN", "").strip():
        return "huggingface-blip"
    return "opencv-hybrid"


def _draw_aerial_backdrop(
    canvas: Any,
    zone: str,
    is_night: bool,
) -> None:
    """Draw a clean aerial tarmac/perimeter grid suited to the FlytBase drone camera HUD."""
    base_color = (22, 23, 26) if is_night else (118, 122, 126)
    line_color = (42, 45, 50) if is_night else (146, 150, 154)
    canvas[:] = base_color

    # Subtle perspective tarmac & perimeter markings.
    for x in range(0, _FRAME_W, 48):
        cv2.line(canvas, (x, 0), (x, _FRAME_H), line_color, 1)
    for y in range(0, _FRAME_H, 48):
        cv2.line(canvas, (0, y), (_FRAME_W, y), line_color, 1)

    zone_lower = zone.lower()
    road_color = (34, 36, 40) if is_night else (78, 82, 86)
    if "gate" in zone_lower or "dock" in zone_lower or "garage" in zone_lower:
        cv2.rectangle(canvas, (0, 130), (_FRAME_W, 250), road_color, -1)
        for dash_x in range(18, _FRAME_W, 44):
            cv2.line(canvas, (dash_x, 190), (dash_x + 22, 190), (96, 98, 102), 2)
        cv2.line(canvas, (0, 128), (_FRAME_W, 128), (112, 116, 120), 2)
        cv2.line(canvas, (0, 252), (_FRAME_W, 252), (112, 116, 120), 2)
    elif "vault" in zone_lower or "substation" in zone_lower:
        cv2.rectangle(canvas, (120, 82), (520, 278), road_color, -1)
        cv2.rectangle(canvas, (120, 82), (520, 278), _ACCENT_BGR, 2)
        cv2.putText(
            canvas,
            "RESTRICTED PERIMETER",
            (132, 104),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            _ACCENT_BGR,
            1,
            cv2.LINE_AA,
        )
    else:
        cv2.circle(canvas, (_FRAME_W // 2, _FRAME_H // 2), 92, line_color, 2)
        cv2.line(canvas, (0, 210), (_FRAME_W, 210), (96, 98, 104), 2)


def _draw_entity_silhouette(
    canvas: Any,
    entity: NormalizedEntity,
    slot_idx: int,
    seed_offset: int,
) -> tuple[int, int, int, int]:
    """Paint high-contrast aerial vehicle/person/object silhouettes for CV contour detection."""
    x_shift = (slot_idx * 135 + seed_offset * 19) % 290
    if entity.category == "vehicle":
        x1 = 105 + x_shift
        y1 = 152 + (slot_idx % 2) * 28
        w = 136 if "truck" in (entity.vehicle_type or "") else 112
        h = 62
        body_bgr = _COLOR_BGR_MAP.get((entity.color or "blue").lower(), (180, 112, 48))
        cv2.rectangle(canvas, (x1, y1), (x1 + w, y1 + h), body_bgr, -1)
        cv2.rectangle(canvas, (x1 + 18, y1 + 10), (x1 + w - 28, y1 + h - 10), (28, 30, 34), -1)
        # Windshield highlight for realistic silhouette contrast.
        cv2.rectangle(
            canvas, (x1 + w - 26, y1 + 10), (x1 + w - 10, y1 + h - 10), (165, 178, 190), -1
        )
        # Headlights
        cv2.rectangle(canvas, (x1 + w - 4, y1 + 6), (x1 + w, y1 + 16), (225, 240, 248), -1)
        cv2.rectangle(canvas, (x1 + w - 4, y1 + h - 16), (x1 + w, y1 + h - 6), (225, 240, 248), -1)
        return (x1, y1, w, h)

    if entity.category == "person":
        cx = 190 + x_shift
        cy = 186 + (slot_idx % 2) * 22
        cv2.circle(canvas, (cx, cy - 16), 11, (220, 224, 228), -1)
        cv2.ellipse(canvas, (cx, cy + 8), (18, 22), 0, 0, 360, (192, 196, 202), -1)
        return (cx - 20, cy - 29, 40, 62)

    if entity.category == "drone":
        cx = 340 + (seed_offset * 17) % 140
        cy = 120
        cv2.line(canvas, (cx - 22, cy - 16), (cx + 22, cy + 16), (218, 220, 224), 2)
        cv2.line(canvas, (cx + 22, cy - 16), (cx - 22, cy + 16), (218, 220, 224), 2)
        for rx, ry in ((-22, -16), (22, -16), (-22, 16), (22, 16)):
            cv2.circle(canvas, (cx + rx, cy + ry), 8, (186, 190, 196), 2)
        cv2.circle(canvas, (cx, cy), 6, _ACCENT_BGR, -1)
        return (cx - 32, cy - 26, 64, 52)

    bx = 240 + x_shift
    by = 194
    cv2.rectangle(canvas, (bx, by), (bx + 36, by + 30), (190, 168, 128), -1)
    return (bx, by, 36, 30)


def _add_camera_hud(
    canvas: Any,
    frame_id: str,
    zone: str,
    timestamp_utc: str,
    altitude_m: float,
    battery_pct: float,
    lighting_label: str,
) -> None:
    """Stamp clean monospace tactical HUD corners without neon clutter."""
    # Corner reticle brackets.
    for cx, cy, dx, dy in (
        (16, 16, 18, 18),
        (_FRAME_W - 16, 16, -18, 18),
        (16, _FRAME_H - 16, 18, -18),
        (_FRAME_W - 16, _FRAME_H - 16, -18, -18),
    ):
        cv2.line(canvas, (cx, cy), (cx + dx, cy), _MUTED_BGR, 1)
        cv2.line(canvas, (cx, cy), (cx, cy + dy), _MUTED_BGR, 1)

    cv2.rectangle(canvas, (0, 0), (_FRAME_W, 28), _DARK_PANEL_BGR, -1)
    cv2.rectangle(canvas, (0, _FRAME_H - 24), (_FRAME_W, _FRAME_H), _DARK_PANEL_BGR, -1)

    top_left = f"{frame_id}  |  {zone.upper()}  |  {lighting_label.upper()}"
    top_right = f"{timestamp_utc}  ALT {altitude_m:.0f}M  BAT {battery_pct:.0f}%"
    cv2.putText(
        canvas, top_left, (22, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.42, _HUD_TEXT_BGR, 1, cv2.LINE_AA
    )
    cv2.putText(
        canvas, top_right, (356, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.40, _ACCENT_BGR, 1, cv2.LINE_AA
    )
    cv2.putText(
        canvas,
        f"OPENCV {get_opencv_version()}  •  640X360  •  RECTIFIED FEED",
        (22, _FRAME_H - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.36,
        _MUTED_BGR,
        1,
        cv2.LINE_AA,
    )


def render_synthetic_drone_frame(
    frame_id: str,
    zone: str,
    timestamp_utc: str,
    hour_utc: int,
    altitude_m: float,
    battery_pct: float,
    entities: list[NormalizedEntity],
) -> bytes:
    """Render a realistic 640x360 JPEG aerial frame for OpenCV inspection (BGR)."""
    is_night = 0 <= hour_utc < 6 or hour_utc >= 20
    canvas = np.zeros((_FRAME_H, _FRAME_W, 3), dtype=np.uint8)
    _draw_aerial_backdrop(canvas, zone=zone, is_night=is_night)

    # Deterministic subtle sensor grain for realism without visual noise.
    seed = sum(ord(ch) for ch in frame_id) % 10000
    rng = np.random.default_rng(seed)
    grain_amp = 6 if is_night else 3
    noise = rng.integers(-grain_amp, grain_amp + 1, size=canvas.shape, dtype=np.int16)
    canvas = np.clip(canvas.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    for idx, entity in enumerate(entities[:4]):
        _draw_entity_silhouette(canvas, entity, slot_idx=idx, seed_offset=seed % 7)

    lighting_label = "night-ir" if is_night else "daylight"
    _add_camera_hud(
        canvas,
        frame_id=frame_id,
        zone=zone,
        timestamp_utc=timestamp_utc,
        altitude_m=altitude_m,
        battery_pct=battery_pct,
        lighting_label=lighting_label,
    )

    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise RuntimeError("Failed to encode synthetic drone frame to JPEG.")
    return bytes(buf.tobytes())


def _classify_hsv_color(bgr_roi: Any) -> str:
    """Classify dominant foreground HSV hue using OpenCV inRange masks."""
    if bgr_roi.size == 0:
        return "neutral"
    hsv = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2HSV)
    total_px = float(hsv.shape[0] * hsv.shape[1]) or 1.0

    # Prioritize chromatic hues over dark tarmac pixels inside bounding boxes.
    chromatic = {
        "blue": cv2.inRange(hsv, np.array([92, 50, 35]), np.array([138, 255, 255])),
        "red": cv2.bitwise_or(
            cv2.inRange(hsv, np.array([0, 70, 50]), np.array([12, 255, 255])),
            cv2.inRange(hsv, np.array([165, 70, 50]), np.array([180, 255, 255])),
        ),
        "yellow": cv2.inRange(hsv, np.array([18, 70, 70]), np.array([38, 255, 255])),
        "green": cv2.inRange(hsv, np.array([40, 55, 40]), np.array([88, 255, 255])),
    }
    best_name = "neutral"
    best_ratio = 0.0
    for name, mask in chromatic.items():
        ratio = float(cv2.countNonZero(mask)) / total_px
        if ratio >= 0.06 and ratio > best_ratio:
            best_ratio = ratio
            best_name = name
    if best_name != "neutral":
        return best_name

    achromatic = {
        "white": cv2.inRange(hsv, np.array([0, 0, 185]), np.array([180, 48, 255])),
        "dark": cv2.inRange(hsv, np.array([0, 0, 0]), np.array([180, 255, 58])),
    }
    for name, mask in achromatic.items():
        ratio = float(cv2.countNonZero(mask)) / total_px
        if ratio > best_ratio:
            best_ratio = ratio
            best_name = name
    return best_name if best_ratio >= 0.08 else "neutral"


def analyze_frame_cv2(
    image_bytes: bytes,
    prev_image_bytes: bytes | None = None,
    hint_entities: list[NormalizedEntity] | None = None,
    caption_source: Literal[
        "gemini-vision", "huggingface-blip", "opencv-hybrid", "telemetry-caption"
    ] = "opencv-hybrid",
) -> tuple[VisionMetrics, bytes]:
    """Run real OpenCV brightness, motion diff, contour bounding-box, and HSV color analysis."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Invalid image bytes; OpenCV could not decode frame.")

    h, w = int(img.shape[0]), int(img.shape[1])
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness_mean = round(float(np.mean(gray)), 2)
    lighting_mode: Literal["night-ir", "daylight"] = (
        "night-ir" if brightness_mean < 75.0 else "daylight"
    )

    # Compute motion diff when a previous frame is supplied; otherwise Canny/foreground energy.
    motion_score_pct = 0.0
    if prev_image_bytes:
        prev_arr = np.frombuffer(prev_image_bytes, dtype=np.uint8)
        prev_img = cv2.imdecode(prev_arr, cv2.IMREAD_COLOR)
        if prev_img is not None:
            prev_resized = cv2.resize(prev_img, (w, h))
            prev_gray = cv2.cvtColor(prev_resized, cv2.COLOR_BGR2GRAY)
            diff = cv2.absdiff(
                cv2.GaussianBlur(gray, (5, 5), 0), cv2.GaussianBlur(prev_gray, (5, 5), 0)
            )
            _, motion_mask = cv2.threshold(diff, 18, 255, cv2.THRESH_BINARY)
            motion_mask = cv2.dilate(motion_mask, np.ones((5, 5), np.uint8), iterations=2)
            motion_score_pct = round(
                min(100.0, float(cv2.countNonZero(motion_mask)) / float(w * h) * 100.0), 2
            )
            fg_mask = motion_mask
        else:
            fg_mask = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 45, 130)
            fg_mask = cv2.dilate(fg_mask, np.ones((5, 5), np.uint8), iterations=2)
    else:
        # Exclude HUD top/bottom bands so contours focus on scene objects.
        roi_gray = gray.copy()
        if h > 80:
            roi_gray[:30, :] = int(brightness_mean)
            roi_gray[h - 26 :, :] = int(brightness_mean)
        edges = cv2.Canny(cv2.GaussianBlur(roi_gray, (5, 5), 0), 40, 125)
        fg_mask = cv2.dilate(edges, np.ones((7, 7), np.uint8), iterations=2)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        motion_score_pct = round(
            min(100.0, float(cv2.countNonZero(fg_mask)) / float(w * h) * 100.0), 2
        )

    contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = max(550.0, float(w * h) * 0.004)
    ranked_boxes: list[tuple[float, int, int, int, int]] = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = float(bw * bh)
        # Skip full-frame borders, thin horizontal lane markings, or HUD strips.
        if (
            area < min_area
            or area > float(w * h) * 0.65
            or bw > int(w * 0.78)
            or bh < 18
            or y < 22
            or y + bh > h - 18
        ):
            continue
        ranked_boxes.append((area, int(x), int(y), int(bw), int(bh)))

    ranked_boxes.sort(key=lambda item: item[0], reverse=True)
    annotated = img.copy()
    boxes: list[BoundingBox] = []
    dominant_color = "neutral"

    for idx, (area, x, y, bw, bh) in enumerate(ranked_boxes[:4]):
        roi = img[y : y + bh, x : x + bw]
        roi_color = _classify_hsv_color(roi)
        if idx == 0:
            dominant_color = roi_color
        hint_label = (
            hint_entities[idx].canonical_name
            if hint_entities and idx < len(hint_entities)
            else f"{roi_color} object"
            if roi_color != "neutral"
            else "foreground object"
        )
        conf = round(min(0.97, 0.68 + (area / float(w * h)) * 1.4), 2)
        boxes.append(BoundingBox(x=x, y=y, w=bw, h=bh, label=hint_label, confidence=conf))
        cv2.rectangle(annotated, (x, y), (x + bw, y + bh), _ACCENT_BGR, 2)
        tag = f"{hint_label.upper()} {conf:.2f}"
        tag_y = max(44, y - 6)
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.36, 1)
        cv2.rectangle(annotated, (x, tag_y - th - 6), (x + tw + 8, tag_y + 2), _ACCENT_BGR, -1)
        cv2.putText(
            annotated,
            tag,
            (x + 4, tag_y - 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.36,
            (10, 10, 10),
            1,
            cv2.LINE_AA,
        )

    ok, enc = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise RuntimeError("Failed to encode annotated frame.")

    metrics = VisionMetrics(
        width=w,
        height=h,
        brightness_mean=brightness_mean,
        lighting_mode=lighting_mode,
        motion_score_pct=motion_score_pct,
        dominant_hsv_color=dominant_color,
        boxes=boxes,
        caption_source=caption_source,
        opencv_version=get_opencv_version(),
    )
    return metrics, bytes(enc.tobytes())


def extract_video_keyframes_cv2(
    video_bytes: bytes, max_frames: int = 6
) -> list[tuple[float, bytes]]:
    """Decode uploaded video bytes with cv2.VideoCapture and sample evenly spaced JPEG keyframes."""
    suffix = ".mp4"
    tmp_path = ""
    keyframes: list[tuple[float, bytes]] = []
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(video_bytes)
            tmp_path = tmp.name

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise ValueError("OpenCV VideoCapture could not open the uploaded video file.")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 1.0
        if total_frames <= 0:
            idx = 0
            while len(keyframes) < max_frames:
                ret, frame = cap.read()
                if not ret:
                    break
                ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
                if ok:
                    keyframes.append((round(idx / fps, 2), bytes(buf.tobytes())))
                idx += 1
        else:
            count = max(1, min(max_frames, total_frames))
            indices = sorted(
                {int(round(i * (total_frames - 1) / max(1, count - 1))) for i in range(count)}
            )
            for frame_idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                ret, frame = cap.read()
                if not ret:
                    continue
                ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
                if ok:
                    keyframes.append((round(frame_idx / fps, 2), bytes(buf.tobytes())))
        cap.release()
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    if not keyframes:
        raise ValueError("No decodable video frames were extracted.")
    return keyframes


def generate_demo_patrol_mp4() -> tuple[bytes, list[dict[str, object]]]:
    """Create a real 5-frame MP4 patrol video via cv2.VideoWriter for 1-click live demo."""
    scenes: list[dict[str, object]] = [
        {
            "frame_id": "cv2-mp4-01",
            "zone": "Main Gate",
            "hour": 0,
            "minute": 1,
            "altitude_m": 24.0,
            "battery_pct": 88.0,
            "caption": "Person loitering at main gate with backpack",
            "entities": [
                NormalizedEntity(raw_text="person", category="person", canonical_name="person"),
                NormalizedEntity(raw_text="backpack", category="object", canonical_name="backpack"),
            ],
        },
        {
            "frame_id": "cv2-mp4-02",
            "zone": "Main Gate",
            "hour": 0,
            "minute": 6,
            "altitude_m": 26.0,
            "battery_pct": 81.0,
            "caption": "Blue Ford F-150 pickup truck entering main gate",
            "entities": [
                NormalizedEntity(
                    raw_text="blue Ford F-150",
                    category="vehicle",
                    canonical_name="blue Ford F150",
                    color="blue",
                    make_model="Ford F150",
                    vehicle_type="truck",
                ),
            ],
        },
        {
            "frame_id": "cv2-mp4-03",
            "zone": "Loading Dock",
            "hour": 0,
            "minute": 14,
            "altitude_m": 23.0,
            "battery_pct": 72.0,
            "caption": "White box truck backing into loading dock",
            "entities": [
                NormalizedEntity(
                    raw_text="white box truck",
                    category="vehicle",
                    canonical_name="white box truck",
                    color="white",
                    vehicle_type="truck",
                ),
            ],
        },
        {
            "frame_id": "cv2-mp4-04",
            "zone": "Restricted Vault",
            "hour": 0,
            "minute": 22,
            "altitude_m": 19.0,
            "battery_pct": 54.0,
            "caption": "Person loitering near restricted vault carrying ladder",
            "entities": [
                NormalizedEntity(raw_text="person", category="person", canonical_name="person"),
                NormalizedEntity(raw_text="ladder", category="object", canonical_name="ladder"),
            ],
        },
        {
            "frame_id": "cv2-mp4-05",
            "zone": "Loading Dock",
            "hour": 0,
            "minute": 31,
            "altitude_m": 22.0,
            "battery_pct": 16.0,
            "caption": "Blue Ford F150 spotted again near loading dock",
            "entities": [
                NormalizedEntity(
                    raw_text="blue Ford F150",
                    category="vehicle",
                    canonical_name="blue Ford F150",
                    color="blue",
                    make_model="Ford F150",
                    vehicle_type="truck",
                ),
            ],
        },
    ]

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp_path = tmp.name

        fourcc_fn = cv2.VideoWriter_fourcc  # type: ignore[attr-defined]
        writer = cv2.VideoWriter(tmp_path, fourcc_fn(*"mp4v"), 1.0, (_FRAME_W, _FRAME_H))
        if not writer.isOpened():
            raise RuntimeError("OpenCV VideoWriter failed to initialize mp4v codec.")

        for sc in scenes:
            hh = int(str(sc["hour"]))
            mm = int(str(sc["minute"]))
            jpeg = render_synthetic_drone_frame(
                frame_id=str(sc["frame_id"]),
                zone=str(sc["zone"]),
                timestamp_utc=f"{hh:02d}:{mm:02d} UTC",
                hour_utc=hh,
                altitude_m=float(str(sc["altitude_m"])),
                battery_pct=float(str(sc["battery_pct"])),
                entities=sc["entities"],  # type: ignore[arg-type]
            )
            frame_bgr = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame_bgr is not None:
                writer.write(frame_bgr)
        writer.release()
        mp4_bytes = Path(tmp_path).read_bytes()
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    return mp4_bytes, scenes


def describe_frame_vlm(
    image_bytes: bytes,
    metrics: VisionMetrics,
    fallback_caption: str | None = None,
) -> tuple[str, Literal["gemini-vision", "huggingface-blip", "opencv-hybrid"]]:
    """Generate a frame caption via Gemini Vision, Hugging Face BLIP API, or OpenCV hybrid."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={gemini_key}"
        )
        body = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "Describe this drone security frame in one short factual sentence "
                                "naming vehicles (color/type), people, and objects."
                            )
                        },
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 90},
        }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(url, json=body)
                if resp.status_code == 200:
                    data = resp.json()
                    cands = data.get("candidates") or []
                    if cands:
                        parts = cands[0].get("content", {}).get("parts") or []
                        text = " ".join(str(p.get("text", "")).strip() for p in parts).strip()
                        if text:
                            return text, "gemini-vision"
        except Exception:
            pass

    hf_token = os.getenv("HF_TOKEN", "").strip()
    if hf_token:
        hf_url = (
            "https://api-inference.huggingface.co/models/Salesforce/blip-image-captioning-large"
        )
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    hf_url,
                    headers={"Authorization": f"Bearer {hf_token}"},
                    content=image_bytes,
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, list) and payload:
                        gen_text = str(payload[0].get("generated_text", "")).strip()
                        if gen_text:
                            return gen_text, "huggingface-blip"
        except Exception:
            pass

    if fallback_caption and fallback_caption.strip():
        return fallback_caption.strip(), "opencv-hybrid"

    color_word = f"{metrics.dominant_hsv_color} " if metrics.dominant_hsv_color != "neutral" else ""
    box_count = len(metrics.boxes)
    label_hint = metrics.boxes[0].label if metrics.boxes else "activity"
    return (
        f"OpenCV ({metrics.lighting_mode}): detected {box_count} region(s), "
        f"{color_word}{label_hint}, motion {metrics.motion_score_pct:.1f}%."
    ), "opencv-hybrid"
