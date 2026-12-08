// 0.26.5.3 (community: recorder load): the card receives the dashboard state over
// the live channel freshairiq/dashboard/subscribe; the status sensor carries only
// a summary. Older status sensors with the full attributes keep working.
import { test, expect } from '@playwright/test';
import { loadCard } from './harness.mjs';

// Test note 0.26.7.3: every wait follows the card's real render/update state (subscription made, room drawn, notice
// shown) instead of a fixed sleep – WebKit draws later than Chromium, so 80 ms were not always enough there.
const until = (page, fn, arg) => page.waitForFunction(fn, arg, { timeout: 10000 });
const liveRoom = name => { const card = document.getElementById('card'); const s = card && card._statusEntity && card._statusEntity();
  return !!(s && s.attributes.rooms && s.attributes.rooms.bad && s.attributes.rooms.bad.name === name) && card.shadowRoot.textContent.includes(name); };

async function mount(page, { fail = false } = {}) {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await loadCard(page, '<!doctype html><html><body><main><freshairiq-card id="card"></freshairiq-card></main></body></html>');
  await page.evaluate(({ fail }) => {
    window.__subs = [];
    window.__unsubscribed = 0;
    const connection = {
      subscribeMessage(callback, message) {
        window.__subs.push({ callback, message });
        if (fail) return Promise.reject(new Error('unknown command'));
        return Promise.resolve(() => { window.__unsubscribed += 1; });
      },
    };
    const status = { entity_id: 'sensor.freshairiq_status', state: 'ok', attributes: {
      status: 'ok', status_text: 'Alles gut', freshairiq_transport: 'status_v2', freshairiq_live_api: 'dashboard_ws_v1',
      freshairiq_entry_id: 'entry1', freshairiq_version: '0.26.5.3', output_language: 'de',
    } };
    window.__room = name => ({ key: 'bad', name, calculation_enabled: true, data_quality: 'ok', temperature: 21, humidity: 64,
      absolute_humidity: 11.8, action: 'Ventilate', potential_ml: 140, surface_rh: 78, mould_level: 'Low', active: false });
    window.__payload = name => ({ ...status.attributes, rooms: { bad: window.__room(name) }, room_sort_order: ['bad'],
      intelligent_recommendation: { kind: 'ventilate', title: 'Jetzt lüften', room_keys: ['bad'] } });
    const card = document.getElementById('card');
    card.setConfig({ dashboard_variant: 'classic' });
    card.hass = { states: { [status.entity_id]: status }, connection, language: 'de' };
  }, { fail });
  await until(page, () => window.__subs.length >= 1 && !!document.getElementById('card').shadowRoot.querySelector('ha-card'));
  return errors;
}

const text = page => page.locator('#card').evaluate(card => card.shadowRoot.textContent);
const roomName = page => page.locator('#card').evaluate(card => {
  const status = card._statusEntity();
  return status && status.attributes.rooms ? status.attributes.rooms.bad.name : null;
});

test('the card subscribes once and renders what the live channel pushes', async ({ page }) => {
  const errors = await mount(page);
  expect(await page.evaluate(() => window.__subs.map(s => s.message))).toEqual([{ type: 'freshairiq/dashboard/subscribe', entry_id: 'entry1' }]);
  expect(await text(page)).toContain('wartet');  // nothing pushed yet
  expect(await roomName(page)).toBe(null);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Badezimmer')));
  await until(page, liveRoom, 'Badezimmer');
  expect(await text(page)).not.toContain('wartet');
  expect(await roomName(page)).toBe('Badezimmer');
  // a new push re-renders; the subscription is not repeated
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Duschbad')));
  await until(page, liveRoom, 'Duschbad');
  expect(await roomName(page)).toBe('Duschbad');
  await page.evaluate(() => { const card = document.getElementById('card'); card.hass = { ...card._hass }; card._render(); });
  expect(await page.evaluate(() => window.__subs.length)).toBe(1);
  // leaving the dashboard ends the subscription; coming back subscribes again
  await page.evaluate(() => { const card = document.getElementById('card'); const parent = card.parentNode; parent.removeChild(card); window.__card = card; });
  expect(await page.evaluate(() => window.__unsubscribed)).toBe(1);
  await page.evaluate(() => { document.querySelector('main').appendChild(window.__card); window.__card._render(); });
  expect(await page.evaluate(() => window.__subs.length)).toBe(2);
  expect(errors).toEqual([]);
});

test('an open room view is updated live by a push', async ({ page }) => {
  await mount(page);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Badezimmer')));
  await until(page, liveRoom, 'Badezimmer');
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Gästebad')));
  await until(page, () => { const d = document.getElementById('card').shadowRoot.querySelector('.subdialog'); return !!d && d.textContent.includes('Gästebad'); });
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.subdialog').textContent)).toContain('Gästebad');
});

