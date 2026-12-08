// House map: seasonal flight and gift (state from freshairiq/house_map/subscribe, key "season"). Mount as in house.spec.mjs.
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { loadModule, settle } from './harness.mjs';
// the stand-alone frontend module, loaded explicitly as an ES module (the repository's package.json declares no
// "type": "module", so a static import of the .js file stops Playwright's collection with "Unexpected token 'export'")
const S = await import(`data:text/javascript;base64,${fs.readFileSync(new URL('../custom_components/freshairiq/frontend/freshairiq-house-season.js', import.meta.url)).toString('base64')}`);

const LAYOUT = {
  schema_version: 1, revision: 3, building: { north_deg: 0, units: 'm', north_confirmed: true },
  floors: [{ id: 'f_eg', name: 'EG', level_key: 'ground_floor', order: 0 }, { id: 'f_og', name: 'OG', level_key: 'upper_floor', order: 1 }],
  rooms: [
    { id: 'r_bad', room_key: 'bad', floor_id: 'f_eg', polygon: [[0, 4], [4, 4], [4, 8], [0, 8]], provenance: 'user' },
    { id: 'r_flur', room_key: 'flur', floor_id: 'f_eg', polygon: [[0, 0], [8, 0], [8, 4], [0, 4]], provenance: 'config' },
    { id: 'r_wohnen', room_key: 'wohnen', floor_id: 'f_eg', polygon: [[4, 4], [10, 4], [10, 7], [7, 7], [7, 10], [4, 10]], provenance: 'user' },
    { id: 'r_schlaf', room_key: 'schlaf', floor_id: 'f_og', polygon: [[0, 0], [5, 0], [4, 4], [0, 3]], provenance: 'user' },
  ],
  openings: [
    { id: 'o_bad', room_id: 'r_bad', edge: 2, offset: 0.5, width_m: null, kind: 'window', mechanics: 'unknown', contacts: ['binary_sensor.bad_fenster'] },
    { id: 'o_wohnen', room_id: 'r_wohnen', edge: 1, offset: 0.5, width_m: 1.2, kind: 'window', mechanics: 'turn_tilt', contacts: ['sensor.wohnen_lage'] },
    { id: 'd_bad', room_id: 'r_bad', edge: 0, offset: 0.5, width_m: null, kind: 'door', mechanics: 'door', contacts: ['binary_sensor.bad_tuer'] },
    { id: 'o_schlaf', room_id: 'r_schlaf', edge: 0, offset: 0.5, width_m: null, kind: 'window', mechanics: 'unknown', contacts: ['binary_sensor.schlaf_fenster'] },
  ],
  connections: [{ id: 'c1', a: 'r_flur', b: 'r_wohnen', kind: 'open_passage', confirmed: true }], shading: [],
};
const BASE_ROOM = JSON.parse(fs.readFileSync(new URL('./fixtures/house_room_payload.json', import.meta.url), 'utf8')).room;
const ACTION_CODE = { Close: 'close', Okay: 'okay', Ventilate: 'ventilate', Wait: 'wait' };
const room = (key, name, action, extra = {}) => ({ ...BASE_ROOM, key, name, action, house_aligned_action: ACTION_CODE[action], reason: `${name}: Grund`, ...extra });
const ROOMS = {
  bad: room('bad', 'Bad', 'Close', { house_aligned_action: 'close' }),
  flur: room('flur', 'Flur', 'Okay'),
  wohnen: room('wohnen', 'Wohnen', 'Ventilate', { contact_entities: ['sensor.wohnen_lage'] }),
  schlaf: room('schlaf', 'Schlafzimmer', 'Okay'),
};
const WIND = { available: true, reason: null, from_deg: 307, to_deg: 127, speed_ms: 5, gust_ms: null, unit: 'km/h', unit_assumed: false, calm: false,
  stale: false, age_s: 120, source: 'weather.home', label_en: 'NW', label_de: 'NW' };
const HOUSE = { house_map_api: 'house_map_v1', revision: 3, layout_usable: true, wind: WIND, rooms: {}, airflow: null };

