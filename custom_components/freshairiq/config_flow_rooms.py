"""Room forms of the config flows: room schemas, per-opening references and normalisation of submitted room data."""
from __future__ import annotations

import re
import voluptuous as vol
from copy import deepcopy
from typing import Any

from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .room_close_strategy import CLOSE_STRATEGIES, CONF_ROOM_AIRING_MIN_TEMP, CONF_ROOM_CLOSE_STRATEGY, close_strategy, room_temperature_limit
from .contact_sides import conflicting_side
from .const import (
    CONF_CONTACT_CONNECTED_ROOMS,
    CONF_CONTACT_SIDES,
    CONTACT_SIDE_INSIDE,
    CONTACT_SIDE_OUTSIDE,
    CONTACT_SIDES,
    CONF_CONTACT_COVERS,
    CONF_CONTACT_COVER_FOLLOW,
    CONF_CONTACT_DELAY,
    CONF_CONTACT_DELAYS,
    CONF_CONTACT_MODE,
    CONF_CONTACT_ORIENTATIONS,
    CONF_CONTACT_PASSAGE_DOORS,
    CONF_CONTACT_KINDS,
    CONTACT_KINDS,
    CONF_CONTACT_REFERENCE_HUMIDITIES,
    CONF_CONTACT_REFERENCE_TEMPERATURES,
    CONF_ROOMS,
    CONF_ROOM_AIR_PURIFIER,
    CONF_ROOM_AUTO_SUN_PROTECTION,
    CONF_ROOM_CLIMATE,
    CONF_ROOM_CO2,
    CONF_ROOM_MOLD_INDICATOR,
    CONF_ROOM_WALL_TEMPERATURES,
    CONF_ROOM_DISHWASHER_SIGNAL,
    CONF_ROOM_CONTACT,
    CONF_ROOM_CONTACTS,
    CONF_ROOM_COVERS,
    CONF_ROOM_DEHUMIDIFIER,
    CONF_ROOM_EXHAUST_FAN,
    CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY,
    CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE,
    CONF_ROOM_EXHAUST_FAN_CONTROL,
    CONF_ROOM_EXHAUST_FAN_FOLLOW_UP,
    CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME,
    CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK,
    CONF_ROOM_EXHAUST_FAN_BLOCK_START,
    CONF_ROOM_EXHAUST_FAN_BLOCK_END,
    CONF_ROOM_FLOOR,
    CONF_ROOM_DISABLED_GOALS,
    CONF_ROOM_GOAL_PRIORITIES,
    CONF_ROOM_HEIGHT,
    CONF_ROOM_HUMIDIFIER,
    CONF_ROOM_HUMIDITY,
    CONF_ROOM_HUMIDITY_AGGREGATION,
    CONF_ROOM_ICON,
    CONF_ROOM_ILLUMINANCE,
    CONF_ROOM_INCLUDE_CALCULATIONS,
    CONF_ROOM_LENGTH,
    CONF_ROOM_MOISTURE_SOURCES,
    CONF_ROOM_NAME,
    CONF_ROOM_PM25,
    CONF_ROOM_REFERENCE_HUMIDITY,
    CONF_ROOM_REFERENCE_TEMPERATURE,
    CONF_ROOM_SORT_ORDER,
    CONF_ROOM_SUPPLY_FAN,
    CONF_ROOM_TARGET_TEMPERATURE,
    CONF_ROOM_TARGET_TEMPERATURE_FALLBACK,
    CONF_ROOM_TARGET_TEMPERATURE_MODE,
    CONF_ROOM_TEMPERATURE,
    CONF_ROOM_TEMPERATURE_AGGREGATION,
    CONF_ROOM_THRESHOLD_ML,
    CONF_ROOM_THRESHOLD_MODE,
    CONF_ROOM_THRESHOLD_PERCENT,
    CONF_ROOM_VENTILATION_DEVICE,
    CONF_ROOM_VOC,
    CONF_ROOM_VOLUME,
    CONF_ROOM_WIDTH,
    CONF_ROOM_WINDOW_ORIENTATION,
    CONTACT_MODE_ALL,
    CONTACT_MODE_ANY,
    FLOOR_GROUND,
    MOISTURE_SOURCES,
    ORIENTATIONS,
    ORIENTATION_UNKNOWN,
    ROOM_THRESHOLD_AUTOMATIC,
    ROOM_THRESHOLD_FIXED,
    ROOM_THRESHOLD_PERCENT,
)
from .actuator_control import (
    clock_minutes,
    DEFAULT_FAN_FOLLOW_UP_MIN,
    DEFAULT_FAN_MAX_RUNTIME_MIN,
    FAN_CONTROL_MODES,
    FAN_CONTROL_OFF,
)
from .config_flow_fields import (
    COVER_ZERO,
    COVER_ZERO_CHOICES,
    COVER_ZERO_HOUSE,
    FORMER_SECTIONS,
    _ClearableFormSchema,
    _bounded,
    _choice,
    _climate_sensor_selector,
    _entity_list,
    _number,
    _number_or_none,
    _optional,
    _required,
    _safe_int,
    _slug,
)
from .goals import normalise_disabled_goals
from .config_flow_goals import _filter_room_priorities


# Legacy room-level reference keys remain readable for migration only: CONF_ROOM_REFERENCE_TEMPERATURE, CONF_ROOM_REFERENCE_HUMIDITY
def _surface_humidity_selector() -> selector.EntitySelector:
    """1.0.1 (#37): the Mold Indicator helper or any sensor reporting humidity (a template sensor for the surface)."""
    return selector.EntitySelector(selector.EntitySelectorConfig(filter=[{"domain": "sensor", "integration": "mold_indicator"}, {"domain": "sensor", "device_class": "humidity"}]))


