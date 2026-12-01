"""Regression guards for v0.25.2.22 opening conflict and attic-apartment hotfix."""
from __future__ import annotations

from copy import deepcopy

from custom_components.freshairiq.const import PROPERTY_TYPES
from custom_components.freshairiq.forecast import _property_background_factor
from custom_components.freshairiq.opening_strategy import enrich_opening_recommendation


def test_single_open_cooling_candidate_is_never_told_open_and_close():
    opening = {
        "entity_id": "binary_sensor.sz_fenster", "name": "SZ-Fenster",
        "available": True, "is_open": True, "delta_g_m3": -0.4,
        "potential_ml": 0, "moisture_effect_next_5_min_ml": -2,
        "temperature_effect_next_5_min_c": -1.6,
        "ventilation_candidate": False, "cooling_candidate": True,
    }
    rooms = {"bedroom": {"name": "Schlafzimmer", "active": True, "delta_g_m3": -0.4, "opening_assessments": [opening]}}
    rec = {"kind": "close", "status": "close_windows", "title": "Schließen", "instruction": "Schlafzimmer schließen", "room_keys": ["bedroom"], "reasons": []}
    out = enrich_opening_recommendation(deepcopy(rec), rooms, {"operating_profile": "comfort", "close_delta": 0.4})
    assert out["kind"] == "close"
    assert out["status"] == "close_windows"
    assert "offen lassen" not in out.get("instruction", "")


def test_mixed_openings_still_keep_good_path_and_close_only_harmful_path():
    good = {"name":"Gut", "available":True, "is_open":True, "delta_g_m3":2.0, "moisture_effect_next_5_min_ml":30, "temperature_effect_next_5_min_c":-0.2, "ventilation_candidate":True, "cooling_candidate":False}
    bad = {"name":"Schlecht", "available":True, "is_open":True, "delta_g_m3":-0.5, "moisture_effect_next_5_min_ml":-8, "temperature_effect_next_5_min_c":-0.2, "ventilation_candidate":False, "cooling_candidate":False}
    rooms={"r":{"name":"Raum","active":True,"opening_assessments":[good,bad]}}
    rec={"kind":"continue","status":"ventilation_running","instruction":"Raum offen lassen","room_keys":["r"],"reasons":[]}
    out=enrich_opening_recommendation(rec, rooms, {"operating_profile":"comfort","close_delta":0.4})
    assert "Gut offen lassen" in out["instruction"]
    assert "Schlecht schließen" in out["instruction"]


def test_attic_apartment_is_supported_without_changing_existing_apartment_prior():
    assert "apartment" in PROPERTY_TYPES
    assert "attic_apartment" in PROPERTY_TYPES
    assert _property_background_factor({"property_type":"attic_apartment"}) == _property_background_factor({"property_type":"apartment"}) == 0.85


def test_instructions_name_windows_and_doors_never_raw_ids_or_technical_contact_names():
    # 15 (0.26.7.3): "Bad: Fenster offen lassen" instead of "Bad: Bad Fenster Opening state offen lassen" or an entity ID
    from custom_components.freshairiq.close_wording import opening_name, opening_word

    bad = {"name": "Bad", "contact_entities": ["binary_sensor.bad_fenster_opening_state"]}
    assert opening_name("Bad Fenster Opening state", "binary_sensor.bad_fenster_opening_state", bad) == "Fenster"
    assert opening_name("Fensterkontakt Bad", "binary_sensor.x", bad) == "Fenster"
    assert opening_name("binary_sensor.bad_fenster_opening_state", "binary_sensor.bad_fenster_opening_state", bad) == "Fenster"
    assert opening_name("Opening state", "binary_sensor.contact_1", bad) == "Fenster/Tür"  # no name, no stated kind
    assert opening_name(None, "binary_sensor.contact_1", bad, fallback=False) == ""
    flur = {"name": "Flur", "contact_entities": ["a", "b"], "contact_kinds": {"a": "door", "b": "door"}}
    assert opening_word(flur) == "Türen" and opening_word(flur, ["a"]) == "Tür"
    assert opening_word({"contact_entities": ["a", "b"], "contact_kinds": {"a": "window", "b": "door"}}) == "Fenster und Tür"
    assert opening_word({"contact_entities": ["x", "y"]}) == "Fenster/Türen" and opening_word({"name": "Keller"}) == ""

    def item(entity, name, delta, effect, **extra):
        return {"entity_id": entity, "name": name, "available": True, "is_open": True, "delta_g_m3": delta,
                "moisture_effect_next_5_min_ml": effect, "temperature_effect_next_5_min_c": -0.2,
                "ventilation_candidate": delta > 0, "cooling_candidate": False, **extra}
    good = item("binary_sensor.bad_fenster_s", "Bad Fenster Opening state", 2.0, 30, orientation="s")
    harmful = item("binary_sensor.bad_fenster_n", "Fenster Bad Opening", -0.5, -8, orientation="n")
    rooms = {"bad": {"name": "Bad", "active": True, "opening_state": "tilted", "opening_assessments": [good, harmful]}}
    rec = {"kind": "continue", "status": "ventilation_running", "instruction": "Bad offen lassen", "room_keys": ["bad"], "reasons": []}
    out = enrich_opening_recommendation(deepcopy(rec), rooms, {"operating_profile": "comfort", "close_delta": 0.4})
    assert out["instruction"] == "Bad: Fenster Süd gekippt lassen · Fenster Nord schließen"
    assert "binary_sensor" not in str(out["reasons"]) and "Opening state" not in str(out["reasons"])
    # before opening: a door and an unnamed contact
    door = item("binary_sensor.flur_tuer", "", 2.0, 30, is_open=False)
    other = item("binary_sensor.contact_7", "binary_sensor.contact_7", 2.0, 29, is_open=False)
    rooms = {"flur": {"name": "Flur", "active": False, "contact_kinds": {"binary_sensor.flur_tuer": "door"}, "opening_assessments": [door, other]}}
    rec = {"kind": "ventilate", "status": "ventilate", "instruction": "Flur öffnen", "room_keys": ["flur"], "reasons": []}
    out = enrich_opening_recommendation(deepcopy(rec), rooms, {"operating_profile": "comfort", "close_delta": 0.4})
    assert out["instruction"] == "Flur: Fenster/Türen öffnen"
    assert out["opening_guidance"][0]["preferred"] == ["binary_sensor.flur_tuer", "binary_sensor.contact_7"]  # IDs stay in metadata only
