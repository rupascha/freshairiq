from pathlib import Path
from custom_components.freshairiq.const import MOISTURE_SOURCES, DEFAULT_GOAL_PRIORITIES
from custom_components.freshairiq.moisture_source import source_label
from tests._source import module_source

ROOT=Path(__file__).parents[1]

def test_laundry_drying_is_backend_contract_not_frontend_only():
    assert "laundry_drying" in MOISTURE_SOURCES
    assert source_label(["laundry_drying"]) == "Wäsche trocknen"

def test_mechanical_exhaust_is_first_class_session_and_learning_mode():
    src=module_source("coordinator")
    assert 'mechanical_exhaust_active = _entity_active' in src
    assert '"mechanical_exhaust" if mechanical_exhaust_active' in src
    assert 'session_mode in {"open", "tilted", "cross", "mechanical_exhaust"}' in src
    assert '"mechanical_exhaust": 0.02' in src

def test_co2_and_exhaust_are_in_primary_native_room_section():
    # 1.1.0 (owner order "zusammengehörige Einstellungen an einem Ort"): CO2 sits with the room's air quality sensors, the
    # exhaust fan with its control, run-on and limits – in that order – each in its own section of every room form
    src=module_source("config_flow")
    section=src[src.index('def _room_sections'):src.index('# 1.1.0: the room pages')]
    block=lambda name, nxt: section[section.index(f'"{name}": ('):section.index(f'"{nxt}": (')]
    assert 'CONF_ROOM_CO2' in block("optional_sensors", "exhaust") and 'CONF_ROOM_CO2' not in block("sensors", "geometry")
    exhaust=block("exhaust", "optional_actuators")
    order=[exhaust.index(k) for k in ("CONF_ROOM_EXHAUST_FAN,", "CONF_ROOM_EXHAUST_FAN_CONTROL", "CONF_ROOM_EXHAUST_FAN_FOLLOW_UP", "CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE")]
    assert order == sorted(order)
    assert 'CONF_ROOM_EXHAUST' not in section[:section.index('"exhaust": (')]

# test_dashboard_has_goal_tracker_and_all_room_edit_fields: retired — dashboard settings removed in 0.26.4.3 (single settings surface: Devices & services); intent now covered by ha_tests/test_retired_replacements_20261016.py::test_room_form_has_goal_ranking_target_temperature_and_mechanical_ventilation (goal tracker: tests/test_hotfix_026214_rooms_render_and_ui.py::test_goal_tracker_uses_existing_language_helper)

def test_de_en_native_translations_cover_new_contract():
    for lang in ('de','en'):
        src=(ROOT/f'custom_components/freshairiq/translations/{lang}.json').read_text()
        for token in ('goal_priorities','target_temperature_mode','target_temperature_fallback','exhaust_fan','co2'):
            assert token in src

def test_default_goal_order_is_complete():
    assert set(DEFAULT_GOAL_PRIORITIES)=={"humidity","co2","temperature"}
