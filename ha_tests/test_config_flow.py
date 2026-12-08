"""Real Home Assistant config-flow tests for FreshAirIQ."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.freshairiq.const import (
    CONF_CONTACT_MODE,
    CONF_OUTDOOR_HUMIDITY,
    CONF_OUTDOOR_TEMPERATURE,
    CONF_OUTDOOR_WEATHER,
    CONF_ROOM_CONTACTS,
    CONF_ROOM_HUMIDITY,
    CONF_ROOM_NAME,
    CONF_ROOM_TEMPERATURE,
    CONF_ROOM_VOLUME,
    CONTACT_MODE_ANY,
    DOMAIN,
)


async def test_user_flow_requires_complete_outdoor_source(hass) -> None:
    """The first setup page rejects partial outdoor sensor pairs."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_OUTDOOR_TEMPERATURE: ["sensor.outdoor_temperature"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"]["base"] == "outdoor_pair_required"


async def test_user_flow_creates_entry_without_forcing_room_setup(hass) -> None:
    """FreshAirIQ is installable immediately; rooms can be added afterwards."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_OUTDOOR_WEATHER: "weather.home"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "FreshAirIQ"
    assert result["data"][CONF_OUTDOOR_WEATHER] == "weather.home"
    assert result["data"]["rooms"] == []


async def test_user_flow_can_create_completely_empty_entry(hass) -> None:
    """Even the outdoor source may be configured later from either settings UI."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["rooms"] == []
    assert result["data"]["levels"] == []