def _room_schema(room: dict[str, Any] | None = None, levels: list[str] | None = None) -> vol.Schema:
    room = room or {}
    levels = list(dict.fromkeys(levels or []))
    return vol.Schema({
        _required(CONF_ROOM_NAME, room.get(CONF_ROOM_NAME)): selector.TextSelector(),
        _optional(CONF_ROOM_ICON, room.get(CONF_ROOM_ICON)): selector.IconSelector(),
        _optional(CONF_ROOM_TEMPERATURE, _entity_list(room.get(CONF_ROOM_TEMPERATURE))): _climate_sensor_selector(device_class="temperature", multiple=True),
        _optional(CONF_ROOM_HUMIDITY, _entity_list(room.get(CONF_ROOM_HUMIDITY))): _climate_sensor_selector(device_class="humidity", multiple=True),
        vol.Required(CONF_ROOM_TEMPERATURE_AGGREGATION, default=str(room.get(CONF_ROOM_TEMPERATURE_AGGREGATION, "mean"))): selector.SelectSelector(selector.SelectSelectorConfig(options=["mean", "median", "max", "min"], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="climate_aggregation")),
        vol.Required(CONF_ROOM_HUMIDITY_AGGREGATION, default=str(room.get(CONF_ROOM_HUMIDITY_AGGREGATION, "mean"))): selector.SelectSelector(selector.SelectSelectorConfig(options=["mean", "median", "max", "min"], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="climate_aggregation")),
        vol.Optional(CONF_ROOM_CONTACTS, default=room.get(CONF_ROOM_CONTACTS, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor", "sensor", "input_select", "select"], multiple=True)
        ),
        vol.Required(CONF_CONTACT_MODE, default=room.get(CONF_CONTACT_MODE, CONTACT_MODE_ANY)): selector.SelectSelector(
            selector.SelectSelectorConfig(options=[CONTACT_MODE_ANY, CONTACT_MODE_ALL], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="contact_mode")
        ),
        # No volume-mode selector: users may provide a direct m³ value OR dimensions.
        _optional(CONF_ROOM_VOLUME, room.get(CONF_ROOM_VOLUME)): _number(2, 1000, 0.1, "m³"),
        _optional(CONF_ROOM_LENGTH, room.get(CONF_ROOM_LENGTH)): _number(0.5, 100, 0.01, "m"),
        _optional(CONF_ROOM_WIDTH, room.get(CONF_ROOM_WIDTH)): _number(0.5, 100, 0.01, "m"),
        _optional(CONF_ROOM_HEIGHT, room.get(CONF_ROOM_HEIGHT)): _number(1, 20, 0.01, "m"),
        _optional(CONF_ROOM_CO2, room.get(CONF_ROOM_CO2)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="carbon_dioxide")
        ),
        # v0.26.6.1 (#21) / 1.0.1 (#37): a Mold Indicator helper or a sensor reporting the surface humidity in % (template);
        # nothing is assigned here automatically, and the room's own humidity sensor is refused (see _normalise_room)
        _optional(CONF_ROOM_MOLD_INDICATOR, room.get(CONF_ROOM_MOLD_INDICATOR)): _surface_humidity_selector(),
        _optional(CONF_ROOM_WALL_TEMPERATURES, _entity_list(room.get(CONF_ROOM_WALL_TEMPERATURES))): _climate_sensor_selector(device_class="temperature", multiple=True),
        vol.Required(CONF_ROOM_TARGET_TEMPERATURE_MODE, default=str(room.get(CONF_ROOM_TARGET_TEMPERATURE_MODE, "automatic"))): selector.SelectSelector(
            selector.SelectSelectorConfig(options=["automatic", "manual"], mode=selector.SelectSelectorMode.DROPDOWN)
        ),
        _optional(CONF_ROOM_TARGET_TEMPERATURE, room.get(CONF_ROOM_TARGET_TEMPERATURE)): _number(12, 30, 0.5, "°C"),
        _optional(CONF_ROOM_TARGET_TEMPERATURE_FALLBACK, room.get(CONF_ROOM_TARGET_TEMPERATURE_FALLBACK)): _number(12, 30, 0.5, "°C"),
        _optional(CONF_ROOM_VOC, room.get(CONF_ROOM_VOC)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        ),
        _optional(CONF_ROOM_PM25, room.get(CONF_ROOM_PM25)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="pm25")
        ),
        _optional(CONF_ROOM_ILLUMINANCE, room.get(CONF_ROOM_ILLUMINANCE)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="illuminance")
        ),
        _optional(CONF_ROOM_CLIMATE, room.get(CONF_ROOM_CLIMATE)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate")
        ),
        _optional(CONF_ROOM_EXHAUST_FAN, _entity_list(room.get(CONF_ROOM_EXHAUST_FAN))): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["fan", "switch"], multiple=True)
        ),
        _optional(CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE, room.get(CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE)): _climate_sensor_selector(device_class="temperature"),
        _optional(CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY, room.get(CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY)): _climate_sensor_selector(device_class="humidity"),
        _optional(CONF_ROOM_SUPPLY_FAN, room.get(CONF_ROOM_SUPPLY_FAN)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["fan", "switch"])
        ),
        _optional(CONF_ROOM_VENTILATION_DEVICE, room.get(CONF_ROOM_VENTILATION_DEVICE)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["fan", "switch"])
        ),
        _optional(CONF_ROOM_DEHUMIDIFIER, room.get(CONF_ROOM_DEHUMIDIFIER)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["humidifier", "fan", "switch"])
        ),
        _optional(CONF_ROOM_HUMIDIFIER, room.get(CONF_ROOM_HUMIDIFIER)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["humidifier", "fan", "switch"])
        ),
        _optional(CONF_ROOM_AIR_PURIFIER, room.get(CONF_ROOM_AIR_PURIFIER)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["fan", "switch"])
        ),
        vol.Optional(CONF_ROOM_FLOOR, default=room.get(CONF_ROOM_FLOOR, "")): selector.SelectSelector(
            selector.SelectSelectorConfig(options=levels, mode=selector.SelectSelectorMode.DROPDOWN, custom_value=True, translation_key="floor")
        ),
        vol.Required(CONF_ROOM_INCLUDE_CALCULATIONS, default=bool(room.get(CONF_ROOM_INCLUDE_CALCULATIONS, True))): bool,
        vol.Optional(CONF_ROOM_MOISTURE_SOURCES, default=room.get(CONF_ROOM_MOISTURE_SOURCES, [])): selector.SelectSelector(
            selector.SelectSelectorConfig(options=MOISTURE_SOURCES, multiple=True, mode=selector.SelectSelectorMode.LIST, translation_key="moisture_source")
        ),
        # 0.26.7.0 (#18): optional dishwasher signal – drying / door open, or a programme phase of the appliance
        _optional(CONF_ROOM_DISHWASHER_SIGNAL, room.get(CONF_ROOM_DISHWASHER_SIGNAL)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor", "sensor", "select", "input_select", "input_boolean", "switch"])
        ),
        vol.Required(CONF_ROOM_THRESHOLD_MODE, default=_choice(room.get(CONF_ROOM_THRESHOLD_MODE), ROOM_THRESHOLD_AUTOMATIC, [ROOM_THRESHOLD_AUTOMATIC, ROOM_THRESHOLD_PERCENT, ROOM_THRESHOLD_FIXED])): selector.SelectSelector(
            selector.SelectSelectorConfig(options=[ROOM_THRESHOLD_AUTOMATIC, ROOM_THRESHOLD_PERCENT, ROOM_THRESHOLD_FIXED], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="room_threshold_mode")
        ),
        vol.Required(CONF_ROOM_THRESHOLD_PERCENT, default=_bounded(room.get(CONF_ROOM_THRESHOLD_PERCENT), 5, 1, 30)): _number(1, 30, 0.5, "%"),
        vol.Required(CONF_ROOM_THRESHOLD_ML, default=_bounded(room.get(CONF_ROOM_THRESHOLD_ML), 100, 10, 1000)): _number(10, 1000, 10, "mL"),
        # K02 (0.26.7.1): optional close strategy and own temperature limit (empty = the global value)
        vol.Required(CONF_ROOM_CLOSE_STRATEGY, default=close_strategy(room)): selector.SelectSelector(
            selector.SelectSelectorConfig(options=list(CLOSE_STRATEGIES), mode=selector.SelectSelectorMode.DROPDOWN, translation_key="close_strategy")
        ),
        _optional(CONF_ROOM_AIRING_MIN_TEMP, room_temperature_limit(room)): _number(0, 30, 0.5, "°C"),
    })


