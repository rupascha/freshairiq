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
  // the running subscription keeps delivering and is not started twice; the card watches for the next reconnect (1.1.1)
  expect(await page.evaluate(() => window.__listeners.size)).toBe(1);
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

// 1.1.1 (F02/F03): long timers of the page are recorded so the retry pause can be run out without waiting
async function recordPauses(page) {
  await page.evaluate(() => {
    const pending = new Map(), set = window.setTimeout.bind(window), clear = window.clearTimeout.bind(window);
    window.__pauses = pending;
    window.setTimeout = (fn, ms, ...args) => { const id = set(fn, ms, ...args); if (ms >= 20000) pending.set(id, fn); return id; };
    window.clearTimeout = id => { pending.delete(id); clear(id); };
    window.__runPauses = () => { const due = [...pending.values()]; pending.clear(); for (const fn of due) fn(); return due.length; };
  });
}

test('1.1.1: a retry pause of a lost connection does not rebuild the card after it is live again', async ({ page }) => {
  const errors = await mount(page);
  await recordPauses(page);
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
  await until(page, () => window.__subs.length === 1 && window.__pauses.size === 1);
  await page.evaluate(() => { window.__connection.connected = true; for (const fn of [...window.__listeners]) fn(); });
  await until(page, () => window.__subs.length === 2);
  await page.evaluate(() => window.__subs[1].callback(window.__payload('Duschbad')));
  await until(page, liveRoom, 'Duschbad');
  const renders = await page.locator('#card').evaluate(card => { card.__renders = 0; const own = card._renderImpl; card._renderImpl = function () { card.__renders += 1; return own.call(this); }; return card.__renders; });
  expect(await page.evaluate(() => window.__runPauses())).toBe(0);   // the pause of the failed attempt is gone
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await page.locator('#card').evaluate(card => card.__renders)).toBe(renders);
  expect(await page.evaluate(() => [window.__subs.length, window.__unsubscribed])).toEqual([2, 0]);
  expect(errors).toEqual([]);
});

test('1.1.1: "Connection lost" arriving after the connection is back subscribes again at once, once', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(() => {
    const card = document.getElementById('card'), listeners = new Set();
    window.__listeners = listeners; window.__failures = 2;
    // the connection is up again when the rejection of the attempt made during the drop is handled
    const connection = { connected: true,
      addEventListener(type, fn) { if (type === 'ready') listeners.add(fn); },
      removeEventListener(type, fn) { if (type === 'ready') listeners.delete(fn); },
      subscribeMessage(callback, message) {
        window.__subs.push({ callback, message });
        if (window.__failures > 0) { window.__failures -= 1; return Promise.reject({ code: 3, message: 'Connection lost' }); }
        return Promise.resolve(() => { window.__unsubscribed += 1; });
      } };
    window.__connection = connection;
    card._stopLive(); card._live = null; card._liveFailed = false; card._liveRetryAt = 0; window.__subs = []; window.__unsubscribed = 0;
    card.hass = { ...card._hass, connection };
  });
  await until(page, () => window.__subs.length === 2);   // no ready event follows: the second attempt runs without one
  await page.evaluate(() => new Promise(done => setTimeout(done, 200)));
  // a second rejection right away does not start a loop; the card waits for the retry pause or the next ready
  expect(await page.evaluate(() => [window.__subs.length, window.__listeners.size])).toEqual([2, 1]);
  expect(await page.locator('#card').evaluate(card => card._liveRetryAt - Date.now())).toBeGreaterThan(20000);
  await page.evaluate(() => { for (const fn of [...window.__listeners]) fn(); });
  await until(page, () => window.__subs.length === 3);
  await page.evaluate(() => window.__subs[2].callback(window.__payload('Duschbad')));
  await until(page, liveRoom, 'Duschbad');
  expect(errors).toEqual([]);
});

