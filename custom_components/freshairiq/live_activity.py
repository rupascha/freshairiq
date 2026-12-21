"""iOS Live Activity push for FreshAirIQ.

Home Assistant cannot render iOS Live Activities itself; apps like Pushcut
turn an incoming webhook call into a Live Activity / Dynamic Island update.
FreshAirIQ therefore posts the compact JSON document built by
``live_activity_payload`` – the same wording the dashboard and the automation
events already use – to a user-configured webhook whenever the house
recommendation or a room action changes.

Nothing leaves Home Assistant unless the user stores a webhook URL via the
``freshairiq.set_live_activity_webhook`` service or passes one to
``freshairiq.push_live_activity``. The URL usually contains a secret token;
prefer the setter service over hard-coding it in automations.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from urllib.parse import urlsplit

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN
from .live_activity_payload import (
    CONF_LIVE_ACTIVITY_WEBHOOK,
    build_live_activity_payload,
    live_activity_webhook_url,
    payload_signature,
)

_LOGGER = logging.getLogger(__name__)

LIVE_ACTIVITY_TIMEOUT_SECONDS = 10

__all__ = [
    "LIVE_ACTIVITY_TIMEOUT_SECONDS",
    "async_push_live_activity",
    "async_track_live_activity",
    "build_live_activity_payload",
    "live_activity_webhook_url",
    "payload_signature",
]


async def async_push_live_activity(hass: HomeAssistant, webhook_url: str, payload: dict[str, Any]) -> bool:
    """POST the payload to the configured webhook; False on any transport error."""
    timeout = ClientTimeout(total=LIVE_ACTIVITY_TIMEOUT_SECONDS)
    session = async_get_clientsession(hass)
    try:
        async with session.post(webhook_url, json=payload, timeout=timeout) as response:
            if 200 <= response.status < 300:
                return True
            _LOGGER.warning("FreshAirIQ live activity push failed: HTTP %s", response.status)
            return False
    except (ClientError, TimeoutError) as err:
        _LOGGER.warning("FreshAirIQ live activity push failed: %s", err)
        return False


@callback
def async_track_live_activity(hass: HomeAssistant, entry: Any) -> Callable[[], None]:
    """Push the live-activity payload whenever the recommendation changes.

    Mirrors ``async_track_dashboard``: the listener follows the config entry,
    so a reload keeps pushing without re-subscribing. The first coordinator
    cycle pushes the current state once so a freshly started Live Activity is
    not empty; afterwards only real changes are sent.
    """
    last_signature: list[str | None] = [None]

    @callback
    def _updated() -> None:
        coordinator = getattr(entry, "runtime_data", None)
        data = getattr(coordinator, "data", None)
        url = live_activity_webhook_url(entry)
        if not url or not isinstance(data, dict):
            return
        payload = build_live_activity_payload(data, entry_id=entry.entry_id)
        signature = payload_signature(payload)
        if signature == last_signature[0]:
            return
        last_signature[0] = signature
        hass.async_create_task(async_push_live_activity(hass, url, payload))

    unsub = entry.runtime_data.async_add_listener(_updated)
    _updated()
    return unsub


def _live_activity_entry(hass: HomeAssistant, entry_id: Any) -> Any:
    """Config entry targeted by a live-activity service call."""
    wanted = str(entry_id or "").strip()
    for entry in hass.config_entries.async_entries(DOMAIN):
        if not wanted or entry.entry_id == wanted:
            return entry
    return None


async def async_push_live_activity_service(hass: HomeAssistant, call: ServiceCall) -> None:
    """Push the current recommendation to an iOS Live Activity webhook now.

    The webhook URL comes from the ``live_activity_webhook_url`` option unless
    the call carries an explicit ``webhook_url`` override.
    """
    entry = _live_activity_entry(hass, call.data.get("entry_id"))
    if entry is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="integration_not_loaded")
    coordinator = getattr(entry, "runtime_data", None)
    data = getattr(coordinator, "data", None)
    if not isinstance(data, dict):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="integration_not_loaded")
    url = str(call.data.get("webhook_url") or "").strip() or live_activity_webhook_url(entry)
    if not url:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="live_activity_webhook_required")
    payload = build_live_activity_payload(data, entry_id=entry.entry_id)
    if not await async_push_live_activity(hass, url, payload):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="live_activity_push_failed",
        )


async def async_set_live_activity_webhook_service(hass: HomeAssistant, call: ServiceCall) -> None:
    """Store (or clear, with an empty URL) the live-activity webhook of an entry."""
    entry = _live_activity_entry(hass, call.data.get("entry_id"))
    if entry is None:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="integration_not_loaded")
    url = str(call.data.get("webhook_url") or "").strip()
    if url:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="live_activity_webhook_invalid")
    options = {**dict(entry.options), CONF_LIVE_ACTIVITY_WEBHOOK: url}
    hass.config_entries.async_update_entry(entry, options=options)