test('a failed subscription is retried later and the card stays usable', async ({ page }) => {
  const errors = await mount(page, { fail: true });
  await until(page, () => { const c = document.getElementById('card'); return c.shadowRoot.textContent.includes('Live-Verbindung zu FreshAirIQ gestört'); });
  // 0.26.5.4 (audit S13): no longer an empty "wartet" card – the limited view with a notice
  expect(await text(page)).toContain('Live-Verbindung zu FreshAirIQ gestört');
  await page.locator('#card').evaluate(card => card._render());
  expect(await page.evaluate(() => window.__subs.length)).toBe(1);  // no retry storm
  await page.locator('#card').evaluate(card => { card._liveRetryAt = 0; card._render(); });
  expect(await page.evaluate(() => window.__subs.length)).toBe(2);
  expect(errors).toEqual([]);
});


// 1.1.0 (community, Firefox): Home Assistant rejects the subscription with code 3 "Connection lost" while the
// connection drops; when it is ready again the classic card subscribes once more at once and shows live data
async function lostConnection(page) {
  const errors = await mount(page);
  await page.evaluate(() => {
    const card = document.getElementById('card'), listeners = new Set();
    window.__listeners = listeners;
    const connection = { connected: false,
      addEventListener(type, fn) { if (type === 'ready') listeners.add(fn); },
      removeEventListener(type, fn) { if (type === 'ready') listeners.delete(fn); },
      subscribeMessage(callback, message) {
        window.__subs.push({ callback, message });
        if (!connection.connected) return Promise.reject({ code: 3, message: 'Connection lost' });
        return Promise.resolve(() => { window.__unsubscribed += 1; });
      } };
    window.__connection = connection;
    card._stopLive(); card._live = null; card._liveFailed = false; card._liveRetryAt = 0; window.__subs = []; window.__unsubscribed = 0;
    card.hass = { ...card._hass, connection };
  });
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Live-Verbindung zu FreshAirIQ gestört'));
  return errors;
}

test('1.1.0: after "Connection lost" the classic card subscribes again when the connection is ready', async ({ page }) => {
  const errors = await lostConnection(page);
  expect(await page.evaluate(() => [window.__subs.length, window.__listeners.size])).toEqual([1, 1]);
  await page.locator('#card').evaluate(card => card._render());
  expect(await page.evaluate(() => window.__subs.length)).toBe(1);  // no retry storm while the connection is down
  const pause = await page.locator('#card').evaluate(card => card._liveRetryAt - Date.now());
  expect(pause).toBeGreaterThan(20000);
  await page.evaluate(() => { window.__connection.connected = true; for (const fn of [...window.__listeners]) fn(); });
  await until(page, () => window.__subs.length === 2);
  await page.evaluate(() => window.__subs[1].callback(window.__payload('Duschbad')));
  await until(page, () => !document.getElementById('card').shadowRoot.querySelector('ha-card').innerText.includes('Live-Verbindung zu FreshAirIQ gestört'));
  expect(await roomName(page)).toBe('Duschbad');
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('ha-card').innerText)).toContain('Jetzt lüften');
  // the running subscription keeps delivering and is not started twice
  expect(await page.evaluate(() => window.__listeners.size)).toBe(0);
  await page.evaluate(() => window.__subs[1].callback(window.__payload('Bad')));
  await until(page, () => { const s = document.getElementById('card')._statusEntity(); return s.attributes.rooms.bad.name === 'Bad'; });
  await page.locator('#card').evaluate(card => card._render());
  expect(await page.evaluate(() => [window.__subs.length, window.__unsubscribed])).toEqual([2, 0]);
  expect(errors).toEqual([]);
});

test('1.1.0: a classic card removed after "Connection lost" does not subscribe again', async ({ page }) => {
  const errors = await lostConnection(page);
  await page.evaluate(() => document.getElementById('card').remove());
  expect(await page.evaluate(() => window.__listeners.size)).toBe(0);
  await page.evaluate(() => { window.__connection.connected = true; for (const fn of [...window.__listeners]) fn(); });
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await page.evaluate(() => window.__subs.length)).toBe(1);
  expect(errors).toEqual([]);
});