test('1.1.1: an open window survives a lost and restored live connection with its scroll position', async ({ page }) => {
  const errors = await mount(page);
  await recordPauses(page);
  await page.evaluate(() => {
    window.__subs[0].callback({ ...window.__payload('Bad'), rooms: Object.fromEntries(Array.from({ length: 24 }, (_, i) => [`r${i}`, { ...window.__room(`Raum ${i}`), key: `r${i}` }])),
      room_sort_order: Array.from({ length: 24 }, (_, i) => `r${i}`) });
  });
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Raum 23'));
  await page.locator('#card').evaluate(card => { card._info = 'rooms'; card._render(); });
  const scroller = '.subdialog';
  await page.locator('#card').evaluate((card, sel) => { const el = card.shadowRoot.querySelector(sel); el.scrollTop = 400; }, scroller);
  const before = await page.locator('#card').evaluate((card, sel) => { const el = card.shadowRoot.querySelector(sel); el.__mark = 1; return el.scrollTop; }, scroller);
  expect(before).toBeGreaterThan(100);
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
    card._stopLive(); card._liveRetryAt = 0; window.__subs = [];
    card.hass = { ...card._hass, connection };
  });
  await until(page, () => window.__subs.length === 1 && window.__listeners.size === 1);
  await page.evaluate(() => { window.__connection.connected = true; for (const fn of [...window.__listeners]) fn(); });
  await until(page, () => window.__subs.length === 2);
  await page.evaluate(() => window.__subs[1].callback({ ...window.__payload('Bad'), rooms: Object.fromEntries(Array.from({ length: 24 }, (_, i) => [`r${i}`, { ...window.__room(`Raum ${i}`), key: `r${i}`, humidity: 70 }])),
    room_sort_order: Array.from({ length: 24 }, (_, i) => `r${i}`) }));
  await page.evaluate(() => window.__runPauses());
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  const after = await page.locator('#card').evaluate((card, sel) => { const el = card.shadowRoot.querySelector(sel); return el && [card._info, el.__mark, el.scrollTop]; }, scroller);
  expect(after).toEqual(['rooms', 1, before]);
  expect(errors).toEqual([]);
});

// 1.1.1 (F02): after a Home Assistant restart the frontend reconnects before FreshAirIQ is loaded. Home Assistant's own
// resubscribe then fails without telling the card, so the live values stood still until the page was loaded again.
// The stub keeps those semantics: a resubscribe it makes itself dies silently while FreshAirIQ is not loaded.
async function restartable(page) {
  await page.evaluate(() => {
    const card = document.getElementById('card'), listeners = new Set();
    window.__listeners = listeners; window.__loaded = true; window.__active = [];
    const connection = { connected: true,
      addEventListener(type, fn) { if (type === 'ready') listeners.add(fn); },
      removeEventListener(type, fn) { if (type === 'ready') listeners.delete(fn); },
      subscribeMessage(callback, message, options) {
        window.__subs.push({ callback, message, options });
        if (!window.__loaded) return Promise.reject({ code: 'not_loaded', message: 'FreshAirIQ is not loaded' });
        const entry = { callback, options };
        window.__active.push(entry);
        return Promise.resolve(() => { window.__active = window.__active.filter(e => e !== entry); window.__unsubscribed += 1; });
      } };
    window.__restart = () => {
      const kept = window.__active.filter(e => !e.options || e.options.resubscribe !== false);
      window.__active = window.__loaded ? kept : [];   // the server lost every subscription; a failed resubscribe is silent
      for (const fn of [...listeners]) fn();
    };
    window.__push = payload => { for (const e of window.__active) e.callback(payload); };
    window.__connection = connection;
    card._stopLive(); card._live = null; card._liveFailed = false; card._liveRetryAt = 0; window.__subs = []; window.__unsubscribed = 0;
    card.hass = { ...card._hass, connection };
  });
  await until(page, () => window.__active.length === 1);
}