def _flatten_sections(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten one level of HA data-entry sections into a normal mapping."""
    flat: dict[str, Any] = {}
    for key, value in dict(user_input).items():
        if isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    return flat


def _room_sections(room: dict[str, Any], levels: list[str]) -> dict[str, tuple[Any, dict[str, Any], bool]]:
    """1.1.0: every room setting once, grouped by task and ordered from the basics to the fine-tuning.

    name -> (section schema, fields, required). The full room form shows them in this order; the room pages of the
    settings show a page's own sections only (``ROOM_PAGES``)."""
    aggregation = lambda key: selector.SelectSelector(selector.SelectSelectorConfig(options=["mean", "median", "max", "min"], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="climate_aggregation"))
    groups: dict[str, tuple[dict[Any, Any], bool]] = {
        "identity": ({
            _required(CONF_ROOM_NAME, room.get(CONF_ROOM_NAME)): selector.TextSelector(),
            vol.Optional(CONF_ROOM_FLOOR, default=room.get(CONF_ROOM_FLOOR, "")): selector.SelectSelector(
                selector.SelectSelectorConfig(options=levels, mode=selector.SelectSelectorMode.DROPDOWN, custom_value=True, translation_key="floor")
            ),
            vol.Required(CONF_ROOM_INCLUDE_CALCULATIONS, default=bool(room.get(CONF_ROOM_INCLUDE_CALCULATIONS, True))): bool,
            _optional(CONF_ROOM_ICON, room.get(CONF_ROOM_ICON)): selector.IconSelector(),
        }, True),
        "sensors": ({
            _optional(CONF_ROOM_TEMPERATURE, _entity_list(room.get(CONF_ROOM_TEMPERATURE))): _climate_sensor_selector(device_class="temperature", multiple=True),
            _optional(CONF_ROOM_HUMIDITY, _entity_list(room.get(CONF_ROOM_HUMIDITY))): _climate_sensor_selector(device_class="humidity", multiple=True),
            vol.Required(CONF_ROOM_TEMPERATURE_AGGREGATION, default=str(room.get(CONF_ROOM_TEMPERATURE_AGGREGATION, "mean"))): aggregation("t"),
            vol.Required(CONF_ROOM_HUMIDITY_AGGREGATION, default=str(room.get(CONF_ROOM_HUMIDITY_AGGREGATION, "mean"))): aggregation("h"),
        }, True),
        "geometry": ({
            _optional(CONF_ROOM_VOLUME, room.get(CONF_ROOM_VOLUME)): _number(2, 1000, 0.1, "m³"),
            _optional(CONF_ROOM_LENGTH, room.get(CONF_ROOM_LENGTH)): _number(0.5, 100, 0.01, "m"),
            _optional(CONF_ROOM_WIDTH, room.get(CONF_ROOM_WIDTH)): _number(0.5, 100, 0.01, "m"),
            _optional(CONF_ROOM_HEIGHT, room.get(CONF_ROOM_HEIGHT)): _number(1, 20, 0.01, "m"),
        }, True),
        "openings": ({
            vol.Optional(CONF_ROOM_CONTACTS, default=room.get(CONF_ROOM_CONTACTS, [])): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["binary_sensor", "sensor", "input_select", "select"], multiple=True)
            ),
            vol.Required(CONF_CONTACT_MODE, default=room.get(CONF_CONTACT_MODE, CONTACT_MODE_ANY)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[CONTACT_MODE_ANY, CONTACT_MODE_ALL], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="contact_mode")
            ),
        }, False),
        # K02 (0.26.7.1): close strategy and own temperature limit first (empty = the house standard), then the threshold
        # (mode, then its value), the moisture sources and the temperature target
        "properties": ({
            vol.Required(CONF_ROOM_CLOSE_STRATEGY, default=close_strategy(room)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(CLOSE_STRATEGIES), mode=selector.SelectSelectorMode.DROPDOWN, translation_key="close_strategy")
            ),
            _optional(CONF_ROOM_AIRING_MIN_TEMP, room_temperature_limit(room)): _number(0, 30, 0.5, "°C"),
            vol.Required(CONF_ROOM_THRESHOLD_MODE, default=_choice(room.get(CONF_ROOM_THRESHOLD_MODE), ROOM_THRESHOLD_AUTOMATIC, [ROOM_THRESHOLD_AUTOMATIC, ROOM_THRESHOLD_PERCENT, ROOM_THRESHOLD_FIXED])): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[ROOM_THRESHOLD_AUTOMATIC, ROOM_THRESHOLD_PERCENT, ROOM_THRESHOLD_FIXED], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="room_threshold_mode")
            ),
            vol.Required(CONF_ROOM_THRESHOLD_PERCENT, default=_bounded(room.get(CONF_ROOM_THRESHOLD_PERCENT), 5, 1, 30)): _number(1, 30, 0.5, "%"),
            vol.Required(CONF_ROOM_THRESHOLD_ML, default=_bounded(room.get(CONF_ROOM_THRESHOLD_ML), 100, 10, 1000)): _number(10, 1000, 10, "mL"),
            vol.Optional(CONF_ROOM_MOISTURE_SOURCES, default=room.get(CONF_ROOM_MOISTURE_SOURCES, [])): selector.SelectSelector(
                selector.SelectSelectorConfig(options=MOISTURE_SOURCES, multiple=True, mode=selector.SelectSelectorMode.LIST, translation_key="moisture_source")
            ),
            # 0.26.7.0 (#18): optional dishwasher signal – drying / door open, or a programme phase of the appliance
            _optional(CONF_ROOM_DISHWASHER_SIGNAL, room.get(CONF_ROOM_DISHWASHER_SIGNAL)): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["binary_sensor", "sensor", "select", "input_select", "input_boolean", "switch"])
            ),
            _optional(CONF_ROOM_CLIMATE, room.get(CONF_ROOM_CLIMATE)): selector.EntitySelector(selector.EntitySelectorConfig(domain="climate")),
            vol.Required(CONF_ROOM_TARGET_TEMPERATURE_MODE, default=str(room.get(CONF_ROOM_TARGET_TEMPERATURE_MODE, "automatic"))): selector.SelectSelector(
                selector.SelectSelectorConfig(options=["automatic", "manual"], mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            _optional(CONF_ROOM_TARGET_TEMPERATURE, room.get(CONF_ROOM_TARGET_TEMPERATURE)): _number(12, 30, 0.5, "°C"),
            _optional(CONF_ROOM_TARGET_TEMPERATURE_FALLBACK, room.get(CONF_ROOM_TARGET_TEMPERATURE_FALLBACK)): _number(12, 30, 0.5, "°C"),
        }, False),
        # v0.26.6.1 (#21) / 1.0.1 (#37): a Mold Indicator helper or a surface humidity sensor (template), and wall sensors;
        # nothing is assigned here automatically, the room's own sensors are refused (see _normalise_room)
        "mould": ({
            _optional(CONF_ROOM_MOLD_INDICATOR, room.get(CONF_ROOM_MOLD_INDICATOR)): _surface_humidity_selector(),
            _optional(CONF_ROOM_WALL_TEMPERATURES, _entity_list(room.get(CONF_ROOM_WALL_TEMPERATURES))): _climate_sensor_selector(device_class="temperature", multiple=True),
        }, False),
        "optional_sensors": ({
            _optional(CONF_ROOM_CO2, room.get(CONF_ROOM_CO2)): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="carbon_dioxide")),
            _optional(CONF_ROOM_VOC, room.get(CONF_ROOM_VOC)): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            _optional(CONF_ROOM_PM25, room.get(CONF_ROOM_PM25)): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="pm25")),
            _optional(CONF_ROOM_ILLUMINANCE, room.get(CONF_ROOM_ILLUMINANCE)): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="illuminance")),
        }, False),
        # the exhaust fan as one task: assign it, then its automatic control, then the run-on and limits, last the
        # neighbouring-room air it draws in (0.26.5.1: FreshAirIQ only switches devices when enabled here)
        "exhaust": ({
            _optional(CONF_ROOM_EXHAUST_FAN, _entity_list(room.get(CONF_ROOM_EXHAUST_FAN))): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["fan", "switch"], multiple=True)
            ),
            vol.Required(CONF_ROOM_EXHAUST_FAN_CONTROL, default=_choice(room.get(CONF_ROOM_EXHAUST_FAN_CONTROL), FAN_CONTROL_OFF, FAN_CONTROL_MODES)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=FAN_CONTROL_MODES, mode=selector.SelectSelectorMode.DROPDOWN, translation_key="exhaust_fan_control")
            ),
            vol.Required(CONF_ROOM_EXHAUST_FAN_FOLLOW_UP, default=_bounded(room.get(CONF_ROOM_EXHAUST_FAN_FOLLOW_UP), DEFAULT_FAN_FOLLOW_UP_MIN, 0, 60)): _number(0, 60, 1, "min"),
            vol.Required(CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME, default=_bounded(room.get(CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME), DEFAULT_FAN_MAX_RUNTIME_MIN, 5, 240)): _number(5, 240, 5, "min"),
            _optional(CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK, room.get(CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK)): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["input_boolean", "binary_sensor", "switch", "timer"])
            ),
            _optional(CONF_ROOM_EXHAUST_FAN_BLOCK_START, room.get(CONF_ROOM_EXHAUST_FAN_BLOCK_START)): selector.TimeSelector(),
            _optional(CONF_ROOM_EXHAUST_FAN_BLOCK_END, room.get(CONF_ROOM_EXHAUST_FAN_BLOCK_END)): selector.TimeSelector(),
            _optional(CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE, room.get(CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE)): _climate_sensor_selector(device_class="temperature"),
            _optional(CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY, room.get(CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY)): _climate_sensor_selector(device_class="humidity"),
        }, False),
        "optional_actuators": ({
            _optional(CONF_ROOM_DEHUMIDIFIER, room.get(CONF_ROOM_DEHUMIDIFIER)): selector.EntitySelector(selector.EntitySelectorConfig(domain=["humidifier", "fan", "switch"])),
            _optional(CONF_ROOM_HUMIDIFIER, room.get(CONF_ROOM_HUMIDIFIER)): selector.EntitySelector(selector.EntitySelectorConfig(domain=["humidifier", "fan", "switch"])),
            _optional(CONF_ROOM_AIR_PURIFIER, room.get(CONF_ROOM_AIR_PURIFIER)): selector.EntitySelector(selector.EntitySelectorConfig(domain=["fan", "switch"])),
            _optional(CONF_ROOM_SUPPLY_FAN, room.get(CONF_ROOM_SUPPLY_FAN)): selector.EntitySelector(selector.EntitySelectorConfig(domain=["fan", "switch"])),
            _optional(CONF_ROOM_VENTILATION_DEVICE, room.get(CONF_ROOM_VENTILATION_DEVICE)): selector.EntitySelector(selector.EntitySelectorConfig(domain=["fan", "switch"])),
        }, False),
        "automation": ({
            vol.Required(CONF_ROOM_AUTO_SUN_PROTECTION, default=bool(room.get(CONF_ROOM_AUTO_SUN_PROTECTION, False))): selector.BooleanSelector(),
        }, False),
    }
    # a section also accepts the other room fields, so a payload grouped the way of earlier versions keeps working; any
    # other key is refused (see _flatten_room_input)
    known = frozenset(str(k) for fields, _required in groups.values() for k in fields)
    return {name: (_room_section(fields, known), {str(k) for k in fields}, required) for name, (fields, required) in groups.items()}


