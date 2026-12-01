from tests.release_version import CURRENT_RELEASE_VERSION
from pathlib import Path
import json
from tests._source import module_source

ROOT = Path(__file__).resolve().parents[1]
FLOW = module_source("config_flow")


def test_native_ha_area_and_floor_registries_are_used():
    assert 'area_registry as ar' in FLOW
    assert 'floor_registry as fr' in FLOW
    assert 'ar.async_get(self.hass)' in FLOW
    assert 'fr.async_get(self.hass)' in FLOW
    assert 'area.floor_id' in FLOW


def test_room_import_is_explicit_and_multi_select():
    assert '"import_ha_rooms"' in FLOW
    assert 'async_step_import_ha_rooms' in FLOW
    assert 'multiple=True' in FLOW
    assert 'async_step_import_ha_room_details' in FLOW


def test_import_does_not_invent_room_physics():
    block = FLOW.split('async def async_step_import_ha_room_details', 1)[1].split('async def async_step_add_room', 1)[0]
    assert 'CONF_ROOM_INCLUDE_CALCULATIONS: False' in block
    assert 'CONF_ROOM_VOLUME:' not in block
    assert '_room_section_schema' in block
    assert '_normalise_room' in block


def test_existing_room_names_are_not_offered_again():
    assert 'existing_names' in FLOW
    assert 'area.name.strip().casefold() in existing_names' in FLOW


def test_import_strings_exist_in_both_languages():
    for language in ('de', 'en'):
        data = json.loads((ROOT / f'custom_components/freshairiq/translations/{language}.json').read_text(encoding='utf-8'))
        steps = data['options']['step']
        assert 'import_ha_rooms' in steps
        assert 'import_ha_room_details' in steps
        assert 'import_ha_rooms' in steps['rooms']['menu_options']


def test_current_version():
    assert CURRENT_RELEASE_VERSION in (ROOT / 'custom_components/freshairiq/const.py').read_text(encoding='utf-8')


def test_both_import_steps_explain_the_default_off_and_the_unavailable_room_sensors_before_saving():
    # GitHub #35: the switch stays off by default; both import dialogs say so with the consequence and the way back.
    expected = {
        "de": ("ausgeschaltet", "„Nicht verfügbar“", "Home-Assistant-Sensoren bleiben nutzbar", "„Raum bearbeiten“"),
        "en": ("is off for imported rooms", "“Unavailable”", "Home Assistant sensors stay usable", "“Edit room”"),
    }
    for name, lang in (("strings.json", "en"), ("translations/en.json", "en"), ("translations/de.json", "de")):
        data = json.loads((ROOT / "custom_components/freshairiq" / name).read_text(encoding="utf-8"))
        for step in (data["options"]["step"]["import_ha_room_details"], data["config_subentries"]["room"]["step"]["import_ha_room_details"]):
            for phrase in expected[lang]:
                assert phrase in step["description"], (name, phrase)
            helps = [step.get("data_description", {}).get("include_in_calculations")]
            helps += [section.get("data_description", {}).get("include_in_calculations") for section in (step.get("sections") or {}).values()]
            helps = [text for text in helps if text]
            assert helps and all(("„Nicht verfügbar“" if lang == "de" else "“Unavailable”") in text for text in helps), name
    # manual rooms keep their default (on), imported ones start off
    assert "default=bool(room.get(CONF_ROOM_INCLUDE_CALCULATIONS, True))" in module_source("config_flow")


def test_the_automation_docs_name_the_real_state_of_a_room_without_calculations():
    for name, phrase in (("AUTOMATIONEN.md", "ist der Zustand `unavailable`"), ("AUTOMATIONS.md", "the state is `unavailable`")):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| `sensor.<r"))
        assert phrase in row and "`monitor_only`, `ventilate_indirectly`" not in row
    assert "`monitor_only` ist nur interner Raumstatus" in (ROOT / "docs/INTERFACES.md").read_text(encoding="utf-8")
