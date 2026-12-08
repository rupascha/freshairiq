"""Constants for FreshAirIQ."""
from __future__ import annotations

DOMAIN = "freshairiq"
VERSION = "1.1.0"
DIAGNOSTICS_SCHEMA_VERSION = 15
PLATFORMS = ["sensor", "binary_sensor", "button", "select", "number"]
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.learning"
DEFAULT_SCAN_INTERVAL = 30

# Diagnostics Hub production endpoint. Public HTTPS is terminated by Cloudflare
# and forwarded through the private Cloudflare Tunnel to the Diagnostics Hub.
DIAGNOSTICS_HUB_ENDPOINT = "https://diagnostics.freshairiq.com"
DIAGNOSTICS_UPLOAD_MAX_BYTES = 2 * 1024 * 1024
DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS = 20
SUPPORT_DIAGNOSTICS_UPLOAD_TIMEOUT_SECONDS = 90
SUPPORT_DIAGNOSTICS_COOLDOWN_SECONDS = 60 * 60
SUPPORT_DIAGNOSTICS_MESSAGE_MAX_CHARS = 4000
# 0.26.5.5: a support diagnostic needs a description of the problem (owner request: files
# without one cannot be assigned to a case).
SUPPORT_DIAGNOSTICS_MESSAGE_MIN_CHARS = 10
POST_VENTILATION_RESULT_MINUTES = 5
SESSION_CLOSE_CONFIRM_SECONDS = 3.0
SESSION_END_MEASUREMENT_WAIT_SECONDS = 10.0
LEGACY_DOMAIN = "ventilation_assistant"
CONF_LEGACY_ENTRY_ID = "legacy_entry_id"

CONF_OUTDOOR_WEATHER = "outdoor_weather"
CONF_OUTDOOR_TEMPERATURE = "outdoor_temperature"
CONF_OUTDOOR_HUMIDITY = "outdoor_humidity"
CONF_POLLEN_ENTITY = "pollen_entity"
# 0.26.4.7 (user feedback): outdoor PM2.5 sensors (e.g. Sensor.Community); highest value counts.
CONF_OUTDOOR_PM25_ENTITY = "outdoor_pm25_entity"
CONF_ROOMS = "rooms"
# Room subentries FreshAirIQ has mirrored; used to detect rooms the user deleted
# directly in Devices & services (0.26.4.6).
CONF_ROOM_SUBENTRY_KEYS = "room_subentry_keys"
CONF_LEVELS = "levels"
CONF_ROOM_NAME = "name"
CONF_ROOM_ICON = "icon"
CONF_ROOM_TEMPERATURE = "temperature"
CONF_ROOM_HUMIDITY = "humidity"
CONF_ROOM_TEMPERATURE_AGGREGATION = "temperature_aggregation"
CONF_ROOM_HUMIDITY_AGGREGATION = "humidity_aggregation"
CONF_ROOM_CONTACT = "contact"
CONF_ROOM_CONTACTS = "contacts"
CONF_CONTACT_MODE = "contact_mode"
CONTACT_MODE_ANY = "any"
CONTACT_MODE_ALL = "all"
CONF_ROOM_VOLUME = "volume"
CONF_ROOM_LENGTH = "length"
CONF_ROOM_WIDTH = "width"
CONF_ROOM_HEIGHT = "height"
CONF_VOLUME_MODE = "volume_mode"  # legacy compatibility only
VOLUME_MODE_DIRECT = "direct"
VOLUME_MODE_DIMENSIONS = "dimensions"
CONF_ROOM_REFERENCE_TEMPERATURE = "reference_temperature"
CONF_ROOM_REFERENCE_HUMIDITY = "reference_humidity"
CONF_ROOM_CO2 = "co2"
CONF_ROOM_MOLD_INDICATOR = "mold_indicator"  # v0.26.6.1 (#21): optional HA Mold Indicator helper for the surface RH
CONF_ROOM_WALL_TEMPERATURES = "wall_temperature_sensors"  # 1.0.1 (#37): optional wall surface temperature sensors (several)
CONF_ROOM_GOAL_PRIORITIES = "goal_priorities"
CONF_ROOM_DISABLED_GOALS = "disabled_goals"
CONF_ROOM_TARGET_TEMPERATURE = "target_temperature"
CONF_ROOM_TARGET_TEMPERATURE_MODE = "target_temperature_mode"
CONF_ROOM_TARGET_TEMPERATURE_FALLBACK = "target_temperature_fallback"
GOAL_HUMIDITY = "humidity"
GOAL_CO2 = "co2"
GOAL_TEMPERATURE = "temperature"
DEFAULT_GOAL_PRIORITIES = [GOAL_HUMIDITY, GOAL_CO2, GOAL_TEMPERATURE]

