"""Room-specific recommendation text: trigger, suitability and action of one evaluated room."""
from __future__ import annotations

from typing import Any

from .model import BENEFIT_EXHAUSTED_CLOSE_REASON, CO2_HYSTERESIS_PPM, CO2_PLATEAU_CLOSE_REASON, GOALS_HELD_CLOSE_REASON, GOALS_REACHED_CLOSE_REASON, SUMMER_WARMING_CLOSE_REASON, TEMPERATURE_LIMIT_CLOSE_REASON, ROOM_TOO_DRY_CLOSE_REASON, co2_release_configured, co2_release_ppm, VENTILATION_HYSTERESIS_DELTA_G_M3, VENTILATION_HYSTERESIS_RH, co2_lead
from .outdoor_air import outdoor_pm25_blocked, pm25_reason



def _co2_band_reason(co2: float, co2_warn: float, options: dict[str, Any]) -> str:
    """CO2 below the warning threshold but still inside the release band of a started airing (#29)."""
    if co2_release_configured(options):
        return (f"CO₂ {round(co2)} ppm liegt unter der Warnschwelle {round(co2_warn)} ppm; "
                f"die Empfehlung endet erst unter {round(co2_release_ppm(options))} ppm")
    return f"CO₂ {round(co2)} ppm liegt knapp unter der Warnschwelle {round(co2_warn)} ppm; die Empfehlung endet erst {round(CO2_HYSTERESIS_PPM)} ppm darunter"


# 1.1.0: the reference air a room really compared with, named by its origin ("Referenzluft" when it cannot be named)
REFERENCE_AIR = {"outdoor": "Die Außenluft", "neighbour": "Die Nebenraumluft", "reference": "Die Referenzluft"}


def reference_kind(path: Any, room_reference: Any) -> str:
    """Origin of the reference air used: outdoor air, the neighbouring room of an exhaust fan, otherwise unnamed."""
    if path == "neighbour_room":
        return "neighbour"
    return "outdoor" if path == "default" and not room_reference else "reference"


def _close_reason(result: Any, options: dict[str, Any], reference: str = "outdoor") -> str:
    """0.26.7.0 (F11): why a running airing closes – the physical situation or the user's temperature limit, never a time."""
    reason = getattr(result, "reason", "")
    air = REFERENCE_AIR.get(reference, REFERENCE_AIR["reference"])
    inner = "d" + air[1:]
    if reason == SUMMER_WARMING_CLOSE_REASON:
        return f"{air} ist nicht mehr kühler als der Raum; Schließen hält die Kühle im Raum"
    if reason == TEMPERATURE_LIMIT_CLOSE_REASON:
        limit = float(options.get("airing_min_room_temp_c") or 0.0)
        return (f"Deine Temperaturgrenze beim Lüften ({limit:.1f} °C) ist erreicht – Schließen wegen der Temperatur, "
                "nicht weil genug Feuchtigkeit entfernt wurde")
    if reason == GOALS_HELD_CLOSE_REASON:
        # R02 (0.26.7.2): the goal close of this airing stays inside the existing humidity hysteresis – the honest physics:
        # the outdoor air could still dry the room, the goal is not reached right now, the close is held on purpose
        target = float(options.get("target_rh", 55.0))
        return (f"Die Ziele dieses Raums wurden in dieser Lüftung erreicht; die Schließempfehlung bleibt bestehen, bis die "
                f"Luftfeuchte über {target + VENTILATION_HYSTERESIS_RH:.0f} % steigt (jetzt {round(float(getattr(result, 'humidity', 0) or 0))} %, "
                f"Ziel {target:.0f} %) – {inner} könnte noch Feuchte abführen")
    if reason == GOALS_REACHED_CLOSE_REASON:
        return (f"Die Ziele dieses Raums sind erreicht (Luftfeuchte höchstens {float(options.get('target_rh', 55.0)):.0f} %) – "
                f"für diesen Raum ist „Schließen, wenn die Ziele erreicht sind“ eingestellt; {inner} könnte noch Feuchte abführen")
    if reason == BENEFIT_EXHAUSTED_CLOSE_REASON:
        return (f"Weiteres Lüften entfernt kaum noch Feuchtigkeit – Schließen, obwohl das Feuchteziel von "
                f"{float(options.get('target_rh', 55.0)):.0f} % noch nicht erreicht ist")
    if reason == CO2_PLATEAU_CLOSE_REASON:
        # GitHub #31: the CO2 target stays open and visible; CO2 asks for air again from the warning threshold
        return (f"Weiteres Lüften senkt CO₂ kaum noch – Schließen, obwohl das CO₂-Ziel von "
                f"{round(co2_release_ppm(options))} ppm noch nicht erreicht ist")
    if reason == ROOM_TOO_DRY_CLOSE_REASON:
        return (f"Die Raumluft ist bereits trocken (höchstens {float(options.get('humidify_below_rh', 35.0) or 0.0):.0f} % rF); "
                "weiteres Lüften würde sie zu stark austrocknen")
    if float(getattr(result, "delta_g_m3", 0.0) or 0.0) < 0.0:
        return f"{air} ist jetzt feuchter als die Raumluft; weiteres Lüften würde Feuchtigkeit hereinbringen"
    return (f"{air} ist kaum noch trockener als die Raumluft (höchstens {float(options.get('close_delta', 0.4)):.1f} g/m³); "
            "weiteres Lüften entfernt keine nennenswerte Feuchtigkeit mehr")

