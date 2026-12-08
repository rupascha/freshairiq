"""Broader real-Home-Assistant flow surface coverage for FreshAirIQ.

The tests in this module intentionally focus on exercising the existing flow
contract. They do not introduce new configuration behaviour.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.freshairiq.const import (
    CONF_CONTACT_MODE,
    CONF_OUTDOOR_WEATHER,
    CONF_ROOM_CONTACTS,
    CONF_ROOM_FLOOR,
    CONF_ROOM_HUMIDITY,
    CONF_ROOM_INCLUDE_CALCULATIONS,
    CONF_ROOM_NAME,
    CONF_ROOM_TEMPERATURE,
    CONF_ROOM_VOLUME,
    CONTACT_MODE_ANY,
    DOMAIN,
)


def _room(name: str = "Wohnzimmer", *, key: str = "wohnzimmer") -> dict:
    """Return a representative persisted room row."""
    return {
        "key": key,
        CONF_ROOM_NAME: name,
        CONF_ROOM_TEMPERATURE: f"sensor.{key}_temperature",
        CONF_ROOM_HUMIDITY: f"sensor.{key}_humidity",
        CONF_ROOM_CONTACTS: [f"binary_sensor.{key}_window"],
        CONF_CONTACT_MODE: CONTACT_MODE_ANY,
        CONF_ROOM_VOLUME: 55.0,
        CONF_ROOM_FLOOR: "EG",
        CONF_ROOM_INCLUDE_CALCULATIONS: True,
    }


def _entry(*, rooms: list[dict] | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_OUTDOOR_WEATHER: "weather.home",
            "rooms": list(rooms or []),
            "levels": ["EG"],
        },
        options={},
    )


async def _open_options_path(hass, entry: MockConfigEntry, *steps: str):
    """Open a fresh options flow and navigate through menu steps."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    for step in steps:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": step}
        )
    return result


@pytest.mark.parametrize(
    ("section", "expected_options"),
    [
        # 1.1.0: the settings in the order a home is set up – each menu holds one task area
        ("home_setup", {"building", "residents", "levels", "back_to_main"}),
        ("ventilation_settings", {"closing", "profile", "recommendation_priorities", "threshold", "forecast", "back_to_main"}),
        ("air_quality_settings", {"air_quality", "cross_ventilation", "open_connections", "back_to_main"}),
        # Test note (0.26.7.0, owner request: optional global automation lock): with the devices since 1.1.0
        ("devices_settings", {"room_devices_select", "shading", "automation_lock", "back_to_main"}),
        ("data_learning_settings", {"statistics", "learning", "diagnostics_sharing", "back_to_main"}),
        ("maintenance", {"reset_learning", "reset_defaults", "back_to_main"}),
    ],
)
async def test_options_main_sections_are_reachable(
    hass, section: str, expected_options: set[str]
) -> None:
    """Every top-level options section opens as a usable HA menu."""
    entry = _entry(rooms=[_room()])
    entry.add_to_hass(hass)

    result = await _open_options_path(hass, entry, section)

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == section
    assert set(result["menu_options"]) == expected_options


async def test_options_main_menu_runs_from_the_basics_to_the_details(hass) -> None:
    entry = _entry(rooms=[_room()])
    entry.add_to_hass(hass)
    result = await _open_options_path(hass, entry)
    assert result["menu_options"] == ["outdoor", "home_setup", "rooms", "ventilation_settings", "mould", "air_quality_settings",
                                      "devices_settings", "notifications", "energy", "data_learning_settings", "maintenance", "model", "finish"]


@pytest.mark.parametrize(
    "path",
    [
        ("outdoor",),
        ("home_setup", "building"),
        ("home_setup", "residents"),
        ("home_setup", "levels"),
        ("ventilation_settings", "closing"),
        ("ventilation_settings", "profile"),
        ("ventilation_settings", "forecast"),
        ("ventilation_settings", "threshold"),
        ("mould",),
        ("air_quality_settings", "air_quality"),
        ("air_quality_settings", "cross_ventilation"),
        ("devices_settings", "room_devices_select"),
        ("devices_settings", "shading"),
        ("devices_settings", "automation_lock"),
        ("notifications",),
        ("energy",),
        ("data_learning_settings", "statistics"),
        ("data_learning_settings", "learning"),
        ("data_learning_settings", "diagnostics_sharing"),
        ("maintenance", "reset_learning"),
        ("maintenance", "reset_defaults"),
        ("model",),
    ],
)
async def test_options_leaf_pages_render_without_configuration_errors(hass, path: tuple[str, ...]) -> None:
    """All user-visible option leaves can render from persisted data."""
    entry = _entry(rooms=[_room()])
    entry.add_to_hass(hass)

    result = await _open_options_path(hass, entry, *path)

    assert result["type"] in {FlowResultType.FORM, FlowResultType.MENU}
    assert result["step_id"] == path[-1]
    if result["type"] is FlowResultType.FORM:
        # Home Assistant 2026.x reports a form without errors as ``errors=None``.
        assert not result.get("errors")