test('1.1.1: live values continue after a Home Assistant restart that reconnects before FreshAirIQ is loaded', async ({ page }) => {
  const errors = await mount(page);
  await recordPauses(page);
  await restartable(page);
  await page.evaluate(() => window.__push(window.__payload('Bad')));
  await until(page, liveRoom, 'Bad');
  await page.evaluate(() => { window.__loaded = false; window.__restart(); });
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Live-Verbindung zu FreshAirIQ gestört'));
  expect(await page.evaluate(() => [window.__subs.length, window.__active.length])).toEqual([2, 0]);
  // the retry pause is over: its clock is moved on and its timer runs
  await page.evaluate(() => { window.__loaded = true; document.getElementById('card')._liveRetryAt = Date.now() - 1; window.__runPauses(); });
  await until(page, () => window.__active.length === 1);
  await page.evaluate(() => window.__push(window.__payload('Duschbad')));
  await until(page, liveRoom, 'Duschbad');
  expect(await page.evaluate(() => window.__subs.length)).toBe(3);
  expect(errors).toEqual([]);
});

test('1.1.1: a plain reconnect renews the live subscription exactly once', async ({ page }) => {
  const errors = await mount(page);
  await restartable(page);
  await page.evaluate(() => window.__restart());
  await until(page, () => window.__subs.length === 2);
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await page.evaluate(() => [window.__subs.length, window.__active.length, window.__listeners.size])).toEqual([2, 1, 1]);
  await page.evaluate(() => window.__push(window.__payload('Duschbad')));
  await until(page, liveRoom, 'Duschbad');
  await page.evaluate(() => document.getElementById('card').remove());
  expect(await page.evaluate(() => [window.__active.length, window.__listeners.size])).toEqual([0, 0]);
  expect(errors).toEqual([]);
});

// 1.1.1 (F03): a failed live update no longer closes the open window; a window that cannot be drawn comes back with
// "Try again". The error stays visible in both cases.
const manyRooms = (humidity = 60) => ({ ...window.__payload('Bad'), rooms: Object.fromEntries(Array.from({ length: 24 }, (_, i) => [`r${i}`, { ...window.__room(`Raum ${i}`), key: `r${i}`, humidity }])),
  room_sort_order: Array.from({ length: 24 }, (_, i) => `r${i}`) });

test('1.1.1: a failed live update keeps the open window with scroll and stack and shows the error in it', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(src => { window.__many = new Function(`return (${src})`)(); window.__subs[0].callback(window.__many(60)); }, manyRooms.toString());
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Raum 23'));
  await page.locator('#card').evaluate(card => { card._infoStack = ['next5']; card._info = 'rooms'; card._render(); });
  const before = await page.locator('#card').evaluate(card => { const el = card.shadowRoot.querySelector('.subdialog'); el.scrollTop = 300; el.__mark = 1; return el.scrollTop; });
  expect(before).toBeGreaterThan(100);
  await page.locator('#card').evaluate(card => { card.__panel = card._infoPanel; card._infoPanel = () => { throw new TypeError('boom'); }; });
  for (let i = 0; i < 20; i += 1) await page.evaluate(h => window.__subs[0].callback(window.__many(h)), 61 + i);
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  const failed = await page.locator('#card').evaluate(card => { const el = card.shadowRoot.querySelector('.subdialog');
    return [card._info, card._infoStack.join(), el.__mark, el.scrollTop, (el.querySelector('.faiq-render-notice') || {}).textContent || '', card.shadowRoot.querySelectorAll('.faiq-render-notice').length]; });
  expect(failed.slice(0, 4)).toEqual(['rooms', 'next5', 1, before]);
  expect(failed[4]).toContain('FAIQ-UI-RENDER-001');
  expect(failed[5]).toBe(1);
  // the next update that works removes the notice; the window was never closed
  await page.locator('#card').evaluate(card => { card._infoPanel = card.__panel; });
  await page.evaluate(() => window.__subs[0].callback(window.__many(90)));
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await page.locator('#card').evaluate(card => [card._info, card.shadowRoot.querySelectorAll('.faiq-render-notice').length])).toEqual(['rooms', 0]);
  expect(errors).toEqual([]);
});