async function mount(page, { config = { weather_info: ['compass'] }, reducedMotion = 'no-preference', lang = 'de', openError = null, season = null, viewport = null, stall = 0, admin = true } = {}) {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  if (viewport) await page.setViewportSize(viewport);
  await page.emulateMedia({ reducedMotion });
  await loadModule(page, '<!doctype html><html><body><main id="m"></main></body></html>', 'freshairiq-loader.js', 'freshairiq-house-card');
  await page.evaluate(async ({ config, LAYOUT, ROOMS, HOUSE, openError, lang, admin }) => {
    window.__subs = {}; window.__calls = []; window.__active = 0;
    window.__ROOMS = ROOMS; window.__HOUSE = HOUSE; window.__LANG = lang;
    const connection = { subscribeMessage(cb, msg) { window.__active += 1; window.__subs[msg.type] = cb; return Promise.resolve(() => { window.__active -= 1; }); } };
    const callWS = async msg => {
      const card = document.querySelector('freshairiq-house-card-impl');
      window.__calls.push({ ...JSON.parse(JSON.stringify(msg)), dialogOpen: !!(card && card.shadowRoot.querySelector('dialog.fqs-dlg[open]')) });
      if (msg.type === 'freshairiq/house_map/get') return { house_map_api: 'house_map_v1', entry_id: 'e1', revision: 3, layout: LAYOUT, issues: [], rooms: [], levels: [] };
      if (msg.type === 'freshairiq/house_map/season_place') return { result: 'ok' };
      if (msg.type === 'freshairiq/house_map/season_open') {
        if (openError) throw new Error(openError);
        window.__opened = window.__opened || new Set();
        const first = !window.__opened.has(msg.gift_id); window.__opened.add(msg.gift_id);
        return { result: first ? 'ok' : 'gone' };
      }
      throw new Error('unexpected');
    };
    const card = document.createElement('freshairiq-house-card');
    card.setConfig(config);
    document.getElementById('m').appendChild(card);
    card.hass = { connection, callWS, language: lang, locale: { language: lang }, user: { is_admin: admin } };
    await customElements.whenDefined('freshairiq-house-card-impl');
  }, { config, LAYOUT, ROOMS, HOUSE, openError, lang, admin });
  await page.waitForFunction(() => window.__subs['freshairiq/house_map/subscribe']);
  await page.evaluate(() => window.__subs['freshairiq/dashboard/subscribe']({ rooms: window.__ROOMS, output_language: window.__LANG }));
  if (stall) await page.evaluate(ms => {
    // a slow frame: the first plan measurement of the season layer keeps the main thread busy for `ms`
    const rect = Element.prototype.getBoundingClientRect;
    Element.prototype.getBoundingClientRect = function () {
      if (this.classList && this.classList.contains('fqs-layer')) {
        Element.prototype.getBoundingClientRect = rect;
        for (const until = performance.now() + ms; performance.now() < until;) { /* busy */ }
      }
      return rect.call(this);
    };
  }, stall);
  await push(page, season);
  return errors;
}
// one house map push; season "now" and flight times relative to the page's clock (offsets in ms)
async function push(page, season) {
  await page.evaluate(season => {
    const now = Date.now(), s = season && JSON.parse(JSON.stringify(season));
    if (s && s.flight) {
      window.__flightAt = { at: now, elapsed: (s.skew || 0) - s.flight.start };   // the flight's moment on Home Assistant's clock at this push
      s.flight.start = now + s.flight.start; s.flight.end = s.flight.start + 30000; s.now = now + (s.skew || 0); delete s.skew;
    }
    window.__subs['freshairiq/house_map/subscribe']({ ...window.__HOUSE, ...(s ? { season: s } : {}) });
  }, season);
  await settle(page, 120);
}
const impl = page => page.locator('freshairiq-house-card-impl');
const flight = (start, extra = {}) => ({ active: true, flight: { id: '2026-12-24T09', start, dir: 1, lane: 0.3, ...extra }, gift: null });
const GIFT = { id: 'g1', year: 2026, floor_id: null, x: null, y: null, rev: 0 };
const anim = page => impl(page).evaluate(el => {
  const fly = el.shadowRoot.querySelector('.fqs-fly');
  if (!fly) return null;
  const a = fly.getAnimations();
  // elapsed: the flight's real age at this reading (push offset plus the time the runner took since), whatever its speed
  return { count: el.shadowRoot.querySelectorAll('.fqs-fly').length, anims: a.length, t: a[0].currentTime, duration: a[0].effect.getTiming().duration, rtl: fly.classList.contains('rtl'),
    frames: a[0].effect.getKeyframes().map(k => k.transform), elapsed: window.__flightAt.elapsed + Date.now() - window.__flightAt.at };
});
// joined at its moment: not from second zero, and where the flight really is now (at most one frame behind, never ahead)
const joined = (a, from) => { expect(a.t).toBeGreaterThan(from - 500); expect(a.t).toBeGreaterThan(a.elapsed - 1000); expect(a.t).toBeLessThan(a.elapsed + 250); };
// screen boxes of the flight lane, the gift, the house, the controls and labels (page pixels)
const boxes = page => impl(page).evaluate(el => {
  const r = n => { const b = n.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom }; };
  const root = el.shadowRoot, fly = root.querySelector('.fqs-fly'), sky = root.querySelector('.fqs-sky'), gift = root.querySelector('.fqs-gift');
  const rooms = [...root.querySelectorAll('polygon.room')].map(r);
  const house = rooms.length ? { l: Math.min(...rooms.map(b => b.l)), t: Math.min(...rooms.map(b => b.t)), r: Math.max(...rooms.map(b => b.r)), b: Math.max(...rooms.map(b => b.b)) } : null;
  const controls = [...root.querySelectorAll('.topbar .warns > *, .topbar > :not(.warns), .mapbar .floors > *, .mapbar > :not(.floors), svg.plan .compass, svg.plan text, .wxside')].map(r).filter(b => b.r > b.l && b.b > b.t);
  const map = r(root.querySelector('.map'));
  // any point of the gift's square inside a room of the plan (the house itself, not its bounding box)
  let giftInHouse = false;
  if (gift) {
    const svg = root.querySelector('svg.plan'), inv = svg.getScreenCTM().inverse(), g = r(gift);
    for (let i = 0; i <= 4; i += 1) for (let j = 0; j <= 4; j += 1) {
      const p = new DOMPoint(g.l + (g.r - g.l) * i / 4, g.t + (g.b - g.t) * j / 4).matrixTransform(inv), pt = svg.createSVGPoint();
      pt.x = p.x; pt.y = p.y;
      if ([...root.querySelectorAll('polygon.room')].some(poly => poly.isPointInFill(pt))) giftInHouse = true;
    }
  }
  let lane = null;
  if (fly && sky) { const s = r(sky), m = new DOMMatrix(getComputedStyle(fly).transform); lane = { l: s.l, r: s.r, t: s.t + m.f, b: s.t + m.f + fly.offsetHeight }; }
  return { lane, sky: sky && r(sky), gift: gift && r(gift), giftInHouse, house, controls, map };
});
const overlap = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;

