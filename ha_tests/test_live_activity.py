"""Real-Home-Assistant-runtime coverage for the iOS live activity push."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientError
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

import custom_components.freshairiq.live_activity as live_activity
from custom_components.freshairiq.const import DOMAIN
from custom_components.freshairiq.live_activity_payload import CONF_LIVE_ACTIVITY_WEBHOOK


def _call(data: dict) -> SimpleNamespace:
    return SimpleNamespace(data=data)


def _entry(*, data=None, options=None, entry_id="entry1"):
    coordinator = SimpleNamespace(data={} if data is None else data)
    return SimpleNamespace(entry_id=entry_id, options=dict(options or {}), runtime_data=coordinator)


def _hass(entries):
    def _update_entry(entry, **kwargs):
        if "options" in kwargs:
            entry.options = dict(kwargs["options"])

    return SimpleNamespace(
        config_entries=SimpleNamespace(
            async_entries=lambda domain: list(entries),
            async_update_entry=_update_entry,
        ),
        async_create_task=lambda coro: asyncio.ensure_future(coro),
    )


# ---------------------------------------------------------------------------
# async_push_live_activity


class _Response:
    def __init__(self, status: int) -> None:
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _Session:
    def __init__(self, response=None, error=None) -> None:
        self._response = response
        self._error = error

    def post(self, url, json=None, timeout=None):
        if self._error is not None:
            raise self._error
        return self._response


@pytest.mark.asyncio
async def test_push_live_activity_success(hass, monkeypatch) -> None:
    monkeypatch.setattr(live_activity, "async_get_clientsession", lambda _hass: _Session(_Response(200)))
    assert await live_activity.async_push_live_activity(hass, "https://example/hook", {"a": 1}) is True


@pytest.mark.asyncio
async def test_push_live_activity_http_error(hass, monkeypatch) -> None:
    monkeypatch.setattr(live_activity, "async_get_clientsession", lambda _hass: _Session(_Response(500)))
    assert await live_activity.async_push_live_activity(hass, "https://example/hook", {}) is False


@pytest.mark.asyncio
async def test_push_live_activity_transport_error(hass, monkeypatch) -> None:
    monkeypatch.setattr(live_activity, "async_get_clientsession", lambda _hass: _Session(error=ClientError("down")))
    assert await live_activity.async_push_live_activity(hass, "https://example/hook", {}) is False


# ---------------------------------------------------------------------------
# async_track_live_activity


@pytest.mark.asyncio
async def test_track_pushes_on_change_only(hass, monkeypatch) -> None:
    pushed: list[dict] = []

    async def fake_push(_hass, url, payload):
        pushed.append({"url": url, "payload": payload})
        return True

    monkeypatch.setattr(live_activity, "async_push_live_activity", fake_push)
    data = {"status": "ventilate", "status_text": "Jetzt lüften", "rooms": {},
            "intelligent_recommendation": {"kind": "ventilate", "title": "T", "instruction": "Raum öffnen · ca. 10 min"}}
    listeners: list = []
    coordinator = SimpleNamespace(data=data, async_add_listener=lambda cb: listeners.append(cb) or (lambda: None))
    entry = SimpleNamespace(entry_id="e1", options={CONF_LIVE_ACTIVITY_WEBHOOK: "https://example/hook"}, runtime_data=coordinator)

    unsub = live_activity.async_track_live_activity(hass, entry)
    await hass.async_block_till_done()
    assert len(pushed) == 1 and pushed[0]["url"] == "https://example/hook"

    listeners[0]()  # identical recommendation -> no new push
    await hass.async_block_till_done()
    assert len(pushed) == 1

    data["rooms"] = {"bad": {"key": "bad", "name": "Bad", "action": "Close", "house_aligned_action": "close"}}
    listeners[0]()
    await hass.async_block_till_done()
    assert len(pushed) == 2
    unsub()


@pytest.mark.asyncio
async def test_track_without_webhook_or_data_is_silent(hass, monkeypatch) -> None:
    pushed = AsyncMock()
    monkeypatch.setattr(live_activity, "async_push_live_activity", pushed)
    listeners: list = []
    coordinator = SimpleNamespace(data=None, async_add_listener=lambda cb: listeners.append(cb) or (lambda: None))
    entry = SimpleNamespace(entry_id="e1", options={}, runtime_data=coordinator)
    live_activity.async_track_live_activity(hass, entry)
    listeners[0]()
    await hass.async_block_till_done()
    pushed.assert_not_awaited()


# ---------------------------------------------------------------------------
# services


@pytest.mark.asyncio
async def test_push_service_requires_loaded_entry() -> None:
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_entries=lambda domain: []))
    with pytest.raises(ServiceValidationError) as err:
        await live_activity.async_push_live_activity_service(hass, _call({}))
    assert err.value.translation_key == "integration_not_loaded"


@pytest.mark.asyncio
async def test_push_service_requires_coordinator_data() -> None:
    entry = _entry(data=None)
    entry.runtime_data.data = None
    hass = _hass([entry])
    with pytest.raises(ServiceValidationError) as err:
        await live_activity.async_push_live_activity_service(hass, _call({}))
    assert err.value.translation_key == "integration_not_loaded"


@pytest.mark.asyncio
async def test_push_service_requires_webhook() -> None:
    entry = _entry(data={"status": "okay"})
    hass = _hass([entry])
    with pytest.raises(ServiceValidationError) as err:
        await live_activity.async_push_live_activity_service(hass, _call({}))
    assert err.value.translation_key == "live_activity_webhook_required"


@pytest.mark.asyncio
async def test_push_service_uses_stored_or_override_url(monkeypatch) -> None:
    entry = _entry(data={"status": "ventilate"}, options={CONF_LIVE_ACTIVITY_WEBHOOK: "https://stored/hook"})
    hass = _hass([entry])
    push = AsyncMock(return_value=True)
    monkeypatch.setattr(live_activity, "async_push_live_activity", push)

    await live_activity.async_push_live_activity_service(hass, _call({}))
    assert push.await_args.args[1] == "https://stored/hook"

    await live_activity.async_push_live_activity_service(hass, _call({"webhook_url": "https://override/hook"}))
    assert push.await_args.args[1] == "https://override/hook"

    with pytest.raises(ServiceValidationError):
        await live_activity.async_push_live_activity_service(hass, _call({"entry_id": "missing"}))
    assert push.await_count == 2


@pytest.mark.asyncio
async def test_push_service_raises_when_push_fails(monkeypatch) -> None:
    entry = _entry(data={"status": "ventilate"}, options={CONF_LIVE_ACTIVITY_WEBHOOK: "https://stored/hook"})
    hass = _hass([entry])
    monkeypatch.setattr(live_activity, "async_push_live_activity", AsyncMock(return_value=False))
    with pytest.raises(HomeAssistantError) as err:
        await live_activity.async_push_live_activity_service(hass, _call({}))
    assert err.value.translation_key == "live_activity_push_failed"


@pytest.mark.asyncio
async def test_set_webhook_service_validates_and_stores() -> None:
    entry = _entry()
    svc_hass = _hass([entry])

    with pytest.raises(ServiceValidationError) as err:
        await live_activity.async_set_live_activity_webhook_service(svc_hass, _call({"webhook_url": "ftp://nope"}))
    assert err.value.translation_key == "live_activity_webhook_invalid"

    await live_activity.async_set_live_activity_webhook_service(svc_hass, _call({"webhook_url": "https://pushcut.example/hook"}))
    assert entry.options[CONF_LIVE_ACTIVITY_WEBHOOK] == "https://pushcut.example/hook"

    await live_activity.async_set_live_activity_webhook_service(svc_hass, _call({"webhook_url": ""}))
    assert entry.options[CONF_LIVE_ACTIVITY_WEBHOOK] == ""

    with pytest.raises(ServiceValidationError):
        await live_activity.async_set_live_activity_webhook_service(svc_hass, _call({"entry_id": "missing", "webhook_url": "https://x"}))