test('1.1.1: a window that cannot be drawn falls back to the dashboard with the error; "Try again" opens it again', async ({ page }) => {
  const errors = await mount(page);
  await page.evaluate(() => window.__subs[0].callback(window.__payload('Bad')));
  await until(page, liveRoom, 'Bad');
  await page.locator('#card').evaluate(card => { card.__panel = card._infoPanel; let fail = true; card._infoPanel = function (...a) { if (fail) { fail = false; throw new TypeError('boom'); } return card.__panel.apply(this, a); }; card._infoStack = ['next5']; card._info = 'rooms'; card._render(); });
  expect(await page.locator('#card').evaluate(card => [card._info, (card.shadowRoot.querySelector('.faiq-render-notice') || {}).textContent || ''])).toEqual([null, expect.stringContaining('FAIQ-UI-RENDER-001')]);
  await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.faiq-render-retry').click());
  expect(await page.locator('#card').evaluate(card => [card._info, card._infoStack.join(), !!card.shadowRoot.querySelector('.subdialog'), card.shadowRoot.querySelectorAll('.faiq-render-notice').length])).toEqual(['rooms', 'next5', true, 0]);
  expect(errors).toEqual([]);
});

// 1.1.1 (connection switch): Home Assistant can hand the card a new connection object for the same FreshAirIQ entry
// while every sensor state stays the same. The card leaves the old subscription, its ready watch and its retry pause
// behind and subscribes exactly once on the new connection; whatever the old one delivers later is ignored.
// Everything goes through the hass setter, as in Home Assistant.
async function connections(page) {
  await page.evaluate(() => {
    window.__conns = {};
    window.__conn = (name, { connected = true, mode = 'ok' } = {}) => {
      const c = { name, connected, mode, subs: [], unsubscribed: 0, ready: new Set(), pending: [],
        addEventListener(type, fn) { if (type === 'ready') this.ready.add(fn); },
        removeEventListener(type, fn) { if (type === 'ready') this.ready.delete(fn); },
        subscribeMessage(callback, message, options) {
          const entry = { callback, message, options, active: false };
          this.subs.push(entry);
          if (this.mode === 'lost') return Promise.reject({ code: 3, message: 'Connection lost' });
          if (this.mode === 'refused') return Promise.reject({ code: 'not_loaded', message: 'FreshAirIQ is not loaded' });
          const done = () => { entry.active = true; return () => { entry.active = false; this.unsubscribed += 1; }; };
          if (this.mode === 'pending') return new Promise((resolve, reject) => this.pending.push({ resolve: () => resolve(done()), reject }));
          return Promise.resolve(done());
        } };
      window.__conns[name] = c;
      return c;
    };
    window.__switch = name => { const card = document.getElementById('card'); card.hass = { ...card._hass, connection: window.__conns[name] }; };
    window.__push = (name, i, room) => window.__conns[name].subs[i].callback(window.__payload(room));
    window.__counts = () => Object.fromEntries(Object.values(window.__conns).map(c => [c.name, [c.subs.length, c.subs.filter(s => s.active).length, c.unsubscribed, c.ready.size]]));
  });
}
const settleCard = page => page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));