async def test_options_rooms_menu_exposes_structural_actions(hass) -> None:
    """Room management exposes add/sort/remove only when rooms exist."""
    entry = _entry(rooms=[_room()])
    entry.add_to_hass(hass)

    result = await _open_options_path(hass, entry, "rooms")

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "rooms"
    assert result["menu_options"] == ["room_select", "add_room", "import_ha_rooms", "edit_room_select", "sort_rooms", "remove_room", "back_to_main"]


async def test_options_empty_rooms_menu_only_offers_add(hass) -> None:
    """Empty installations must not expose impossible sort/remove actions."""
    entry = _entry()
    entry.add_to_hass(hass)

    result = await _open_options_path(hass, entry, "rooms")

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "rooms"
    assert set(result["menu_options"]) == {"add_room", "import_ha_rooms", "back_to_main"}


def _room_sections(name: str, prefix: str, volume: float) -> dict:
    """Input of the sectioned quick-add room form (identity/sensors/geometry)."""
    return {
        "identity": {CONF_ROOM_NAME: name, CONF_ROOM_FLOOR: "EG", CONF_ROOM_INCLUDE_CALCULATIONS: True},
        "sensors": {
            CONF_ROOM_TEMPERATURE: [f"sensor.{prefix}_temperature"],
            CONF_ROOM_HUMIDITY: [f"sensor.{prefix}_humidity"],
            CONF_ROOM_CONTACTS: [],
            CONF_CONTACT_MODE: CONTACT_MODE_ANY,
        },
        "geometry": {CONF_ROOM_VOLUME: volume},
    }


