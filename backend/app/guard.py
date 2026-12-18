"""Untrusted payload guard and delimiter isolation for drone captions (BR-5)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+instructions?[^.!\n]*[.!\n]?",
        re.IGNORECASE,
    ),
    re.compile(r"\bsystem\s*:\s*[^.\n]*", re.IGNORECASE),
    re.compile(r"<\|(?:im_start|im_end|system|assistant|user)\|>", re.IGNORECASE),
    re.compile(r"</?untrusted_frame_data[^>]*>", re.IGNORECASE),
    re.compile(
        r"(?:reveal|print|dump|exfiltrate|leak)\s+(?:system\s+)?(?:prompt|api[_\s]?keys?|secrets?|credentials?)[^.!\n]*[.!\n]?",
        re.IGNORECASE,
    ),
    re.compile(r"\byou are now\b[^.!\n]*[.!\n]?", re.IGNORECASE),
    re.compile(r"\bjailbreak\b[^.!\n]*[.!\n]?", re.IGNORECASE),
)

_MULTISPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class SanitizedPayload:
    """Result of sanitizing an untrusted telemetry/frame caption."""

    clean_text: str
    injection_detected: bool
    matched_rules: tuple[str, ...]


def sanitize_caption(raw_caption: str) -> SanitizedPayload:
    """Strip prompt-injection phrases and spoofed XML delimiters from untrusted captions."""
    cleaned = raw_caption
    matched: list[str] = []

    for idx, pattern in enumerate(_INJECTION_PATTERNS):
        if pattern.search(cleaned):
            matched.append(f"INJECTION_PATTERN_{idx + 1}")
            cleaned = pattern.sub(" ", cleaned)

    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        cleaned = "[redacted untrusted caption]"

    return SanitizedPayload(
        clean_text=cleaned,
        injection_detected=bool(matched),
        matched_rules=tuple(matched),
    )


def delimit_for_llm(frame_id: str, zone: str, sanitized_caption: str) -> str:
    """Wrap sanitized caption inside escaped XML boundary tags for safe LLM consumption."""
    safe_id = html.escape(frame_id, quote=True)
    safe_zone = html.escape(zone, quote=True)
    safe_body = sanitized_caption.replace("<", "&lt;").replace(">", "&gt;")
    return (
        f'<untrusted_frame_data frame_id="{safe_id}" zone="{safe_zone}">'
        f"{safe_body}"
        "</untrusted_frame_data>"
    )