def benefit_close_text(benefit_ml: float, threshold_ml: float, humidity: Any, options: dict[str, Any]) -> str:
    """Why a running airing closes before its humidity target: the confirmed IQ2 benefit and the room's threshold."""
    return (f"Weiteres Lüften entfernt kaum noch Feuchtigkeit (bestätigt etwa {max(round(benefit_ml), 0)} ml in 5 min, "
            f"Schwelle für diesen Raum {round(threshold_ml)} ml) – Schließen, obwohl das Feuchteziel von "
            f"{float(options.get('target_rh', 55.0)):.0f} % noch nicht erreicht ist (jetzt {round(float(humidity or 0.0))} %)")


def running_check_text(benefit_ml: float) -> str:
    return f"Kurzfristiger Schließcheck (5 min): voraussichtlich {max(round(benefit_ml), 0)} ml Feuchteabbau"


def _running_reasons(result: Any) -> list[str]:
    """Why a running airing stays open."""
    if not bool(getattr(result, "close_decision_ready", True)):
        fresh = max(int(getattr(result, "fresh_measurements", 0) or 0), 0)
        reasons = [f"Schließentscheidung wartet auf neue Klimamessungen ({fresh}/2)"]
    elif bool(getattr(result, "close_decision_model_fallback", False)):
        reasons = ["Seit 15 Minuten fehlen zwei neue Klimamessungen; Modellbewertung sieht aktuell noch einen sinnvollen Lüftungsvorteil"]
    elif str(getattr(result, "reason", "")).startswith("Cooling remains useful"):
        reasons = ["Kühlen wirkt weiter: die Außenluft ist deutlich kühler als der Raum"]
    else:
        reasons = [running_check_text(result.moisture_effect_next_5_min_ml)]
    if getattr(result, "co2_sensor_missing", False):  # audit P1-04: never "CO2 reached" without a value
        reasons.append("Der CO₂-Sensor liefert keinen Wert; CO₂ wird nicht bewertet, die Lüftung folgt der geplanten Dauer")
    return reasons