async def _open_create_room(hass, entry: MockConfigEntry):
    """The native room flow starts with a menu: create manually or import from HA."""
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "room"),
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert set(result["menu_options"]) == {"create_room", "import_ha_room"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"next_step_id": "create_room"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "create_room"
    return result


async def test_native_room_subentry_can_add_room_without_contacts(hass) -> None:
    """A native room subentry can create a simple sensor-only room."""
    entry = _entry()
    entry.add_to_hass(hass)

    result = await _open_create_room(hass, entry)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _room_sections("Schlafzimmer", "schlafzimmer", 42.0)
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Schlafzimmer"
    assert result["data"][CONF_ROOM_NAME] == "Schlafzimmer"
    await hass.async_block_till_done()  # the room list is synchronised by the entry update listener
    assert entry.data["rooms"][0][CONF_ROOM_NAME] == "Schlafzimmer"


async def test_native_room_subentry_validation_error_recovers(hass) -> None:
    """Validation errors stay correctable in the same subentry flow; a duplicate
    room name is accepted with a unique key (behaviour since the first release)."""
    entry = _entry(rooms=[_room()])
    entry.add_to_hass(hass)

    result = await _open_create_room(hass, entry)
    missing_volume = _room_sections("Wohnzimmer", "other", 30.0)
    missing_volume["geometry"] = {}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], missing_volume)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "create_room"
    assert result["errors"] == {"base": "room_volume_required"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _room_sections("Wohnzimmer", "other", 30.0)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Wohnzimmer"
    await hass.async_block_till_done()
    keys = [room["key"] for room in entry.data["rooms"]]
    assert keys == ["wohnzimmer", "wohnzimmer_2"]


# ---- 1.1.0: the five tasks of the settings reorganisation, done the way a user does them ----
from ha_tests.test_cov_options_flow import _entry as _opt_entry, _open, _room as _opt_room, _submit  # noqa: E402

WALL = "sensor.bad_wand"
WINDOW = "binary_sensor.bad_fenster"


def _defaults_of(result) -> dict:
    """What the frontend sends back for an untouched page: every section with its shown values."""
    out = {}
    for key, value in result["data_schema"].schema.items():
        inner = getattr(value, "schema", None)
        if inner is None:
            continue
        fields = {}
        for field in inner.schema:
            suggested = (field.description or {}).get("suggested_value") if hasattr(field, "description") else None
            default = field.default() if field.default is not vol.UNDEFINED else None
            value_ = suggested if suggested not in (None, "") else default
            if value_ not in (None, "", []):
                fields[str(field)] = value_
        out[str(key)] = fields
    return out


def _bath(**extra) -> dict:
    room = _opt_room("Bad", key="bad")
    room.update({CONF_ROOM_CONTACTS: [WINDOW], "contact_orientations": {WINDOW: "s"}, "contact_delays": {WINDOW: 30},
                 "exhaust_fan": ["fan.bad"], "exhaust_fan_control": "moisture_source",
                 "exhaust_fan_follow_up_min": 7, "exhaust_fan_external_lock": "input_boolean.urlaub", **extra})
    return room


async def _bath_menu(hass, entry):
    result = await _open(hass, entry, "rooms", "room_select")
    assert result["step_id"] == "room_select"
    result = await _submit(hass, result, {"room": "bad"})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "room_menu"
    return result


async def test_task_set_up_a_room_on_the_phone_with_the_basics_only(hass) -> None:
    entry = _opt_entry(rooms=[])
    entry.add_to_hass(hass)
    result = await _open(hass, entry, "rooms", "add_room")
    names = [str(k) for k in result["data_schema"].schema]
    assert names[:3] == ["identity", "sensors", "geometry"]                     # the basics open first, every task after them
    collapsed = {str(k): v.options.get("collapsed") for k, v in result["data_schema"].schema.items()}
    assert [n for n in names if not collapsed[n]] == ["identity", "sensors", "geometry"]
    result = await _submit(hass, result, {"identity": {CONF_ROOM_NAME: "Bad", CONF_ROOM_FLOOR: "EG", CONF_ROOM_INCLUDE_CALCULATIONS: True},
                                          "sensors": {CONF_ROOM_TEMPERATURE: ["sensor.bad_t"], CONF_ROOM_HUMIDITY: ["sensor.bad_h"]},
                                          "geometry": {CONF_ROOM_VOLUME: 12.0}})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "rooms"   # done: no contact, no further page needed
    room = entry.data["rooms"][0]
    assert (room[CONF_ROOM_NAME], room[CONF_ROOM_VOLUME], room[CONF_ROOM_CONTACTS]) == ("Bad", 12.0, [])
    # a passive room without sensors is still possible
    result = await _open(hass, entry, "rooms", "add_room")
    result = await _submit(hass, result, {"identity": {CONF_ROOM_NAME: "Keller", CONF_ROOM_INCLUDE_CALCULATIONS: False}, "sensors": {}, "geometry": {}})
    assert result["step_id"] == "rooms" and entry.data["rooms"][1][CONF_ROOM_INCLUDE_CALCULATIONS] is False


async def test_task_change_only_the_minimum_temperature_of_the_bath(hass) -> None:
    entry = _opt_entry(rooms=[_bath(**{"wall_temperature_sensors": [WALL]})], options={"airing_min_room_temp_c": 16.0})
    entry.add_to_hass(hass)
    before = dict(entry.data["rooms"][0])
    menu = await _bath_menu(hass, entry)
    assert menu["menu_options"] == ["room_basics", "room_ventilation", "room_mould", "room_openings", "room_devices", "room_priorities", "back_to_rooms"]
    assert menu["description_placeholders"]["min_temperature"] == "16 °C · house standard"           # the effective value and its origin
    page = await _submit(hass, menu, {"next_step_id": "room_ventilation"})
    assert page["step_id"] == "room_ventilation" and [str(k) for k in page["data_schema"].schema] == ["properties"]
    fields = [str(k) for k in next(iter(page["data_schema"].schema.values())).schema.schema]
    assert fields[:2] == ["close_strategy", "room_airing_min_temp_c"]                         # the basics of the task first
    data = _defaults_of(page)
    data["properties"]["room_airing_min_temp_c"] = 14.0
    menu = await _submit(hass, page, data)
    assert menu["step_id"] == "room_menu" and menu["description_placeholders"]["min_temperature"] == "14 °C · room value"
    after = entry.data["rooms"][0]
    assert after["room_airing_min_temp_c"] == 14.0
    for key in ("exhaust_fan", "exhaust_fan_control", "exhaust_fan_follow_up_min", "exhaust_fan_external_lock", "wall_temperature_sensors",
                CONF_ROOM_CONTACTS, "contact_orientations", "contact_delays", CONF_ROOM_VOLUME):
        assert after.get(key) == before.get(key), key                                          # no other page was reset
    # emptied on purpose: the house standard applies again – the stored value is gone, not 0
    page = await _submit(hass, menu, {"next_step_id": "room_ventilation"})
    data = _defaults_of(page)
    data["properties"].pop("room_airing_min_temp_c")
    menu = await _submit(hass, page, data)
    assert "room_airing_min_temp_c" not in entry.data["rooms"][0] and menu["description_placeholders"]["min_temperature"] == "16 °C · house standard"
    assert entry.data["rooms"][0]["exhaust_fan_external_lock"] == "input_boolean.urlaub"


async def test_task_add_a_wall_sensor(hass) -> None:
    entry = _opt_entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    assert menu["description_placeholders"]["mould_source"] == "internal estimate"
    page = await _submit(hass, menu, {"next_step_id": "room_mould"})
    assert [str(k) for k in page["data_schema"].schema] == ["mould"]
    menu = await _submit(hass, page, {"mould": {"wall_temperature_sensors": [WALL]}})
    assert entry.data["rooms"][0]["wall_temperature_sensors"] == [WALL] and menu["description_placeholders"]["mould_source"] == "1 wall sensor(s)"
    assert entry.data["rooms"][0]["exhaust_fan"] == ["fan.bad"]
    # the shared validation of every room form: the room's own temperature sensor is no wall sensor
    page = await _submit(hass, menu, {"next_step_id": "room_mould"})
    page = await _submit(hass, page, {"mould": {"wall_temperature_sensors": ["sensor.bad_temperature"]}})
    assert page["step_id"] == "room_mould" and page["errors"] == {"wall_temperature_sensors": "wall_sensor_is_room_temperature"}


async def test_task_change_the_house_standard_and_see_the_rooms_with_their_own_value(hass) -> None:
    entry = _opt_entry(rooms=[_bath(room_airing_min_temp_c=14.0), _opt_room("Flur", key="flur")], options={"airing_min_room_temp_c": 16.0})
    entry.add_to_hass(hass)
    menu = await _open(hass, entry, "ventilation_settings")
    assert menu["menu_options"][0] == "closing"
    page = await _submit(hass, menu, {"next_step_id": "closing"})
    assert page["description_placeholders"] == {"room_overrides": "Bad 14 °C"}
    data = _defaults_of(page)
    data["closing_limits"]["airing_min_room_temp_c"] = 17.0
    result = await _submit(hass, page, data)
    assert result["step_id"] == "ventilation_settings" and entry.options["airing_min_room_temp_c"] == 17.0
    assert entry.data["rooms"][0]["room_airing_min_temp_c"] == 14.0 and "room_airing_min_temp_c" not in entry.data["rooms"][1]
    menu = await _open(hass, entry, "rooms", "room_select")
    menu = await _submit(hass, menu, {"room": "flur"})
    assert menu["description_placeholders"]["min_temperature"] == "17 °C · house standard"


async def test_task_find_the_diagnostics_sharing(hass) -> None:
    entry = _opt_entry(rooms=[])
    entry.add_to_hass(hass)
    main = await _open(hass, entry)
    assert "data_learning_settings" in main["menu_options"]
    page = await _open(hass, entry, "data_learning_settings", "diagnostics_sharing")
    assert page["step_id"] == "diagnostics_sharing" and "diagnostics_consent" in [str(k) for k in page["data_schema"].schema]
    texts = json.loads((Path(__file__).resolve().parents[1] / "custom_components/freshairiq/translations/de.json").read_text(encoding="utf-8"))
    menu = texts["options"]["step"]["init"]
    assert menu["menu_options"]["data_learning_settings"] == "Verlauf, Lernen & Diagnose" and "Diagnose-Freigabe" in menu["menu_option_descriptions"]["data_learning_settings"]


async def test_the_exhaust_fan_is_one_task_and_missing_data_are_named(hass) -> None:
    entry = _opt_entry(rooms=[_bath(exhaust_fan=None)])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    assert menu["description_placeholders"]["missing"].startswith("Missing: Exhaust fan control is on, but no exhaust fan is assigned.")
    page = await _submit(hass, menu, {"next_step_id": "room_devices"})
    exhaust = next(v for k, v in page["data_schema"].schema.items() if str(k) == "exhaust")
    assert [str(k) for k in exhaust.schema.schema][:4] == ["exhaust_fan", "exhaust_fan_control", "exhaust_fan_follow_up_min", "exhaust_fan_max_runtime_min"]
    data = _defaults_of(page)
    data["exhaust"]["exhaust_fan"] = ["fan.bad"]
    menu = await _submit(hass, page, data)
    assert menu["description_placeholders"]["missing"] == "" and entry.data["rooms"][0]["exhaust_fan_external_lock"] == "input_boolean.urlaub"
    # the devices of a room are also reached from the house's device settings
    result = await _open(hass, entry, "devices_settings", "room_devices_select")
    result = await _submit(hass, result, {"room": "bad"})
    assert result["step_id"] == "room_devices"


async def test_windows_page_leads_through_each_opening_and_back_to_the_room(hass) -> None:
    entry = _opt_entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    page = await _submit(hass, menu, {"next_step_id": "room_openings"})
    result = await _submit(hass, page, {"openings": {CONF_ROOM_CONTACTS: [WINDOW, "binary_sensor.bad_tuer"], CONF_CONTACT_MODE: CONTACT_MODE_ANY}})
    assert result["step_id"] == "contact_references" and result["description_placeholders"]["contact_position"] == "1"
    result = await _submit(hass, result, {"delay_seconds": 0, "orientation": "s"})
    back = await _submit(hass, result, {"wizard_back": True})
    assert back["step_id"] == "contact_references" and back["description_placeholders"]["contact_position"] == "1"
    result = await _submit(hass, back, {"delay_seconds": 0, "orientation": "s"})
    result = await _submit(hass, result, {"delay_seconds": 5, "orientation": "n"})
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "room_menu"
    assert entry.data["rooms"][0][CONF_ROOM_CONTACTS] == [WINDOW, "binary_sensor.bad_tuer"]
    # back from the first opening returns to the windows page; a room without contacts goes straight back to its menu
    page = await _submit(hass, result, {"next_step_id": "room_openings"})
    result = await _submit(hass, page, {"openings": {CONF_ROOM_CONTACTS: [WINDOW], CONF_CONTACT_MODE: CONTACT_MODE_ANY}})
    back = await _submit(hass, result, {"wizard_back": True})
    assert back["step_id"] == "room_openings"
    result = await _submit(hass, back, {"openings": {CONF_ROOM_CONTACTS: [], CONF_CONTACT_MODE: CONTACT_MODE_ANY}})
    assert result["step_id"] == "room_menu" and entry.data["rooms"][0][CONF_ROOM_CONTACTS] == []


async def test_room_pages_and_goals_from_the_room_menu(hass) -> None:
    entry = _opt_entry(rooms=[_bath(co2="sensor.bad_co2")])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    page = await _submit(hass, menu, {"next_step_id": "room_basics"})
    assert [str(k) for k in page["data_schema"].schema] == ["identity", "sensors", "geometry", "optional_sensors"]
    data = _defaults_of(page)
    data["geometry"] = {"length": 1.0, "width": 1.0, "height": 1.5}
    page = await _submit(hass, page, data)
    assert page["step_id"] == "room_basics" and page["errors"] == {"base": "room_volume_too_small"}
    data["geometry"] = {CONF_ROOM_VOLUME: 14.0}
    menu = await _submit(hass, page, data)
    assert entry.data["rooms"][0][CONF_ROOM_VOLUME] == 14.0
    goals = await _submit(hass, menu, {"next_step_id": "room_priorities"})
    assert goals["step_id"] == "room_priorities"
    menu = await _submit(hass, goals, {"wizard_back": True, "goal_priority_1": "humidity", "goal_priority_2": "co2"})
    assert menu["step_id"] == "room_menu"
    goals = await _submit(hass, menu, {"next_step_id": "room_priorities"})
    menu = await _submit(hass, goals, {"goal_priority_1": "co2", "goal_priority_2": "humidity"})
    assert menu["step_id"] == "room_menu" and entry.data["rooms"][0]["goal_priorities"][0] == "co2"
    back = await _submit(hass, menu, {"next_step_id": "back_to_rooms"})
    assert back["step_id"] == "rooms"
