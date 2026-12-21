"""Pure payload builder for the iOS Live Activity push (see live_activity.py).

Kept free of Home Assistant imports so the contract is covered by the pure
logic test suite.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .automation_events import (
    house_payload,
    house_signature,
    recommendation_payload,
    room_payload,
)

LIVE_ACTIVITY_API = "freshairiq_live_activity_v1"
LIVE_ACTIVITY_SCHEMA_VERSION = 1
# Keep the pushed document small: Live Activities have little screen space.
MAX_LIVE_ACTIVITY_ROOMS = 12

# Entry-option key holding the webhook URL. Deliberately NOT part of
# DEFAULT_OPTIONS: the URL usually contains a secret token, so it must stay
# out of diagnostics snapshots (_SAFE_OPTION_KEYS) and default exports. The
# options flow keeps unknown keys, so the value survives settings saves and
# "reset defaults" (unknown keys are preserved there on purpose).
CONF_LIVE_ACTIVITY_WEBHOOK = "live_activity_webhook_url"

# Per-room states that carry no instruction for the user and are left out of
# the Live Activity to keep it readable.
_SKIP_ROOM_RECOMMENDATIONS = {"", "unknown", "okay", "monitor_only"}


def live_activity_webhook_url(entry: Any) -> str:
    """Configured push URL of a config entry, or "" when disabled."""
    return str(dict(getattr(entry, "options", {}) or {}).get(CONF_LIVE_ACTIVITY_WEBHOOK) or "").strip()


def _language(data: dict[str, Any]) -> str:
    return "en" if str(data.get("output_language") or "").lower() == "en" else "de"


def _room_summaries(data: dict[str, Any], *, entry_id: str) -> list[dict[str, Any]]:
    """Compact per-room action list in the user's language (dashboard wording)."""
    language = _language(data)
    rooms = data.get("rooms") if isinstance(data.get("rooms"), dict) else {}
    out: list[dict[str, Any]] = []
    for room in rooms.values():
        if not isinstance(room, dict):
            continue
        if room.get("house_aligned_action") is None:
            # Rooms without a house-aligned recommendation still carry their
            # raw action; fall back to the room-action wording.
            payload = room_payload(room, previous_action=None, language=language, entry_id=entry_id)
            code = str(payload.get("action") or "")
            label = str(payload.get("action_label") or "")
        else:
            payload = recommendation_payload(room, previous_recommendation=None, language=language, entry_id=entry_id)
            code = str(payload.get("recommendation") or "")
            label = str(payload.get("recommendation_label") or "")
        if code in _SKIP_ROOM_RECOMMENDATIONS:
            continue
        out.append({
            "room_key": str(payload.get("room_key") or ""),
            "room_name": str(payload.get("room_name") or ""),
            "recommendation": code,
            "label": label,
            "message": str(payload.get("message") or ""),
            "duration_min": payload.get("recommended_duration_min"),
            "ventilation_active": bool(payload.get("ventilation_active")),
        })
        if len(out) >= MAX_LIVE_ACTIVITY_ROOMS:
            break
    return out


def build_live_activity_payload(data: dict[str, Any], *, entry_id: str, now: datetime | None = None) -> dict[str, Any]:
    """Compact document for an iOS Live Activity webhook (Pushcut & friends)."""
    iq = data.get("intelligent_recommendation") if isinstance(data.get("intelligent_recommendation"), dict) else {}
    payload: dict[str, Any] = {
        "api": LIVE_ACTIVITY_API,
        "schema_version": LIVE_ACTIVITY_SCHEMA_VERSION,
        "entry_id": entry_id,
        "updated_at": (now or datetime.now().astimezone()).isoformat(),
        "language": _language(data),
        "status": str(data.get("status") or ""),
        "status_text": str(data.get("status_text") or ""),
    }
    if iq:
        payload["house"] = house_payload(iq, previous_kind=None, data=data, entry_id=entry_id)
    payload["remaining_duration_min"] = data.get("remaining_duration_min")
    payload["next_5_min_effect_ml"] = data.get("next_5_min_effect_ml")
    payload["rooms"] = _room_summaries(data, entry_id=entry_id)
    return payload


def payload_signature(payload: dict[str, Any]) -> str:
    """Change identity ignoring the running countdown (like ``house_signature``)."""
    house = payload.get("house") if isinstance(payload.get("house"), dict) else {}
    rooms = payload.get("rooms") if isinstance(payload.get("rooms"), list) else []
    room_part = ";".join(
        f"{room.get('room_key')}:{room.get('recommendation')}" for room in rooms if isinstance(room, dict)
    )
    return f"{house_signature(house)}|{room_part}|{payload.get('status')}"