test('outside the season nothing is added: no layer, no style, no animation, still two subscriptions', async ({ page }) => {
  const errors = await mount(page);
  const state = await impl(page).evaluate(el => ({ layer: !!el.shadowRoot.querySelector('.fqs-layer'), style: [...el.shadowRoot.querySelectorAll('style')].some(s => s.textContent.includes('fqs-')),
    anims: el.shadowRoot.getAnimations ? el.shadowRoot.getAnimations().filter(a => String(a.animationName || '').startsWith('fqs')).length : 0 }));
  expect(state).toEqual({ layer: false, style: false, anims: 0 });
  // no channel of its own: the season part arrives with the house map's subscription
  expect(await page.evaluate(() => Object.keys(window.__subs).filter(t => t.startsWith('freshairiq/')).sort())).toEqual(['freshairiq/dashboard/subscribe', 'freshairiq/house_map/subscribe']);
  expect(await page.evaluate(() => window.__calls.filter(c => c.type.includes('season')).length)).toBe(0);
  expect(errors).toEqual([]);
});

test('a running flight lasts exactly 30 s, joins at its elapsed time and survives redraws without restarting', async ({ page }) => {
  const errors = await mount(page, { season: flight(-12000) });
  const a = await anim(page);
  expect(a.count).toBe(1);
  expect(a.duration).toBe(30000);
  joined(a, 12000);                                                       // opened mid-flight: not from second zero
  expect(a.rtl).toBe(false);
  const handle = await impl(page).evaluate(el => { window.__anim = el.shadowRoot.querySelector('.fqs-fly').getAnimations()[0]; return true; });
  expect(handle).toBe(true);
  // regular updates: a new room payload, the same season again, a floor switch
  await page.evaluate(() => window.__subs['freshairiq/dashboard/subscribe']({ rooms: { ...window.__ROOMS, flur: { ...window.__ROOMS.flur, temperature: 23.4 } }, output_language: 'de' }));
  await push(page, flight(-12500));
  await impl(page).evaluate(el => el.shadowRoot.querySelector('[data-floor="f_og"]').click());
  await settle(page, 150);
  const b = await anim(page);
  expect(b.count).toBe(1);
  expect(await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-fly').getAnimations()[0] === window.__anim)).toBe(true);
  expect(b.t).toBeGreaterThan(a.t);
  // another flight while one runs: still one sleigh
  await push(page, flight(-1000, { id: '2026-12-24T12' }));
  expect((await anim(page)).count).toBe(1);
  expect(errors).toEqual([]);
});

test('the flight lane crosses the free sky only: never the house, a label, the compass or a bar – phone and desktop', async ({ page }) => {
  for (const viewport of [{ width: 412, height: 915 }, { width: 1280, height: 900 }]) {
    await mount(page, { season: flight(-15000, { lane: 0.9 }), viewport });
    const box = await boxes(page);
    expect(box.lane).toBeTruthy();
    expect(box.lane.t).toBeGreaterThanOrEqual(box.map.t - 1); expect(box.lane.b).toBeLessThanOrEqual(box.map.b + 1);
    expect(overlap(box.lane, box.house)).toBe(false);
    for (const c of box.controls) expect(overlap(box.lane, c), JSON.stringify([viewport, c])).toBe(false);
    // from fully outside to fully outside the visible plan
    const frames = (await anim(page)).frames, first = Number(frames[0].match(/translate\(([-\d.]+)px/)[1]), last = Number(frames[frames.length - 1].match(/translate\(([-\d.]+)px/)[1]);
    expect(first).toBeLessThan(0); expect(last).toBeGreaterThanOrEqual(box.sky.r - box.sky.l);
  }
});

test('direction comes with the flight; an ended flight, reduced motion and "animation: false" show no sleigh', async ({ page }) => {
  await mount(page, { season: flight(-3000, { dir: -1 }) });
  const a = await anim(page);
  expect(a.rtl).toBe(true);
  expect(Number(a.frames[0].match(/translate\(([-\d.]+)px/)[1])).toBeGreaterThan(0);
  await push(page, flight(-31000, { id: '2026-12-24T15' }));
  expect(await anim(page)).toBeNull();
  await mount(page, { season: { ...flight(-3000), gift: { ...GIFT, floor_id: null } }, reducedMotion: 'reduce' });
  expect(await anim(page)).toBeNull();
  expect(await impl(page).evaluate(el => !!el.shadowRoot.querySelector('.fqs-gift'))).toBe(true);   // the gift still comes
  await mount(page, { season: flight(-3000), config: { animation: false } });
  expect(await anim(page)).toBeNull();
});

test('a flight read seconds after the map opened (slow runner): still at its real moment, not at a fixed window', async ({ page }) => {
  const errors = await mount(page, { season: flight(-12000) });
  await page.waitForTimeout(3000);
  const a = await anim(page);
  expect(a.elapsed).toBeGreaterThan(15000);
  joined(a, 12000);
  expect(a.t).toBeGreaterThan(14500);
  expect(errors).toEqual([]);
});

test('a far-off device clock: the flight runs on Home Assistant time', async ({ page }) => {
  // the page clock is 10 minutes behind Home Assistant; the flight began 8 s ago on Home Assistant's clock
  await mount(page, { season: { ...flight(600000 - 8000), skew: 600000 } });
  const a = await anim(page);
  joined(a, 8000);
});

test('a far-off device clock and a slow frame before the flight starts: the rendering time counts once', async ({ page }) => {
  // as above, with 400 ms of rendering between the measurement of the plan and the first frame of the flight
  await mount(page, { season: { ...flight(600000 - 8000), skew: 600000 }, stall: 400 });
  expect(await page.evaluate(() => Element.prototype.getBoundingClientRect.toString())).toContain('[native code]');
  const a = await anim(page);
  joined(a, 8000);
});

test('a waiting gift is placed from the drawn plan: outside the house, clear of walls and controls, fully visible, big enough', async ({ page }) => {
  for (const viewport of [{ width: 412, height: 915 }, { width: 1280, height: 900 }]) {
    const errors = await mount(page, { season: { active: true, flight: null, gift: GIFT }, viewport });
    const box = await boxes(page);
    expect(box.gift).toBeTruthy();
    expect(box.gift.r - box.gift.l).toBeGreaterThanOrEqual(44); expect(box.gift.b - box.gift.t).toBeGreaterThanOrEqual(44);
    expect(box.gift.l).toBeGreaterThanOrEqual(box.map.l); expect(box.gift.r).toBeLessThanOrEqual(box.map.r);
    expect(box.gift.t).toBeGreaterThanOrEqual(box.map.t); expect(box.gift.b).toBeLessThanOrEqual(box.map.b);
    for (const c of box.controls) expect(overlap(box.gift, c), JSON.stringify(c)).toBe(false);
    expect(box.giftInHouse).toBe(false);
    const place = (await page.evaluate(() => window.__calls)).filter(c => c.type === 'freshairiq/house_map/season_place');
    expect(place.length).toBe(1);
    expect(place[0]).toMatchObject({ gift_id: 'g1', floor_id: 'f_eg', rev: 0 });
    // the stored place lies outside every room of the floor, clear of the walls (plan coordinates)
    const polys = LAYOUT.rooms.filter(r => r.floor_id === 'f_eg').map(r => r.polygon);
    expect(S.worldOk([place[0].x, place[0].y], polys, 10)).toBe(true);
    for (const p of polys) { expect(S.inside([place[0].x, place[0].y], p)).toBe(false); }
    expect(errors).toEqual([]);
  }
});

test('a placed gift: shown on its floor only, kept across redraws; a place inside a changed plan is moved and stored again', async ({ page }) => {
  await mount(page, { season: { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 2 } } });
  const at = (await boxes(page)).gift;
  expect(at).toBeTruthy();
  await page.evaluate(() => window.__subs['freshairiq/dashboard/subscribe']({ rooms: window.__ROOMS, output_language: 'de' }));
  await push(page, { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 2 } });
  expect((await boxes(page)).gift).toEqual(at);
  await impl(page).evaluate(el => el.shadowRoot.querySelector('[data-floor="f_og"]').click());
  await settle(page, 120);
  const upstairs = await boxes(page);                     // the same open gift on the other floor, at a free place
  expect(upstairs.gift).toBeTruthy();
  expect(upstairs.giftInHouse).toBe(false);
  for (const c of upstairs.controls) expect(overlap(upstairs.gift, c), JSON.stringify(c)).toBe(false);
  expect(upstairs.gift.l).toBeGreaterThanOrEqual(upstairs.map.l + 10); expect(upstairs.gift.r).toBeLessThanOrEqual(upstairs.map.r - 10);
  await impl(page).evaluate(el => el.shadowRoot.querySelector('[data-floor="f_eg"]').click());
  await settle(page, 120);
  expect((await boxes(page)).gift).toEqual(at);
  expect((await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_place'))).toEqual([]);
  // the plan changed: the stored place is now inside a room
  await push(page, { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 5, y: 5, rev: 3 } });
  const moved = (await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_place'));
  expect(moved.length).toBe(1);
  expect(moved[0]).toMatchObject({ gift_id: 'g1', floor_id: 'f_eg', rev: 3 });
  expect((await boxes(page)).gift).toBeTruthy();
  // its floor was deleted from the plan: placed again on the floor shown
  await push(page, { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_gone', x: 1, y: 1, rev: 4 } });
  expect((await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_place')).pop()).toMatchObject({ floor_id: 'f_eg', rev: 4 });
});

test('no free place: nothing is forced and nothing is stored; the gift keeps waiting', async ({ page }) => {
  await mount(page, { season: { active: true, flight: null, gift: GIFT }, viewport: { width: 412, height: 915 } });
  const free = S.findSpot({ area: { l: 0, t: 0, r: 100, b: 100 }, obstacles: [{ l: 0, t: 0, r: 100, b: 100 }], size: 44 });
  expect(free).toBeNull();
  expect(S.findSpot({ area: { l: 0, t: 0, r: 60, b: 60 }, polygons: [[[0, 0], [60, 0], [60, 60], [0, 60]]], size: 44 })).toBeNull();
  // a card so narrow that no free square is left beside the house
  await page.setViewportSize({ width: 150, height: 300 });
  await page.evaluate(() => { window.__calls = []; });
  await push(page, { active: true, flight: null, gift: { ...GIFT, id: 'g2' } });
  await settle(page, 200);
  const calls = (await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_place'));
  const shown = (await boxes(page)).gift;
  if (shown) expect(calls.length).toBe(1); else expect(calls.length).toBe(0);
});

test('opening the gift: the greeting follows the confirmed "ok"; then the gift disappears (German)', async ({ page }) => {
  const errors = await mount(page, { season: { active: true, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-gift').click());
  await settle(page, 120);
  const dlg = await impl(page).evaluate(el => { const d = el.shadowRoot.querySelector('dialog.fqs-dlg'); return d && { open: d.open, text: d.textContent }; });
  expect(dlg.open).toBe(true);
  for (const line of ['🎄 Frohe Weihnachten! 🎄', 'Auch frische Luft gehört zu einem gemütlichen Zuhause.', 'Vielen Dank, dass du FreshAirIQ zu einem Teil deines Zuhauses gemacht hast und dieses Projekt auf seinem Weg begleitest.',
    'Ich wünsche dir und deinen Liebsten wunderschöne Weihnachten, besinnliche Feiertage und viele gemütliche Stunden in eurem Zuhause.', 'Genießt die gemeinsame Zeit, bleibt gesund und lasst es euch gut gehen!', 'Herzliche Weihnachtsgrüße', 'FreshAirIQ 💙']) {
    expect(dlg.text).toContain(line);
  }
  const opened = (await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_open'));
  expect(opened).toEqual([{ type: 'freshairiq/house_map/season_open', gift_id: 'g1', dialogOpen: false }]);   // asked before any greeting
  expect((await boxes(page)).gift).toBeNull();
  await page.keyboard.press('Escape');
  await settle(page, 80);
  expect(await impl(page).evaluate(el => !!el.shadowRoot.querySelector('dialog.fqs-dlg'))).toBe(false);
  expect(errors).toEqual([]);
});

test('a failed save shows no greeting and the gift stays tappable; quick double clicks ask once; "gone" hides it; English', async ({ page }) => {
  await mount(page, { lang: 'en', openError: 'down', season: { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  await impl(page).evaluate(el => { const g = el.shadowRoot.querySelector('.fqs-gift'); g.click(); g.click(); });
  await settle(page, 120);
  expect(await impl(page).evaluate(el => !!el.shadowRoot.querySelector('dialog.fqs-dlg'))).toBe(false);
  expect((await page.evaluate(() => window.__calls)).filter(c => c.type.endsWith('season_open')).length).toBe(1);
  expect((await boxes(page)).gift).toBeTruthy();   // not lost: Home Assistant still has it
  expect(await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-gift').getAttribute('aria-label'))).toBe('A golden gift');
  // the connection is back: the same gift opens with the English greeting
  await impl(page).evaluate(el => { el._hass = { ...el._hass, callWS: async msg => (msg.type.endsWith('season_open') ? { result: 'ok' } : {}) }; el.shadowRoot.querySelector('.fqs-gift').click(); });
  await settle(page, 120);
  const text = await impl(page).evaluate(el => el.shadowRoot.querySelector('dialog.fqs-dlg').textContent);
  for (const line of ['🎄 Merry Christmas! 🎄', 'Fresh air is part of a cozy home, too.', 'Thank you for making FreshAirIQ a part of your home and for being part of this project’s journey.',
    'I wish you and your loved ones a wonderful Christmas, peaceful holidays, and many cozy moments at home.', 'Enjoy your time together, stay healthy, and take care!', 'Warm Christmas wishes,', 'FreshAirIQ 💙']) {
    expect(text).toContain(line);
  }
  // already opened elsewhere: the stale gift disappears without a greeting
  await mount(page, { season: { active: true, flight: null, gift: { ...GIFT, id: 'g9', floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  await page.evaluate(() => { window.__opened = new Set(['g9']); });
  await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-gift').click());
  await settle(page, 120);
  expect(await impl(page).evaluate(el => !!el.shadowRoot.querySelector('dialog.fqs-dlg'))).toBe(false);
  expect((await boxes(page)).gift).toBeNull();
});

test('two views of the same gift clicked at once: at most one greeting', async ({ page }) => {
  await mount(page, { season: { active: true, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  // a second map on the same dashboard (its own connection, the same Home Assistant behind it)
  await page.evaluate(async () => {
    const first = document.querySelector('freshairiq-house-card-impl'), hass = first._hass, subs = {};
    const card = document.createElement('freshairiq-house-card');
    card.setConfig({});
    document.getElementById('m').appendChild(card);
    card.hass = { ...hass, connection: { subscribeMessage(cb, msg) { subs[msg.type] = cb; return Promise.resolve(() => {}); } } };
    await customElements.whenDefined('freshairiq-house-card-impl');
    await new Promise(r => { const t = () => (subs['freshairiq/house_map/subscribe'] ? r() : setTimeout(t, 20)); t(); });
    subs['freshairiq/dashboard/subscribe']({ rooms: window.__ROOMS, output_language: 'de' });
    subs['freshairiq/house_map/subscribe']({ ...window.__HOUSE, season: first._house.season });
  });
  await settle(page, 300);
  const result = await page.evaluate(async () => {
    const cards = [...document.querySelectorAll('freshairiq-house-card-impl')];
    cards.forEach(c => c.shadowRoot.querySelector('.fqs-gift').click());
    await new Promise(r => setTimeout(r, 300));
    return { cards: cards.length, greetings: cards.filter(c => c.shadowRoot.querySelector('dialog.fqs-dlg[open]')).length,
      gifts: cards.filter(c => c.shadowRoot.querySelector('.fqs-gift')).length };
  });
  expect(result).toEqual({ cards: 2, greetings: 1, gifts: 0 });
});

test('without admin rights the flight shows, the gift is neither shown, placed nor opened; with them it is', async ({ page }) => {
  // placing and opening change the stored state: Home Assistant refuses both for non-admins, the map offers neither
  const errors = await mount(page, { season: { ...flight(-4000), gift: GIFT }, admin: false });
  const a = await anim(page);
  expect(a && a.anims).toBe(1);
  expect((await boxes(page)).gift).toBeNull();
  const placed = { active: true, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } };
  await push(page, placed);
  expect(await impl(page).evaluate(el => el.shadowRoot.querySelectorAll('.fqs-gift').length)).toBe(0);
  await impl(page).evaluate(el => el.shadowRoot.querySelector('[data-floor="f_og"]').click());
  await settle(page, 120);
  expect((await boxes(page)).gift).toBeNull();
  expect((await page.evaluate(() => window.__calls)).filter(c => c.type.includes('season_'))).toEqual([]);
  // the same view signed in as an administrator: shown, tappable, opened once
  await impl(page).evaluate(el => el.shadowRoot.querySelector('[data-floor="f_eg"]').click());
  await page.evaluate(() => { const card = document.querySelector('freshairiq-house-card'); card.hass = { ...card.hass, user: { is_admin: true } }; });
  await push(page, placed);
  await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-gift').click());
  await settle(page, 120);
  expect(await impl(page).evaluate(el => !!el.shadowRoot.querySelector('dialog.fqs-dlg[open]'))).toBe(true);
  expect((await page.evaluate(() => window.__calls)).filter(c => c.type.includes('season_')).map(c => c.type)).toEqual(['freshairiq/house_map/season_open']);
  expect(errors).toEqual([]);
});

test('the greeting stays readable in light and dark themes (Home Assistant design)', async ({ page }) => {
  for (const scheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme: scheme });
    await mount(page, { config: { design: 'ha' }, season: { active: true, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
    await page.evaluate(scheme => { const s = document.documentElement.style; if (scheme === 'dark') { s.setProperty('--card-background-color', '#1c1c1c'); s.setProperty('--primary-text-color', '#e1e1e1'); } else { s.setProperty('--card-background-color', '#ffffff'); s.setProperty('--primary-text-color', '#212121'); } }, scheme);
    await impl(page).evaluate(el => el.shadowRoot.querySelector('.fqs-gift').click());
    await settle(page, 200);
    const contrast = await impl(page).evaluate(el => {
      const parse = c => c.match(/[\d.]+/g).slice(0, 3).map(Number);
      const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
      const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
      const d = el.shadowRoot.querySelector('dialog.fqs-dlg'), dlg = d.querySelector('.dlg'), p = d.querySelector('.body p'), h = d.querySelector('header');
      return { body: ratio(parse(getComputedStyle(p).color), parse(getComputedStyle(dlg).backgroundColor)), head: ratio(parse(getComputedStyle(h).color), [255, 201, 60]) };
    });
    expect(contrast.body).toBeGreaterThanOrEqual(4.5);
    expect(contrast.head).toBeGreaterThanOrEqual(4.5);
  }
});

test('removing the card ends everything: no layer, no style, no running animation, no listener left behind', async ({ page }) => {
  await mount(page, { season: { ...flight(-5000), gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  expect(await anim(page)).toBeTruthy();
  const left = await page.evaluate(() => {
    const card = document.querySelector('freshairiq-house-card-impl'), root = card.shadowRoot, fly = root.querySelector('.fqs-fly'), anims = fly.getAnimations();
    card.remove();
    return { layer: !!root.querySelector('.fqs-layer'), style: [...root.querySelectorAll('style')].some(s => s.textContent.includes('fqs-')), running: anims.filter(a => a.playState === 'running').length, active: window.__active };
  });
  expect(left).toEqual({ layer: false, style: false, running: 0, active: 0 });
});

test('the season part leaving the payload removes flight and gift; a new one draws them again', async ({ page }) => {
  await mount(page, { season: { ...flight(-5000), gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } } });
  await push(page, null);
  const gone = await impl(page).evaluate(el => ({ layer: !!el.shadowRoot.querySelector('.fqs-layer'), fly: !!el.shadowRoot.querySelector('.fqs-fly'), gift: !!el.shadowRoot.querySelector('.fqs-gift') }));
  expect(gone).toEqual({ layer: false, fly: false, gift: false });
  await push(page, { active: false, flight: null, gift: { ...GIFT, floor_id: 'f_eg', x: 12.5, y: 5, rev: 1 } });
  expect((await boxes(page)).gift).toBeTruthy();
});

test('narrow plan: a smaller sleigh, else a shorter free stretch, else none – never over the house or a control', () => {
  const area = { l: 0, t: 0, r: 400, b: 300 };
  // a 26 px gap above the house: no normal sleigh, a smaller one across the whole plan
  const small = S.flightBand({ area, obstacles: [{ l: 0, t: 38, r: 400, b: 300 }] });
  expect(small.short).toBe(false); expect(small.h).toBeGreaterThanOrEqual(18); expect(small.h).toBeLessThan(30);
  expect(small.y + small.h).toBeLessThanOrEqual(38 - 6);
  // the top strip is cut by the weather tile and the compass: a shorter free stretch, long enough for three sleighs
  const cut = [{ l: 0, t: 60, r: 400, b: 300 }, { l: 300, t: 0, r: 400, b: 60 }];
  const run = S.flightBand({ area, obstacles: cut });
  expect(run.short).toBe(true); expect(run.x1 - run.x0).toBeGreaterThanOrEqual(3 * run.w);
  for (const o of cut) expect(run.x1 <= o.l || run.y + run.h <= o.t || run.y >= o.b).toBe(true);
  const frames = S.flightFrames(run, 400, 1, 0);
  expect(frames[0].opacity).toBe(0); expect(frames[6].opacity).toBe(1); expect(frames[12].opacity).toBe(0);
  const xs = frames.map(f => Number(f.transform.match(/translate\(([-\d.]+)px/)[1]));
  expect(Math.min(...xs)).toBeGreaterThanOrEqual(run.x0 - 0.1); expect(Math.max(...xs) + run.w).toBeLessThanOrEqual(run.x1 + 0.1);
  // no safe place at all: no flight
  expect(S.flightBand({ area, obstacles: [{ l: 0, t: 14, r: 400, b: 300 }, { l: 0, t: 0, r: 400, b: 14 }] })).toBeNull();
});

test('a narrow card: the flight takes a free lane or stretch or is left out, and keeps its moment across redraws', async ({ page }) => {
  const errors = await mount(page, { season: flight(-9000, { lane: 0.5 }), viewport: { width: 320, height: 640 } });
  const box = await boxes(page), a = await anim(page);
  if (box.lane) {
    expect(overlap(box.lane, box.house)).toBe(false);
    for (const c of box.controls) expect(overlap(box.lane, c), JSON.stringify(c)).toBe(false);
    await page.setViewportSize({ width: 360, height: 640 });   // the map changes: the same flight goes on from its moment
    await settle(page, 200);
    const b = await anim(page);
    if (b) { expect(b.count).toBe(1); expect(b.t).toBeGreaterThan(a.t); expect(b.t).toBeLessThan(30000); }
  } else {
    expect(a).toBeNull();
  }
  expect(errors).toEqual([]);
});

test('pure helpers: lane search, frames and spot search', () => {
  const area = { l: 0, t: 0, r: 400, b: 300 };
  expect(S.flightBand({ area, obstacles: [{ l: 0, t: 0, r: 400, b: 300 }] })).toBeNull();
  const band = S.flightBand({ area, obstacles: [{ l: 50, t: 80, r: 350, b: 300 }], lane: 0 });
  expect(band.y).toBeGreaterThanOrEqual(6); expect(band.y + band.h).toBeLessThanOrEqual(80 - 6);
  expect(band.w).toBe(Math.round(band.h * S.ART_RATIO));
  const two = [S.flightBand({ area, obstacles: [{ l: 0, t: 100, r: 400, b: 200 }], lane: 0.1 }), S.flightBand({ area, obstacles: [{ l: 0, t: 100, r: 400, b: 200 }], lane: 0.9 })];
  expect(two[0].y).toBeLessThan(100); expect(two[1].y).toBeGreaterThan(200);
  const frames = S.flightFrames({ y: 10, h: 30, w: 98, bob: 4 }, 400, 1);
  expect(frames.length).toBe(13); expect(frames[0].offset).toBe(0); expect(frames[12].offset).toBe(1);
  expect(frames[0].transform).toBe('translate(-98.0px,10.0px)'); expect(frames[12].transform).toMatch(/^translate\(400\.0px,/);
  const spot = S.findSpot({ area, polygons: [[[100, 100], [300, 100], [300, 200], [100, 200]]], size: 44, seed: 'x' });
  expect(S.spotFree(spot, { area, polygons: [[[100, 100], [300, 100], [300, 200], [100, 200]]], size: 44 })).toBe(true);
  expect(S.findSpot({ area, size: 44, seed: 'x' })).toEqual(S.findSpot({ area, size: 44, seed: 'x' }));   // same gift, same place
  const near = S.findSpot({ area, size: 44, near: [200, 150] });
  expect(Math.hypot(near[0] - 200, near[1] - 150)).toBeLessThan(12);
  expect(S.worldOk([5, 5], [[[0, 0], [10, 0], [10, 10], [0, 10]]], 10)).toBe(false);
  expect(S.worldOk([10.1, 5], [[[0, 0], [10, 0], [10, 10], [0, 10]]], 10)).toBe(false);   // too close to the wall
  expect(S.worldOk([12, 5], [[[0, 0], [10, 0], [10, 10], [0, 10]]], 10)).toBe(true);
  expect(S.worldOk([40, 5], [[[0, 0], [10, 0], [10, 10], [0, 10]]], 10)).toBe(false);   // far off the plan
  expect(S.worldOk([NaN, 5], [[[0, 0], [10, 0], [10, 10], [0, 10]]], 10)).toBe(false);
  expect(S.TEXT.de.lines.length).toBe(4); expect(S.TEXT.en.lines.length).toBe(4);
});