def _dryness_reason(result: Any, options: dict[str, Any], latched: bool) -> str | None:
    """Notification hotfix F3: the dryness the decision really used (same thresholds as ``evaluate_room``).

    Start value, high humidity, the dehumidify profile and the hysteresis of a running
    recommendation each have their own threshold; an active moisture source needs only the
    close threshold (at least 0.4 g/m³). None when dryness did not decide (critical CO₂).
    """
    start_rh, high_rh = float(options.get("start_rh", 62.0)), float(options.get("high_rh", 68.0))
    min_delta, min_delta_high = float(options.get("min_delta", 2.5)), float(options.get("min_delta_high_rh", 1.5))
    if str(options.get("operating_profile", "comfort")) == "dehumidify":
        start_rh, min_delta, min_delta_high = max(40.0, start_rh - 2.0), max(0.1, min_delta * 0.85), max(0.1, min_delta_high * 0.85)
    if latched and not getattr(result, "active", False):
        start_rh, high_rh = start_rh - VENTILATION_HYSTERESIS_RH, high_rh - VENTILATION_HYSTERESIS_RH
        min_delta = max(0.1, min_delta - VENTILATION_HYSTERESIS_DELTA_G_M3)
        min_delta_high = max(0.1, min_delta_high - VENTILATION_HYSTERESIS_DELTA_G_M3)
    humidity, delta = float(result.humidity or 0), float(result.delta_g_m3)
    # the smallest threshold that is met is the one that is needed
    met = [need for rh, need in ((start_rh, min_delta), (high_rh, min_delta_high)) if humidity >= rh and delta >= need]
    if met:
        return f"Außen-/Referenzluft ist {delta:.1f} g/m³ trockener (mindestens {min(met):.1f} g/m³ nötig)"
    source_delta = max(float(options.get("close_delta", 0.4)), 0.4)
    if bool(getattr(result, "moisture_source_active", False)) and delta >= source_delta:
        return f"Außen-/Referenzluft ist {delta:.1f} g/m³ trockener; bei aktiver Feuchtequelle genügen {source_delta:.1f} g/m³"
    return None


def _recommendation(*args: Any, **kwargs: Any) -> tuple[str, str, list[str]]:
    """The room's recommendation: action, reason text and reasons (see ``recommendation_with_cause``)."""
    return recommendation_with_cause(*args, **kwargs)[:3]


