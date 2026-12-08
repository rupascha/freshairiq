"""Options flow: main menu, working copy and persistence; the steps live in mixin modules."""
from __future__ import annotations

from copy import deepcopy
from functools import wraps
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_LEVELS,
    CONF_OUTDOOR_HUMIDITY,
    CONF_OUTDOOR_TEMPERATURE,
    CONF_OUTDOOR_WEATHER,
    CONF_ROOMS,
    CONF_ROOM_NAME,
    CONF_ROOM_SORT_ORDER,
    DEFAULT_OPTIONS,
)
from .config_flow_fields import (
    ClearableFormMixin,
    _RUNTIME_LISTENER_DATA_KEYS,
    _RUNTIME_LISTENER_OPTION_KEYS,
    _room_entity_ids,
    _safe_int,
)
from .config_flow_rooms import _normalise_legacy_entry_data, _normalise_room
from .config_flow_fields import edited_fields, form_values, rebase_input
from .live_settings import room_structure
from .validation import option_relationship_error
from .open_connections import OPTION as OPEN_CONNECTIONS, connected_pairs
from .settings_contract import RESET_PROTECTED_OPTION_KEYS
from .config_flow_schemas import _outdoor_configuration_error, _outdoor_input, _outdoor_schema
from .config_flow_options_connections import OptionsConnectionsMixin
from .config_flow_options_rooms import OptionsRoomsMixin
from .config_flow_options_settings import OptionsSettingsMixin


MAIN_MENU = (
    "outdoor", "home_setup", "rooms", "ventilation_settings", "mould", "air_quality_settings", "devices_settings",
    "notifications", "energy", "data_learning_settings", "maintenance", "model", "finish",
)