// 0.26.5.4 (audit S13): without the live channel the card shows what the status sensor and the
// room entities still carry, says so, and returns to the full view with the first live push.
test('without the live channel the card shows the rooms from their entities with a notice', async ({ page }) => {
  const errors = await mount(page, { fail: true });
  await page.evaluate(() => {
    const card = document.getElementById('card');
    const room = { entity_id: 'sensor.bad_aktion', state: 'ventilate', attributes: { freshairiq_transport: 'room_v2', freshairiq_entry_id: 'entry1',
      freshairiq_room_key: 'bad', freshairiq_room_payload: window.__room('Badezimmer') } };
    card.hass = { ...card._hass, states: { ...card._hass.states, [room.entity_id]: room } };
    card._invalidateEntityCaches(); card._render();  // the room entity exists from the start in Home Assistant
  });
  await until(page, () => { const t = document.getElementById('card').shadowRoot.querySelector('ha-card').innerText;
    return t.includes('Live-Verbindung zu FreshAirIQ gestört') && t.includes('Badezimmer'); });
  const visible = () => page.locator('#card').evaluate(card => card.shadowRoot.querySelector('ha-card').innerText);
  expect(await visible()).toContain('Live-Verbindung zu FreshAirIQ gestört');
  expect(await visible()).toContain('Badezimmer');
  expect(await page.locator('#card').evaluate(card => card._statusEntity().attributes.freshairiq_live_unavailable)).toBe(true);
  // the retry succeeds: full view, no notice
  await page.evaluate(() => {
    const card = document.getElementById('card');
    card._hass.connection.subscribeMessage = (callback, message) => { window.__subs.push({ callback, message }); return Promise.resolve(() => {}); };
    card._liveRetryAt = 0; card._render();
  });
  await page.evaluate(() => window.__subs[window.__subs.length - 1].callback(window.__payload('Duschbad')));
  await until(page, () => !document.getElementById('card').shadowRoot.querySelector('ha-card').innerText.includes('Live-Verbindung zu FreshAirIQ gestört'));
  expect(await visible()).not.toContain('Live-Verbindung zu FreshAirIQ gestört');
  expect(await roomName(page)).toBe('Duschbad');
  expect(errors).toEqual([]);
});

test('a Home Assistant without the live command shows the limited view in English', async ({ page }) => {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await loadCard(page, '<!doctype html><html><body><main><freshairiq-card id="card"></freshairiq-card></main></body></html>');
  await page.evaluate(() => {
    const status = { entity_id: 'sensor.freshairiq_status', state: 'ok', attributes: { status: 'ok', status_text: 'All good', freshairiq_transport: 'status_v2',
      freshairiq_live_api: 'dashboard_ws_v1', freshairiq_entry_id: 'entry1', output_language: 'en' } };
    const card = document.getElementById('card');
    card.setConfig({});
    card.hass = { states: { [status.entity_id]: status }, connection: {}, language: 'en' };
  });
  await until(page, () => { const c = document.getElementById('card'); const h = c.shadowRoot && c.shadowRoot.querySelector('ha-card');
    return !!h && h.innerText.includes('Live connection to FreshAirIQ disrupted'); });
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('ha-card').innerText)).toContain('Live connection to FreshAirIQ disrupted');
  expect(errors).toEqual([]);
});


// 0.26.5.4 (audit F04): a payload of another FreshAirIQ entry is no working live channel – the notice stays
test('the notice stays when only a payload of another entry is left', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Badezimmer')));  // entry1 works
  await until(page, liveRoom, 'Badezimmer');
  await page.evaluate(() => {
    const card = document.getElementById('card');
    const status = card._hass.states['sensor.freshairiq_status'];
    const replaced = { ...status, attributes: { ...status.attributes, freshairiq_entry_id: 'entry2' } };
    card._hass.connection.subscribeMessage = (callback, message) => { window.__subs.push({ callback, message }); return Promise.reject(new Error('gone')); };
    card.hass = { ...card._hass, states: { 'sensor.freshairiq_status': replaced } };
  });
  await until(page, () => { const c = document.getElementById('card'); const s = c._statusEntity();
    return !!(s && s.attributes.freshairiq_live_unavailable) && c.shadowRoot.querySelector('ha-card').innerText.includes('Live-Verbindung zu FreshAirIQ gestört'); });
  expect(await page.locator('#card').evaluate(card => card._statusEntity().attributes.freshairiq_live_unavailable)).toBe(true);
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('ha-card').innerText)).toContain('Live-Verbindung zu FreshAirIQ gestört');
  expect(errors).toEqual([]);
});

