"""Manual cover changes during a window session (1.1.1).

FreshAirIQ marks a window session of a cover as overridden when someone else moves or commands the cover; the
session then ends without moving it back (see ``decide_cover``). Its own commands carry their own context.
"""
from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.const import ENTITY_MATCH_ALL
from homeassistant.core import Context, Event, State, callback
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids

from .actuator_control import CoverView

SET_POSITION_FEATURE = 4
OWN_CONTEXT_S = 300.0


@callback
def cover_call(event_data: Any) -> bool:
    return event_data.get("domain") == "cover"


class CoverOverride:
    """Part of ``ActuatorController``: tells its own cover commands from those of anyone else."""

    hass: Any
    _memory: dict[str, Any]
    _store: Any
    _own_contexts: dict[str, float]
    _covers: dict[str, bool]   # controlled cover -> position 0 means open

    def _own_context(self) -> Context:
        now = asyncio.get_running_loop().time()
        self._own_contexts = {cid: at for cid, at in self._own_contexts.items() if now - at < OWN_CONTEXT_S}
        context = Context()
        self._own_contexts[context.id] = now
        return context

    @staticmethod
    def _view_of(state: State | None, zero_means_open: bool) -> CoverView:
        if state is None:
            return CoverView("unavailable")
        try:
            position = int(state.attributes["current_position"])
        except (KeyError, TypeError, ValueError):
            position = None
        try:
            features = int(state.attributes.get("supported_features") or 0)
        except (TypeError, ValueError):
            features = 0
        return CoverView(
            str(state.state), position,
            supports_position=bool(features & SET_POSITION_FEATURE), zero_means_open=zero_means_open,
        )

    def _session_mem(self, cover: str, context: Context) -> dict[str, Any] | None:
        mem = self._memory["covers"].get(cover)
        if not isinstance(mem, dict) or not mem.get("follow_active") or mem.get("manual") or context.id in self._own_contexts:
            return None
        return mem

    def _mark_manual(self, mem: dict[str, Any]) -> None:
        mem["manual"] = True
        if self._store is not None:
            self._store.async_delay_save(lambda: self._memory, 5)

    @callback
    def _note_cover_move(self, event: Event) -> None:
        """A cover leaving the open position of a window session was moved by someone else.

        In a window session FreshAirIQ only opens, so a movement away from open is never its own (late) feedback;
        this also covers buttons on the device, which send no service call.
        """
        cover = event.data["entity_id"]
        mem = self._session_mem(cover, event.context)
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if mem is None or old is None or new is None:
            return
        inverse = self._covers.get(cover, False)
        before, after = self._view_of(old, inverse), self._view_of(new, inverse)
        if not (before.available and after.available):
            return
        closing = after.state == "closing" and before.state != "closing"
        away = before.position is not None and after.position is not None and \
            abs(after.position - after.open_position) > abs(before.position - before.open_position)
        if closing or away:
            self._mark_manual(mem)

    @callback
    def _on_cover_call(self, event: Event) -> None:
        """A cover command of someone else (app, automation, voice) during a window session – also an "open" for a
        cover that is open already, which changes no state."""
        if event.context.id in self._own_contexts:
            return
        data = event.data.get("service_data") or {}
        try:
            if data.get("entity_id") == ENTITY_MATCH_ALL:
                targets = set(self._covers)
            else:
                selected = async_extract_referenced_entity_ids(self.hass, TargetSelection(data))
                targets = selected.referenced | selected.indirectly_referenced
        except Exception:  # noqa: BLE001 - an unusual target must not break the event bus
            return
        for cover in targets & set(self._covers):
            mem = self._session_mem(cover, event.context)
            if mem is not None:
                self._mark_manual(mem)