test('1.1.1: a new connection object with the same entry and unchanged states ends the old subscription and makes one new', async ({ page }) => {
  const errors = await mount(page);
  await connections(page);
  await page.evaluate(() => { window.__conn('a'); window.__switch('a'); });
  await until(page, () => window.__conns.a.subs.length === 1);
  await page.evaluate(() => window.__push('a', 0, 'Bad A'));
  await until(page, liveRoom, 'Bad A');
  const states = await page.locator('#card').evaluate(card => card._hass.states);
  await page.evaluate(() => { window.__conn('b'); window.__switch('b'); });
  await until(page, () => window.__conns.b.subs.length === 1);
  await settleCard(page);
  // the states object is the same one – only the connection changed
  expect(await page.locator('#card').evaluate((card, s) => JSON.stringify(card._hass.states) === JSON.stringify(s), states)).toBe(true);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 1, 0, 1] });
  expect(await page.evaluate(() => window.__conns.b.subs[0].message)).toEqual({ type: 'freshairiq/dashboard/subscribe', entry_id: 'entry1' });
  expect(await page.evaluate(() => window.__conns.b.subs[0].options)).toEqual({ resubscribe: false });
  // until the new connection answers, the last payload only bridges the gap (as on a reconnect); the first push replaces it
  expect(await roomName(page)).toBe('Bad A');
  await page.evaluate(() => window.__push('b', 0, 'Bad B'));
  await until(page, liveRoom, 'Bad B');
  // a late push of the old connection changes nothing
  await page.evaluate(() => window.__push('a', 0, 'Bad alt'));
  await settleCard(page);
  expect(await roomName(page)).toBe('Bad B');
  expect(await text(page)).not.toContain('Bad alt');
  // a hass object with the same connection does not subscribe again
  await page.evaluate(() => window.__switch('b'));
  await settleCard(page);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 1, 0, 1] });
  // a new connection that refuses: the old payload is not kept as a live value; the sensor view and its notice show
  await page.evaluate(() => { window.__conn('e', { mode: 'refused' }); window.__switch('e'); });
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Live-Verbindung zu FreshAirIQ gestört'));
  expect(await roomName(page)).toBe(null);
  await page.evaluate(() => window.__push('b', 0, 'Bad alt'));
  await settleCard(page);
  expect(await roomName(page)).toBe(null);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 0, 1, 0], e: [1, 0, 0, 1] });
  expect(errors).toEqual([]);
});

test('1.1.1: a connection switch during the retry pause subscribes at once on the new connection', async ({ page }) => {
  const errors = await mount(page);
  await connections(page);
  await recordPauses(page);
  await page.evaluate(() => { window.__conn('a', { connected: false, mode: 'lost' }); window.__switch('a'); });
  await until(page, () => window.__conns.a.subs.length === 1 && window.__pauses.size === 1);
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Live-Verbindung zu FreshAirIQ gestört'));
  expect(await page.locator('#card').evaluate(card => card._liveRetryAt - Date.now())).toBeGreaterThan(20000);
  await page.evaluate(() => { window.__conn('b'); window.__switch('b'); });
  await until(page, () => window.__conns.b.subs.length === 1);
  await settleCard(page);
  // the old pause and the old ready watch are gone; no loop
  expect(await page.evaluate(() => [window.__pauses.size, window.__counts()])).toEqual([0, { a: [1, 0, 0, 0], b: [1, 1, 0, 1] }]);
  await page.evaluate(() => window.__push('b', 0, 'Bad B'));
  await until(page, liveRoom, 'Bad B');
  expect(await text(page)).not.toContain('Live-Verbindung zu FreshAirIQ gestört');
  // the old connection's ready event arrives late: nothing happens
  await page.evaluate(() => { window.__conns.a.connected = true; for (const fn of [...window.__conns.a.ready]) fn(); });
  await settleCard(page);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 0, 0], b: [1, 1, 0, 1] });
  expect(errors).toEqual([]);
});

test('1.1.1: a connection switch while the old subscription is still pending releases it once it resolves or fails', async ({ page }) => {
  const errors = await mount(page);
  await connections(page);
  await page.evaluate(() => { window.__conn('a', { mode: 'pending' }); window.__switch('a'); });
  await until(page, () => window.__conns.a.subs.length === 1);
  await page.evaluate(() => { window.__conn('b', { mode: 'pending' }); window.__switch('b'); });
  await until(page, () => window.__conns.b.subs.length === 1);
  // the old promise resolves late: released at once, no ready watch on the old connection
  await page.evaluate(() => window.__conns.a.pending[0].resolve());
  await settleCard(page);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 0, 0, 0] });
  await page.evaluate(() => window.__conns.b.pending[0].resolve());
  await until(page, () => window.__conns.b.ready.size === 1);
  await page.evaluate(() => window.__push('b', 0, 'Bad B'));
  await until(page, liveRoom, 'Bad B');
  // a third and a fourth connection: the second one's subscription ends, a late failure of the third is ignored
  await page.evaluate(() => { window.__conn('c', { mode: 'pending' }); window.__switch('c'); });
  await until(page, () => window.__conns.c.subs.length === 1);
  await page.evaluate(() => { window.__conn('d'); window.__switch('d'); });
  await until(page, () => window.__conns.d.subs.length === 1);
  await page.evaluate(() => window.__conns.c.pending[0].reject({ code: 3, message: 'Connection lost' }));
  await settleCard(page);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 0, 1, 0], c: [1, 0, 0, 0], d: [1, 1, 0, 1] });
  await page.evaluate(() => window.__push('d', 0, 'Bad D'));
  await until(page, liveRoom, 'Bad D');
  expect(errors).toEqual([]);
});

