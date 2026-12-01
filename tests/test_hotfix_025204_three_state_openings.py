from types import SimpleNamespace
from custom_components.freshairiq.opening_state import advertises_three_states, aggregate_opening_mode, normalize_opening_state, opening_contact_profile
from tests._source import module_source

class States:
    def __init__(self, rows): self.rows=rows
    def get(self, key): return self.rows.get(key)
class Hass:
    def __init__(self, rows): self.states=States(rows)
def st(value, **attrs): return SimpleNamespace(state=value, attributes=attrs)

def test_binary_contact_stays_binary_even_when_open():
    state=st('on', device_class='window')
    assert not advertises_three_states('binary_sensor.window', state)
    modes, proven = opening_contact_profile(Hass({'binary_sensor.window':state}), ['binary_sensor.window'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'open' and proven == set()

def test_native_enum_three_state_is_automatic_before_first_tilt():
    state=st('closed', options=['closed','open','tilted'])
    assert advertises_three_states('sensor.window_position', state)
    modes, proven = opening_contact_profile(Hass({'sensor.window_position':state}), ['sensor.window_position'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'closed' and proven == {'sensor.window_position'}

def test_helper_three_way_contact_is_compatible():
    state=st('gekippt', options=['zu','auf','gekippt'])
    modes, proven = opening_contact_profile(Hass({'input_select.window_state':state}), ['input_select.window_state'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'tilted' and proven == {'input_select.window_state'}

def test_observed_tilt_proves_sensor_without_options_and_persists():
    hass=Hass({'sensor.window':st('tilted')})
    modes, proven = opening_contact_profile(hass,['sensor.window'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'tilted' and proven == {'sensor.window'}
    hass.states.rows['sensor.window']=st('open')
    modes, proven2 = opening_contact_profile(hass,['sensor.window'],proven)
    mode = aggregate_opening_mode(modes)
    assert mode == 'open' and proven2 == proven

def test_unknown_fails_safe_instead_of_guessing():
    modes, proven = opening_contact_profile(Hass({'sensor.window':st('half_open')}),['sensor.window'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'unknown' and not proven

def test_german_and_english_normalization():
    for raw in ('tilted','kipp','gekippt'): assert normalize_opening_state(raw)=='tilted'
    for raw in ('open','on','auf'): assert normalize_opening_state(raw)=='open'
    for raw in ('closed','off','zu'): assert normalize_opening_state(raw)=='closed'

def test_binary_long_open_compatibility_guard_is_preserved():
    from pathlib import Path
    text=(Path(__file__).parents[1]/'custom_components/freshairiq/consolidation.py').read_text()
    assert 'not bool(r.get("opening_state_explicit"))' in text
    assert 'max_duration + 10.0' in text

def test_mode_specific_learning_and_recommendation_are_wired():
    from pathlib import Path
    text=module_source("coordinator")
    assert 'session_opening_mode_mixed' in text
    assert 'session_mode in {"open", "tilted", "cross"}' in text
    assert 'action = "Open fully"' not in text
    assert 'apply_three_state_recommendation' not in text
    assert 'opening_learning' in text


def test_missing_entity_and_malformed_options_fail_safe():
    modes, proven = opening_contact_profile(Hass({}), ['sensor.missing'])
    mode = aggregate_opening_mode(modes)
    assert mode == 'unknown' and not proven
    state = st('closed', options='closed,open,tilted')
    assert not advertises_three_states('sensor.bad_options', state)


# 0.26.7.3 (public review): the two-contact example of the READMEs and both automation guides never reports "closed"
# while a contact is unknown, unavailable or missing. Rendered as Home Assistant does: states() of a missing entity is
# "unknown"; the YAML availability holds only for on/off.
import re  # noqa: E402
from pathlib import Path  # noqa: E402

import jinja2  # noqa: E402
import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
_DOCS = ("README.md", "README_EN.md", "README_DE.md", "docs/AUTOMATIONS.md", "docs/AUTOMATIONEN.md")


def _templates(path):
    text = (_ROOT / path).read_text(encoding="utf-8")
    state = re.findall(r"state: >\n((?:          .*\n)+?)        availability: >\n          (.*)\n", text)
    ui = re.findall(r"```jinja\n((?:   .*\n)+?)   ```", text)
    return state, ui


def _render(template, rows):
    env = jinja2.Environment()
    env.globals["states"] = lambda entity: rows.get(entity, "unknown")
    return env.from_string(template).render().strip()


@pytest.mark.parametrize("path", _DOCS)
@pytest.mark.parametrize(("bottom", "top", "expected"), [
    ("on", "off", "open"), ("on", "on", "open"), ("off", "on", "tilted"), ("off", "off", "closed"),
    ("unavailable", "off", "unknown"), ("off", "unavailable", "unknown"), ("unknown", "off", "unknown"),
    ("on", "unavailable", "unknown"), (None, "off", "unknown"), ("off", None, "unknown"), (None, None, "unknown"),
])
def test_the_two_contact_template_reports_unknown_instead_of_closed(path, bottom, top, expected):
    state, ui = _templates(path)
    assert len(state) == 1 and len(ui) == (0 if path.startswith("docs/") else 1)
    names = re.findall(r"states\('([^']+)'\)", state[0][0])
    rows = {name: value for name, value in zip(names, (bottom, top)) if value is not None}
    body, availability = state[0]
    assert _render(body, rows) == expected
    assert normalize_opening_state(_render(body, rows)) == ("unknown" if expected == "unknown" else expected)
    assert _render(availability, rows) == str(expected != "unknown")
    for template in ui:                                   # the UI example (no availability field) is the same logic
        assert _render(template, rows) == expected


def test_valid_values_coming_back_restore_the_window_state():
    state, _ui = _templates("README.md")
    body = state[0][0]
    rows = {"binary_sensor.bedroom_window_bottom": "unavailable", "binary_sensor.bedroom_window_top": "on"}
    assert _render(body, rows) == "unknown"
    rows["binary_sensor.bedroom_window_bottom"] = "off"
    assert _render(body, rows) == "tilted"
