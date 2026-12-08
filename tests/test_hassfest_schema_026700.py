"""0.26.7.0 hassfest hotfix: the translation files and the integration follow hassfest's rules.

Reproduced from the failed hassfest run: ``options.selector``, ``options.step.*.section`` (instead of ``sections``),
``config_subentries.room.entry_type`` missing, and the ``config_schema`` notice (``async_setup`` without
``CONFIG_SCHEMA``). The rules below are those of home-assistant/core ``script/hassfest/translations.py`` and
``config_schema.py`` for the parts FreshAirIQ uses.
"""
from __future__ import annotations

import ast
import json
import re
import string
from pathlib import Path

COMP = Path(__file__).resolve().parents[1] / "custom_components" / "freshairiq"
FILES = ("strings.json", "translations/en.json", "translations/de.json")
STEP_KEYS = {"title", "description", "data", "data_description", "menu_options", "menu_option_descriptions", "submit", "sections"}
SECTION_KEYS = {"data", "data_description", "description", "name"}
FLOW_KEYS = {"flow_title", "step", "error", "abort", "progress", "create_entry", "initiate_flow", "title"}
RE_URL = re.compile(r"(((ftp|ftps|scp|http|https|mqtt|mqtts|socket|socks5):\/\/|www\.)[a-z0-9]+([\-\.]{1}[a-z0-9]+)*\.[a-z]{2,5}(:[0-9]{1,5})?(\/.*)?)", re.I)


def _flow_problems(name: str, flow: dict, subentry: bool = False) -> list[str]:
    problems = [f"{name}.{key}" for key in flow if key not in FLOW_KEYS | ({"entry_type"} if subentry else set())]
    if subentry and ("entry_type" not in flow or "user" not in flow.get("initiate_flow", {})):
        problems.append(f"{name}: entry_type and initiate_flow.user are required")
    for step_id, step in flow.get("step", {}).items():
        for key, value in step.items():
            if key not in STEP_KEYS:
                problems.append(f"{name}.step.{step_id}.{key}")
            if key == "sections":
                problems += [f"{name}.step.{step_id}.sections.{sec}.{k}" for sec, body in value.items() for k in body if k not in SECTION_KEYS]
    return problems


def _strings(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}" if path else key)
    elif isinstance(node, str):
        yield path, node


def test_config_options_and_subentry_translations_follow_the_hassfest_schema() -> None:
    for name in FILES:
        data = json.loads((COMP / name).read_text(encoding="utf-8"))
        problems = _flow_problems("config", data["config"]) + _flow_problems("options", data["options"])
        for sub, flow in data.get("config_subentries", {}).items():
            problems += _flow_problems(f"config_subentries.{sub}", flow, subentry=True)
        assert problems == [], name


def test_every_translation_value_is_valid_and_german_and_english_match() -> None:
    texts = {}
    for name in FILES:
        texts[name] = dict(_strings(json.loads((COMP / name).read_text(encoding="utf-8"))))
        for path, value in texts[name].items():
            fields = {f for _, f, _, _ in string.Formatter().parse(value) if f}
            assert all(f.isidentifier() for f in fields), (name, path)
            assert value == value.strip() and not re.search(r"<[a-z].*?>", value, re.I) and not RE_URL.search(value), (name, path)
            assert not re.search(r"(.+\[%)|(%\].+)", value) and not re.search(r"'{\w+}'", value), (name, path)
    en, de = texts["translations/en.json"], texts["translations/de.json"]
    assert texts["strings.json"] == en
    assert set(en) == set(de)
    place = lambda v: {f for _, f, _, _ in string.Formatter().parse(v) if f}  # noqa: E731
    assert [k for k in en if place(en[k]) != place(de[k])] == []


def test_the_room_subentry_names_its_type_and_the_form_sections_exist_in_the_flows() -> None:
    de = json.loads((COMP / "translations/de.json").read_text(encoding="utf-8"))
    en = json.loads((COMP / "translations/en.json").read_text(encoding="utf-8"))
    assert (de["config_subentries"]["room"]["entry_type"], en["config_subentries"]["room"]["entry_type"]) == ("Raum", "Room")
    source = "\n".join(p.read_text(encoding="utf-8") for p in COMP.glob("config_flow*.py"))
    assert 'return {"room": FreshAirIQRoomSubentryFlow}' in source
    used = set(re.findall(r'vol\.(?:Required|Optional)\("([a-z_]+)"\)\s*:\s*section\(', source))
    shown = {sec for step in de["options"]["step"].values() for sec in step.get("sections", {})}
    assert used and used <= shown
    keys = set(re.findall(r'translation_key="([a-z_]+)"', source))
    assert keys and keys <= set(de["selector"]) and "selector" not in de["options"]