// 0.26.7.2 (owner order 21.11., third): the full render and the live update of an open dialog merge the rooms the same way
// (_mergedRooms) – the room's own payload of the same entry wins over the dashboard's room, another entry and a room_v1 payload
// next to an entry are left out, the order stays the canonical one, total_water_ml is filled when missing.
test('room payloads merge the same way in the full render and in the live update of an open dialog', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(() => {
    const payload = window.__payload('Bad');
    payload.rooms.flur = { ...window.__room('Flur'), key: 'flur', sort_order: -1, temperature: 19.5, water_in_air_ml: 300 };
    payload.rooms.bad.water_in_air_ml = 500;
    payload.room_sort_order = ['flur', 'bad'];
    window.__subs[0].callback(payload);
    const card = document.getElementById('card');
    const entity = (id, transport, entry, room) => ({ entity_id: id, state: 'x', attributes: { freshairiq_transport: transport, freshairiq_entry_id: entry, freshairiq_room_key: room.key, freshairiq_room_payload: room } });
    window.__entities = temp => ({
      'sensor.bad_aktion': entity('sensor.bad_aktion', 'room_v2', 'entry1', { ...window.__room('Bad'), temperature: temp, water_in_air_ml: 500 }),
      'sensor.bad_other': entity('sensor.bad_other', 'room_v2', 'entry2', { ...window.__room('Bad (anderer Eintrag)'), temperature: 30.5 }),
      'sensor.bad_old': entity('sensor.bad_old', 'room_v1', null, { ...window.__room('Bad (alt)'), temperature: 31.5 }),
    });
    card.hass = { ...card._hass, states: { ...card._hass.states, ...window.__entities(23.5) } };
    card._invalidateEntityCaches(); card._render();
  });
  await until(page, () => document.getElementById('card').shadowRoot.querySelector('ha-card').textContent.includes('800 ml'));
  const merged = () => page.locator('#card').evaluate(card => { const data = card._collectLiveViewData();
    return { keys: data.rooms.map(r => r.key), bad: data.rooms.find(r => r.key === 'bad').temperature, name: data.rooms.find(r => r.key === 'bad').name, water: data.st.total_water_ml }; });
  expect(await merged()).toEqual({ keys: ['flur', 'bad'], bad: 23.5, name: 'Bad', water: 800 });
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('ha-card').textContent)).toContain('800 ml');
  // the rooms window drawn by the full render, then following a new reading of the room entity (live update, no full render)
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  const full = await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.subdialog').textContent);
  expect(/23[,.]5/.test(full) && /19[,.]5/.test(full) && !/3[01][,.]5/.test(full)).toBe(true);
  expect(full.indexOf('Flur') < full.indexOf('Bad')).toBe(true);
  await page.locator('#card').evaluate(card => { window.__dialog = card.shadowRoot.querySelector('.subdialog'); card.hass = { ...card._hass, states: { ...card._hass.states, ...window.__entities(24.5) } }; });
  await until(page, () => /24[,.]5/.test(document.getElementById('card').shadowRoot.querySelector('.subdialog').textContent));
  const dialog = await page.locator('#card').evaluate(card => ({ text: card.shadowRoot.querySelector('.subdialog').textContent, same: card.shadowRoot.querySelector('.subdialog') === window.__dialog }));
  expect(dialog.same && /24[,.]5/.test(dialog.text) && !/3[01][,.]5/.test(dialog.text)).toBe(true);
  expect(dialog.text.indexOf('Flur') < dialog.text.indexOf('Bad')).toBe(true);
  expect(await merged()).toEqual({ keys: ['flur', 'bad'], bad: 24.5, name: 'Bad', water: 800 });
  expect(errors).toEqual([]);
});

// 0.26.7.3 (issue #34 and audit): the room views say when the room's dehumidifier runs, and without the live channel the
// room's 14-day statistics come from the room history API (no recorder history); unknown values show as unavailable.
async function limited(page, room, api) {
  const errors = await mount(page, { fail: true });
  await page.evaluate(({ room, api }) => {
    const card = document.getElementById('card');
    window.__api = [];
    const entity = { entity_id: 'sensor.bad_aktion', state: 'ventilate', attributes: { freshairiq_transport: 'room_v2', freshairiq_entry_id: 'entry1',
      freshairiq_room_key: 'bad', freshairiq_room_payload: { ...window.__room('Badezimmer'), ...room } } };
    card.hass = { ...card._hass, callApi: (method, path) => { window.__api.push([method, path]); return api ? Promise.resolve(api) : Promise.reject(new Error('down')); },
      states: { ...card._hass.states, [entity.entity_id]: entity } };
    card._invalidateEntityCaches(); card._render();
  }, { room, api });
  await until(page, () => document.getElementById('card').shadowRoot.querySelector('ha-card').innerText.includes('Badezimmer'));
  return errors;
}

test('the room views show a running dehumidifier and hide it when it stops', async ({ page }) => {
  const errors = await limited(page, { dehumidifier_running: true }, null);
  const device = () => page.locator('#card').evaluate(card => [...card.shadowRoot.querySelectorAll('[data-device="dehumidifier"]')].map(n => n.textContent.trim()));
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  await until(page, () => document.getElementById('card').shadowRoot.querySelectorAll('[data-device="dehumidifier"]').length > 0);
  expect(await device()).toContain('Entfeuchter läuft');
  await page.locator('#card').evaluate(card => { card._info = 'room:bad'; card._render(); });
  await until(page, () => !!document.getElementById('card').shadowRoot.querySelector('.room-detail [data-device="dehumidifier"]'));
  await page.evaluate(() => {
    const card = document.getElementById('card'), entity = card._hass.states['sensor.bad_aktion'];
    const stopped = { ...entity, attributes: { ...entity.attributes, freshairiq_room_payload: { ...entity.attributes.freshairiq_room_payload, dehumidifier_running: false } } };
    card.hass = { ...card._hass, states: { ...card._hass.states, 'sensor.bad_aktion': stopped } };
    card._invalidateEntityCaches(); card._render();
  });
  await until(page, () => document.getElementById('card').shadowRoot.querySelectorAll('[data-device="dehumidifier"]').length === 0);
  expect(errors).toEqual([]);
});

