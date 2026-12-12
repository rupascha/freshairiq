"""1.1.0: edges of the reorganised settings – a room that disappears while its pages are open, missing data, errors."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.data_entry_flow import FlowResultType

from custom_components.freshairiq.config_flow_schemas import _house_page_schema, _model_schema
from ha_tests.test_config_flow_matrix import WINDOW, _bath, _bath_menu, _defaults_of
from ha_tests.test_cov_options_flow import _entry, _flow, _open, _submit


async def test_a_room_removed_meanwhile_leads_back_to_the_rooms(hass) -> None:
    entry = _entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    flow = _flow(hass, menu)
    flow._selected_room_key = "gone"
    for step in (flow.async_step_room_menu, flow.async_step_room_basics, flow.async_step_room_priorities):
        result = await step()
        assert result["type"] is FlowResultType.MENU and result["step_id"] == "rooms"


async def test_back_from_the_room_choice_and_the_device_choice(hass) -> None:
    entry = _entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    result = await _open(hass, entry, "rooms", "room_select")
    result = await _submit(hass, result, {"wizard_back": True, "room": "bad"})
    assert result["step_id"] == "rooms"
    result = await _open(hass, entry, "devices_settings", "room_devices_select")
    result = await _submit(hass, result, {"wizard_back": True, "room": "bad"})
    assert result["step_id"] == "devices_settings"


async def test_devices_per_room_without_rooms_stays_in_the_device_settings(hass) -> None:
    entry = _entry(rooms=[])
    entry.add_to_hass(hass)
    result = await _open(hass, entry, "devices_settings", "room_devices_select")
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "devices_settings"


async def test_sun_protection_without_covers_is_named(hass) -> None:
    entry = _entry(rooms=[_bath(auto_sun_protection=True, contact_covers={WINDOW: []})])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    assert "no window has a cover assigned" in menu["description_placeholders"]["missing"]


async def test_air_quality_names_a_missing_pollen_sensor_and_keeps_an_invalid_co2_order(hass) -> None:
    entry = _entry(rooms=[], options={"pollen_enabled": True, "co2_warn": 1000.0, "co2_critical": 1400.0})
    entry.add_to_hass(hass)
    page = await _open(hass, entry, "air_quality_settings", "air_quality")
    assert "pollen block without a pollen sensor" in page["description_placeholders"]["missing"]
    data = _defaults_of(page)
    data["co2_limits"]["co2_warn"], data["co2_limits"]["co2_critical"] = 1500.0, 1400.0
    page = await _submit(hass, page, data)
    assert page["step_id"] == "air_quality" and page["errors"] == {"base": "invalid_co2_order"}
    assert entry.options["co2_warn"] == 1000.0


async def test_notifications_without_a_target_are_named(hass) -> None:
    entry = _entry(rooms=[], options={"notifications_enabled": True, "notification_targets": []})
    entry.add_to_hass(hass)
    page = await _open(hass, entry, "notifications")
    assert page["description_placeholders"]["missing"].startswith("Missing:")


def test_the_advanced_page_is_the_model_page() -> None:
    assert list(_model_schema({}).schema) == list(_house_page_schema("model", {}).schema)



# ---- 1.1.0: a page saves only what it shows, parallel dialogs never overwrite each other, failed forms come back as sent ----
from homeassistant import config_entries  # noqa: E402
from homeassistant.helpers import area_registry as ar  # noqa: E402

from ha_tests.test_config_flow_matrix import WALL  # noqa: E402
from ha_tests.test_cov_options_flow import _room as _opt_room  # noqa: E402

C1, C2 = "binary_sensor.bad_fenster", "binary_sensor.bad_tuer"


def _shown(result) -> dict:
    """What a sectioned form shows (suggested value or default) – flat."""
    return {k: v for section in _defaults_of(result).values() for k, v in section.items()}


async def _page(hass, entry, page: str, room: str = "bad"):
    result = await _open(hass, entry, "rooms", "room_select")
    result = await _submit(hass, result, {"room": room})
    return await _submit(hass, result, {"next_step_id": page})


def _sub_room(entry, key: str = "bad") -> dict:
    return next(dict(s.data) for s in entry.subentries.values() if s.unique_id == f"room:{key}")


async def test_an_omitted_section_keeps_its_values_a_cleared_field_is_removed(hass) -> None:
    entry = _entry(rooms=[_bath(co2="sensor.bad_co2", voc="sensor.bad_voc")])
    entry.add_to_hass(hass)
    page = await _page(hass, entry, "room_basics")
    data = _defaults_of(page)
    data.pop("optional_sensors")                       # the collapsed section was not sent
    data["geometry"] = {"volume": 14.0}
    await _submit(hass, page, data)
    room = entry.data["rooms"][0]
    assert (room["co2"], room["voc"], room["volume"]) == ("sensor.bad_co2", "sensor.bad_voc", 14.0)
    assert _sub_room(entry)["co2"] == "sensor.bad_co2" and _sub_room(entry)["volume"] == 14.0   # sub-entry in lockstep
    page = await _page(hass, entry, "room_basics")
    data = _defaults_of(page)
    data["optional_sensors"].pop("co2")               # emptied on purpose in a sent section
    await _submit(hass, page, data)
    assert "co2" not in entry.data["rooms"][0] and entry.data["rooms"][0]["voc"] == "sensor.bad_voc" and "co2" not in _sub_room(entry)
    # the same for the other optional groups: devices without their actuator section
    page = await _page(hass, entry, "room_devices")
    data = _defaults_of(page)
    entry_room = entry.data["rooms"][0]
    hass.config_entries.async_update_entry(entry, data={**entry.data, "rooms": [{**entry_room, "dehumidifier": "switch.bad_entfeuchter"}]})
    page = await _page(hass, entry, "room_devices")
    data = _defaults_of(page)
    data.pop("optional_actuators")
    await _submit(hass, page, data)
    assert entry.data["rooms"][0]["dehumidifier"] == "switch.bad_entfeuchter"


async def test_two_dialogs_keep_each_others_changes(hass) -> None:
    entry = _entry(rooms=[_bath(), _opt_room("Flur", key="flur", contacts=[])], options={"airing_min_room_temp_c": 16.0, "target_rh": 55.0})
    entry.add_to_hass(hass)
    a = await _page(hass, entry, "room_ventilation")
    b = await _page(hass, entry, "room_ventilation")
    c = await _open(hass, entry, "ventilation_settings", "closing")
    data = _defaults_of(a)
    data["properties"]["room_airing_min_temp_c"] = 14.0
    await _submit(hass, a, data)                        # dialog A: the bath's minimum temperature 16 → 14
    data = _defaults_of(b)
    data["properties"]["close_strategy"] = "keep_drying"
    menu = await _submit(hass, b, data)                 # dialog B: only the closing strategy
    assert menu["step_id"] == "room_menu"
    room = entry.data["rooms"][0]
    assert (room["room_airing_min_temp_c"], room["close_strategy"]) == (14.0, "keep_drying")
    data = _defaults_of(c)
    data["humidity_thresholds"]["target_rh"] = 54.0
    await _submit(hass, c, data)                        # dialog C: the house humidity target
    assert entry.options["target_rh"] == 54.0 and entry.data["rooms"][0]["room_airing_min_temp_c"] == 14.0
    # a new area saved after another dialog changed the house minimum temperature
    add = await _open(hass, entry, "home_setup", "levels")
    add = await _submit(hass, add, {"action": "add"})
    house = await _open(hass, entry, "ventilation_settings", "closing")
    data = _defaults_of(house)
    data["closing_limits"]["airing_min_room_temp_c"] = 17.0
    await _submit(hass, house, data)
    await _submit(hass, add, {"name": "Dachgeschoss"})
    assert "Dachgeschoss" in entry.data["levels"] and entry.options["airing_min_room_temp_c"] == 17.0


async def test_the_same_field_changed_in_two_dialogs_reloads_the_form(hass) -> None:
    entry = _entry(rooms=[_bath()], options={"airing_min_room_temp_c": 16.0})
    entry.add_to_hass(hass)
    a, b = await _page(hass, entry, "room_ventilation"), await _page(hass, entry, "room_ventilation")
    data = _defaults_of(a)
    data["properties"]["room_airing_min_temp_c"] = 14.0
    await _submit(hass, a, data)
    data = _defaults_of(b)
    data["properties"]["room_airing_min_temp_c"] = 12.0
    again = await _submit(hass, b, data)
    assert again["step_id"] == "room_ventilation" and again["errors"] == {"base": "changed_elsewhere"}
    assert entry.data["rooms"][0]["room_airing_min_temp_c"] == 14.0 and _shown(again)["room_airing_min_temp_c"] == 14.0
    data = _defaults_of(again)
    data["properties"]["room_airing_min_temp_c"] = 12.0
    assert (await _submit(hass, again, data))["step_id"] == "room_menu" and entry.data["rooms"][0]["room_airing_min_temp_c"] == 12.0
    # a validation error is no conflict: the form keeps what was sent
    page = await _page(hass, entry, "room_basics")
    data = _defaults_of(page)
    data["geometry"] = {"length": 1.0, "width": 1.0, "height": 1.0}
    data["identity"]["name"] = "Badezimmer"
    page = await _submit(hass, page, data)
    assert page["errors"] == {"base": "room_volume_too_small"} and _shown(page)["name"] == "Badezimmer" and entry.data["rooms"][0]["name"] == "Bad"


async def test_price_and_profile_pages_follow_other_dialogs_and_reload_when_their_basis_changed(hass) -> None:
    entry = _entry(rooms=[], options={"gas_price_per_kwh": 0.11, "statistics_days": 30, "cooling_start_temp_c": 24.0})
    entry.add_to_hass(hass)
    details = await _submit(hass, await _open(hass, entry, "energy"), {"heating_system": "gas"})
    assert details["step_id"] == "energy_details"
    stats = await _open(hass, entry, "data_learning_settings", "statistics")
    await _submit(hass, stats, {"statistics_days": 60})
    data = _shown(details) | {"gas_price_per_kwh": 0.29}
    assert (await _submit(hass, details, data))["type"] is FlowResultType.MENU
    assert (entry.options["gas_price_per_kwh"], entry.options["statistics_days"]) == (0.29, 60)
    comfort = await _submit(hass, await _open(hass, entry, "ventilation_settings", "profile"), {"operating_profile": "comfort"})
    await _submit(hass, await _open(hass, entry, "data_learning_settings", "statistics"), {"statistics_days": 90})
    await _submit(hass, comfort, {"cooling_start_temp_c": 26.0})
    assert (entry.options["cooling_start_temp_c"], entry.options["statistics_days"]) == (26.0, 90)
    # the heating system was changed meanwhile: the price page comes back for the system now set
    details = await _submit(hass, await _open(hass, entry, "energy"), {"heating_system": "gas"})
    await _submit(hass, await _open(hass, entry, "energy"), {"heating_system": "oil"})
    again = await _submit(hass, details, _shown(details) | {"gas_price_per_kwh": 0.31})
    assert again["step_id"] == "energy_details" and again["errors"] == {"base": "changed_elsewhere"}
    assert entry.options["gas_price_per_kwh"] == 0.29 and "oil_price_per_liter" in [str(k) for k in again["data_schema"].schema]
    # the same for the operating profile
    comfort = await _submit(hass, await _open(hass, entry, "ventilation_settings", "profile"), {"operating_profile": "comfort"})
    await _submit(hass, await _open(hass, entry, "ventilation_settings", "profile"), {"operating_profile": "summer_cooling"})
    again = await _submit(hass, comfort, {"cooling_start_temp_c": 23.0})
    assert again["errors"] == {"base": "changed_elsewhere"} and entry.options["cooling_start_temp_c"] == 26.0


async def test_open_connections_added_in_two_dialogs_both_stay_and_removing_still_works(hass) -> None:
    rooms = [_opt_room(n, key=n.lower(), contacts=[]) for n in ("A", "B", "C")]
    entry = _entry(rooms=rooms)
    entry.add_to_hass(hass)
    first = await _submit(hass, await _open(hass, entry, "air_quality_settings", "open_connections"), {"room": "a"})
    second = await _submit(hass, await _open(hass, entry, "air_quality_settings", "open_connections"), {"room": "a"})
    await _submit(hass, second, {"connected_rooms": ["b"]})
    await _submit(hass, first, {"connected_rooms": ["c"]})
    assert entry.options["open_connections"] == {"a": ["b", "c"], "b": ["a"], "c": ["a"]}
    again = await _submit(hass, await _open(hass, entry, "air_quality_settings", "open_connections"), {"room": "a"})
    assert sorted(_field(again, "connected_rooms")) == ["b", "c"]
    await _submit(hass, again, {"connected_rooms": ["c"]})
    assert entry.options["open_connections"] == {"a": ["c"], "c": ["a"]}


async def test_the_opening_form_belongs_to_its_contact(hass) -> None:
    room = _bath()
    room.update({"contacts": [C1, C2], "contact_delays": {C1: 30, C2: 120}, "contact_orientations": {C1: "s", C2: "n"},
                 "contact_covers": {C2: ["cover.bad"]}, "contact_reference_temperatures": {C2: "sensor.flur_t"}, "contact_reference_humidities": {C2: "sensor.flur_h"}})
    entry = _entry(rooms=[room])
    entry.add_to_hass(hass)
    a = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C1, C2], "contact_mode": "any"}})
    assert a["description_placeholders"]["contact_entity"] == C1
    b = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C2, C1], "contact_mode": "any"}})
    assert b["description_placeholders"]["contact_entity"] == C2   # dialog B saved the reversed order
    await _submit(hass, a, {"delay_seconds": 45, "orientation": "s"})
    stored = entry.data["rooms"][0]
    assert stored["contacts"] == [C2, C1] and stored["contact_delays"] == {C1: 45, C2: 120}
    assert (stored["contact_orientations"][C2], stored["contact_covers"], stored["contact_reference_temperatures"]) == ("n", {C2: ["cover.bad"]}, {C2: "sensor.flur_t"})
    # removed meanwhile: nothing is written for it
    a = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C2, C1], "contact_mode": "any"}})
    a = await _submit(hass, a, _shown_contact(a))        # C2 done, the form now shows C1
    assert a["description_placeholders"]["contact_entity"] == C1
    await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C2], "contact_mode": "any"}})
    refused = await _submit(hass, a, {"delay_seconds": 5, "orientation": "e"})
    assert refused["errors"] == {"base": "contact_removed"} and entry.data["rooms"][0]["contact_delays"] == {C2: 120}


def _field(result, name: str):
    key = next(k for k in result["data_schema"].schema if str(k) == name)
    return key.default() if key.default is not vol.UNDEFINED else (key.description or {}).get("suggested_value")


def _shown_contact(result) -> dict:
    return {str(k): (k.default() if k.default is not vol.UNDEFINED else (k.description or {}).get("suggested_value"))
            for k in result["data_schema"].schema if str(k) in ("delay_seconds", "orientation")}


async def test_an_area_is_removed_only_while_it_is_still_free(hass) -> None:
    entry = _entry(rooms=[_bath()], levels=["EG", "OG"])
    entry.add_to_hass(hass)
    remove = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "remove"})
    assert remove["step_id"] == "level_remove"
    page = await _page(hass, entry, "room_basics")
    data = _defaults_of(page)
    data["identity"]["floor"] = "OG"
    await _submit(hass, page, data)                     # another dialog puts the bath on OG
    refused = await _submit(hass, remove, {"name": "OG"})
    assert refused["errors"] == {"base": "level_in_use"} and entry.data["levels"] == ["EG", "OG"]
    assert entry.data["rooms"][0]["floor"] == "OG" and _sub_room(entry)["floor"] == "OG"


async def test_a_failed_room_form_comes_back_as_it_was_sent(hass) -> None:
    entry = _entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    sent = {"identity": {"name": "Gäste-WC", "floor": "EG", "include_in_calculations": True},
            "sensors": {"temperature": ["sensor.wc_t"], "humidity": ["sensor.wc_h"]}, "geometry": {}}
    for path in (("rooms", "add_room"),):
        result = await _submit(hass, await _open(hass, entry, *path), sent)
        assert result["errors"] == {"base": "room_volume_required"}
        shown = _shown(result)
        assert (shown["name"], shown["temperature"], shown["humidity"]) == ("Gäste-WC", ["sensor.wc_t"], ["sensor.wc_h"])
    # all room settings: the submitted values, not the stored ones; an emptied field stays empty
    result = await _submit(hass, await _open(hass, entry, "rooms", "edit_room_select"), {"room": "bad"})
    data = _defaults_of(result)
    data["identity"]["name"] = "Badezimmer"
    data["geometry"] = {}
    data["optional_sensors"] = {}
    result = await _submit(hass, result, data)
    assert result["errors"] == {"base": "room_volume_required"} and _shown(result)["name"] == "Badezimmer" and entry.data["rooms"][0]["name"] == "Bad"
    # the import of a Home Assistant area: the sent values, not the import suggestions
    area = ar.async_get(hass).async_create("Arbeitszimmer")
    hass.states.async_set("sensor.az_t", "20", {"device_class": "temperature"})
    result = await _submit(hass, await _open(hass, entry, "rooms", "import_ha_rooms"), {"areas": [area.id]})
    result = await _submit(hass, result, sent | {"identity": {**sent["identity"], "name": "Büro"}})
    assert result["step_id"] == "import_ha_room_details" and result["errors"] == {"base": "room_volume_required"}
    assert (_shown(result)["name"], _shown(result)["temperature"]) == ("Büro", ["sensor.wc_t"])
    # outdoor air: the chosen temperature sensor is shown again with the missing-humidity error
    result = await _submit(hass, await _open(hass, entry, "outdoor"), {"outdoor_temperature": ["sensor.aussen_t"]})
    assert result["errors"] == {"base": "outdoor_pair_required"}
    suggested = {str(k): (k.description or {}).get("suggested_value") for k in result["data_schema"].schema}
    assert suggested["outdoor_temperature"] == ["sensor.aussen_t"] and not suggested["outdoor_weather"]


async def test_a_failed_room_sub_entry_form_comes_back_as_it_was_sent(hass) -> None:
    entry = _entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    sent = {"identity": {"name": "Gäste-WC", "floor": "EG", "include_in_calculations": True},
            "sensors": {"temperature": ["sensor.wc_t"], "humidity": ["sensor.wc_h"]}, "geometry": {}}
    start = await hass.config_entries.subentries.async_init((entry.entry_id, "room"), context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(start["flow_id"], {"next_step_id": "create_room"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], sent)
    assert result["errors"] == {"base": "room_volume_required"} and (_shown(result)["name"], _shown(result)["humidity"]) == ("Gäste-WC", ["sensor.wc_h"])
    area = ar.async_get(hass).async_create("Arbeitszimmer")
    start = await hass.config_entries.subentries.async_init((entry.entry_id, "room"), context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(start["flow_id"], {"next_step_id": "import_ha_room"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"area": area.id})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], sent | {"identity": {**sent["identity"], "name": "Büro"}})
    assert result["errors"] == {"base": "room_volume_required"} and (_shown(result)["name"], _shown(result)["temperature"]) == ("Büro", ["sensor.wc_t"])


async def test_the_cover_direction_is_inherited_until_a_room_chooses_its_own(hass) -> None:
    room = _bath(contact_covers={WINDOW: ["cover.bad"]})
    entry = _entry(rooms=[room], options={"cover_position_zero_means": "open"})
    entry.add_to_hass(hass)
    page = await _page(hass, entry, "room_mould")
    await _submit(hass, page, {"mould": {"wall_temperature_sensors": [WALL]}})
    assert "cover_position_zero_means" not in entry.data["rooms"][0]                       # still the house value
    form = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [WINDOW], "contact_mode": "any"}})
    field = next(k for k in form["data_schema"].schema if str(k) == "cover_position_zero_means")
    assert field.default() == "house"
    menu = await _submit(hass, form, {"delay_seconds": 30, "orientation": "s", "covers": ["cover.bad"], "cover_position_zero_means": "closed"})
    assert menu["step_id"] == "room_menu" and entry.data["rooms"][0]["cover_position_zero_means"] == "closed"   # chosen on purpose
    form = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [WINDOW], "contact_mode": "any"}})
    await _submit(hass, form, {"delay_seconds": 30, "orientation": "s", "covers": ["cover.bad"], "cover_position_zero_means": "house"})
    assert "cover_position_zero_means" not in entry.data["rooms"][0]


async def test_restoring_the_defaults_keeps_every_assignment_and_the_consent(hass) -> None:
    assigned = {"adult_occupants": 1, "adult_presence_entities": ["person.anna"], "presence_sensor_entities": ["binary_sensor.flur_bewegung"],
                "pet_safe_presence_entities": ["binary_sensor.katze"], "automation_lock_entity": ["input_boolean.urlaub"],
                "notification_targets": ["notify.mobile_app_anna"], "diagnostics_consent": "granted", "open_connections": {"a": ["b"], "b": ["a"]}}
    entry = _entry(rooms=[_bath()], options={**assigned, "target_rh": 50.0, "gas_price_per_kwh": 0.3})
    entry.add_to_hass(hass)
    await _submit(hass, await _open(hass, entry, "maintenance", "reset_defaults"), {"confirm": False})
    assert entry.options["target_rh"] == 50.0
    await _submit(hass, await _open(hass, entry, "maintenance", "reset_defaults"), {"confirm": True})
    assert {k: entry.options[k] for k in assigned} == assigned
    assert entry.options["target_rh"] != 50.0 and entry.options["gas_price_per_kwh"] != 0.3 and entry.data["rooms"][0]["name"] == "Bad"


def test_the_three_way_merge_of_rooms_areas_and_options() -> None:
    from custom_components.freshairiq.config_flow_options import _merge_state
    room = lambda key, **extra: {**_opt_room(key.upper(), key=key, contacts=[]), **extra}
    base = ({"rooms": [room("a"), room("b"), room("c")], "levels": ["EG", "OG"]}, {"target_rh": 55.0})
    mine = ({"rooms": [room("a", volume=40.0), room("c", volume=30.0), room("n")], "levels": ["EG", "OG", "DG"]}, {"target_rh": 54.0})
    theirs = ({"rooms": [room("a"), room("b", volume=20.0), room("t")], "levels": ["KG", "EG", "OG"]}, {"target_rh": 53.0})
    (data, options), clash = _merge_state(base, mine, theirs, mine_wins=False)
    # b removed here but edited elsewhere, c edited here but removed elsewhere, the same option changed both ways: clashes
    assert clash is True and options["target_rh"] == 53.0 and data["levels"] == ["KG", "EG", "OG", "DG"]
    assert {r["key"] for r in data["rooms"]} == {"a", "b", "n", "t"}
    (data, options), clash = _merge_state(base, mine, theirs, mine_wins=True)   # while loading: this dialog's pending values win
    assert options["target_rh"] == 54.0 and {r["key"] for r in data["rooms"]} == {"a", "b", "c", "n", "t"}
    assert next(r for r in data["rooms"] if r["key"] == "a")["volume"] == 40.0
    both = ({"rooms": [room("x", volume=10.0)]}, {}), ({"rooms": [room("x", volume=12.0)]}, {})
    (data, _o), clash = _merge_state(({"rooms": []}, {}), *both, mine_wins=False)   # the same new room key from two dialogs
    assert clash is True and data["rooms"][0]["volume"] == 12.0


# ---- 1.1.0: the merged state is validated before anything is written; a retried form keeps what others saved ----
async def _closing(hass, entry):
    return await _open(hass, entry, "ventilation_settings", "closing")


async def test_an_invalid_pair_from_two_dialogs_is_not_written(hass) -> None:
    entry = _entry(rooms=[], options={"target_rh": 55.0, "start_rh": 62.0, "high_rh": 68.0, "co2_warn": 1000.0, "co2_critical": 1400.0})
    entry.add_to_hass(hass)
    a, b = await _closing(hass, entry), await _closing(hass, entry)
    data = _defaults_of(a); data["humidity_thresholds"]["high_rh"] = 65.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["humidity_thresholds"]["start_rh"] = 66.0
    refused = await _submit(hass, b, data)
    assert refused["step_id"] == "closing" and refused["errors"]["base"] in ("invalid_humidity_order", "changed_elsewhere_invalid")
    assert (entry.options["start_rh"], entry.options["high_rh"]) == (62.0, 65.0) and _shown(refused)["high_rh"] == 65.0
    # CO2: warning and critical limit from two dialogs
    a = await _open(hass, entry, "air_quality_settings", "air_quality")
    b = await _open(hass, entry, "air_quality_settings", "air_quality")
    data = _defaults_of(a); data["co2_limits"]["co2_critical"] = 1100.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["co2_limits"]["co2_warn"] = 1200.0
    refused = await _submit(hass, b, data)
    assert refused["errors"]["base"] in ("invalid_co2_order", "changed_elsewhere_invalid")
    assert (entry.options["co2_warn"], entry.options["co2_critical"]) == (1000.0, 1100.0)
    # independent valid changes still go together
    a, b = await _closing(hass, entry), await _closing(hass, entry)
    data = _defaults_of(a); data["closing_limits"]["airing_min_room_temp_c"] = 15.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["humidity_thresholds"]["target_rh"] = 54.0
    assert (await _submit(hass, b, data))["step_id"] == "ventilation_settings"
    assert (entry.options["airing_min_room_temp_c"], entry.options["target_rh"]) == (15.0, 54.0)


async def test_an_outdoor_source_made_incomplete_by_two_dialogs_is_not_written(hass) -> None:
    entry = _entry(rooms=[])
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "outdoor_temperature": "sensor.out_t", "outdoor_humidity": "sensor.out_h"})
    a, b = await _open(hass, entry, "outdoor"), await _open(hass, entry, "outdoor")
    sent = lambda page, drop: {str(k): (k.description or {}).get("suggested_value") for k in page["data_schema"].schema
                               if str(k) != drop and (k.description or {}).get("suggested_value")}
    await _submit(hass, a, sent(a, "outdoor_weather"))                                   # A: no weather entity any more
    refused = await _submit(hass, b, sent(b, "outdoor_humidity"))                        # B (older form): no humidity sensor
    assert refused["errors"] == {"base": "outdoor_pair_required"}
    assert entry.data.get("outdoor_weather") is None and (entry.data["outdoor_temperature"], entry.data["outdoor_humidity"]) == ("sensor.out_t", "sensor.out_h")


async def test_a_combination_only_the_merge_makes_invalid_is_refused_with_its_own_note(hass) -> None:
    from custom_components.freshairiq.config_flow_options import SettingsChangedElsewhere
    entry = _entry(rooms=[], options={"target_rh": 55.0, "start_rh": 62.0, "high_rh": 68.0})
    entry.add_to_hass(hass)
    page = await _closing(hass, entry)
    flow = _flow(hass, page)
    flow._working_options["start_rh"] = 66.0                                              # this dialog's change, valid alone
    hass.config_entries.async_update_entry(entry, options={**entry.options, "high_rh": 65.0})
    try:
        flow._persist_working_state()
    except SettingsChangedElsewhere as refused:
        assert refused.code == "changed_elsewhere_invalid"
    else:
        raise AssertionError("an invalid merged state was written")
    assert (entry.options["start_rh"], entry.options["high_rh"]) == (62.0, 65.0)


async def test_retrying_after_a_validation_error_keeps_what_another_dialog_saved(hass) -> None:
    entry = _entry(rooms=[], options={"target_rh": 55.0, "start_rh": 62.0, "high_rh": 68.0, "airing_min_room_temp_c": 16.0})
    entry.add_to_hass(hass)
    a, b = await _closing(hass, entry), await _closing(hass, entry)
    data = _defaults_of(a); data["closing_limits"]["airing_min_room_temp_c"] = 14.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["humidity_thresholds"]["target_rh"] = 65.0
    refused = await _submit(hass, b, data)
    assert refused["errors"] == {"base": "invalid_humidity_order"}
    shown = _shown(refused)
    assert (shown["airing_min_room_temp_c"], shown["target_rh"]) == (14.0, 65.0)          # the current value, the own draft
    data = _defaults_of(refused); data["humidity_thresholds"]["target_rh"] = 57.0
    assert (await _submit(hass, refused, data))["step_id"] == "ventilation_settings"
    assert (entry.options["airing_min_room_temp_c"], entry.options["target_rh"]) == (14.0, 57.0)
    # a real conflict on the same field is shown, nothing is written
    a, b = await _closing(hass, entry), await _closing(hass, entry)
    data = _defaults_of(a); data["closing_limits"]["airing_min_room_temp_c"] = 13.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["closing_limits"]["airing_min_room_temp_c"] = 15.0
    clash = await _submit(hass, b, data)
    assert clash["errors"] == {"base": "changed_elsewhere"} and entry.options["airing_min_room_temp_c"] == 13.0
    # an emptied field of the own draft stays empty in the rebuilt form
    page = await _open(hass, entry, "outdoor")
    hass.config_entries.async_update_entry(entry, data={**entry.data, "outdoor_weather": "weather.new"})
    refused = await _submit(hass, page, {"outdoor_temperature": ["sensor.only_t"]})
    assert refused["errors"] == {"base": "outdoor_pair_required"} or refused["type"] is FlowResultType.MENU


async def test_a_rejected_opening_form_shows_the_whole_draft_of_its_contact(hass) -> None:
    room = _bath()
    room.update({"contacts": [C1, C2], "contact_delays": {C1: 30, C2: 120}})
    entry = _entry(rooms=[room])
    entry.add_to_hass(hass)
    form = await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C1, C2], "contact_mode": "any"}})
    assert form["description_placeholders"]["contact_entity"] == C1
    refused = await _submit(hass, form, {"reference_temperature": "sensor.flur_t", "delay_seconds": 55, "orientation": "s"})
    assert refused["errors"] == {"base": "contact_reference_pair_required"}
    assert (_field(refused, "reference_temperature"), _field(refused, "delay_seconds")) == ("sensor.flur_t", 55)
    assert refused["description_placeholders"]["contact_entity"] == C1 and entry.data["rooms"][0]["contact_delays"] == {C1: 30, C2: 120}
    await _submit(hass, refused, {"reference_temperature": "sensor.flur_t", "reference_humidity": "sensor.flur_h", "delay_seconds": 55, "orientation": "s"})
    stored = entry.data["rooms"][0]
    assert stored["contact_delays"] == {C1: 55, C2: 120} and stored["contact_reference_temperatures"] == {C1: "sensor.flur_t"}


async def test_area_order_from_an_older_form_keeps_new_areas_and_a_refusal_is_shown(hass) -> None:
    entry = _entry(rooms=[_bath(floor="EG"), _opt_room("Flur", key="flur", contacts=[], floor="EG")], levels=["EG", "OG", "KG"])
    entry.add_to_hass(hass)
    order = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "reorder"})
    add = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "add"})
    await _submit(hass, add, {"name": "Dachgeschoss"})
    await _submit(hass, order, {"EG": 2, "OG": 1, "KG": 3})
    assert entry.data["levels"] == ["OG", "EG", "KG", "Dachgeschoss"]
    # moved differently in two dialogs: the current order is shown with the note
    a = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "reorder"})
    b = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "reorder"})
    await _submit(hass, b, {"OG": 1, "EG": 2, "KG": 4, "Dachgeschoss": 3})
    clash = await _submit(hass, a, {"OG": 2, "EG": 1, "KG": 3, "Dachgeschoss": 4})
    assert clash["step_id"] == "level_reorder" and clash["errors"] == {"base": "changed_elsewhere"}
    assert entry.data["levels"] == ["OG", "EG", "Dachgeschoss", "KG"]
    # two areas showing the same name keep their own positions (the stored ids decide, not the label)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "levels": ["EG", "ground_floor", "Ground floor"]})
    order = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "reorder"})
    assert sorted(str(k) for k in order["data_schema"].schema) == ["EG", "Ground floor", "Ground floor (2)"]
    await _submit(hass, order, {"EG": 1, "Ground floor": 3, "Ground floor (2)": 2})
    assert entry.data["levels"] == ["EG", "Ground floor", "ground_floor"]


async def test_the_last_free_area_taken_meanwhile_is_refused_visibly(hass) -> None:
    entry = _entry(rooms=[_bath(floor="EG"), _opt_room("Flur", key="flur", contacts=[], floor="EG")], levels=["EG", "OG"])
    entry.add_to_hass(hass)
    remove = await _submit(hass, await _open(hass, entry, "home_setup", "levels"), {"action": "remove"})
    assert remove["step_id"] == "level_remove"
    page = await _page(hass, entry, "room_basics", "flur")
    data = _defaults_of(page); data["identity"]["floor"] = "OG"
    await _submit(hass, page, data)
    refused = await _submit(hass, remove, {"name": "OG"})
    assert refused["step_id"] == "level_remove" and refused["errors"] == {"base": "level_in_use"} and list(refused["data_schema"].schema) == []
    assert entry.data["levels"] == ["EG", "OG"] and {r["key"]: r["floor"] for r in entry.data["rooms"]} == {"bad": "EG", "flur": "OG"}
    assert (await _submit(hass, refused, {}))["step_id"] == "levels"


async def test_looking_at_a_form_again_never_writes(hass) -> None:
    entry = _entry(rooms=[], options={"target_rh": 55.0})
    entry.add_to_hass(hass)
    page = await _closing(hass, entry)
    flow = _flow(hass, page)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "target_rh": 54.0})

    async def saving_step(self, user_input=None):   # a step that would save while only being shown
        self._working_options["target_rh"] = 50.0
        self._persist_working_state()

    sent = {"humidity_thresholds": {"target_rh": 55.0}}
    assert await flow._rebased_input(saving_step, "closing", sent) == sent
    assert entry.options["target_rh"] == 54.0 and getattr(flow, "_dry_capture", None) is None


# ---- 1.1.0: a form shown again with its validation error keeps the state it was first shown for ----
async def test_an_own_change_from_an_older_form_stays_a_conflict_after_a_validation_error(hass) -> None:
    entry = _entry(rooms=[], options={"target_rh": 55.0, "start_rh": 62.0, "high_rh": 68.0, "airing_min_room_temp_c": 16.0})
    entry.add_to_hass(hass)
    a, b = await _closing(hass, entry), await _closing(hass, entry)
    data = _defaults_of(a); data["closing_limits"]["airing_min_room_temp_c"] = 14.0
    await _submit(hass, a, data)
    data = _defaults_of(b); data["closing_limits"]["airing_min_room_temp_c"] = 13.0; data["humidity_thresholds"]["target_rh"] = 65.0
    refused = await _submit(hass, b, data)
    assert refused["errors"] == {"base": "invalid_humidity_order"} and _shown(refused)["airing_min_room_temp_c"] == 13.0   # the own draft
    data = _defaults_of(refused); data["humidity_thresholds"]["target_rh"] = 57.0
    clash = await _submit(hass, refused, data)
    assert clash["errors"] == {"base": "changed_elsewhere"} and entry.options["airing_min_room_temp_c"] == 14.0 and entry.options["target_rh"] == 55.0
    assert _shown(clash)["airing_min_room_temp_c"] == 14.0
    data = _defaults_of(clash); data["closing_limits"]["airing_min_room_temp_c"] = 13.0; data["humidity_thresholds"]["target_rh"] = 57.0
    assert (await _submit(hass, clash, data))["step_id"] == "ventilation_settings"                      # resolved on purpose
    assert (entry.options["airing_min_room_temp_c"], entry.options["target_rh"]) == (13.0, 57.0)


async def test_the_opening_form_keeps_a_delay_saved_elsewhere_across_its_pair_error(hass) -> None:
    room = _bath()
    room.update({"contacts": [C1], "contact_delays": {C1: 30}})
    entry = _entry(rooms=[room])
    entry.add_to_hass(hass)

    async def opening():
        return await _submit(hass, await _page(hass, entry, "room_openings"), {"openings": {"contacts": [C1], "contact_mode": "any"}})

    a, b = await opening(), await opening()
    await _submit(hass, a, {"delay_seconds": 45, "orientation": "s"})
    assert entry.data["rooms"][0]["contact_delays"] == {C1: 45}
    refused = await _submit(hass, b, {"reference_temperature": "sensor.flur_t", "delay_seconds": 30, "orientation": "s"})
    assert refused["errors"] == {"base": "contact_reference_pair_required"}
    assert (_field(refused, "delay_seconds"), _field(refused, "reference_temperature")) == (45, "sensor.flur_t")   # current value, own draft
    sent = {"reference_temperature": "sensor.flur_t", "reference_humidity": "sensor.flur_h", "delay_seconds": 45, "orientation": "s"}
    await _submit(hass, refused, sent)
    stored = entry.data["rooms"][0]
    assert stored["contact_delays"] == {C1: 45} and (stored["contact_reference_temperatures"], stored["contact_reference_humidities"]) == ({C1: "sensor.flur_t"}, {C1: "sensor.flur_h"})
    assert _sub_room(entry)["contact_delays"] == {C1: 45}
    # B's own 55 s from the older form against A's 45 s: a conflict, 45 s stays
    a, b = await opening(), await opening()
    await _submit(hass, a, {**sent, "delay_seconds": 50})
    refused = await _submit(hass, b, {"reference_temperature": "sensor.kueche_t", "delay_seconds": 55, "orientation": "s"})
    assert refused["errors"] == {"base": "contact_reference_pair_required"} and _field(refused, "delay_seconds") == 55
    clash = await _submit(hass, refused, {"reference_temperature": "sensor.kueche_t", "reference_humidity": "sensor.kueche_h", "delay_seconds": 55, "orientation": "s"})
    assert clash["errors"] == {"base": "changed_elsewhere"} and entry.data["rooms"][0]["contact_delays"] == {C1: 50}
    assert entry.data["rooms"][0]["contact_reference_temperatures"] == {C1: "sensor.flur_t"} and _sub_room(entry)["contact_delays"] == {C1: 50}
    # one dialog alone: 55 s set on purpose, the pair corrected afterwards – 55 s is saved
    alone = await opening()
    refused = await _submit(hass, alone, {"reference_temperature": "sensor.kueche_t", "delay_seconds": 55, "orientation": "s"})
    await _submit(hass, refused, {"reference_temperature": "sensor.kueche_t", "reference_humidity": "sensor.kueche_h", "delay_seconds": 55, "orientation": "s"})
    assert entry.data["rooms"][0]["contact_delays"] == {C1: 55} and entry.data["rooms"][0]["contact_reference_humidities"] == {C1: "sensor.kueche_h"}


def _menu_steps() -> dict[str, set[str]]:
    """Step ids shown with async_show_menu, per section of strings.json."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "custom_components" / "freshairiq"
    found = {"options": set(), "config_subentries": set(), "config": set()}
    for name, section in (("config_flow_options.py", "options"), ("config_flow_options_rooms.py", "options"), ("config_flow_subentry.py", "config_subentries"), ("config_flow.py", "config")):
        text = (root / name).read_text(encoding="utf-8")
        found[section] |= set(re.findall(r'async_show_menu\(\s*step_id="([a-z_]+)"', text))
    return found