class FreshAirIQOptionsFlow(ClearableFormMixin, OptionsSettingsMixin, OptionsRoomsMixin, OptionsConnectionsMixin, config_entries.OptionsFlowWithReload):
    def __init__(self) -> None:
        self._working_data = None; self._working_options = None; self._selected_room_key = None
        self._structural_reload_pending = False
        self._pending_data_keys: set[str] = set()
        self._pending_option_keys: set[str] = set()
        self._room_entities_pending = False
        self._ha_import_queue: list[dict[str, str]] = []

    def _entry_snapshot(self) -> tuple[dict[str, Any], dict[str, Any]]:
        return deepcopy(dict(self.config_entry.data)), deepcopy(dict(self.config_entry.options))

    def _current_state(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """The stored settings in the form the dialog works on."""
        return _normalise_legacy_entry_data(dict(self.config_entry.data)), deepcopy({**DEFAULT_OPTIONS, **dict(self.config_entry.options)})

    def _ensure_working_copy(self) -> None:
        # 1.1.0: another dialog, a room sub-entry or an automation may have saved meanwhile – the working copy follows
        # the stored state and keeps only what this dialog itself changed since it last loaded or saved
        if self._working_data is None or self._working_options is None:
            self._working_data, self._working_options = self._current_state()
            self._loaded_state = self._current_state()
        else:
            current = self._current_state()
            if current != getattr(self, "_loaded_state", None):
                (self._working_data, self._working_options), _clash = _merge_state(
                    getattr(self, "_loaded_state", None) or current, (self._working_data, self._working_options), current, mine_wins=True)
                self._loaded_state = current
        self._working_base = self._entry_snapshot()

    def _before_show_form(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        """Every form remembers the stored state it was shown for and the values it shows: on submit only what the user
        changed in it is applied."""
        values = form_values(kwargs.get("data_schema"))
        capture = getattr(self, "_dry_capture", None)
        if capture is not None:   # a look at what the form would show now – nothing is remembered
            capture[kwargs.get("step_id")] = values
            return kwargs
        step_id = kwargs.get("step_id")
        # a form shown again with its validation error keeps the state it was first shown for: what the user changed then
        # is still checked against what was stored at that time (a value saved elsewhere meanwhile is a conflict, not lost)
        if not (kwargs.get("errors") and getattr(self, "_form_step", None) == step_id and getattr(self, "_form_state", None) is not None):
            self._form_state, self._draft_fields = self._current_state(), set()
        self._form_step = step_id
        self._shown_values = {step_id: values}
        errors = getattr(self, "_pending_errors", None)
        if errors:
            kwargs["errors"] = {**errors, **(kwargs.get("errors") or {})}
            self._pending_errors = None
        return kwargs

    def async_show_menu(self, **kwargs: Any) -> Any:
        self._form_state = None   # a menu carries no values
        return super().async_show_menu(**kwargs)

    async def _rebased_input(self, step: Any, step_id: str, user_input: dict[str, Any]) -> dict[str, Any]:
        """Fields the user left as the (older) form showed them take what is stored now – what another dialog saved
        meanwhile is neither written back nor shown again as if it were this dialog's input."""
        shown = (getattr(self, "_shown_values", None) or {}).get(step_id)
        base = getattr(self, "_form_state", None)
        if shown is None or base is None:
            return user_input
        # what the user changed in this form – now or in an earlier try that came back with a validation error – is the draft
        draft = self._draft_fields = edited_fields(user_input, shown[0]) | set(getattr(self, "_draft_fields", set()))
        if self._current_state() == base:
            return user_input
        if step_id in ENTITY_BOUND_FORMS:
            # the opening form belongs to one room and one contact: its current values are read for exactly that contact
            fresh = self._bound_form_values(step_id)
            return user_input if fresh is None else rebase_input(user_input, shown[0], fresh[0], fresh[1], draft)
        kept = {key: getattr(self, key) for key in list(vars(self))}
        working = deepcopy((self._working_data, self._working_options))
        self._dry_capture = {}
        try:
            await step(self, None)
            fresh = self._dry_capture.get(step_id)
        except Exception:   # a form that cannot be shown again right now: the submission stays as it is
            fresh = None
        finally:
            vars(self).clear()
            vars(self).update(kept)
            self._working_data, self._working_options = working
        return user_input if fresh is None else rebase_input(user_input, shown[0], fresh[0], fresh[1], draft)

    def _merge_submitted(self, depends: tuple[str, ...] = ()) -> None:
        """Apply this form's changes to the current stored state; a field changed here and elsewhere (or a setting the form
        depends on, e.g. the heating system of the price page) reloads the form instead of overwriting."""
        base = getattr(self, "_form_state", None)
        if base is None:
            return
        current = self._current_state()
        merged, clash = _merge_state(base, (self._working_data, self._working_options), current, mine_wins=False)
        # the combination of this save with what was stored meanwhile must itself be valid (e.g. 66 % start over 65 % high)
        invalid = not clash and _invalid_combination(merged) and not _invalid_combination(current)
        if clash or invalid or any(current[1].get(key) != base[1].get(key) for key in depends):
            self._working_data = self._working_options = None
            self._form_state = None
            raise SettingsChangedElsewhere("changed_elsewhere_invalid" if invalid else "changed_elsewhere")
        self._working_data, self._working_options = merged

    def _rooms(self) -> list[dict[str, Any]]:
        self._ensure_working_copy()
        rooms = self._working_data.setdefault(CONF_ROOMS, [])
        rooms.sort(key=lambda r: (_safe_int(r.get(CONF_ROOM_SORT_ORDER), 9999, minimum=0), r.get("name", "")))
        for idx, room in enumerate(rooms): room[CONF_ROOM_SORT_ORDER] = idx
        return rooms

    def _room_selector(self):
        return selector.SelectSelector(selector.SelectSelectorConfig(options=[{"value": r["key"], "label": r.get("name", r["key"])} for r in self._rooms()], mode=selector.SelectSelectorMode.DROPDOWN))

    def _persist_working_state(self, *, reload_entry: bool = True, depends: tuple[str, ...] = ()) -> bool:
        """Persist the current page immediately without closing the options flow.

        Home Assistant data-entry forms cannot save individual fields while the user is
        still typing.  The earliest reliable point is therefore the form submission.
        FreshAirIQ writes the submitted page to the config entry immediately, mirrors
        room subentries, and optionally reloads the integration.
        """
        if getattr(self, "_dry_capture", None) is not None:
            raise _DryRender   # only looking at a form: nothing is written
        self._ensure_working_copy()
        self._merge_submitted(depends)
        old_data = dict(self.config_entry.data)
        old_options = dict(self.config_entry.options)
        new_data = deepcopy(self._working_data)
        new_options = deepcopy(self._working_options)
        data_changed = new_data != old_data
        options_changed = new_options != old_options

        if data_changed or options_changed:
            kwargs = {}
            if data_changed:
                kwargs["data"] = new_data
            if options_changed:
                kwargs["options"] = new_options
            self.hass.config_entries.async_update_entry(self.config_entry, **kwargs)
            self._working_base = self._entry_snapshot()
        self._loaded_state, self._form_state = self._current_state(), None

        if data_changed:
            # Keep native room subentries in lockstep with the canonical room data.
            by_unique = {
                sub.unique_id: sub
                for sub in self.config_entry.subentries.values()
                if sub.subentry_type == "room"
            }
            room_keys = {room["key"] for room in new_data.get(CONF_ROOMS, [])}
            for unique_id, subentry in list(by_unique.items()):
                key = (unique_id or "").removeprefix("room:")
                if key not in room_keys:
                    self.hass.config_entries.async_remove_subentry(
                        self.config_entry, subentry.subentry_id
                    )
            for room in new_data.get(CONF_ROOMS, []):
                unique_id = f"room:{room['key']}"
                existing = by_unique.get(unique_id)
                if existing is not None:
                    self.hass.config_entries.async_update_subentry(
                        self.config_entry,
                        existing,
                        data=dict(room),
                        title=room.get(CONF_ROOM_NAME, room["key"]),
                    )
                else:
                    from types import MappingProxyType

                    self.hass.config_entries.async_add_subentry(
                        self.config_entry,
                        config_entries.ConfigSubentry(
                            data=MappingProxyType(dict(room)),
                            subentry_type="room",
                            title=room.get(CONF_ROOM_NAME, room["key"]),
                            unique_id=unique_id,
                        ),
                    )

        changed = data_changed or options_changed
        # Room structure changes still need a real config-entry reload because
        # HA platform entities are created per room during async_setup_entry.
        # The room wizard saves its pages with reload_entry=False; remember such
        # a structural change so the deferred reload at the end of the wizard
        # (or on finish) still happens although the room keys were already
        # written by then.
        old_room_keys = {str(room.get("key")) for room in old_data.get(CONF_ROOMS, [])}
        new_room_keys = {str(room.get("key")) for room in new_data.get(CONF_ROOMS, [])}
        changed_data_keys = {
            key for key in set(old_data) | set(new_data)
            if old_data.get(key) != new_data.get(key)
        }
        changed_option_keys = {
            key for key in set(old_options) | set(new_options)
            if old_options.get(key) != new_options.get(key)
        }
        room_entities_changed = _room_entity_ids(old_data) != _room_entity_ids(new_data)
        if not reload_entry:
            if old_room_keys != new_room_keys:
                self._structural_reload_pending = True
            # A-26: edits saved page by page (e.g. a contact added to an existing
            # room) must still reach the running coordinator when the wizard ends.
            self._pending_data_keys |= changed_data_keys
            self._pending_option_keys |= changed_option_keys
            self._room_entities_pending |= room_entities_changed
        elif changed or self._structural_reload_pending or self._pending_data_keys or self._pending_option_keys:
            changed_data_keys |= self._pending_data_keys
            changed_option_keys |= self._pending_option_keys
            room_entities_changed = room_entities_changed or self._room_entities_pending
            self._pending_data_keys = set()
            self._pending_option_keys = set()
            self._room_entities_pending = False
            # All other settings are consumed live by the coordinator and can be
            # applied without tearing down/recreating the complete integration.
            structural_change = old_room_keys != new_room_keys or self._structural_reload_pending
            # 0.26.5.3: the running integration already reloads itself for every saved
            # room change (live_settings); reload here only if that did not happen yet
            running = getattr(self.config_entry, "runtime_data", None)
            structural_change = structural_change and getattr(running, "_room_structure", None) != room_structure(new_data)
            self._structural_reload_pending = False
            if structural_change:
                self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
            else:
                coordinator = getattr(self.config_entry, "runtime_data", None)
                if coordinator is not None:
                    # Room sensors/contacts are listened to per room (A-26).
                    rebuild_listeners = bool(
                        room_entities_changed
                        or changed_data_keys & _RUNTIME_LISTENER_DATA_KEYS
                        or changed_option_keys & _RUNTIME_LISTENER_OPTION_KEYS
                    )

                    invalidate_weather_cache = (
                        CONF_OUTDOOR_WEATHER in changed_data_keys
                    )

                    async def _apply_runtime_change() -> None:
                        if rebuild_listeners:
                            await coordinator.async_rebuild_listeners(
                                invalidate_weather_cache=invalidate_weather_cache
                            )
                        await coordinator.async_request_refresh()
                        if {"diagnostics_reporting_mode", "diagnostics_consent"} & set(changed_option_keys):
                            coordinator.telemetry.request_check()

                    self.hass.async_create_task(_apply_runtime_change())
        return changed

    def _commit_and_close(self) -> FlowResult:
        """Persist any remaining state and close the options dialog."""
        self._persist_working_state(reload_entry=True)
        return self.async_create_entry(data=deepcopy(self._working_options))

    async def async_step_init(self, user_input=None):
        # Dashboard and native options write the same ConfigEntry. Rebase the
        # native working copy whenever the main menu is entered so a dashboard
        # change made while an options dialog was open cannot remain stale or
        # later overwrite the newer value. In-progress submenu edits are already
        # persisted before returning here.
        self._working_data = _normalise_legacy_entry_data(dict(self.config_entry.data))
        self._working_options = {**DEFAULT_OPTIONS, **dict(self.config_entry.options)}
        self._loaded_state, self._working_base = self._current_state(), self._entry_snapshot()
        return self.async_show_menu(step_id="init", menu_options=list(MAIN_MENU))

    # 1.1.0: the settings in the order a home is set up – the basics first (outdoor air, house, rooms), then what
    # builds on them (airing and closing, mould protection, air quality, devices, notifications, energy), then
    # history, learning and diagnostics, maintenance and the advanced model values
    async def async_step_home_setup(self, user_input=None):
        return self.async_show_menu(step_id="home_setup", menu_options=["building", "residents", "levels", "back_to_main"])

    async def async_step_ventilation_settings(self, user_input=None):
        return self.async_show_menu(
            step_id="ventilation_settings",
            menu_options=["closing", "profile", "threshold", "recommendation_priorities", "forecast", "back_to_main"],
        )

    async def async_step_air_quality_settings(self, user_input=None):
        return self.async_show_menu(step_id="air_quality_settings", menu_options=["air_quality", "cross_ventilation", "open_connections", "back_to_main"])

    async def async_step_devices_settings(self, user_input=None):
        return self.async_show_menu(step_id="devices_settings", menu_options=["room_devices_select", "shading", "automation_lock", "back_to_main"])

    async def async_step_notification_energy_settings(self, user_input=None):
        """Compatibility target of steps saved before 1.1.0: notifications and energy are main menu entries now."""
        return await self.async_step_init()

    async def async_step_data_learning_settings(self, user_input=None):
        return self.async_show_menu(
            step_id="data_learning_settings",
            menu_options=["statistics", "learning", "diagnostics_sharing", "back_to_main"],
        )

    # Compatibility aliases for flows started with v0.19.0.0 or older.
    async def async_step_comfort_health(self, user_input=None):
        return await self.async_step_ventilation_settings(user_input)

    async def async_step_automation_costs(self, user_input=None):
        return await self.async_step_notification_energy_settings(user_input)

    async def async_step_expert_data(self, user_input=None):
        return await self.async_step_data_learning_settings(user_input)

    async def async_step_maintenance(self, user_input=None):
        return self.async_show_menu(
            step_id="maintenance",
            menu_options=["reset_learning", "reset_defaults", "back_to_main"],
        )

    async def async_step_outdoor(self, user_input=None):
        self._ensure_working_copy()
        errors = {}
        shown = self._working_data
        if user_input is not None:
            error = _outdoor_configuration_error(dict(user_input))
            if error:
                errors["base"] = error
                shown = {**self._working_data, **_outdoor_input(user_input)}   # the form comes back as it was sent
            else:
                user_input = _outdoor_input(user_input)
                # PM2.5 and pollen sensors are set beside their blocks and limits (air quality)
                for key in (CONF_OUTDOOR_WEATHER, CONF_OUTDOOR_TEMPERATURE, CONF_OUTDOOR_HUMIDITY):
                    value = user_input.get(key)
                    if value in (None, "", []):
                        self._working_data.pop(key, None)
                    else:
                        self._working_data[key] = value
                self._persist_working_state()
                return await self.async_step_init()
        return self.async_show_form(
            step_id="outdoor",
            data_schema=_outdoor_schema(shown, air_quality=False),
            errors=errors,
        )


    async def async_step_reset_defaults(self, user_input=None):
        self._ensure_working_copy()
        if user_input is not None:
            if user_input.get("confirm"):
                kept = {k: v for k, v in self._working_options.items() if k in RESET_PROTECTED_OPTION_KEYS or k not in DEFAULT_OPTIONS}
                self._working_options = {**DEFAULT_OPTIONS, **kept}
                self._persist_working_state()
            return await self.async_step_maintenance()
        return self.async_show_form(
            step_id="reset_defaults",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
        )

    async def async_step_reset_learning(self, user_input=None):
        if user_input is not None:
            if user_input.get("confirm"):
                coordinator = getattr(self.config_entry, "runtime_data", None)
                if coordinator:
                    await coordinator.store.async_reset_learning()
                    await coordinator.async_request_refresh()
            return await self.async_step_maintenance()
        return self.async_show_form(
            step_id="reset_learning",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
        )

    async def async_step_back_to_main(self, user_input=None):
        return await self.async_step_init()

    async def async_step_back_to_home_setup(self, user_input=None):
        return await self.async_step_home_setup()

    async def async_step_back_to_rooms(self, user_input=None):
        return await self.async_step_rooms()

    # Legacy generic back target.
    async def async_step_back(self, user_input=None):
        return await self.async_step_init()

    async def async_step_finish(self, user_input=None):
        return self._commit_and_close()


ENTITY_BOUND_FORMS = frozenset({"contact_references"})


class SettingsChangedElsewhere(Exception):
    """The same setting was saved in another dialog after this form was shown (or this save and that one together would
    be an invalid combination)."""

    def __init__(self, code: str = "changed_elsewhere") -> None:
        super().__init__(code)
        self.code = code


class _DryRender(Exception):
    """A step tried to save while its form was only being looked at."""


def _invalid_combination(state: tuple[dict[str, Any], dict[str, Any]]) -> str | None:
    """The shared validators on a whole stored state: limits that belong together, a complete outdoor source."""
    return option_relationship_error(state[1]) or _outdoor_configuration_error(state[0])


_MISSING = object()


def _merge_value(base: Any, mine: Any, theirs: Any) -> tuple[Any, bool]:
    """A value changed here (``_merge_mapping`` takes the stored one where it was not): kept unless changed elsewhere too."""
    if theirs in (base, mine):
        return mine, False
    return theirs, True


def _merge_links(base: Any, mine: Any, theirs: Any) -> tuple[Any, bool]:
    """Open connections as a set of pairs: what this dialog added or removed, applied to the stored pairs (symmetric)."""
    pairs = lambda value: set() if value is _MISSING else connected_pairs({OPEN_CONNECTIONS: value})
    result = (pairs(theirs) | (pairs(mine) - pairs(base))) - (pairs(base) - pairs(mine))
    mapping: dict[str, set[str]] = {}
    for pair in result:
        a, b = sorted(pair)
        mapping.setdefault(a, set()).add(b)
        mapping.setdefault(b, set()).add(a)
    return {key: sorted(values) for key, values in sorted(mapping.items())}, False


def _merge_items(base: Any, mine: Any, theirs: Any) -> tuple[Any, bool]:
    """A list of names (areas): what this dialog added, removed or moved, applied to the stored list; areas added
    elsewhere stay (after the moved ones). Moved here and moved differently elsewhere clashes."""
    b, m, t = ([] if v is _MISSING else list(v or []) for v in (base, mine, theirs))
    if t in (b, m):
        return m, False   # only this dialog changed the list (also its order)
    removed = set(b) - set(m)
    kept = [x for x in t if x not in removed] + [x for x in m if x not in b and x not in t]
    order_b, order_m = [x for x in b if x in m and x in t], [x for x in m if x in b and x in t]
    order_t = [x for x in t if x in b and x in m]
    if order_m == order_b:
        return kept, False                                  # nothing moved here: the stored order
    if order_t not in (order_b, order_m):
        return t, True                                      # moved here and elsewhere differently
    return [x for x in m if x in kept] + [x for x in kept if x not in m], False


def _canonical_rooms(rows: dict[str, Any]) -> dict[str, Any]:
    """Each room as the room editors save it, so a default filled in by an earlier save is no change of its own."""
    rooms = list(rows.values())
    out = {}
    for key, room in rows.items():
        saved, errors = _normalise_room(dict(room), rooms, keep_key=key)
        out[key] = saved if saved and not errors else room
    return out


def _merge_room(base: dict[str, Any], mine: dict[str, Any], theirs: dict[str, Any], canon: tuple[dict, dict, dict], mine_wins: bool) -> tuple[dict, bool]:
    """One room field by field; each field is judged on the saved form of the room, the stored value is kept as it is."""
    cb, cm, ct = canon
    out, clash = {}, False
    for field in dict.fromkeys([*theirs, *mine, *base, *cm, *ct]):
        b, m, t = cb.get(field, _MISSING), cm.get(field, _MISSING), ct.get(field, _MISSING)
        take_mine = t == b or (m != b and (t == m or mine_wins))   # unchanged elsewhere: this save's (normalised) value
        clash |= m != b and t not in (b, m)
        source = mine if take_mine else theirs
        if field in source:
            out[field] = source[field]
    return out, clash


def _merge_rooms(base: Any, mine: Any, theirs: Any, mine_wins: bool) -> tuple[Any, bool]:
    """Rooms by key and field: a room added, removed or edited here or elsewhere; one field changed both ways clashes."""
    rows = lambda value: {} if value is _MISSING else {str(r.get("key")): r for r in value or []}
    b, m, t = rows(base), rows(mine), rows(theirs)
    cb, cm, ct = _canonical_rooms(b), _canonical_rooms(m), _canonical_rooms(t)
    out, clash = [], False
    for key in dict.fromkeys([*t, *m]):
        if key not in b:                       # added here or elsewhere
            out.append(m[key] if key not in t or (key in m and mine_wins) else t[key])
            clash |= key in m and key in t and cm[key] != ct[key]
        elif key not in m:                     # removed here
            if key in t and ct[key] != cb[key]:
                clash = True
                out.append(t[key])
        elif key not in t:                     # removed elsewhere
            if cm[key] != cb[key]:
                clash = True
                if mine_wins:
                    out.append(m[key])
        else:
            room, room_clash = _merge_room(b[key], m[key], t[key], (cb[key], cm[key], ct[key]), mine_wins)
            out.append(room)
            clash |= room_clash
    out.sort(key=lambda r: (_safe_int(r.get(CONF_ROOM_SORT_ORDER), 9999, minimum=0), r.get("name", "")))   # the merged order
    return out, clash


def _merge_mapping(base: dict[str, Any], mine: dict[str, Any], theirs: dict[str, Any], special: dict[str, Any], mine_wins: bool) -> tuple[dict[str, Any], bool]:
    out, clash = {}, False
    for key in dict.fromkeys([*theirs, *mine, *base]):
        b, m, t = base.get(key, _MISSING), mine.get(key, _MISSING), theirs.get(key, _MISSING)
        if m == b:
            value, key_clash = t, False
        elif key in special:
            value, key_clash = special[key](b, m, t)
        else:
            value, key_clash = _merge_value(b, m, t)
        if key_clash and mine_wins and key not in special:   # rooms decide field by field themselves
            value = m
        clash |= key_clash
        if value is not _MISSING:
            out[key] = value
    return out, clash


def _merge_state(base: tuple[dict[str, Any], dict[str, Any]], mine: tuple[dict[str, Any], dict[str, Any]], theirs: tuple[dict[str, Any], dict[str, Any]],
                 *, mine_wins: bool) -> tuple[tuple[dict[str, Any], dict[str, Any]], bool]:
    """Three-way merge of (entry data, options): ``base`` as the form was shown, ``mine`` with this dialog's changes,
    ``theirs`` as stored now."""
    rooms = lambda b, m, t: _merge_rooms(b, m, t, mine_wins)
    data, data_clash = _merge_mapping(base[0], mine[0], theirs[0], {CONF_ROOMS: rooms, CONF_LEVELS: _merge_items}, mine_wins)
    options, options_clash = _merge_mapping(base[1], mine[1], theirs[1], {OPEN_CONNECTIONS: _merge_links}, mine_wins)
    return (deepcopy(data), deepcopy(options)), data_clash or options_clash


def _guarded(step: Any) -> Any:
    """Each step starts from the current stored state; a save that would overwrite a newer value shows the form again."""
    step_id = step.__name__.removeprefix("async_step_")

    @wraps(step)
    async def run(self: FreshAirIQOptionsFlow, user_input: Any = None) -> Any:
        if getattr(self, "_dry_capture", None) is not None:
            return await step(self, user_input)
        self._ensure_working_copy()
        if isinstance(user_input, dict):
            user_input = await self._rebased_input(step, step_id, user_input)
        try:
            return await step(self, user_input)
        except SettingsChangedElsewhere as conflict:
            self._pending_errors = {"base": conflict.code}
            self._ensure_working_copy()
            return await step(self, None)
    return run


for _name in [name for name in dir(FreshAirIQOptionsFlow) if name.startswith("async_step_")]:
    setattr(FreshAirIQOptionsFlow, _name, _guarded(getattr(FreshAirIQOptionsFlow, _name)))