// 1.0.1 (simon42): a monitor-only room (not in the calculation) shows its running dehumidifier in the room overview too –
// e.g. a Zigbee plug configured as the dehumidifier: on shows it, off and unavailable (false from FreshAirIQ) hide it
test('1.0.1: the room overview shows the running dehumidifier of a monitor-only room and hides it when it is off or unavailable', async ({ page }) => {
  const watch = { calculation_enabled: false, monitor_only: true, data_quality: 'monitor_only', action: 'Monitor only', active: false };
  const errors = await limited(page, { dehumidifier_running: true }, null);
  const shown = () => page.locator('#card').evaluate(card => [...card.shadowRoot.querySelectorAll('article.room [data-device="dehumidifier"]')].map(n => n.textContent.trim()));
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  await until(page, () => document.getElementById('card').shadowRoot.querySelectorAll('article.room').length > 0);
  expect(await shown()).toEqual(['Entfeuchter läuft']);
  const set = value => page.evaluate(([watch, value]) => {
    const card = document.getElementById('card'), entity = card._hass.states['sensor.bad_aktion'];
    const next = { ...entity, attributes: { ...entity.attributes, freshairiq_room_payload: { ...entity.attributes.freshairiq_room_payload, ...watch, dehumidifier_running: value } } };
    card.hass = { ...card._hass, states: { ...card._hass.states, 'sensor.bad_aktion': next } };
    card._invalidateEntityCaches(); card._render();
  }, [watch, value]);
  // the room is taken out of the calculation (monitor only): the running dehumidifier stays in the overview
  for (const [value, expected] of [[true, ['Entfeuchter läuft']], [false, []], [null, []], [true, ['Entfeuchter läuft']]]) {
    await set(value);
    await expect.poll(shown).toEqual(expected);
  }
  expect(errors).toEqual([]);
});

test('without the live channel the room statistics come from the room history API, unknown ones show as unavailable', async ({ page }) => {
  const history = [{ date: '2026-11-25', sessions: 2, removed_ml: 1250, ventilation_minutes: 18, cost: 0.12 }, { date: '2026-11-26', sessions: 1, removed_ml: 250, ventilation_minutes: 7, cost: 0.03 }];
  const errors = await limited(page, {}, { api: 'room_history_v1', rooms: { bad: { temperature_history_14d: [], humidity_history_14d: [], history_14d: history } } });
  await page.locator('#card').evaluate(card => { card._info = 'room:bad'; card._render(); });
  const stats = () => page.locator('#card').evaluate(card => ['balance_days', 'sessions', 'cost'].map(k => card.shadowRoot.querySelector(`.room-detail [data-explain="${k}"]`).innerText.replace(/\s+/g, ' ').trim()));
  await until(page, () => /3 Lüftungen/.test(document.getElementById('card').shadowRoot.querySelector('.room-detail [data-explain="sessions"]').innerText.replace(/\s+/g, ' ')));
  const [balance, sessions, cost] = await stats();
  expect(balance).toMatch(/1,50 l/); expect(sessions).toMatch(/^3 Lüftungen · 25 min/); expect(cost).toMatch(/0,15 €/);
  expect(await page.evaluate(() => window.__api.filter(([, path]) => path.startsWith('freshairiq/room-history')))).toEqual([['GET', 'freshairiq/room-history/entry1?room=bad']]);
  // the API has no statistics for this room: unavailable, never a made-up zero
  await page.locator('#card').evaluate(card => { card._roomHistoryCache = { bad: { at: Date.now(), data: { history_14d: null } } }; card._render(); });
  await until(page, () => document.getElementById('card').shadowRoot.querySelector('.room-detail [data-explain="sessions"]').innerText.includes('nicht verfügbar'));
  const missing = await stats();
  expect(missing[0]).toMatch(/^– .*nicht verfügbar/); expect(missing[1]).toBe('– Lüftungen · nicht verfügbar'); expect(missing[2]).toMatch(/^– /);
  expect(errors).toEqual([]);
});