def _strings(name: str) -> dict:
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "custom_components" / "freshairiq"
    return json.loads((root / name).read_text(encoding="utf-8"))


def test_menu_titles_carry_no_placeholders_and_de_en_stay_in_step() -> None:
    # 1.1.1 (F01): Home Assistant renders a menu title without the step's description placeholders – "{room_name}"
    # showed as a missing translation; the room name moved into the description
    import string
    menus = _menu_steps()
    assert {"room_menu", "init", "rooms"} <= menus["options"] and {"reconfigure", "user"} <= menus["config_subentries"]
    files = {name: _strings(name) for name in ("strings.json", "translations/de.json", "translations/en.json")}
    for name, data in files.items():
        for step in menus["options"]:
            assert "{" not in data["options"]["step"][step].get("title", ""), (name, step)
        for step in menus["config_subentries"]:
            assert "{" not in data["config_subentries"]["room"]["step"][step].get("title", ""), (name, step)
        for step in menus["config"]:
            assert "{" not in data["config"]["step"][step].get("title", ""), (name, step)
        assert data["options"]["step"]["room_menu"]["description"].startswith("**{room_name}**")
        assert data["config_subentries"]["room"]["step"]["reconfigure"]["description"].startswith("**{room_name}**")
    assert files["translations/de.json"]["options"]["step"]["room_menu"]["title"] == "Raumeinstellungen"
    assert files["translations/en.json"]["options"]["step"]["room_menu"]["title"] == "Room settings"

    def flat(data, path=()):
        if isinstance(data, dict):
            for key, value in data.items():
                yield from flat(value, path + (key,))
        else:
            yield path, data

    fields = lambda text: {f for _, f, _, _ in string.Formatter().parse(text) if f} if isinstance(text, str) else set()
    base = dict(flat(files["strings.json"]))
    for name in ("translations/de.json", "translations/en.json"):
        other = dict(flat(files[name]))
        assert set(other) == set(base), name
        assert {k: fields(v) for k, v in other.items()} == {k: fields(v) for k, v in base.items()}, name


async def test_the_room_menu_names_the_room_in_its_description(hass) -> None:
    entry = _entry(rooms=[_bath()])
    entry.add_to_hass(hass)
    menu = await _bath_menu(hass, entry)
    text = _strings("translations/de.json")["options"]["step"]["room_menu"]
    assert text["title"].format(**menu["description_placeholders"]) == "Raumeinstellungen"
    assert text["description"].format(**menu["description_placeholders"]).startswith(f"**{menu['description_placeholders']['room_name']}**")