def _room_section(fields: dict[Any, Any], known: frozenset[str]) -> vol.Schema:
    schema = _ClearableFormSchema(fields, extra=vol.ALLOW_EXTRA)
    schema.known_extra = known
    return schema


# 1.1.0: the room pages of the settings – each page one task, saved on its own
ROOM_PAGES: dict[str, tuple[str, ...]] = {
    "room_basics": ("identity", "sensors", "geometry", "optional_sensors"),
    "room_ventilation": ("properties",),
    "room_mould": ("mould",),
    "room_openings": ("openings",),
    "room_devices": ("exhaust", "optional_actuators", "automation"),
}
# the full room form (adding, importing): the basics open, every further task as its own collapsed section
ROOM_FORM_OPEN = ("identity", "sensors", "geometry")


def _room_form_fields() -> set[str]:
    return {f for _schema, fields, _required in _room_sections({}, []).values() for f in fields}


def _flatten_room_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten a sectioned room payload; from sections only known room fields are taken."""
    known = _room_form_fields()
    flat: dict[str, Any] = {}
    for key, value in dict(user_input).items():
        if not isinstance(value, dict):
            flat[key] = value
            continue
        for field, item in value.items():
            # a field sent in its former section is not emptied again by the (cleared) field of its own section
            if field in known and not (item in (None, "", []) and flat.get(field) not in (None, "", [])):
                flat[field] = item
    return flat


def _room_section_schema(room: dict[str, Any] | None = None, levels: list[str] | None = None, *, page: str | None = None) -> vol.Schema:
    """The room form grouped into task sections (mobile first): all of them, or the sections of one room page."""
    room = room or {}
    sections = _room_sections(room, list(dict.fromkeys(levels or [])))
    names = ROOM_PAGES[page] if page else tuple(sections)
    return vol.Schema({
        (vol.Required(name) if sections[name][2] else vol.Optional(name)): section(
            sections[name][0], {"collapsed": name not in ROOM_FORM_OPEN if page is None else name == "optional_sensors"})
        for name in names
    })


def _room_page_fields(page: str) -> set[str]:
    sections = _room_sections({}, [])
    return {f for name in ROOM_PAGES[page] for f in sections[name][1]}


def _submitted_room(room: dict[str, Any], user_input: dict[str, Any], names: tuple[str, ...] | None = None) -> dict[str, Any]:
    """The room as the form now holds it: a submitted section replaces its fields (an empty or missing field was cleared on
    purpose), a section the submission left out keeps the stored values, top-level fields replace theirs."""
    sections = _room_sections({}, [])
    sent = [n for n in (names or tuple(sections)) if isinstance(user_input.get(n), dict)]
    flat = _flatten_room_input({n: user_input[n] for n in sent})
    # a section sent in its layout before 1.1.0 (it carries a field it no longer holds) covers its former fields
    covered = {f for n in sent for f in set(sections[n][1]) | (FORMER_SECTIONS.get(n, set()) if set(user_input[n]) - set(sections[n][1]) else set())} | set(flat)
    top = {k: v for k, v in user_input.items() if not isinstance(v, dict) and k not in sections}
    return {**{k: v for k, v in room.items() if k not in covered}, **{f: flat.get(f) for f in covered}, **top}


def _merge_room_page(room: dict[str, Any], page: str, user_input: dict[str, Any]) -> dict[str, Any]:
    """The room after one page: only the page's submitted sections change (an empty temperature limit inherits the house
    standard); omitted sections and every other setting stay exactly as stored."""
    fields = _room_page_fields(page)
    merged = _submitted_room(room, {k: v for k, v in user_input.items() if isinstance(v, dict)}, ROOM_PAGES[page])
    return {**room, **{k: v for k, v in merged.items() if k in fields}}


def _contact_reference_field(contact: str, kind: str) -> str:
    """Legacy key retained only for backwards compatibility with older flows."""
    return f"{contact}__freshairiq_reference_{kind}"


def _contact_display_name(hass, entity_id: str) -> str:
    """Return the user's HA entity name, with a readable entity-id fallback."""
    entity_id = str(entity_id or "").strip()
    state = hass.states.get(entity_id) if hass is not None else None
    friendly = str((state.attributes or {}).get("friendly_name") or "").strip() if state else ""
    if friendly:
        return friendly
    object_id = entity_id.split(".", 1)[-1] if "." in entity_id else entity_id
    readable = re.sub(r"[_-]+", " ", object_id).strip()
    return readable.title() if readable else entity_id