# Optional room air-quality sensors. They enrich decisions but are never required.
CONF_ROOM_VOC = "voc"
CONF_ROOM_PM25 = "pm25"
CONF_ROOM_ILLUMINANCE = "illuminance"

# Optional room actuators / intervention targets. FreshAirIQ only recommends
# interventions by default; explicit service calls are required for actuation.
CONF_ROOM_COVERS = "covers"  # legacy room-wide fallback; new UI assigns covers per opening
CONF_CONTACT_COVERS = "contact_covers"
CONF_CONTACT_PASSAGE_DOORS = "contact_passage_doors"
# 0.26.5.5: what each contact is on – "window" or "door"; missing = not stated (old setups: no assumption)
CONF_CONTACT_KINDS = "contact_kinds"
CONTACT_KINDS = ["unknown", "window", "door"]
# Where an opening leads (contact_sides.py): only "inside" is stored; no entry = outside (legacy behaviour)
CONF_CONTACT_SIDES = "contact_sides"
CONTACT_SIDE_OUTSIDE = "outside"
CONTACT_SIDE_INSIDE = "inside"
CONTACT_SIDES = [CONTACT_SIDE_OUTSIDE, CONTACT_SIDE_INSIDE]
CONF_CONTACT_CONNECTED_ROOMS = "contact_connected_rooms"
# 0.26.5.3: optional automatic control (off unless the user enables it)
CONF_CONTACT_COVER_FOLLOW = "contact_cover_follow"
CONF_ROOM_AUTO_SUN_PROTECTION = "auto_sun_protection"
CONF_ROOM_EXHAUST_FAN_CONTROL = "exhaust_fan_control"
CONF_ROOM_EXHAUST_FAN_FOLLOW_UP = "exhaust_fan_follow_up_min"
CONF_ROOM_EXHAUST_FAN_MAX_RUNTIME = "exhaust_fan_max_runtime_min"
# 0.26.5.5: optional switch/timer of another automation (Alexa, washing machine …) – while it is on,
# FreshAirIQ leaves the room's fans to it and never switches them off.
CONF_ROOM_EXHAUST_FAN_EXTERNAL_LOCK = "exhaust_fan_external_lock"
# 0.26.7.1: an optional Home Assistant entity (e.g. input_boolean.urlaub) that pauses every automatic device action
CONF_AUTOMATION_LOCK_ENTITY = "automation_lock_entity"
# 0.26.7.3: pause the ventilation pushes as well while the automation lock is active (default off)
CONF_AUTOMATION_LOCK_PAUSES_NOTIFICATIONS = "automation_lock_pauses_notifications"
# 0.26.5.5: optional lock period of the automatic fan control (e.g. 22:00–07:00); off without both times
CONF_ROOM_EXHAUST_FAN_BLOCK_START = "exhaust_fan_block_start"
CONF_ROOM_EXHAUST_FAN_BLOCK_END = "exhaust_fan_block_end"
THREE_STATE_TRANSITION_STABLE_SECONDS = 3.0
THREE_STATE_UNKNOWN_HOLD_SECONDS = 30.0
# 0.26.5.3: an unavailable/missing contact keeps a running airing open only this
# long (HA start-up, short radio drop-outs). A dead second contact no longer keeps
# the room "open" forever after the other window was closed.
CONTACT_UNKNOWN_HOLD_SECONDS = 900.0
CONF_ROOM_CLIMATE = "climate"
CONF_ROOM_EXHAUST_FAN = "exhaust_fan"
# 0.26.5.3: air drawn in by an exhaust fan comes from a neighbouring room
CONF_ROOM_EXHAUST_REFERENCE_TEMPERATURE = "exhaust_fan_reference_temperature"
CONF_ROOM_EXHAUST_REFERENCE_HUMIDITY = "exhaust_fan_reference_humidity"
CONF_ROOM_SUPPLY_FAN = "supply_fan"
CONF_ROOM_VENTILATION_DEVICE = "ventilation_device"
CONF_ROOM_DEHUMIDIFIER = "dehumidifier"
CONF_ROOM_HUMIDIFIER = "humidifier"
CONF_ROOM_AIR_PURIFIER = "air_purifier"
CONF_CONTACT_DELAY = "contact_delay_seconds"  # legacy room-wide fallback
CONF_CONTACT_DELAYS = "contact_delays"
CONF_CONTACT_ORIENTATIONS = "contact_orientations"
CONF_CONTACT_REFERENCE_TEMPERATURES = "contact_reference_temperatures"
CONF_CONTACT_REFERENCE_HUMIDITIES = "contact_reference_humidities"
CONF_ROOM_FLOOR = "floor"
CONF_ROOM_SORT_ORDER = "sort_order"
CONF_ROOM_INCLUDE_CALCULATIONS = "include_in_calculations"
CONF_ROOM_WINDOW_ORIENTATION = "window_orientation"
CONF_ROOM_MOISTURE_SOURCES = "moisture_sources"
CONF_ROOM_DISHWASHER_SIGNAL = "dishwasher_signal"  # 0.26.7.1 (#18): optional device signal (phase / drying)
# Optional per-room ventilation relevance threshold. "automatic" preserves the
# established global room threshold; percentage/fixed modes only refine when a
# non-urgent room becomes individually actionable. Safety/health overrides remain authoritative.
CONF_ROOM_THRESHOLD_MODE = "ventilation_threshold_mode"
CONF_ROOM_THRESHOLD_PERCENT = "ventilation_threshold_percent"
CONF_ROOM_THRESHOLD_ML = "ventilation_threshold_ml"
ROOM_THRESHOLD_AUTOMATIC = "automatic"
ROOM_THRESHOLD_PERCENT = "percent_room_water"
ROOM_THRESHOLD_FIXED = "fixed_ml"
MOISTURE_SOURCE_SHOWER = "shower"
MOISTURE_SOURCE_BATH = "bath"
MOISTURE_SOURCE_SAUNA = "sauna"
MOISTURE_SOURCE_COOKING = "cooking"
MOISTURE_SOURCE_WASHING_MACHINE = "washing_machine"
MOISTURE_SOURCE_DRYER = "dryer"
MOISTURE_SOURCE_IRONING_STATION = "ironing_station"
MOISTURE_SOURCE_LAUNDRY_DRYING = "laundry_drying"
MOISTURE_SOURCE_DISHWASHER = "dishwasher"  # 0.26.7.1 (#18)
MOISTURE_SOURCES = [
    MOISTURE_SOURCE_SHOWER, MOISTURE_SOURCE_BATH, MOISTURE_SOURCE_SAUNA, MOISTURE_SOURCE_COOKING,
    MOISTURE_SOURCE_WASHING_MACHINE, MOISTURE_SOURCE_DRYER, MOISTURE_SOURCE_IRONING_STATION, MOISTURE_SOURCE_LAUNDRY_DRYING,
    MOISTURE_SOURCE_DISHWASHER,
]