def test_async_setup_comes_with_a_config_entry_only_schema() -> None:
    module = ast.parse((COMP / "__init__.py").read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.AsyncFunctionDef) and n.name == "async_setup" for n in module.body)
    schema = [n for n in module.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "CONFIG_SCHEMA" for t in n.targets)]
    assert len(schema) == 1 and ast.unparse(schema[0].value) == "cv.config_entry_only_config_schema(DOMAIN)"


def _field_texts(data: dict, field: str) -> list[tuple[str, str | None]]:
    out = []
    flows = [data["config"], data["options"], *data["config_subentries"].values()]
    for flow in flows:
        for step in flow["step"].values():
            for block in (step, *step.get("sections", {}).values()):
                if field in block.get("data", {}):
                    out.append((block["data"][field], block.get("data_description", {}).get(field)))
    return out


def test_minimum_temperature_fields_explain_home_default_empty_zero_and_room_value() -> None:
    """Hotfix 01.12.: one name for the limit everywhere it is shown; home default, empty room field, 0 and a room value."""
    expect = {
        "de": {"airing_min_room_temp_c": ("Mindesttemperatur beim Lüften – Hausstandard (°C)", ["ohne eigene Mindesttemperatur", "gemessener Raumtemperatur",
                                                                                                "0 eingeben, um den Hausstandard zu deaktivieren", "kein Hauswert gespeichert, gilt 0",
                                                                                                "Schlafzimmer mit leerem Raumfeld → 18 °C", "Bad mit 20 °C → 20 °C", "Keller mit 0 → keine Grenze",
                                                                                                "Referenzluft kälter", "Komfort-Zieltemperatur", "Kühlen frühestens ab Raumtemperatur",
                                                                                                "maximale Temperaturverlust in 5 Minuten"]),
               "room_airing_min_temp_c": ("Mindesttemperatur beim Lüften – dieser Raum (°C)", ["Leer = der Hausstandard", "0 = keine Grenze für diesen Raum",
                                                                                                "ersetzt den Hausstandard nur für diesen Raum", "Schlafzimmer leer → 18 °C",
                                                                                                "Bad 20 °C → 20 °C", "Keller 0 → keine Grenze"])},
        "en": {"airing_min_room_temp_c": ("Minimum room temperature while airing – home default (°C)", ["without its own minimum temperature", "measured temperature",
                                                                                                       "Enter 0 in the number field to switch the home default off",
                                                                                                       "with no stored home value, 0 applies", "bedroom with an empty room field → 18 °C",
                                                                                                       "bathroom with 20 °C → 20 °C", "basement with 0 → no limit",
                                                                                                       "reference air is colder", "comfort target temperature", "Cool from room temperature",
                                                                                                       "maximum temperature loss in 5 minutes"]),
               "room_airing_min_temp_c": ("Minimum room temperature while airing – this room (°C)", ["Empty = the", "0 = no limit for this room",
                                                                                                       "replaces the home default for this room only", "bedroom empty → 18 °C",
                                                                                                       "bathroom 20 °C → 20 °C", "basement 0 → no limit"])},
    }
    counts = {}
    for name, lang in (("translations/de.json", "de"), ("translations/en.json", "en"), ("strings.json", "en")):
        data = json.loads((COMP / name).read_text(encoding="utf-8"))
        for field, (label, parts) in expect[lang].items():
            texts = _field_texts(data, field)
            counts.setdefault(field, set()).add(len(texts))
            assert texts and all(text_label == label for text_label, _ in texts), (name, field)
            for _label, description in texts:
                assert description and all(part in description for part in parts), (name, field, description)
        assert "Mindesttemperatur" in data["options"]["error"]["invalid_airing_temperature_limit"] or lang == "en"
    assert all(len(found) == 1 for found in counts.values()), counts   # every form shows the field in both languages