def _connected_room_options(room: dict[str, Any], rooms: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Other rooms by their names – the room an inside opening may lead to."""
    own = str(room.get("key") or "")
    return [
        {"value": str(r["key"]), "label": str(r.get(CONF_ROOM_NAME) or r["key"])}
        for r in (rooms or []) if isinstance(r, dict) and r.get("key") and str(r["key"]) != own
    ]


def _single_contact_reference_schema(room: dict[str, Any], contact: str, rooms: list[dict[str, Any]] | None = None) -> vol.Schema:
    """Static translated schema for exactly one real window/door contact."""
    temperatures = room.get(CONF_CONTACT_REFERENCE_TEMPERATURES) or {}
    humidities = room.get(CONF_CONTACT_REFERENCE_HUMIDITIES) or {}
    covers = room.get(CONF_CONTACT_COVERS) or {}
    passage_doors = room.get(CONF_CONTACT_PASSAGE_DOORS) or {}
    orientations = room.get(CONF_CONTACT_ORIENTATIONS) or {}
    delays = room.get(CONF_CONTACT_DELAYS) or {}
    kinds = room.get(CONF_CONTACT_KINDS) or {}
    temp = str(temperatures.get(contact) or "").strip()
    humidity = str(humidities.get(contact) or "").strip()
    fields: dict[Any, Any] = {
        (vol.Optional("reference_temperature", default=temp) if temp else vol.Optional("reference_temperature")):
            _climate_sensor_selector(device_class="temperature"),
        (vol.Optional("reference_humidity", default=humidity) if humidity else vol.Optional("reference_humidity")):
            _climate_sensor_selector(device_class="humidity"),
        vol.Required("contact_kind", default=_choice(kinds.get(contact), "unknown", CONTACT_KINDS)):
            selector.SelectSelector(selector.SelectSelectorConfig(options=CONTACT_KINDS, mode=selector.SelectSelectorMode.DROPDOWN, translation_key="contact_kind")),
        # where the opening leads: no stored entry = outside (the behaviour of every older configuration)
        vol.Required("contact_side", default=CONTACT_SIDE_INSIDE if (room.get(CONF_CONTACT_SIDES) or {}).get(contact) == CONTACT_SIDE_INSIDE else CONTACT_SIDE_OUTSIDE):
            selector.SelectSelector(selector.SelectSelectorConfig(options=CONTACT_SIDES, mode=selector.SelectSelectorMode.LIST, translation_key="contact_side")),
        vol.Required("delay_seconds", default=_safe_int(delays.get(contact, room.get(CONF_CONTACT_DELAY, 0)), 0, minimum=0, maximum=600)):
            _number(0, 600, 1, "s"),
        vol.Required("orientation", default=str(orientations.get(contact, room.get(CONF_ROOM_WINDOW_ORIENTATION, ORIENTATION_UNKNOWN)))):
            selector.SelectSelector(selector.SelectSelectorConfig(options=ORIENTATIONS, mode=selector.SelectSelectorMode.DROPDOWN, translation_key="window_orientation")),
        vol.Optional("covers", default=list(covers.get(contact) or [])):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="cover", multiple=True)),
        vol.Required("cover_position_zero_means", default=room.get(COVER_ZERO) if room.get(COVER_ZERO) in COVER_ZERO_CHOICES else COVER_ZERO_HOUSE):
            selector.SelectSelector(selector.SelectSelectorConfig(options=[COVER_ZERO_HOUSE, *COVER_ZERO_CHOICES], mode=selector.SelectSelectorMode.DROPDOWN, translation_key="cover_position_zero_means_room")),
        vol.Optional("passage_door", default=bool(passage_doors.get(contact, False))):
            selector.BooleanSelector(),
        vol.Optional("cover_follow", default=bool((room.get(CONF_CONTACT_COVER_FOLLOW) or {}).get(contact, False))):
            selector.BooleanSelector(),
    }
    choices = _connected_room_options(room, rooms)
    if choices:
        connected = str((room.get(CONF_CONTACT_CONNECTED_ROOMS) or {}).get(contact) or "")
        key = vol.Optional("connected_room", default=connected) if connected in {c["value"] for c in choices} else vol.Optional("connected_room")
        fields[key] = selector.SelectSelector(selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN))
    return vol.Schema(fields)


def _contact_side_error(room: dict[str, Any], contact: str, user_input: dict[str, Any], rooms: list[dict[str, Any]] | None) -> str | None:
    """One physical opening has one side: refuse a classification another room contradicts."""
    wanted = CONTACT_SIDE_INSIDE if user_input.get("contact_side") == CONTACT_SIDE_INSIDE else CONTACT_SIDE_OUTSIDE
    if conflicting_side(rooms or [], str(room.get("key") or ""), contact, wanted):
        return "contact_side_conflict"
    target = str(user_input.get("connected_room") or "").strip()
    stored = str((room.get(CONF_CONTACT_CONNECTED_ROOMS) or {}).get(contact) or "")
    # a room chosen for an outside opening would be dropped silently; the prefilled room of a door that is
    # being switched to outside is the stored value and goes with the side change, as the field text says
    if wanted == CONTACT_SIDE_OUTSIDE and target and target != stored:
        return "connected_room_outside"
    return None


def _schema_with_wizard_back(schema: vol.Schema) -> vol.Schema:
    """Add the explicit previous-page control only to the editable room wizard."""
    fields = dict(schema.schema)
    fields[vol.Optional("wizard_back", default=False)] = selector.BooleanSelector()
    return vol.Schema(fields)


def _contact_draft(room: dict[str, Any], contact: str, user_input: dict[str, Any]) -> dict[str, Any]:
    """The room as a rejected opening form showed it – everything entered for this contact, also a half reference pair."""
    draft = deepcopy(room)
    _apply_single_contact_reference(draft, contact, {**user_input, "reference_temperature": "", "reference_humidity": ""})
    for key, field in ((CONF_CONTACT_REFERENCE_TEMPERATURES, "reference_temperature"), (CONF_CONTACT_REFERENCE_HUMIDITIES, "reference_humidity")):
        values, value = dict(draft.get(key) or {}), str(user_input.get(field) or "").strip()
        draft[key] = {**values, contact: value} if value else {k: v for k, v in values.items() if k != contact}
    return draft


def _apply_single_contact_reference(room: dict[str, Any], contact: str, user_input: dict[str, Any]) -> bool:
    """Persist one opening without touching metadata belonging to other openings."""
    temp = str(user_input.get("reference_temperature") or "").strip()
    humidity = str(user_input.get("reference_humidity") or "").strip()
    if bool(temp) != bool(humidity):
        return False

    temperatures = dict(room.get(CONF_CONTACT_REFERENCE_TEMPERATURES) or {})
    humidities = dict(room.get(CONF_CONTACT_REFERENCE_HUMIDITIES) or {})
    contact_covers = dict(room.get(CONF_CONTACT_COVERS) or {})
    passage_doors = dict(room.get(CONF_CONTACT_PASSAGE_DOORS) or {})
    orientations = dict(room.get(CONF_CONTACT_ORIENTATIONS) or {})
    delays = dict(room.get(CONF_CONTACT_DELAYS) or {})

    if temp and humidity:
        temperatures[contact] = temp
        humidities[contact] = humidity
    else:
        temperatures.pop(contact, None)
        humidities.pop(contact, None)

    raw_covers = user_input.get("covers") or []
    selected_covers = [str(entity_id) for entity_id in ([raw_covers] if isinstance(raw_covers, str) else raw_covers) if str(entity_id).startswith("cover.")]
    if selected_covers:
        contact_covers[contact] = list(dict.fromkeys(selected_covers))
    else:
        contact_covers.pop(contact, None)

    orientations[contact] = str(user_input.get("orientation", orientations.get(contact, ORIENTATION_UNKNOWN)) or ORIENTATION_UNKNOWN)
    delays[contact] = _safe_int(user_input.get("delay_seconds", delays.get(contact, 0)), 0, minimum=0, maximum=600)
    passage_doors[contact] = bool(user_input.get("passage_door", False))
    kinds = dict(room.get(CONF_CONTACT_KINDS) or {})
    kind = _choice(user_input.get("contact_kind", kinds.get(contact)), "unknown", CONTACT_KINDS)
    if kind == "unknown":
        kinds.pop(contact, None)
    else:
        kinds[contact] = kind
    room[CONF_CONTACT_KINDS] = kinds
    sides = dict(room.get(CONF_CONTACT_SIDES) or {})
    connected = dict(room.get(CONF_CONTACT_CONNECTED_ROOMS) or {})
    side = user_input.get("contact_side", sides.get(contact, CONTACT_SIDE_OUTSIDE))
    target = str(user_input.get("connected_room") or "").strip()
    if side == CONTACT_SIDE_INSIDE:
        sides[contact] = CONTACT_SIDE_INSIDE
        if target and target != str(room.get("key") or ""):
            connected[contact] = target
        else:
            connected.pop(contact, None)
    else:
        sides.pop(contact, None)
        connected.pop(contact, None)
    room[CONF_CONTACT_SIDES] = sides
    room[CONF_CONTACT_CONNECTED_ROOMS] = connected
    follow = dict(room.get(CONF_CONTACT_COVER_FOLLOW) or {})
    follow[contact] = bool(user_input.get("cover_follow", False) and selected_covers)
    room[CONF_CONTACT_COVER_FOLLOW] = follow
    room[CONF_CONTACT_REFERENCE_TEMPERATURES] = temperatures
    room[CONF_CONTACT_REFERENCE_HUMIDITIES] = humidities
    room[CONF_CONTACT_COVERS] = contact_covers
    room[CONF_CONTACT_ORIENTATIONS] = orientations
    room[CONF_CONTACT_DELAYS] = delays
    if user_input.get(COVER_ZERO) in COVER_ZERO_CHOICES:
        room[COVER_ZERO] = user_input[COVER_ZERO]
    elif user_input.get(COVER_ZERO) == COVER_ZERO_HOUSE:
        room.pop(COVER_ZERO, None)
    room[CONF_CONTACT_PASSAGE_DOORS] = passage_doors
    return True


def _normalise_room(user_input: dict[str, Any], existing_rooms: list[dict[str, Any]], *, keep_key: str | None = None) -> tuple[dict[str, Any] | None, dict[str, str]]:
    user_input = _flatten_room_input(user_input)
    errors: dict[str, str] = {}
    contacts = user_input.get(CONF_ROOM_CONTACTS) or []
    if isinstance(contacts, str):
        contacts = [contacts]
    include = bool(user_input.get(CONF_ROOM_INCLUDE_CALCULATIONS, True))
    # A room may be created before its sensors exist: it stays passive until temperature and humidity are set.
    has_temperature = bool(user_input.get(CONF_ROOM_TEMPERATURE))
    has_humidity = bool(user_input.get(CONF_ROOM_HUMIDITY))
    if include and not has_temperature and not has_humidity and not contacts:
        include = False
    if include and not has_temperature:
        errors[CONF_ROOM_TEMPERATURE] = "required"
    if include and not has_humidity:
        errors[CONF_ROOM_HUMIDITY] = "required"
    # Opening contacts are optional for calculated indoor rooms. They describe how a ventilation path is observed.

    volume = _number_or_none(user_input.get(CONF_ROOM_VOLUME))
    length = _number_or_none(user_input.get(CONF_ROOM_LENGTH))
    width = _number_or_none(user_input.get(CONF_ROOM_WIDTH))
    height = _number_or_none(user_input.get(CONF_ROOM_HEIGHT))
    dimensions_complete = all(v is not None and v > 0 for v in (length, width, height))
    # Geometry is required only for calculated rooms; passive/imported rooms may be completed later.
    if include:
        if volume is None and not dimensions_complete:
            errors["base"] = "room_volume_required"
        elif volume is not None and volume < 2:
            errors[CONF_ROOM_VOLUME] = "room_volume_too_small"
        elif volume is None and dimensions_complete and (length * width * height) < 2:
            errors["base"] = "room_volume_too_small"
    else:
        # passive-room geometry, when supplied, must still be possible
        if volume is not None and volume < 2:
            errors[CONF_ROOM_VOLUME] = "room_volume_too_small"
        elif volume is None and any(v is not None for v in (length, width, height)) and not dimensions_complete:
            errors["base"] = "room_dimensions_incomplete"
        elif volume is None and dimensions_complete and (length * width * height) < 2:
            errors["base"] = "room_volume_too_small"

    # 0.26.5.3: the neighbouring-room air of an exhaust fan is an atomic pair
    if bool(user_input.get(CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE)) != bool(user_input.get(CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY)):
        errors["base"] = "exhaust_reference_pair_required"
    # 1.0.1 (#37): a room sensor is never taken as the surface source
    if user_input.get(CONF_ROOM_MOLD_INDICATOR) and str(user_input[CONF_ROOM_MOLD_INDICATOR]) in _entity_list(user_input.get(CONF_ROOM_HUMIDITY)):
        errors[CONF_ROOM_MOLD_INDICATOR] = "surface_sensor_is_room_humidity"
    if set(_entity_list(user_input.get(CONF_ROOM_WALL_TEMPERATURES))) & set(_entity_list(user_input.get(CONF_ROOM_TEMPERATURE))):
        errors[CONF_ROOM_WALL_TEMPERATURES] = "wall_sensor_is_room_temperature"
    name = str(user_input.get(CONF_ROOM_NAME, "")).strip()
    if not name:
        errors[CONF_ROOM_NAME] = "room_name_required"
    if errors:
        return None, errors

    if keep_key:
        key = keep_key
    else:
        key = _slug(name)
        existing = {r["key"] for r in existing_rooms}
        original = key
        i = 2
        while key in existing:
            key = f"{original}_{i}"; i += 1

    previous = next((r for r in existing_rooms if r.get("key") == key), {})
    raw_sources = user_input.get(CONF_ROOM_MOISTURE_SOURCES, previous.get(CONF_ROOM_MOISTURE_SOURCES, [])) or []
    if isinstance(raw_sources, str):
        raw_sources = [raw_sources]
    moisture_sources = [x for x in raw_sources if x in MOISTURE_SOURCES]
    room = {k: v for k, v in dict(user_input).items() if v not in (None, "")}
    for aggregation_key in (CONF_ROOM_TEMPERATURE_AGGREGATION, CONF_ROOM_HUMIDITY_AGGREGATION):
        if str(room.get(aggregation_key, "mean")) not in {"mean", "median", "min", "max"}:
            room[aggregation_key] = "mean"

    priorities = room.get(CONF_ROOM_GOAL_PRIORITIES, previous.get(CONF_ROOM_GOAL_PRIORITIES, []))
    priorities = _filter_room_priorities(priorities, room)

    room.update({
        "key": key,
        CONF_ROOM_NAME: name,
        CONF_ROOM_CONTACTS: list(contacts),
        CONF_CONTACT_MODE: room.get(CONF_CONTACT_MODE, CONTACT_MODE_ANY),
        CONF_ROOM_FLOOR: str(room.get(CONF_ROOM_FLOOR, "")).strip() or "Unzugeordnet",
        CONF_ROOM_WINDOW_ORIENTATION: room.get(CONF_ROOM_WINDOW_ORIENTATION, previous.get(CONF_ROOM_WINDOW_ORIENTATION, ORIENTATION_UNKNOWN)),
        CONF_ROOM_INCLUDE_CALCULATIONS: include,
        CONF_ROOM_MOISTURE_SOURCES: list(moisture_sources),
        CONF_ROOM_GOAL_PRIORITIES: priorities,
        # 0.26.5.3: goals switched "off" survive an edit of the room's other pages
        CONF_ROOM_DISABLED_GOALS: normalise_disabled_goals(room.get(CONF_ROOM_DISABLED_GOALS, previous.get(CONF_ROOM_DISABLED_GOALS))),
        CONF_ROOM_TARGET_TEMPERATURE_MODE: str(room.get(CONF_ROOM_TARGET_TEMPERATURE_MODE, previous.get(CONF_ROOM_TARGET_TEMPERATURE_MODE, "automatic"))),
        CONF_ROOM_THRESHOLD_MODE: _choice(room.get(CONF_ROOM_THRESHOLD_MODE), ROOM_THRESHOLD_AUTOMATIC, [ROOM_THRESHOLD_AUTOMATIC, ROOM_THRESHOLD_PERCENT, ROOM_THRESHOLD_FIXED]),
        CONF_ROOM_THRESHOLD_PERCENT: _bounded(room.get(CONF_ROOM_THRESHOLD_PERCENT), 5, 1, 30),
        CONF_ROOM_THRESHOLD_ML: _bounded(room.get(CONF_ROOM_THRESHOLD_ML), 100, 10, 1000),
        CONF_ROOM_CLOSE_STRATEGY: close_strategy(room),
        CONF_ROOM_SORT_ORDER: _safe_int(previous.get(CONF_ROOM_SORT_ORDER), len(existing_rooms), minimum=0),
        CONF_CONTACT_DELAYS: dict(previous.get(CONF_CONTACT_DELAYS, {})),
        CONF_CONTACT_ORIENTATIONS: dict(previous.get(CONF_CONTACT_ORIENTATIONS, {})),
        CONF_CONTACT_REFERENCE_TEMPERATURES: dict(previous.get(CONF_CONTACT_REFERENCE_TEMPERATURES, {})),
        CONF_CONTACT_REFERENCE_HUMIDITIES: dict(previous.get(CONF_CONTACT_REFERENCE_HUMIDITIES, {})),
        CONF_CONTACT_COVERS: deepcopy(previous.get(CONF_CONTACT_COVERS, {})),
        CONF_CONTACT_PASSAGE_DOORS: deepcopy(previous.get(CONF_CONTACT_PASSAGE_DOORS, {})),
        CONF_CONTACT_KINDS: dict(previous.get(CONF_CONTACT_KINDS, {})),
        CONF_CONTACT_COVER_FOLLOW: deepcopy(previous.get(CONF_CONTACT_COVER_FOLLOW, {})),
        CONF_CONTACT_SIDES: dict(previous.get(CONF_CONTACT_SIDES, {})),
        CONF_CONTACT_CONNECTED_ROOMS: dict(previous.get(CONF_CONTACT_CONNECTED_ROOMS, {})),
    })
    # no room value = the house setting applies; only a deliberately chosen direction is the room's own
    zero = user_input.get(COVER_ZERO) if user_input.get(COVER_ZERO) in COVER_ZERO_CHOICES else previous.get(COVER_ZERO)
    room.pop(COVER_ZERO, None)
    if zero in COVER_ZERO_CHOICES:
        room[COVER_ZERO] = zero
    if room_temperature_limit(room) is None:
        room.pop(CONF_ROOM_AIRING_MIN_TEMP, None)   # K02: empty or invalid = inherit the global limit
    else:
        room[CONF_ROOM_AIRING_MIN_TEMP] = room_temperature_limit(room)
    _normalise_room_control(room, previous)
    # complete dimensions are the source of truth, else the direct m³ value
    if dimensions_complete:
        room[CONF_ROOM_LENGTH] = length; room[CONF_ROOM_WIDTH] = width; room[CONF_ROOM_HEIGHT] = height
        room[CONF_ROOM_VOLUME] = round(length * width * height, 3)
    elif volume is not None:
        room[CONF_ROOM_VOLUME] = round(volume, 3)
        room.pop(CONF_ROOM_LENGTH, None); room.pop(CONF_ROOM_WIDTH, None); room.pop(CONF_ROOM_HEIGHT, None)
    else:
        # Passive/imported planning shell: no physical size is known yet.
        room.pop(CONF_ROOM_VOLUME, None); room.pop(CONF_ROOM_LENGTH, None); room.pop(CONF_ROOM_WIDTH, None); room.pop(CONF_ROOM_HEIGHT, None)

    # superseded room-wide reference air: never written by an editor, a stored pair stays the room's fallback
    for legacy in (CONF_ROOM_REFERENCE_TEMPERATURE, CONF_ROOM_REFERENCE_HUMIDITY):
        if previous.get(legacy):
            room[legacy] = previous[legacy]
        else:
            room.pop(legacy, None)
    _prune_contact_metadata(room, list(contacts), previous, key)
    return room, {}


def _prune_contact_metadata(room: dict[str, Any], contacts: list[str], previous: dict[str, Any], key: str) -> None:
    """Every per-contact setting exists only for the room's current contacts (all config paths): a removed contact
    leaves nothing behind that could come back when the sensor is added again; kept contacts keep their values."""
    room[CONF_CONTACT_DELAYS] = {c: _safe_int(room[CONF_CONTACT_DELAYS].get(c, previous.get(CONF_CONTACT_DELAY, 0)), 0, minimum=0, maximum=600) for c in contacts}
    room[CONF_CONTACT_ORIENTATIONS] = {c: str(room[CONF_CONTACT_ORIENTATIONS].get(c, room.get(CONF_ROOM_WINDOW_ORIENTATION, ORIENTATION_UNKNOWN))) for c in contacts}
    room[CONF_CONTACT_REFERENCE_TEMPERATURES] = {
        c: str(room[CONF_CONTACT_REFERENCE_TEMPERATURES].get(c) or "").strip()
        for c in contacts if str(room[CONF_CONTACT_REFERENCE_TEMPERATURES].get(c) or "").strip()
    }
    room[CONF_CONTACT_REFERENCE_HUMIDITIES] = {
        c: str(room[CONF_CONTACT_REFERENCE_HUMIDITIES].get(c) or "").strip()
        for c in contacts if str(room[CONF_CONTACT_REFERENCE_HUMIDITIES].get(c) or "").strip()
    }
    room[CONF_CONTACT_COVERS] = {
        c: list(dict.fromkeys(str(entity_id) for entity_id in (room[CONF_CONTACT_COVERS].get(c) or []) if str(entity_id).startswith("cover.")))
        for c in contacts if room[CONF_CONTACT_COVERS].get(c)
    }
    room[CONF_CONTACT_PASSAGE_DOORS] = {c: bool(room.get(CONF_CONTACT_PASSAGE_DOORS, {}).get(c, False)) for c in contacts}
    room[CONF_CONTACT_KINDS] = {c: str(room[CONF_CONTACT_KINDS][c]) for c in contacts if room[CONF_CONTACT_KINDS].get(c) in {"window", "door"}}
    room[CONF_CONTACT_COVER_FOLLOW] = {
        c: True for c in contacts if room[CONF_CONTACT_COVER_FOLLOW].get(c) and room[CONF_CONTACT_COVERS].get(c)
    }
    room[CONF_CONTACT_SIDES] = {c: CONTACT_SIDE_INSIDE for c in contacts if room[CONF_CONTACT_SIDES].get(c) == CONTACT_SIDE_INSIDE}
    room[CONF_CONTACT_CONNECTED_ROOMS] = {
        c: str(room[CONF_CONTACT_CONNECTED_ROOMS][c]) for c in contacts
        if c in room[CONF_CONTACT_SIDES] and str(room[CONF_CONTACT_CONNECTED_ROOMS].get(c) or "").strip() not in ("", key)
    }


def _normalise_room_control(room: dict[str, Any], previous: dict[str, Any]) -> None:
    """0.26.5.1: automatic cover/fan control; values missing from a form keep the stored ones."""
    submitted = dict(room)
    room[CONF_ROOM_AUTO_SUN_PROTECTION] = bool(room.get(CONF_ROOM_AUTO_SUN_PROTECTION, previous.get(CONF_ROOM_AUTO_SUN_PROTECTION, False)))
    room[CONF_ROOM_EXHAUST_FAN_CONTROL] = _choice(
        room.get(CONF_ROOM_EXHAUST_FAN_CONTROL, previous.get(CONF_ROOM_EXHAUST_FAN_CONTROL)), FAN_CONTROL_OFF, FAN_CONTROL_MODES,
    )
    room[CONF_ROOM_EXHAUST_FAN_FOLLOW_UP] = _bounded(
        room.get(CONF_ROOM_EXHAUST_FAN_FOLLOW_UP, previous.get(CONF_ROOM_EXHAUST_FAN_FOLLOW_UP)), DEFAULT_FAN_FOLLOW_UP_MIN, 0, 60,
    )
    room[CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME] = _bounded(
        room.get(CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME, previous.get(CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME)), DEFAULT_FAN_MAX_RUNTIME_MIN, 5, 240,
    )
    # 0.26.5.5: the form with the automation settings was sent – a missing lock means it was cleared
    lock = room.get(CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK) if CONF_ROOM_EXHAUST_FAN_CONTROL in submitted else previous.get(CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK)
    room[CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK] = str(lock or "").strip() or None
    # 0.26.5.5: lock period – both times or none (a cleared field switches it off); stored as "HH:MM"
    for key in (CONF_ROOM_EXHAUST_FAN_BLOCK_START, CONF_ROOM_EXHAUST_FAN_BLOCK_END):
        value = room.get(key) if CONF_ROOM_EXHAUST_FAN_CONTROL in submitted else previous.get(key)
        minutes = clock_minutes(value)
        room[key] = f"{minutes // 60:02d}:{minutes % 60:02d}" if minutes is not None else None


def _normalise_legacy_entry_data(data: dict[str, Any]) -> dict[str, Any]:
    migrated = deepcopy(dict(data))
    rooms: list[dict[str, Any]] = []
    for idx, old_room in enumerate(migrated.get(CONF_ROOMS, [])):
        room = dict(old_room)
        if CONF_ROOM_CONTACTS not in room:
            legacy_contact = room.get(CONF_ROOM_CONTACT)
            room[CONF_ROOM_CONTACTS] = [legacy_contact] if legacy_contact else []
        room.setdefault(CONF_CONTACT_MODE, CONTACT_MODE_ANY)
        room.setdefault(CONF_ROOM_FLOOR, FLOOR_GROUND)
        room.setdefault(CONF_ROOM_SORT_ORDER, idx)
        room.setdefault(CONF_ROOM_INCLUDE_CALCULATIONS, True)
        room.setdefault(CONF_ROOM_WINDOW_ORIENTATION, ORIENTATION_UNKNOWN)
        room.setdefault(CONF_ROOM_MOISTURE_SOURCES, [])
        room[CONF_ROOM_GOAL_PRIORITIES] = _filter_room_priorities(room.get(CONF_ROOM_GOAL_PRIORITIES, []), room)
        room.setdefault(CONF_ROOM_TARGET_TEMPERATURE_MODE, "automatic")
        room.setdefault(CONF_ROOM_TEMPERATURE_AGGREGATION, "mean")
        room.setdefault(CONF_ROOM_HUMIDITY_AGGREGATION, "mean")
        room.setdefault(CONF_ROOM_THRESHOLD_MODE, ROOM_THRESHOLD_AUTOMATIC)
        room.setdefault(CONF_ROOM_THRESHOLD_PERCENT, 5.0)
        room.setdefault(CONF_ROOM_THRESHOLD_ML, 100.0)
        room.setdefault(CONF_CONTACT_DELAYS, {c: _safe_int(room.get(CONF_CONTACT_DELAY, 0), 0, minimum=0, maximum=600) for c in room.get(CONF_ROOM_CONTACTS, [])})
        room.setdefault(CONF_CONTACT_ORIENTATIONS, {c: room.get(CONF_ROOM_WINDOW_ORIENTATION, ORIENTATION_UNKNOWN) for c in room.get(CONF_ROOM_CONTACTS, [])})
        room.setdefault(CONF_CONTACT_REFERENCE_TEMPERATURES, {})
        room.setdefault(CONF_CONTACT_REFERENCE_HUMIDITIES, {})
        room.setdefault(CONF_CONTACT_COVERS, {})
        # one legacy opening owns the room-wide covers; with several the list stays a runtime fallback (no guessing)
        contacts = list(room.get(CONF_ROOM_CONTACTS, []) or [])
        if not room.get(CONF_CONTACT_COVERS) and len(contacts) == 1 and room.get(CONF_ROOM_COVERS):
            room[CONF_CONTACT_COVERS] = {contacts[0]: list(room.get(CONF_ROOM_COVERS) or [])}
        room.pop(CONF_ROOM_CONTACT, None)
        rooms.append(room)
    migrated[CONF_ROOMS] = rooms
    return migrated
