import json
from pathlib import Path
from tests._source import module_source

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components/freshairiq"
FLOW = module_source("config_flow")
CARD = (COMP / "frontend/freshairiq-card.js").read_text(encoding="utf-8")


def test_laundry_drying_is_localized_in_both_languages():
    de = json.loads((COMP / "translations/de.json").read_text(encoding="utf-8"))
    en = json.loads((COMP / "translations/en.json").read_text(encoding="utf-8"))
    assert de["selector"]["moisture_source"]["options"]["laundry_drying"] == "Wäsche aufhängen / trocknen"
    assert en["selector"]["moisture_source"]["options"]["laundry_drying"] == "Hang / dry laundry"


# test_dashboard_entity_selection_uses_integrated_ha_search_picker: retired — dashboard settings removed in 0.26.4.3 (single settings surface: Devices & services); intent now covered by ha_tests/test_retired_replacements_20261016.py::test_every_room_entity_field_uses_the_ha_entity_picker


def test_primary_room_settings_include_co2_exhaust_thermostat_and_temperature_targets():
    # 1.1.0: thermostat and temperature target belong to airing & closing, CO2 to the air quality sensors, the exhaust fan to
    # its own group with the control – every room form shows them (full form and the room pages)
    section = FLOW[FLOW.index("def _room_sections"):FLOW.index("# 1.1.0: the room pages")]
    block = lambda name, nxt: section[section.index(f'"{name}": ('):section.index(f'"{nxt}": (')]
    assert "CONF_ROOM_CLIMATE" in block("properties", "mould") and "CONF_ROOM_TARGET_TEMPERATURE_MODE" in block("properties", "mould")
    assert "CONF_ROOM_CO2" in block("optional_sensors", "exhaust")
    assert "CONF_ROOM_EXHAUST_FAN" in block("exhaust", "optional_actuators")
    assert "CONF_ROOM_CLIMATE" not in block("optional_actuators", "automation")


def test_native_goal_priorities_show_complete_ranked_order():
    block = FLOW[FLOW.index('def _goal_priority_schema'):FLOW.index('def _room_schema')]
    assert 'goal_priority_{idx}' in block
    assert 'wizard_back' in block
    assert 'goal_to_move' not in block
    assert 'move_direction' not in block
    assert 'duplicate_goal_order' in block