FLOOR_GROUND = "ground_floor"

ORIENTATION_UNKNOWN = "unknown"
ORIENTATIONS = ["unknown", "n", "ne", "e", "se", "s", "sw", "w", "nw"]

PROPERTY_HOUSE = "house"  # legacy/general
PROPERTY_APARTMENT = "apartment"
PROPERTY_ATTIC_APARTMENT = "attic_apartment"
PROPERTY_MAISONETTE = "maisonette"
PROPERTY_ROW_MID = "row_mid"
PROPERTY_ROW_END = "row_end"
PROPERTY_SEMI_DETACHED = "semi_detached"
PROPERTY_DETACHED = "detached"
PROPERTY_MULTI_FAMILY = "multi_family"
PROPERTY_OTHER = "other"
PROPERTY_TYPES = [
    PROPERTY_DETACHED, PROPERTY_SEMI_DETACHED, PROPERTY_ROW_MID, PROPERTY_ROW_END,
    PROPERTY_APARTMENT, PROPERTY_ATTIC_APARTMENT, PROPERTY_MAISONETTE, PROPERTY_MULTI_FAMILY, PROPERTY_HOUSE, PROPERTY_OTHER,
]

PROFILE_DEHUMIDIFY = "dehumidify"
PROFILE_COMFORT = "comfort"
PROFILE_SUMMER_COOLING = "summer_cooling"