def recommendation_with_cause(result: Any, options: dict[str, Any], *, pollen: float, co2: float | None, airflow: float, wind_bearing: float | None, wind_speed: float | None, outdoor_pm25: float | None = None, ventilation_latched: bool = False, co2_latched: bool = False, reference: str = "outdoor") -> tuple[str, str, list[str], str | None]:
    """Build a room-specific recommendation with an explicit trigger and suitability reason.

    The house threshold is intentionally *not* used here. A room can therefore
    require ventilation because of its own RH / surface-RH / CO2 even when the
    summed house potential is still below the house-wide threshold.

    1.1.0: the fourth value names the branch that chose "Do not ventilate" – "air_quality" (pollen or PM2.5 block
    applied) or "reference_humid" (reference air as humid or more humid) – and is None for every other action.
    """
    reasons: list[str] = []
    cause: str | None = None
    if result.data_quality != "ok":
        return "Check sensor", "Messwerte fehlen oder sind unplausibel", ["Messwerte fehlen oder sind unplausibel; Sensoren prüfen"], None

    start_rh = float(options.get("start_rh", 62.0))
    high_rh = float(options.get("high_rh", 68.0))
    mould_warn = float(options.get("mould_warn_surface_rh", 80.0))
    mould_critical = float(options.get("mould_critical_surface_rh", 90.0))
    co2_warn = float(options.get("co2_warn", 1000.0))
    co2_critical = float(options.get("co2_critical", 1400.0))
    min_delta = float(options.get("min_delta", 2.5))
    min_delta_high = float(options.get("min_delta_high_rh", 1.5))
    if str(options.get("operating_profile", "comfort")) == "dehumidify":
        min_delta = max(0.1, min_delta * 0.85)
        min_delta_high = max(0.1, min_delta_high * 0.85)

    humidity_high = float(result.humidity or 0) >= high_rh
    humidity_start = float(result.humidity or 0) >= start_rh
    mould_high = float(result.surface_rh or 0) >= mould_warn
    co2_high = co2 is not None and co2 >= co2_warn
    co2_urgent = co2 is not None and co2 >= co2_critical
    urgent = float(result.surface_rh or 0) >= mould_critical or co2_urgent
    pollen_blocked = bool(options.get("pollen_enabled", False)) and bool(options.get("pollen_strict_veto", True)) and pollen > float(options.get("pollen_max", 4)) and not urgent
    pm25_blocked = outdoor_pm25_blocked(options, outdoor_pm25) and not urgent

    # State the room-specific trigger first. This text is shown verbatim in the
    # dashboard and notifications, so the user can immediately see *why* this
    # room needs attention.
    if humidity_high:
        reasons.append(f"Raumluftfeuchte {round(float(result.humidity or 0))} % ist zu hoch (Grenze {round(high_rh)} %)")
    elif humidity_start:
        reasons.append(f"Raumluftfeuchte {round(float(result.humidity or 0))} % liegt über dem Lüftungsstartwert {round(start_rh)} %")
    if mould_high:
        reasons.append(f"Oberflächenfeuchte {round(float(result.surface_rh or 0))} % erhöht das Schimmelrisiko")
    if co2_urgent:
        reasons.append(f"CO₂ {round(co2)} ppm ist kritisch (Grenze {round(co2_critical)} ppm)")
    elif co2_high:
        reasons.append(f"CO₂ {round(co2)} ppm liegt über der Warnschwelle {round(co2_warn)} ppm")

    source_active = bool(getattr(result, "moisture_source_active", False))
    source_label = str(getattr(result, "moisture_source_label", "Feuchtequelle") or "Feuchtequelle")
    source_conf = int(getattr(result, "moisture_source_confidence", 0) or 0)
    source_rate = float(getattr(result, "moisture_source_rate_ml_min", 0.0) or 0.0)
    if source_active:
        # notification hotfix F3: a heuristic indicator of the source model, not a calibrated probability
        reasons.append(f"{source_label} wahrscheinlich aktiv (Modellindikator {source_conf}/100); interne Feuchteproduktion etwa {source_rate * 60:.0f} ml/h")

    # the airing only runs while the window is open: after closing, the session lives on for its final measurement
    running = result.active and bool(getattr(result, "open", True))
    # R01 (0.26.7.2): a running source keeps the room open – but never against the explicit temperature limit the room
    # model already released (``close_kind``); the source flag alone does not overrule a protective close
    temperature_close = bool(result.close_recommended) and getattr(result, "close_kind", None) == "temperature_limit"
    if running and source_active and not temperature_close and float(result.delta_g_m3) > float(options.get("close_delta", 0.4)) and not (pollen_blocked or pm25_blocked):
        action = "Continue ventilating"
        reasons.append("Die Referenzluft ist weiterhin trockener; die steigende Raumfeuchte stammt trotz wirksamer Lüftung aus der aktiven Feuchtequelle")
    elif running and result.close_recommended:
        action = "Close"
        if bool(getattr(result, "close_decision_model_fallback", False)):
            if bool(getattr(result, "future_moisture_risk_15", False)):
                reasons.append("Seit 15 Minuten fehlen zwei neue Klimamessungen; Wetterprognose zeigt, dass der Trocknungsvorteil in den nächsten 15 Minuten voraussichtlich verloren geht")
            else:
                reasons.append("Seit 15 Minuten fehlen zwei neue Klimamessungen; FreshAirIQ entscheidet ersatzweise anhand des physikalischen und gelernten Lüftungsmodells")
        else:
            reasons.append(_close_reason(result, options, reference))
    elif running:
        action = "Continue ventilating"
        reasons.extend(_running_reasons(result))
    elif (pollen_blocked or pm25_blocked) and (result.ventilation_candidate or result.cooling_candidate):
        action, cause = "Do not ventilate", "air_quality"
        if pollen_blocked:
            reasons.append(f"Pollenindex {pollen:.1f} liegt über dem Grenzwert {float(options.get('pollen_max',4)):.1f}")
        if pm25_blocked:
            reasons.append(pm25_reason(outdoor_pm25, options))
    elif getattr(result, "co2_airing", False):
        # 0.26.5.4 (review A07): CO2 is a goal of its own; the airing ends once CO2 is down again
        action = "Ventilate"
        if not co2_high:
            reasons.append(_co2_band_reason(co2, co2_warn, options))
        reasons.append("Lüften senkt das CO₂; kurz und kräftig lüften genügt"
                       if float(result.delta_g_m3) >= 0 else "Lüften senkt das CO₂; die etwas feuchtere Außenluft bringt bei kurzem Lüften kaum Feuchte herein")
        if result.cooling_candidate:
            reasons.append("Zusätzlich kühlt die Außenluft den Raum; der Feuchteeintrag bleibt vertretbar")
    elif result.ventilation_candidate:
        action = "Ventilate"
        dryness = _dryness_reason(result, options, ventilation_latched)
        if dryness:
            reasons.append(dryness)
        reasons.append(f"Aktuell sind etwa {max(round(result.potential_ml),0)} ml Feuchtigkeit entfernbar")
        delta_now = float(result.delta_g_m3)
        meets_fresh_start = (humidity_start and delta_now >= min_delta) or (humidity_high and delta_now >= min_delta_high)
        if ventilation_latched and not meets_fresh_start:
            # 0.26.4.7 (GitHub #15): explain why the advice stays although a
            # value dipped just below the start threshold.
            reasons.append(
                f"Empfehlung bleibt trotz leichter Schwankung bestehen: sie endet erst {VENTILATION_HYSTERESIS_RH:.0f} % "
                f"bzw. {VENTILATION_HYSTERESIS_DELTA_G_M3:.1f} g/m³ unter den Startwerten"
            )
    elif result.cooling_candidate and co2_lead(co2, options, co2_latched):
        # 0.26.5.4 (support case): elevated CO2 is its own goal and leads; the
        # cooling is an extra benefit, not the label that hides the CO2.
        action = "Ventilate"
        if not co2_high:
            reasons.append(_co2_band_reason(co2, co2_warn, options))
        reasons.append("Zusätzlich kühlt die Außenluft den Raum; der Feuchteeintrag bleibt vertretbar")
    elif result.cooling_candidate:
        action = "Ventilate for cooling"
        reasons.append("Außenluft ist ausreichend kühler und der Feuchteeintrag bleibt vertretbar")
    elif humidity_high or mould_high or co2_high:
        # There is a genuine room problem, but the reference air is currently
        # unsuitable or not yet effective enough. Do not hide the trigger behind
        # a generic house-threshold message.
        if float(result.delta_g_m3) <= 0:
            action, cause = "Do not ventilate", "reference_humid"
            reasons.append("Lüften aktuell nicht sinnvoll: Außen-/Referenzluft ist gleich feucht oder feuchter")
        else:
            action = "Wait"
            required_delta = min_delta_high if humidity_high else min_delta
            reasons.append(f"Lüften noch nicht wirksam genug: Außen-/Referenzluft ist nur {float(result.delta_g_m3):.1f} g/m³ trockener; benötigt werden etwa {required_delta:.1f} g/m³")
    elif result.delta_g_m3 < -0.4:
        action, cause = "Do not ventilate", "reference_humid"
        reasons.append("Außen-/Referenzluft würde zusätzliche Feuchtigkeit eintragen")
    elif result.potential_ml > 0:
        action = "Wait"
        reasons.append("Etwas Entfeuchtungspotenzial vorhanden, aber noch kein raumspezifischer Lüftungsbedarf")
    else:
        action = "Okay"
        reasons.append("Kein relevanter Lüftungsbedarf")

    if bool(options.get("wind_orientation_enabled", True)) and wind_bearing is not None and action in {"Ventilate", "Continue ventilating", "Ventilate for cooling"}:
        if airflow >= 1.12:
            reasons.append("Windrichtung unterstützt den Luftwechsel")
        elif airflow <= .88:
            reasons.append("Windrichtung bremst den Luftwechsel")
        elif wind_speed is not None:
            reasons.append("Wind hat aktuell nur geringen Einfluss")
    return action, "; ".join(reasons), reasons, cause