async def test_duplicate_config_entry_is_blocked(hass) -> None:
    """FreshAirIQ is a single-house integration and must not be added twice."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_OUTDOOR_WEATHER: "weather.home"})
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] in {"already_configured", "single_instance_allowed"}


async def test_reconfigure_outdoor_source_validates_and_updates(hass) -> None:
    """The native reconfigure flow updates setup data without creating a new entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_OUTDOOR_WEATHER: "weather.old", "rooms": [], "levels": []},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_OUTDOOR_TEMPERATURE: ["sensor.outdoor_temperature"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "outdoor_pair_required"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_OUTDOOR_TEMPERATURE: ["sensor.outdoor_temperature"],
            CONF_OUTDOOR_HUMIDITY: "sensor.outdoor_humidity",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_OUTDOOR_TEMPERATURE] == "sensor.outdoor_temperature"
    assert entry.data[CONF_OUTDOOR_HUMIDITY] == "sensor.outdoor_humidity"
    assert entry.data.get(CONF_OUTDOOR_WEATHER) is None
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    # The successful reconfigure reloads the entry in the background; let it
    # finish and unload it so no telemetry timer outlives the test.
    await hass.async_block_till_done()
    if entry.state is config_entries.ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_several_outdoor_temperature_sensors_are_stored_once_each(hass) -> None:
    """02a (0.26.7.3): several outdoor temperature sensors at setup and reconfiguration; each ID once, one stays a plain ID."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        CONF_OUTDOOR_TEMPERATURE: ["sensor.out_north", "sensor.out_south", "sensor.out_north"],
        CONF_OUTDOOR_HUMIDITY: "sensor.out_rh",
    })
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OUTDOOR_TEMPERATURE] == ["sensor.out_north", "sensor.out_south"]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id})
    shown = {str(key): key for key in result["data_schema"].schema}
    assert (shown[CONF_OUTDOOR_TEMPERATURE].description or {}).get("suggested_value") == ["sensor.out_north", "sensor.out_south"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        CONF_OUTDOOR_TEMPERATURE: ["sensor.out_south"], CONF_OUTDOOR_HUMIDITY: "sensor.out_rh"})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_OUTDOOR_TEMPERATURE] == "sensor.out_south"


# ---- 1.1.0: reconfiguring writes only what was changed in the form, onto what is stored now ----
from custom_components.freshairiq.const import CONF_OUTDOOR_PM25_ENTITY, CONF_POLLEN_ENTITY  # noqa: E402

FULL = {CONF_OUTDOOR_WEATHER: "weather.home", CONF_OUTDOOR_TEMPERATURE: "sensor.out_t", CONF_OUTDOOR_HUMIDITY: "sensor.out_h",
        CONF_POLLEN_ENTITY: ["sensor.pollen"], CONF_OUTDOOR_PM25_ENTITY: ["sensor.old_pm25"]}


def _form(result) -> dict:
    """What the form shows – sent back unchanged it is what a user sees and confirms."""
    return {str(k): (k.description or {}).get("suggested_value") for k in result["data_schema"].schema
            if (k.description or {}).get("suggested_value") not in (None, "", [])}


async def _reconfigure(hass, entry):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id})


async def _finish(hass, entry) -> None:
    await hass.async_block_till_done()
    if entry.state is config_entries.ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_reconfigure_keeps_a_sensor_chosen_elsewhere_meanwhile(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={**FULL, "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    form = await _reconfigure(hass, entry)
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_OUTDOOR_PM25_ENTITY: ["sensor.new_pm25"]})   # the options saved
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {**_form(form), CONF_OUTDOOR_WEATHER: "weather.other"})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.new_pm25"] and entry.data[CONF_OUTDOOR_WEATHER] == "weather.other"
    assert (entry.data[CONF_OUTDOOR_TEMPERATURE], entry.data[CONF_OUTDOOR_HUMIDITY], entry.data[CONF_POLLEN_ENTITY]) == ("sensor.out_t", "sensor.out_h", ["sensor.pollen"])
    await _finish(hass, entry)


async def test_reconfigure_unchanged_cleared_and_the_same_field_changed_twice(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={**FULL, "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    form = await _reconfigure(hass, entry)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], _form(form))     # sent unchanged: nothing changes
    assert result["reason"] == "reconfigure_successful" and {k: entry.data[k] for k in FULL} == FULL
    await _finish(hass, entry)
    form = await _reconfigure(hass, entry)
    sent = {k: v for k, v in _form(form).items() if k != CONF_POLLEN_ENTITY}                  # the pollen sensor emptied on purpose
    assert (await hass.config_entries.flow.async_configure(form["flow_id"], sent))["reason"] == "reconfigure_successful"
    assert entry.data.get(CONF_POLLEN_ENTITY) is None and entry.data[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.old_pm25"]
    await _finish(hass, entry)
    form = await _reconfigure(hass, entry)
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_OUTDOOR_PM25_ENTITY: ["sensor.new_pm25"]})
    clash = await hass.config_entries.flow.async_configure(form["flow_id"], {**_form(form), CONF_OUTDOOR_PM25_ENTITY: ["sensor.mine_pm25"]})
    assert clash["errors"] == {"base": "changed_elsewhere"} and entry.data[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.new_pm25"]
    assert _form(clash)[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.mine_pm25"]                   # the own choice stays as draft
    done = await hass.config_entries.flow.async_configure(clash["flow_id"], _form(clash))      # confirmed after seeing the note
    assert done["reason"] == "reconfigure_successful" and entry.data[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.mine_pm25"]
    await _finish(hass, entry)


async def test_reconfigure_refuses_a_combination_made_invalid_by_another_save(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={**FULL, "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    form = await _reconfigure(hass, entry)
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_OUTDOOR_WEATHER: None})   # removed elsewhere
    sent = {k: v for k, v in _form(form).items() if k != CONF_OUTDOOR_HUMIDITY}                        # here: only the humidity sensor
    refused = await hass.config_entries.flow.async_configure(form["flow_id"], sent)
    assert refused["errors"] == {"base": "changed_elsewhere_invalid"}
    assert (entry.data[CONF_OUTDOOR_TEMPERATURE], entry.data[CONF_OUTDOOR_HUMIDITY]) == ("sensor.out_t", "sensor.out_h")


async def test_options_after_a_reconfiguration_keep_its_weather_entity(hass) -> None:
    from ha_tests.test_cov_options_flow import _open, _submit
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={**FULL, "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    page = await _open(hass, entry, "air_quality_settings", "air_quality")                    # the options show the old values
    form = await _reconfigure(hass, entry)
    assert (await hass.config_entries.flow.async_configure(form["flow_id"], {**_form(form), CONF_OUTDOOR_WEATHER: "weather.other"}))["reason"] == "reconfigure_successful"
    await _finish(hass, entry)
    await _submit(hass, page, {"outdoor_air": {CONF_OUTDOOR_PM25_ENTITY: ["sensor.new_pm25"], CONF_POLLEN_ENTITY: ["sensor.pollen"]}, "co2_limits": {}, "indoor_air": {}})
    assert entry.data[CONF_OUTDOOR_WEATHER] == "weather.other" and entry.data[CONF_OUTDOOR_PM25_ENTITY] == ["sensor.new_pm25"]


async def test_a_rejected_outdoor_form_shows_the_chosen_sensor_at_setup_and_reconfiguration(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_OUTDOOR_TEMPERATURE: ["sensor.out_t"]})
    assert result["errors"] == {"base": "outdoor_pair_required"} and _form(result) == {CONF_OUTDOOR_TEMPERATURE: ["sensor.out_t"]}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_POLLEN_ENTITY: ["sensor.pollen"], "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    form = await _reconfigure(hass, entry)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {**_form(form), CONF_OUTDOOR_TEMPERATURE: ["sensor.out_t"]})
    assert result["errors"] == {"base": "outdoor_pair_required"}
    assert _form(result) == {CONF_OUTDOOR_TEMPERATURE: ["sensor.out_t"], CONF_POLLEN_ENTITY: ["sensor.pollen"]} and entry.data.get(CONF_OUTDOOR_TEMPERATURE) is None


async def test_the_options_outdoor_page_keeps_what_a_reconfiguration_saved_meanwhile(hass) -> None:
    from ha_tests.test_cov_options_flow import _open, _submit
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={**FULL, "rooms": [], "levels": []})
    entry.add_to_hass(hass)
    page = await _open(hass, entry, "outdoor")
    form = await _reconfigure(hass, entry)
    changed = {**_form(form), CONF_OUTDOOR_TEMPERATURE: ["sensor.out_t2"], CONF_OUTDOOR_PM25_ENTITY: ["sensor.new_pm25"]}
    assert (await hass.config_entries.flow.async_configure(form["flow_id"], changed))["reason"] == "reconfigure_successful"
    await _finish(hass, entry)
    await _submit(hass, page, {**_form(page), CONF_OUTDOOR_WEATHER: "weather.other"})          # the older page: only the weather
    assert (entry.data[CONF_OUTDOOR_WEATHER], entry.data[CONF_OUTDOOR_TEMPERATURE], entry.data[CONF_OUTDOOR_PM25_ENTITY]) == ("weather.other", "sensor.out_t2", ["sensor.new_pm25"])