// "Räume → Raumübersicht": the areas follow the order saved under "sort areas" (level_sort_order, untranslated);
// older payloads use "levels" as far as the names match. A live save with the overview open moves the existing blocks.
test('the room overview follows the saved area order (DE/EN, old payloads) and keeps every card once when it changes live', async ({ page }) => {
  const errors = await mount(page);
  const rooms = {
    wohnen: { key: 'wohnen', name: 'Wohnzimmer', floor: 'Erdgeschoss', sort_order: 0 },
    kueche: { key: 'kueche', name: 'Küche', floor: 'Erdgeschoss', sort_order: 1 },
    schlaf: { key: 'schlaf', name: 'Schlafzimmer', floor: 'Erster Stock', sort_order: 2 },
    kind: { key: 'kind', name: 'Kinderzimmer', floor: 'Erster Stock', sort_order: 3 },
    bad: { key: 'bad', name: 'Bad', floor: 'Erster Stock', sort_order: 4 },
    buero: { key: 'buero', name: 'Büro', floor: 'Zweiter Stock', sort_order: 5 },
  };
  const all = Object.fromEntries(Object.entries(rooms).map(([k, r]) => [k, { ...r, calculation_enabled: true, data_quality: 'ok', temperature: 21, humidity: 55,
    absolute_humidity: 10, action: 'Okay', potential_ml: 0, surface_rh: 60, mould_level: 'Low', active: false }]));
  await page.evaluate(all => { window.__all = all; }, all);
  const send = (extra) => page.evaluate(extra => window.__subs[0].callback({ ...window.__payload('Bad'), rooms: window.__all, room_sort_order: Object.keys(window.__all), ...extra }), extra);
  const blocks = () => page.locator('#card').evaluate(card => [...card.shadowRoot.querySelectorAll('.rooms-overview .floor-room-group')].map(g => ({
    floor: g.dataset.floorGroup, heading: g.querySelector('.floor-room-heading').textContent.trim(), rooms: [...g.querySelectorAll('[data-room]')].map(n => n.dataset.room) })));
  const saved = ['Zweiter Stock', 'Erster Stock', 'Erdgeschoss'];
  await send({ levels: saved, level_sort_order: saved });
  await until(page, () => !!document.getElementById('card')._statusEntity().attributes.rooms.buero);
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  expect(await blocks()).toEqual([
    { floor: 'Zweiter Stock', heading: 'Zweiter Stock', rooms: ['buero'] },
    { floor: 'Erster Stock', heading: 'Erster Stock', rooms: ['schlaf', 'kind', 'bad'] },
    { floor: 'Erdgeschoss', heading: 'Erdgeschoss', rooms: ['wohnen', 'kueche'] },
  ]);
  // a live save with the overview open: new order and one room moved upstairs – every card once, under its area, usable
  await page.locator('#card').evaluate(card => { const b = card.shadowRoot.querySelector('[data-room="kind"]'); b.focus(); window.__kind = b; card.shadowRoot.querySelector('.subdialog').scrollTop = 40; });
  const moved = { ...all, bad: { ...all.bad, floor: 'Zweiter Stock' } };
  await page.evaluate(moved => { window.__all = moved; }, moved);
  await send({ levels: ['Erdgeschoss', 'Zweiter Stock', 'Erster Stock'], level_sort_order: ['Erdgeschoss', 'Zweiter Stock', 'Erster Stock'] });
  await until(page, () => { const g = document.getElementById('card').shadowRoot.querySelector('.rooms-overview .floor-room-group'); return !!g && g.dataset.floorGroup === 'Erdgeschoss'; });
  expect(await blocks()).toEqual([
    { floor: 'Erdgeschoss', heading: 'Erdgeschoss', rooms: ['wohnen', 'kueche'] },
    { floor: 'Zweiter Stock', heading: 'Zweiter Stock', rooms: ['bad', 'buero'] },
    { floor: 'Erster Stock', heading: 'Erster Stock', rooms: ['schlaf', 'kind'] },
  ]);
  const kept = await page.locator('#card').evaluate(card => ({ same: card.shadowRoot.querySelector('[data-room="kind"]') === window.__kind,
    focused: card.shadowRoot.activeElement === window.__kind, cards: card.shadowRoot.querySelectorAll('.rooms-overview [data-room]').length }));
  expect(kept).toEqual({ same: true, focused: true, cards: 6 });
  await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.rooms-overview [data-room="bad"]').click());
  await until(page, () => document.getElementById('card')._info === 'room:bad');
  // English: "levels" translated, the room floor and level_sort_order stay German – the order still holds
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  await send({ output_language: 'en', levels: ['Ground floor', 'Second floor', 'First floor'], level_sort_order: ['Erdgeschoss', 'Zweiter Stock', 'Erster Stock'] });
  await until(page, () => document.getElementById('card')._statusEntity().attributes.output_language === 'en');
  expect((await blocks()).map(b => b.floor)).toEqual(['Erdgeschoss', 'Zweiter Stock', 'Erster Stock']);
  // an older payload without level_sort_order: "levels" decides as far as it matches; unknown areas follow in their order
  await page.evaluate(() => { window.__all = { ...window.__all, keller: { ...window.__all.wohnen, key: 'keller', name: 'Keller', floor: 'Keller', sort_order: 9 } }; });
  await page.locator('#card').evaluate(card => { card._info = null; card._render(); });
  await send({ output_language: 'de', levels: ['Erster Stock', 'Erdgeschoss'], level_sort_order: undefined });
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  expect((await blocks()).map(b => b.floor)).toEqual(['Erster Stock', 'Erdgeschoss', 'Zweiter Stock', 'Keller']);
  expect(errors).toEqual([]);
});