def test_corrected_setting_texts_match_the_code() -> None:
    de = json.loads((COMP / "translations/de.json").read_text(encoding="utf-8"))
    en = json.loads((COMP / "translations/en.json").read_text(encoding="utf-8"))
    one = lambda data, field: _field_texts(data, field)[0][1]  # noqa: E731
    # surface factor: with colder reference air a higher factor estimates a colder inner surface
    assert "höherer Faktor eine kälter geschätzte Oberfläche" in one(de, "surface_factor")
    assert "higher factor means a colder estimated surface" in one(en, "surface_factor")
    assert "Niedrigere Werte bedeuten stärkere" not in one(de, "surface_factor") and "Lower values mean stronger" not in one(en, "surface_factor")
    # prices and efficiency: complete, with unit
    for field, unit in (("gas_price_per_kwh", "€/kWh"), ("district_price_per_kwh", "€/kWh"), ("oil_price_per_liter", "€/l"),
                        ("electricity_price_per_kwh", "€/kWh"), ("district_efficiency", "1,00 = verlustfrei")):
        assert unit in one(de, field) and "Beispiel/" not in one(de, field), field
    for field in ("temperature", "humidity"):
        assert all(desc and not desc.endswith(";") for _label, desc in _field_texts(de, field)), field
    # CO2 release: target value, distinct from warning and critical threshold, 0 = automatic 50 ppm below the warning threshold,
    # and the early end at little benefit exactly as _track_co2_plateau decides it – in every form that shows the field
    # (1.1.0: each value is shown on exactly one settings page – CO2 under air quality, the repeat values on the house standard)
    release = {"de": ["Zielwert", "50 ppm unter der Warnschwelle", "unter der Warnschwelle, aber noch auf oder über dem Freigabewert",
                      "nach der Mindestlüftungsdauer", "zwei aufeinanderfolgenden Messintervallen", "kein anderes Lüftungsziel oder Schutzgrund Vorrang"],
               "en": ["Target value", "50 ppm below the warning threshold", "below the warning threshold but still at or above the release level",
                      "after the minimum airing duration", "two consecutive measurement intervals", "unless another ventilation goal or a protective reason"]}
    # repeat cooldown: the minimum benefit lifts nothing (an active source lifts the cooldown on its own, the follow-up phase reports no
    # detection) – no promise of 90/100, 1.5 times or +3 points; the cooldown no longer points to it
    benefit = {"de": (["nicht ausgewertet", "unabhängig von diesem Wert", "Nachphase"], ["90/100", "1,5", "Prozentpunkte"]),
               "en": (["not evaluated", "regardless of this value", "follow-up phase"], ["90/100", "1.5", "percentage points"])}
    for lang, data in (("de", de), ("en", en)):
        texts = _field_texts(data, "co2_release")
        assert len(texts) == 1 and all(part in desc for _l, desc in texts for part in release[lang]), lang
        texts = _field_texts(data, "repeat_min_benefit_ml")
        assert len(texts) == 1 and all(part in desc for _l, desc in texts for part in benefit[lang][0]), lang
        assert not any(part in desc for _l, desc in texts for part in benefit[lang][1]), lang
        cooldown = _field_texts(data, "repeat_recommendation_cooldown_min")
        assert len(cooldown) == 1 and not any("Mindestnutzen" in desc or "minimum benefit" in desc for _l, desc in cooldown), lang
        assert all(("aktive Feuchtequelle im Raum" if lang == "de" else "active moisture source in the room") in desc for _l, desc in cooldown), lang
    # durations: the planned maximum is no close trigger
    assert "Kein eigener Schließauslöser" in one(de, "max_duration_min") and "Not a close trigger" in one(en, "max_duration_min")
    assert "Wiederholungssperre" in one(de, "repeat_recommendation_cooldown_min") and "Beruhigungszeit" in one(de, "post_ventilation_stabilization_min")
    assert "Maximaldauer" not in one(de, "target_rh") and "maximum duration" not in one(en, "target_rh")
    # no visible field help ends cut off (DE and EN)
    for data in (de, en):
        flows = [data["config"], data["options"], *data["config_subentries"].values()]
        for flow in flows:
            for step_id, step in flow["step"].items():
                for block in (step, *step.get("sections", {}).values()):
                    for field, text in block.get("data_description", {}).items():
                        assert re.search(r"[.!?)»“\"]$", text.strip()), (step_id, field, text[-40:])
