"""Optional room-climate intervention planning for FreshAirIQ.

The intervention layer deliberately sits *beside* the canonical ventilation
physics.  It never mutates forecasts, learning coefficients or session state.
It translates an already evaluated room state plus optional equipment into a
ranked list of possible actions.
"""
from __future__ import annotations

from .climate_sources import entity_ids
from dataclasses import asdict, dataclass
from typing import Any, Callable, Mapping

# 0.26.5.1 (support: IKEA VINDSTYRKA "VOC index"): Sensirion-style VOC index
# sensors report 1–500 without unit or device class (100 = average air of the
# last 24 h). They are compared against an index threshold instead of the
# ppb/µg/m³ threshold ``voc_warn``.
VOC_DEVICE_CLASSES = ("volatile_organic_compounds", "volatile_organic_compounds_parts")
VOC_INDEX_WARN = 250.0


def voc_scale(device_class: Any, unit: Any) -> str:
    """``index`` for a unitless VOC index sensor, otherwise ``concentration``."""
    if str(device_class or "") in VOC_DEVICE_CLASSES or str(unit or "").strip():
        return "concentration"
    return "index"


@dataclass(slots=True, frozen=True)
class Intervention:
    """One optional action FreshAirIQ can recommend."""

    key: str
    title: str
    reason: str
    priority: int
    entity_id: str | None = None
    service: str | None = None
    service_data: dict[str, Any] | None = None
    category: str = "assist"
    automatic_safe: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _f(value: Any, default: float = 0.0) -> float:
    """Return a finite float; optional sensor/persistence data is untrusted."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _entity_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if item]
    return []


def dehumidifier_running(entity_id: Any, state: Any, attributes: Any = None) -> bool:
    """Whether a room's dehumidifier runs (issue #34).

    switch and fan: ``on``. humidifier: ``on`` and, when it reports an activity,
    ``drying`` (``idle`` and any other activity is not running).
    """
    if str(state or "").lower() != "on":
        return False
    if str(entity_id or "").startswith("humidifier."):
        action = (attributes or {}).get("action") if isinstance(attributes, Mapping) else None
        return action is None or str(action).lower() == "drying"
    return True


def _service_for_turn_on(entity_id: str | None) -> str | None:
    if not entity_id or "." not in entity_id:
        return None
    domain = entity_id.split(".", 1)[0]
    if domain in {"fan", "switch", "humidifier"}:
        return f"{domain}.turn_on"
    return None


def build_interventions(
    *,
    room: dict[str, Any],
    config: dict[str, Any],
    options: dict[str, Any],
    entity_state: Callable[[str], str | None] | None = None,
) -> list[dict[str, Any]]:
    """Return ranked optional interventions without changing canonical logic.

    The output is deterministic and conservative.  Actuation is opt-in and only
    actions with an explicit Home Assistant service are executable.
    """
    def is_active(entity_ids: list[str]) -> bool:
        if entity_state is None:
            return False
        for entity_id in entity_ids:
            state = entity_state(entity_id)
            if state is not None and str(state).lower() in {"on", "open", "running", "fan_only", "ventilation"}:
                return True
        return False

    humidity = _f(room.get("humidity"))
    temperature = _f(room.get("temperature"))
    co2 = None if room.get("co2") is None else _f(room.get("co2"))
    voc = None if room.get("voc") is None else _f(room.get("voc"))
    pm25 = None if room.get("pm25") is None else _f(room.get("pm25"))
    illuminance = None if room.get("illuminance") is None else _f(room.get("illuminance"))
    action = str(room.get("action") or "")
    source_active = bool(room.get("moisture_source_active"))
    pollen_only = bool(room.get("pollen_blocked"))
    pm25_outdoor = bool(room.get("outdoor_pm25_blocked"))
    pollen_blocked = pollen_only or pm25_outdoor

    interventions: list[Intervention] = []

    def add(
        key: str,
        title: str,
        reason: str,
        priority: int,
        entity_id: str,
        *,
        service: str | None = None,
        service_data: dict[str, Any] | None = None,
        category: str = "assist",
        automatic_safe: bool = False,
    ) -> None:
        # Every caller resolves and validates an entity id before entering this
        # helper. Keeping that invariant here avoids an unreachable nested branch.
        interventions.append(
            Intervention(
                key=key,
                title=title,
                reason=reason,
                priority=priority,
                entity_id=entity_id,
                service=service,
                service_data=service_data,
                category=category,
                automatic_safe=automatic_safe,
            )
        )

    _air_and_moisture_interventions(
        action=action, add=add, co2=co2, config=config, humidity=humidity, is_active=is_active,
        options=options, pm25=pm25, pm25_outdoor=pm25_outdoor, pollen_blocked=pollen_blocked,
        pollen_only=pollen_only, room=room, source_active=source_active, voc=voc,
    )

    # Shading is a passive first-line cooling measure.  It never replaces a
    # ventilation recommendation; it complements it without consuming energy.
    contact_cover_map = config.get("contact_covers") or {}
    cover_pairs: list[tuple[str | None, str]] = []
    if isinstance(contact_cover_map, dict):
        for contact_id, raw_covers in contact_cover_map.items():
            for cover in _entity_list(raw_covers):
                cover_pairs.append((str(contact_id), cover))
    if not cover_pairs:
        # Compatibility only: old multi-opening rooms could have a room-wide
        # list that cannot be migrated to one opening without guessing.
        cover_pairs = [(None, cover) for cover in _entity_list(config.get("covers"))]
    hot = temperature >= _f(options.get("shade_above_temp_c"), 24.0)
    bright = illuminance is None or illuminance >= _f(options.get("shade_min_illuminance_lx"), 10000.0)
    # 0.26.5.1: a cover whose opening has no direct sun right now is not offered
    shaded_side = set((room.get("shading") or {}).get("shaded_side_covers") or [])
    if cover_pairs and hot and bright:
        for contact_id, cover in cover_pairs:
            if cover in shaded_side:
                continue
            add(
                "shade",
                "Sonnenschutz schließen",
                ("Der Raum ist warm und der dieser Öffnung zugeordnete Sonnenschutz steht zur Verfügung." if contact_id else "Der Raum ist warm und Sonnenschutz steht zur Verfügung."),
                76,
                cover,
                service="cover.close_cover",
                service_data={"entity_id": cover},
                category="cooling",
                automatic_safe=True,
            )

    # Climate systems are recommended only when the room is hot and natural
    # cooling is not already the canonical preferred action.  FreshAirIQ does
    # not choose an HVAC mode/target automatically because comfort settings are
    # device- and household-specific.
    climate = str(config.get("climate") or "") or None
    if climate and hot and action != "Ventilate for cooling":
        add(
            "climate_cooling",
            "Klimaanlage prüfen",
            "Der Raum ist warm und natürliche Kühlung ist aktuell nicht die bevorzugte Maßnahme.",
            68,
            climate,
            category="cooling",
            automatic_safe=False,
        )

    interventions.sort(key=lambda item: (-item.priority, item.key, item.entity_id or ""))
    return [item.as_dict() for item in interventions]


def _air_and_moisture_interventions(
    *,
    action: Any, add: Any, co2: Any, config: Any, humidity: Any, is_active: Any, options: Any, pm25: Any,
    pm25_outdoor: Any, pollen_blocked: Any, pollen_only: Any, room: Any, source_active: Any, voc: Any,
) -> Any:
    """Supply air, exhaust fan, dehumidifier, air purifier and humidifier options."""
    # Mechanical ventilation / supply air can substitute for a window when the
    # canonical room decision wants fresh air or when CO2 is critical.
    wants_fresh_air = action in {"Ventilate", "Continue ventilating", "Ventilate for cooling"}
    co2_high = co2 is not None and co2 >= _f(options.get("co2_warn"), 1000.0)
    air_quality_high = (
        (voc is not None and voc >= (VOC_INDEX_WARN if room.get("voc_scale") == "index" else _f(options.get("voc_warn"), 600.0)))
        or (pm25 is not None and pm25 >= _f(options.get("pm25_warn"), 15.0))
    )

    ventilation_entity = str(config.get("ventilation_device") or "") or None
    supply_entity = str(config.get("supply_fan") or "") or None
    if wants_fresh_air:
        target = ventilation_entity or supply_entity
        if target:
            add(
                "mechanical_ventilation",
                "Mechanische Lüftung nutzen",
                "Frischluftbedarf erkannt; vorhandene Lüftung kann die Fensterlüftung unterstützen oder ersetzen.",
                96 if co2_high else 86,
                target,
                service=_service_for_turn_on(target),
                service_data={"entity_id": target},
                category="ventilation",
                automatic_safe=True,
            )

    # Extraction is most useful during a known moisture event.
    exhaust_entities = entity_ids(config.get("exhaust_fan"))
    exhaust_conflicts_with_canonical = action in {"Do not ventilate", "Wait", "Close"}
    exhaust_already_active = is_active(exhaust_entities)
    if exhaust_entities and not exhaust_conflicts_with_canonical and not exhaust_already_active and (source_active or humidity >= _f(options.get("high_rh"), 68.0)):
        # A single configured actuator keeps the established executable action.
        # With multiple entities FreshAirIQ cannot safely infer whether they are
        # independent fans or mutually-exclusive hardware stages. Never choose or
        # energise a stage by assumption; detection/session learning still uses all.
        exhaust = exhaust_entities[0] if len(exhaust_entities) == 1 else None
        add(
            "extract_moisture",
            "Abluft einschalten" if exhaust else "Abluft / Lüfterstufe nutzen",
            (
                "Aktive Feuchtequelle oder hohe Raumfeuchte erkannt."
                if exhaust
                else "Aktive Feuchtequelle oder hohe Raumfeuchte erkannt. Mehrere Ablüfter/Lüfterstufen sind konfiguriert; FreshAirIQ erkennt deren Betrieb, wählt aber keine Stufe automatisch."
            ),
            98 if source_active else 90,
            exhaust,
            service=_service_for_turn_on(exhaust) if exhaust else None,
            service_data={"entity_id": exhaust} if exhaust else None,
            category="dehumidification",
            automatic_safe=bool(exhaust),
        )

    # A dehumidifier is especially valuable when opening windows is currently
    # unfavourable (pollen veto / no drying gradient).
    dehumidifier = str(config.get("dehumidifier") or "") or None
    # issue #34: no suggestion to switch on a dehumidifier that already runs
    if dehumidifier and not room.get("dehumidifier_running") and humidity >= _f(options.get("start_rh"), 62.0):
        priority = 94 if pollen_blocked or action in {"Do not ventilate", "Wait"} else 78
        add(
            "dehumidify",
            "Entfeuchter nutzen",
            "Die Raumfeuchte ist erhöht; technische Entfeuchtung ist verfügbar.",
            priority,
            dehumidifier,
            service=_service_for_turn_on(dehumidifier),
            service_data={"entity_id": dehumidifier},
            category="dehumidification",
            automatic_safe=True,
        )

    # Air purifier for particles/VOC or pollen-limited window ventilation.
    purifier = str(config.get("air_purifier") or "") or None
    if purifier and (air_quality_high or pollen_blocked):
        reason = (
            ("Außenluft ist durch Pollen und Feinstaub belastet." if pollen_only and pm25_outdoor
             else "Außenluft ist pollenbedingt ungünstig." if pollen_only else "Außenluft ist durch Feinstaub belastet.")
            if pollen_blocked and not air_quality_high else "Erhöhte Partikel-/VOC-Belastung erkannt."
        )
        add(
            "purify_air",
            "Luftreiniger nutzen",
            reason,
            92 if air_quality_high else 82,
            purifier,
            service=_service_for_turn_on(purifier),
            service_data={"entity_id": purifier},
            category="air_quality",
            automatic_safe=True,
        )

    # Humidification is intentionally separated from ventilation and only
    # offered at clearly dry indoor humidity.
    humidifier = str(config.get("humidifier") or "") or None
    if humidifier and 0 < humidity < _f(options.get("humidify_below_rh"), 35.0):
        add(
            "humidify",
            "Luft befeuchten",
            "Die Raumluft ist deutlich trocken.",
            72,
            humidifier,
            service=_service_for_turn_on(humidifier),
            service_data={"entity_id": humidifier},
            category="humidification",
            automatic_safe=True,
        )


def executable_intervention(interventions: list[dict[str, Any]], key: str | None = None) -> dict[str, Any] | None:
    """Return the requested or highest-ranked executable intervention."""
    candidates = [item for item in interventions if item.get("service") and item.get("entity_id")]
    if key:
        candidates = [item for item in candidates if item.get("key") == key]
    return candidates[0] if candidates else None