// 1.0.1 (community): the automation lock shows on the start view (classic and IQ) with the sources holding it – live, also
// without a running airing, for one and several sources; off, unavailable, missing or another entry's lock show nothing.
test('1.0.1: the automation lock and its sources show live on the start view of both designs', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Bad')));
  await until(page, liveRoom, 'Bad');
  await page.evaluate(() => {
    window.__lock = (state, attributes = {}, entry = 'entry1') => ({ entity_id: 'binary_sensor.freshairiq_automationssperre', state,
      attributes: { freshairiq_entity_key: 'automation_lock', freshairiq_entry_id: entry, configured: true, ...attributes } });
    window.__set = states => { const card = document.getElementById('card'); card.hass = { ...card._hass, states: { ...card._hass.states, ...states } }; };
    window.__set({ 'input_boolean.urlaub': { entity_id: 'input_boolean.urlaub', state: 'on', attributes: { friendly_name: 'Urlaub' } },
      'timer.putzen': { entity_id: 'timer.putzen', state: 'active', attributes: {} },
      'binary_sensor.freshairiq_automationssperre': window.__lock('off', { lock_entity: 'input_boolean.urlaub', lock_entity_state: 'off' }) });
    document.getElementById('card').setConfig({ dashboard_variant: 'classic' });   // the dashboard is opened with the lock entity there
  });
  const hint = () => page.locator('#card').evaluate(card => { const n = card.shadowRoot.querySelector('.faiq-lock'); return n ? n.textContent.trim() : null; });
  const shown = want => until(page, want => { const n = document.getElementById('card').shadowRoot.querySelector('.faiq-lock'); return want === null ? !n : !!n && n.textContent.includes(want); }, want);
  expect(await hint()).toBe(null);
  // one source: on → the hint with its name, at once (no airing running)
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('on', { lock_entity: 'input_boolean.urlaub', lock_entity_state: 'on' }) }));
  await shown('Urlaub');
  expect(await hint()).toBe('Automationssperre aktiv · Urlaub');
  expect(await page.locator('#card').evaluate(card => !!card.shadowRoot.querySelector('.faiq-lock ha-icon[icon="mdi:lock"]'))).toBe(true);
  // several sources: the active ones; an entity without a name shows its ID
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('on', { lock_entity: 'input_boolean.urlaub',
    lock_entities: ['input_boolean.urlaub', 'timer.putzen', 'input_boolean.gaeste'], active_lock_entities: ['input_boolean.urlaub', 'timer.putzen'] }) }));
  await shown('timer.putzen');
  expect(await hint()).toBe('Automationssperre aktiv · Urlaub, timer.putzen');
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('on', { lock_entity: 'input_boolean.urlaub',
    lock_entities: ['input_boolean.urlaub', 'timer.putzen'], active_lock_entities: ['timer.putzen'] }) }));
  await until(page, () => document.getElementById('card').shadowRoot.querySelector('.faiq-lock').textContent.trim() === 'Automationssperre aktiv · timer.putzen');
  // the IQ design shows the same
  await page.locator('#card').evaluate(card => { card.setConfig({ dashboard_variant: 'iq' }); });
  await until(page, () => { const c = document.getElementById('card').shadowRoot; return !!c.querySelector('.iq-variant') && !!c.querySelector('.faiq-lock'); });
  expect(await hint()).toBe('Automationssperre aktiv · timer.putzen');
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('off', { lock_entity: 'input_boolean.urlaub' }) }));
  await shown(null);
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('on', { lock_entity: 'input_boolean.urlaub' }) }));
  await shown('Urlaub');
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('unavailable', { lock_entity: 'input_boolean.urlaub' }) }));
  await shown(null);
  // another FreshAirIQ entry's lock is not this card's
  await page.evaluate(() => window.__set({ 'binary_sensor.freshairiq_automationssperre': window.__lock('on', { lock_entity: 'input_boolean.urlaub' }, 'entry2') }));
  await page.locator('#card').evaluate(card => card._render());
  expect(await hint()).toBe(null);
  // the entity removed, later created anew under another ID (first source saved): shown with that very HA update
  await page.evaluate(() => { const card = document.getElementById('card'); const states = { ...card._hass.states }; delete states['binary_sensor.freshairiq_automationssperre'];
    card.hass = { ...card._hass, states }; });
  await shown(null);
  await page.evaluate(() => window.__set({ 'binary_sensor.automation_lock_2': { ...window.__lock('on', { lock_entity: 'input_boolean.urlaub' }), entity_id: 'binary_sensor.automation_lock_2' } }));
  await shown('Urlaub');
  expect(await hint()).toBe('Automationssperre aktiv · Urlaub');
  // renamed (new entity ID, the old one gone) and a source renamed: followed at once
  await page.evaluate(() => { const card = document.getElementById('card'); const states = { ...card._hass.states }; const lock = states['binary_sensor.automation_lock_2']; delete states['binary_sensor.automation_lock_2'];
    states['binary_sensor.sperre'] = { ...lock, entity_id: 'binary_sensor.sperre' }; states['input_boolean.urlaub'] = { ...states['input_boolean.urlaub'], attributes: { friendly_name: 'Urlaubsmodus' } };
    card.hass = { ...card._hass, states }; });
  await shown('Urlaubsmodus');
  expect(await hint()).toBe('Automationssperre aktiv · Urlaubsmodus');
  await page.evaluate(() => window.__set({ 'binary_sensor.sperre': { ...window.__lock('off', { lock_entity: 'input_boolean.urlaub' }), entity_id: 'binary_sensor.sperre' } }));
  await shown(null);
  expect(errors).toEqual([]);
});

