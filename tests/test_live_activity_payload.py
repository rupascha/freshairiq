"""iOS Live Activity push: compact payload contract (pure logic)."""
from __future__ import annotations

from datetime import datetime

from custom_components.freshairiq.live_activity_payload import (
    CONF_LIVE_ACTIVITY_WEBHOOK,
    MAX_LIVE_ACTIVITY_ROOMS,
    build_live_activity_payload,
    live_activity_webhook_url,
    payload_signature,
)


def _room(key="schlaf", name="Schlafzimmer", action="Ventilate", **extra):
    return {"key": key, "name": name, "action": action, "humidity": 61, "temperature": "20.1",
            "potential_ml": 120, "mould_level": "Low", "surface_rh": 66, "active": False,
            "data_quality": "ok", "recommendation_reasons": ["Raumluftfeuchte 61 %"], **extra}


def _data(rooms, iq=None, **extra):
    data = {
        "rooms": {r["key"]: r for r in rooms},
        "status": "ventilate",
        "status_text": "Jetzt lüften",
        "intelligent_recommendation": iq if iq is not None else {
            "kind": "ventilate", "status": "ventilate", "title": "Jetzt lüften",
            "instruction": "Schlafzimmer öffnen · ca. 15 min", "summary": "Feuchte reduzieren",
            "room_keys": ["schlaf"], "room_names": ["Schlafzimmer"], "duration_min": 15,
        },
        "remaining_duration_min": 9,
        "next_5_min_effect_ml": 30,
    }
    data.update(extra)
    return data


def test_payload_carries_house_and_room_wording():
    payload = build_live_activity_payload(_data([_room()]), entry_id="e1", now=datetime(2026, 12, 21, 12, 0))
    assert payload["api"] == "freshairiq_live_activity_v1"
    assert payload["entry_id"] == "e1"
    assert payload["house"]["title"] == "Jetzt lüften"
    assert payload["house"]["instruction"] == "Schlafzimmer öffnen · ca. 15 min"
    assert payload["house"]["room_names"] == ["Schlafzimmer"]
    assert payload["remaining_duration_min"] == 9
    assert payload["rooms"] == [{
        "room_key": "schlaf", "room_name": "Schlafzimmer", "recommendation": "ventilate",
        "label": "Bitte lüften", "message": "Schlafzimmer: Bitte lüften.",
        "duration_min": None, "ventilation_active": False,
    }]


def test_house_aligned_recommendation_wins_over_raw_action():
    payload = build_live_activity_payload(
        _data([_room(action="Ventilate", house_aligned_action="ventilate_later")]), entry_id="e1")
    room = payload["rooms"][0]
    assert room["recommendation"] == "ventilate_later"
    assert room["label"] == "Lüften möglich, noch warten"


def test_payload_english_language():
    payload = build_live_activity_payload(_data([_room()], output_language="en"), entry_id="e1")
    assert payload["language"] == "en"
    assert payload["rooms"][0]["label"] == "Please air the room"


def test_okay_rooms_are_left_out():
    payload = build_live_activity_payload(
        _data([_room(action="Okay"), _room(key="bad", name="Bad", action="Close")]), entry_id="e1")
    assert [r["room_key"] for r in payload["rooms"]] == ["bad"]
    assert payload["rooms"][0]["recommendation"] == "close"


def test_room_cap():
    rooms = [_room(key=f"r{i}", name=f"Raum {i}", action="Ventilate") for i in range(MAX_LIVE_ACTIVITY_ROOMS + 3)]
    payload = build_live_activity_payload(_data(rooms), entry_id="e1")
    assert len(payload["rooms"]) == MAX_LIVE_ACTIVITY_ROOMS


def test_signature_ignores_countdown_but_not_action_change():
    base = build_live_activity_payload(_data([_room()]), entry_id="e1")
    counted = build_live_activity_payload(
        _data([_room()], intelligent_recommendation={
            "kind": "ventilate", "status": "ventilate", "title": "Jetzt lüften",
            "instruction": "Schlafzimmer öffnen · ca. 14 min", "summary": "Feuchte reduzieren",
            "room_keys": ["schlaf"], "room_names": ["Schlafzimmer"], "duration_min": 15,
        }), entry_id="e1")
    changed = build_live_activity_payload(
        _data([_room(action="Close")]), entry_id="e1")
    assert payload_signature(base) == payload_signature(counted)
    assert payload_signature(base) != payload_signature(changed)


def test_payload_without_house_recommendation_and_broken_room():
    data = _data([_room()])
    data["rooms"]["kaputt"] = "kein-dict"
    del data["intelligent_recommendation"]
    payload = build_live_activity_payload(data, entry_id="e1")
    assert "house" not in payload
    assert payload["status"] == "ventilate"
    assert payload["rooms"][0]["room_key"] == "schlaf"


def test_webhook_url_helper():
    class Entry:
        options = {CONF_LIVE_ACTIVITY_WEBHOOK: "https://pushcut.example/hook"}
    assert live_activity_webhook_url(Entry()) == "https://pushcut.example/hook"

    class Empty:
        options = {}
    assert live_activity_webhook_url(Empty()) == ""