test('1.1.1: an open window stays open with its scroll position through a connection switch', async ({ page }) => {
  const errors = await mount(page);
  await connections(page);
  await page.evaluate(() => { window.__conn('a'); window.__switch('a'); });
  await until(page, () => window.__conns.a.subs.length === 1);
  await page.evaluate(src => { window.__many = new Function(`return (${src})`)(); window.__conns.a.subs[0].callback(window.__many(60)); }, manyRooms.toString());
  await until(page, () => document.getElementById('card').shadowRoot.textContent.includes('Raum 23'));
  await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('[data-info="moisture"]').click());
  await until(page, () => !!document.getElementById('card').shadowRoot.querySelector('.subdialog'));
  // a short window on every profile (a sheet of the shadow root outlives redrawn content)
  const before = await page.locator('#card').evaluate(card => { const sheet = new CSSStyleSheet(); sheet.replaceSync('.subdialog{max-height:220px!important;overflow:auto!important}');
    card.shadowRoot.adoptedStyleSheets = [...card.shadowRoot.adoptedStyleSheets, sheet];
    const el = card.shadowRoot.querySelector('.subdialog'); el.scrollTop = 120; el.__mark = 1; return [card._info, el.scrollTop]; });
  expect(before[1]).toBe(120);
  await page.evaluate(() => { window.__conn('b'); window.__switch('b'); });
  await until(page, () => window.__conns.b.subs.length === 1);
  await page.evaluate(() => window.__conns.b.subs[0].callback(window.__many(75)));
  await settleCard(page);
  const after = await page.locator('#card').evaluate(card => { const el = card.shadowRoot.querySelector('.subdialog'); return el && [card._info, el.__mark, el.scrollTop]; });
  expect(after).toEqual([before[0], 1, before[1]]);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [1, 0, 1, 0], b: [1, 1, 0, 1] });
  expect(errors).toEqual([]);
});

test('1.1.1: a removed card leaves no subscription, ready listener or timer on either connection; a reconnect of the same connection still works', async ({ page }) => {
  const errors = await mount(page);
  await connections(page);
  await recordPauses(page);
  await page.evaluate(() => { window.__conn('a'); window.__switch('a'); });
  await until(page, () => window.__conns.a.ready.size === 1);
  // a reconnect of the same connection object: renewed once on "ready" (1.1.1 own reconnect handling)
  await page.evaluate(() => { for (const fn of [...window.__conns.a.ready]) fn(); });
  await until(page, () => window.__conns.a.subs.length === 2 && window.__conns.a.ready.size === 1);
  expect(await page.evaluate(() => window.__counts())).toEqual({ a: [2, 1, 1, 1] });
  await page.evaluate(() => window.__push('a', 1, 'Bad A2'));
  await until(page, liveRoom, 'Bad A2');
  await page.evaluate(() => { window.__conn('b', { connected: false, mode: 'lost' }); window.__switch('b'); });
  await until(page, () => window.__conns.b.subs.length === 1 && window.__pauses.size === 1);
  await page.evaluate(() => document.getElementById('card').remove());
  await settleCard(page);
  expect(await page.evaluate(() => [window.__counts(), window.__pauses.size, window.__runPauses()])).toEqual([{ a: [2, 0, 2, 0], b: [1, 0, 0, 0] }, 0, 0]);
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