// 1.0.1 (fix): long names and entity IDs wrap inside the card at 320 px.
test('1.0.1: long lock source names and entity IDs wrap inside the card at 320 px', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const errors = await mount(page);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Bad')));
  await until(page, liveRoom, 'Bad');
  await page.evaluate(() => { const card = document.getElementById('card');
    card.hass = { ...card._hass, states: { ...card._hass.states,
      'input_boolean.sehr_lange_sperrquelle_fuer_den_urlaub_und_die_ferienwohnung_im_obergeschoss': { entity_id: 'input_boolean.sehr_lange_sperrquelle_fuer_den_urlaub_und_die_ferienwohnung_im_obergeschoss', state: 'on', attributes: {} },
      'input_boolean.gaeste': { entity_id: 'input_boolean.gaeste', state: 'on', attributes: { friendly_name: 'Gästemodus für die Einliegerwohnung mit sehr langem Anzeigenamen' } },
      'binary_sensor.freshairiq_automationssperre': { entity_id: 'binary_sensor.freshairiq_automationssperre', state: 'on', attributes: { freshairiq_entity_key: 'automation_lock', freshairiq_entry_id: 'entry1',
        lock_entities: ['input_boolean.sehr_lange_sperrquelle_fuer_den_urlaub_und_die_ferienwohnung_im_obergeschoss', 'input_boolean.gaeste'],
        active_lock_entities: ['input_boolean.sehr_lange_sperrquelle_fuer_den_urlaub_und_die_ferienwohnung_im_obergeschoss', 'input_boolean.gaeste'] } } } }; });
  await until(page, () => !!document.getElementById('card').shadowRoot.querySelector('.faiq-lock'));
  const look = await page.locator('#card').evaluate(card => { const n = card.shadowRoot.querySelector('.faiq-lock'), host = card.shadowRoot.querySelector('.card').getBoundingClientRect(), r = n.getBoundingClientRect();
    return { inside: r.left >= host.left - 0.5 && r.right <= host.right + 0.5, overflow: n.scrollWidth - n.clientWidth, lines: Math.round(r.height), text: n.textContent };
  });
  expect(look.inside).toBe(true);
  expect(look.overflow).toBeLessThanOrEqual(0);
  expect(look.lines).toBeGreaterThan(40);
  expect(look.text).toContain('input_boolean.sehr_lange_sperrquelle_fuer_den_urlaub_und_die_ferienwohnung_im_obergeschoss, Gästemodus für die Einliegerwohnung mit sehr langem Anzeigenamen');
  expect(errors).toEqual([]);
});

test('1.0.1: the automation lock hint in English', async ({ page }) => {
  await mount(page);
  await page.evaluate(() => {
    const card = document.getElementById('card');
    card.hass = { ...card._hass, language: 'en', locale: { language: 'en' }, states: { ...card._hass.states,
      'input_boolean.holiday': { entity_id: 'input_boolean.holiday', state: 'on', attributes: { friendly_name: 'Holiday' } },
      'binary_sensor.freshairiq_automation_lock': { entity_id: 'binary_sensor.freshairiq_automation_lock', state: 'on',
        attributes: { freshairiq_entity_key: 'automation_lock', freshairiq_entry_id: 'entry1', lock_entity: 'input_boolean.holiday' } } } };
    window.__subs[0].callback({ ...window.__payload('Bath'), output_language: 'en' });
  });
  await until(page, () => { const n = document.getElementById('card').shadowRoot.querySelector('.faiq-lock'); return !!n && n.textContent.includes('Holiday'); });
  expect(await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.faiq-lock').textContent.trim())).toBe('Automation lock active · Holiday');
});