HEATING_HEAT_PUMP = "heat_pump"
HEATING_GAS = "gas"
HEATING_DISTRICT = "district_heating"
HEATING_ELECTRIC = "electric"
HEATING_OIL = "oil"

NOTIFY_SCOPE_ROOM = "room"
NOTIFY_SCOPE_HOUSE = "house"
NOTIFY_SCOPE_BOTH = "both"

DEFAULT_OPTIONS = {
    # V14.2.1 moisture / closing model
    "start_rh": 62.0,
    "high_rh": 68.0,
    "target_rh": 58.0,
    "min_delta": 2.5,
    "min_delta_high_rh": 1.5,
    "close_delta": 0.4,
    # Default recommendation threshold adapts to monitored dwelling size and
    # expected daily moisture production, targeting roughly 3–5 meaningful
    # ventilation cycles per day. Fixed and percentage modes remain available.
    "threshold_mode": "adaptive_home_size",
    "min_potential_percent_total_water": 10.0,
    "min_potential_total_ml": 500.0,
    "min_potential_room_ml": 100.0,
    "min_duration_min": 3.0,
    "max_duration_min": 20.0,
    "min_return_next_5_min_ml": 25.0,
    "post_ventilation_stabilization_min": 4.0,
    "repeat_recommendation_cooldown_min": 120.0,
    "repeat_min_benefit_ml": 80.0,
    "repeat_weather_improvement_g_m3": 1.0,
    "moisture_source_postrun_min": 8.0,
    "house_ventilation_enter_ratio": 0.75,
    "house_ventilation_exit_ratio": 0.50,
    # User-selectable live forecast horizon. The legacy fixed 5-minute fields
    # remain available for backwards compatibility.
    "forecast_horizon_min": 5,
    "max_temp_loss_next_5_min_c": 0.6,
    "airing_min_room_temp_c": 0.0,  # 0.26.7.1 (F11): own temperature limit for airing; 0 = none (no hidden default)
    "min_efficiency_ml_per_01c": 8.0,
    "surface_factor": 0.25,
    "mould_slight_surface_rh": 60.0,  # 0.26.6.1(7): all four mould risk limits are settings
    "mould_elevated_surface_rh": 70.0,
    "mould_warn_surface_rh": 80.0,
    "mould_critical_surface_rh": 90.0,
    "co2_warn": 1000.0,
    "co2_critical": 1400.0,
    "co2_release": 0.0,  # #29: 0 = automatic (50 ppm below co2_warn); otherwise absolute ppm
    # Optional post-v0.23 sensors are explicitly gated. They can enrich
    # supplemental recommendations and diagnostics, but never alter the
    # canonical ventilation/forecast physics.
    "voc_sensor_enabled": True,
    "pm25_sensor_enabled": True,
    "illuminance_sensor_enabled": True,
    "voc_warn": 600.0,
    "voc_critical": 1200.0,
    "pm25_warn": 15.0,
    "pm25_critical": 35.0,
    "humidify_below_rh": 35.0,
    "shade_above_temp_c": 24.0,
    "shade_min_illuminance_lx": 10000.0,
    # 0.26.5.3: sun protection closes ahead of the sun on warm, clear days
    "shade_lead_min": 15,
    "shade_forecast_max_c": 25.0,
    "shade_max_cloud_coverage": 80.0,
    "learning_enabled": True,
    "learning_max_duration_min": 120.0,
    # Cover learning guard: normalize all cover devices to percent closed.
    "cover_position_zero_means": "closed",
    "cover_learning_max_closed_percent": 20.0,
    "cross_ventilation_pairs": "",
    "cross_zone_connections": "",

    # Operating profiles. Profile-specific adjustments are applied internally;
    # these are the advanced comfort/cooling bounds exposed to the user.
    "operating_profile": PROFILE_COMFORT,
    # Personal Context Engine: presentation preferences only. These never change
    # health/safety thresholds or the physical forecast.
    "personalisation_enabled": True,
    "thermal_preference": "balanced",
    "personal_priority": "balanced",
    "night_window_preference": "automatic",
    "cooling_start_temp_c": 24.0,
    "cooling_min_outdoor_delta_c": 2.0,
    "cooling_max_indoor_rh": 70.0,
    "cooling_max_moisture_gain_5min_ml": 60.0,

    # Building / occupants. Human moisture production is deliberately modelled
    # by FreshAirIQ rather than being a user-tuned parameter. The learned night
    # model gradually receives more weight as valid observations accumulate.
    "property_type": PROPERTY_HOUSE,
    "adult_occupants": 2,
    "child_occupants": 0,
    # Optional HA person/device_tracker entities. Residents without a tracker
    # remain supported; by default they follow the household away/home signal.
    "adult_presence_entities": [],
    "child_presence_entities": [],
    # Optional display names aligned with the resident/tracker order. Names are
    # local presentation context only and never exported through diagnostics.
    "adult_resident_names": "",
    "child_resident_names": "",
    # Compact local JSON written by the dashboard resident-profile editor.
    # Example: {"adult:0":{"room_keys":["office"],"thermal_preference":"warm"}}
    "resident_room_profiles": "{}",
    "untracked_follow_household": True,
    # 0.26.4.6 (user feedback): phones switched off at night make router-based
    # trackers report "away"; optionally keep those residents at home overnight.
    "presence_night_hold": False,
    # Optional soft presence evidence. Motion is deliberately weak; true
    # presence sensors can be marked pet-safe and receive more weight.
    "presence_sensor_entities": [],
    "pet_safe_presence_entities": [],
    "pets_in_household": False,
    # Fast, persistent guest controls. Zero means guest mode is inactive.
    "guest_adults": 0,
    "guest_children": 0,
    "night_start_hour": "22:00",
    "night_end_hour": "07:00",
    "night_forecast_enabled": True,

    # Biological/background moisture assumptions used as priors only.
    "adult_night_moisture_ml_h": 45.0,
    "child_night_moisture_ml_h": 30.0,
    "background_night_moisture_ml_h": 10.0,
    "adult_day_moisture_ml": 1000.0,
    "child_day_moisture_ml": 700.0,
    "household_day_moisture_ml": 1000.0,

    # Pollen / local weather assistance.
    "pollen_enabled": False,
    "pollen_max": 4.0,
    "pollen_strict_veto": True,
    # 0.26.4.7: outdoor fine dust protection (only active with an outdoor PM2.5 sensor).
    "outdoor_pm25_enabled": True,
    "outdoor_pm25_max": 35.0,
    "wind_orientation_enabled": True,

    # Energy model. System-specific prices avoid presenting heat-pump-only
    # inputs to gas/oil/district-heating users.
    "heating_system": HEATING_HEAT_PUMP,
    "electricity_price_per_kwh": 0.30,
    "heat_pump_cop": 3.5,
    "gas_price_per_kwh": 0.11,
    "gas_efficiency": 0.92,
    "district_price_per_kwh": 0.15,
    "district_efficiency": 0.98,
    "oil_price_per_liter": 1.00,
    "oil_kwh_per_liter": 10.0,
    "oil_efficiency": 0.88,
    # v0.5 compatibility keys
    "energy_price_per_kwh": 0.30,
    "heating_efficiency": 0.92,

    # Notifications
    "notifications_enabled": False,
    "notification_targets": [],
    "notification_scope": NOTIFY_SCOPE_HOUSE,
    "notification_room_keys": [],
    "notify_ventilate": True,
    "notify_close": True,
    "notify_complete": True,
    "notify_mould": True,
    "notify_sensor": True,
    "notify_night": False,
    "notify_learning": False,
    "notify_cooling": True,
    "notification_cooldown_min": 90,
    # 0.26.5.3 (community): status messages can be switched off; a still open
    # action can be repeated after 5–60 min (0 = no reminder).
    "notify_status_messages": True,
    "action_reminder_min": 0,
    "suppress_notifications_at_night": False,
    # Feedback FAIQ-FB-7C943C054B43: only notify residents who are at home.
    "notify_only_when_home": False,
    "notify_important_when_away": True,

    # Statistics
    "statistics_days": 14,

    # Public-beta diagnostics defaults. Beta installations send one
    # pseudonymised diagnostic package nightly and include coarse client
    # compatibility context. Both settings remain user-configurable.
    "diagnostics_reporting_mode": "daily",
    # 0.26.3: automatic diagnostics sharing requires an explicit decision.
    "diagnostics_consent": "unset",
    "diagnostics_include_client_context": True,

    # Dashboard visibility defaults (card editor can override per card).
    "dashboard_show_temperature": True,
    "dashboard_show_time": True,
    "dashboard_show_next5": True,
    "dashboard_show_night": True,
    "dashboard_show_mould": True,
    "dashboard_show_history": True,
}
