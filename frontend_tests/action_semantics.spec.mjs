// Re-audit 31.10. (D03): the canonical house action looks the same in the Classic room tile, the room
// detail, the IQ room cards and the house map. Rooms come from the backend-derived fixture
// (tests/test_display_semantics_026505.py); a real or protective close keeps the close colour.
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { loadCard } from './harness.mjs';

const SEMANTICS = JSON.parse(fs.readFileSync(new URL('./fixtures/display_semantics.json', import.meta.url), 'utf8')).scenarios;
const CYAN = 'rgb(99, 210, 247)', WAIT = 'rgb(226, 189, 105)', CLOSE = 'rgb(255, 180, 95)';

async function mount(page, scenario, variant, info = 'rooms', language = 'de') {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await loadCard(page, '<!doctype html><html><body><main><freshairiq-card id="card"></freshairiq-card></main></body></html>');
  await page.evaluate(({ s, variant, info, language }) => {
    const status = { entity_id: 'sensor.freshairiq_status', state: 'ok', attributes: {
      freshairiq_transport: 'status_v2', freshairiq_entry_id: 'entry1', freshairiq_version: '0.26.5.5', output_language: language,
      status: s.recommendation.status, intelligent_recommendation: s.recommendation, rooms: s.rooms, room_sort_order: Object.keys(s.rooms) } };
    const card = document.getElementById('card');
    card.setConfig({ dashboard_variant: variant });
    card.hass = { states: { [status.entity_id]: status }, language, locale: { language } };
    card._info = info;
    card._render();
  }, { s: SEMANTICS[scenario], variant, info, language });
  await page.waitForTimeout(150);
  return errors;
}

// Classic room tile: chip text and the --status colour of the tile.
const tile = (page, key) => page.locator('#card').evaluate((card, key) => {
  const el = card.shadowRoot.querySelector(`article.room[data-room="${key}"]`);
  const probe = document.createElement('i'); probe.style.color = el.style.getPropertyValue('--status'); document.body.appendChild(probe);
  const color = getComputedStyle(probe).color; probe.remove();
  return { chip: el.querySelector('.room-status').textContent, color };
}, key);
// Room detail: the action headline and the --room-iq colour.
const detail = page => page.locator('#card').evaluate(card => {
  const hero = card.shadowRoot.querySelector('.room-iq-hero');
  const probe = document.createElement('i'); probe.style.color = hero.style.getPropertyValue('--room-iq'); document.body.appendChild(probe);
  const color = getComputedStyle(probe).color; probe.remove();
  return { text: hero.querySelector('strong').textContent, icon: hero.querySelector('ha-icon').getAttribute('icon'), color };
});

test('Classic: a tolerated long opening is a supervised opening in the tile and the detail, never the close colour', async ({ page }) => {
  const errors = await mount(page, 'monitor_open', 'classic');
  expect(await tile(page, 'bad')).toEqual({ chip: 'Daueröffnung überwachen', color: CYAN });
  await mount(page, 'monitor_open', 'classic', 'room:bad');
  expect(await detail(page)).toEqual({ text: 'Daueröffnung überwachen', icon: 'mdi:window-open', color: CYAN });
  expect(errors).toEqual([]);
});

test('Classic: a room the house holds back waits in the tile and the detail', async ({ page }) => {
  await mount(page, 'ventilate_later', 'classic');
  expect(await tile(page, 'wohnen')).toEqual({ chip: 'Lüften möglich · noch warten', color: WAIT });
  await mount(page, 'ventilate_later', 'classic', 'room:wohnen');
  expect(await detail(page)).toMatchObject({ text: 'Lüften möglich · noch warten', color: WAIT });
});

for (const scenario of ['close', 'protection_close']) {
  test(`Classic: a ${scenario === 'close' ? 'normal' : 'protective'} close keeps the close colour and word`, async ({ page }) => {
    await mount(page, scenario, 'classic');
    expect(await tile(page, 'bad')).toEqual({ chip: 'Schließen', color: CLOSE });
    await mount(page, scenario, 'classic', 'room:bad');
    expect(await detail(page)).toMatchObject({ text: 'Schließen', color: CLOSE });
  });
}

test('IQ: the room cards show the same supervised opening and the same close as Classic', async ({ page }) => {
  const errors = await mount(page, 'monitor_open', 'iq', null);
  const card = await page.locator('#card').evaluate(c => { const r = c.shadowRoot.querySelector('.ai-room'); return r ? { text: r.querySelector('small').textContent, icon: r.querySelector('ha-icon').getAttribute('icon'), accent: r.style.getPropertyValue('--room') } : null; });
  expect(card).toMatchObject({ text: 'Daueröffnung überwachen', icon: 'mdi:window-open' });
  expect(card.accent).toContain('#63d2f7');  // the same cyan as the Classic tile (theme variable around it)
  await mount(page, 'protection_close', 'iq', null);
  const closing = await page.locator('#card').evaluate(c => { const r = c.shadowRoot.querySelector('.ai-room'); return r ? r.style.getPropertyValue('--room') : null; });
  expect(closing).toContain('#ffb45f');  // close colour, as in Classic
  expect(errors).toEqual([]);
});

// 0.26.7.3 (simon42 #339): "Räume & Ziele" lists the selected rooms and every further room with its own need to air,
// each once, in the room order – also while the selected room is already being aired. The counter matches the rows.
const goal = (id, value, target, extra = {}) => ({ id, active: true, reached: false, achievable_now: true, value, target, eta_min: 6, ...extra });
const ROOM = (key, name, sort, extra) => ({ key, name, sort_order: sort, calculation_enabled: true, data_quality: 'ok', temperature: 21, humidity: 52,
  absolute_humidity: 9.6, potential_ml: 120, surface_rh: 70, mould_level: 'Low', active: false, ...extra });
function needPayload(kind, wohnen) {
  const rooms = {
    schlaf: ROOM('schlaf', 'Schlafzimmer', 0, { action: 'Continue ventilating', active: true, open: true, house_aligned_action: 'continue_ventilating',
      goal_state: { goals: [goal('co2', 1080, 1000)], priorities: ['co2'] }, recommendation_reasons: ['CO₂ 1080 ppm liegt über der Warnschwelle 1000 ppm'] }),
    kueche: ROOM('kueche', 'Küche', 1, { action: 'Wait', house_aligned_action: 'wait' }),
    wohnen: ROOM('wohnen', 'Wohnzimmer', 2, wohnen),
    keller: ROOM('keller', 'Keller', 3, { action: 'Check sensor', data_quality: 'error', house_aligned_action: 'check_sensor' }),
    lager: ROOM('lager', 'Abstellraum', 4, { action: 'Okay', calculation_enabled: false }),
    flur: ROOM('flur', 'Flur', 5, { action: 'Ventilate for cooling', house_aligned_action: kind === 'wait' ? 'ventilate_later' : 'ventilate_for_cooling',
      goal_state: { goals: [goal('temperature', 25.5, 23)], priorities: ['temperature'] } }),
  };
  const recommendation = { kind, status: kind === 'wait' ? 'wait' : 'ventilation_running', title: 'Lüftung läuft', instruction: 'Schlafzimmer weiterlüften',
    room_keys: ['schlaf'], decision_brain: { headline: 'Lüftung läuft', selected_rooms: ['Schlafzimmer'] } };
  return { recommendation, rooms };
}

async function mountNeed(page, payload, language, cross = false, variant = 'classic', width = null) {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  if (width) await page.setViewportSize({ width, height: 900 });
  const head = width ? '<head><meta name="viewport" content="width=device-width, initial-scale=1"></head>' : '';
  await loadCard(page, `<!doctype html><html>${head}<body><main><freshairiq-card id="card"></freshairiq-card></main></body></html>`);
  await page.evaluate(({ p, language, cross, variant }) => {
    const status = { entity_id: 'sensor.freshairiq_status', state: 'ok', attributes: {
      freshairiq_transport: 'status_v2', freshairiq_entry_id: 'entry1', freshairiq_version: '0.26.7.3', output_language: language,
      status: p.recommendation.status, intelligent_recommendation: p.recommendation, rooms: p.rooms, room_sort_order: Object.keys(p.rooms),
      cross_ventilation: cross } };
    const card = document.getElementById('card');
    card.setConfig({ dashboard_variant: variant });
    card.hass = { states: { [status.entity_id]: status }, language, locale: { language } };
    card._render();
  }, { p: payload, language, cross, variant });
  await page.waitForTimeout(150);
  return errors;
}

const goalRooms = page => page.locator('#card').evaluate(card => {
  const list = card.shadowRoot.querySelector('.decision-goal-rooms');
  if (!list) return null;
  const rows = [...list.querySelectorAll('.decision-goal-room')].map(row => [row.querySelector('.decision-goal-room-name').textContent,
    row.querySelector('.goal-room-status').textContent]);
  return { summary: list.querySelector(':scope > summary span').textContent, rows };
});

for (const language of ['de', 'en']) {
  test(`Classic (${language}): further rooms that need air are listed once each beside the aired room`, async ({ page }) => {
    const errors = await mountNeed(page, needPayload('continue', { action: 'Ventilate', house_aligned_action: 'ventilate' }), language);
    const out = await goalRooms(page);
    expect(out.rows.map(r => r[0])).toEqual(['Schlafzimmer', 'Wohnzimmer', 'Flur']);   // no wait, sensor or structure room
    expect(out.summary).toBe(language === 'de' ? 'Räume & Ziele anzeigen (3)' : 'Show rooms & goals (3)');
    expect(out.rows[1][1]).toBe(language === 'de' ? 'Lüften' : 'Ventilate');                // its need, also without goal data
    expect(errors).toEqual([]);
  });

  test(`Classic (${language}): a room the house holds back is listed as "could air · wait"`, async ({ page }) => {
    await mountNeed(page, needPayload('wait', { action: 'Ventilate', house_aligned_action: 'ventilate_later',
      goal_state: { goals: [goal('humidity', 66, 55)], priorities: ['humidity'] } }), language);
    const out = await goalRooms(page);
    const waiting = language === 'de' ? 'Lüften möglich · noch warten' : 'Could air · wait for now';
    expect(out.rows).toEqual([[ 'Schlafzimmer', expect.any(String) ], ['Wohnzimmer', waiting], ['Flur', waiting]]);
    expect(out.summary.endsWith('(3)')).toBe(true);
  });
}

test('Classic: the house selection still decides scope and goals – two aired rooms stay the selection', async ({ page }) => {
  const payload = needPayload('continue', { action: 'Continue ventilating', active: true, open: true, house_aligned_action: 'continue_ventilating',
    goal_state: { goals: [goal('humidity', 63, 55)], priorities: ['humidity'] } });
  payload.recommendation.decision_brain.selected_rooms = ['Schlafzimmer', 'Wohnzimmer'];
  const errors = await mountNeed(page, payload, 'de', true);
  const out = await goalRooms(page);
  expect(out.rows.map(r => r[0])).toEqual(['Schlafzimmer', 'Wohnzimmer', 'Flur']);
  const head = await page.locator('#card').evaluate(card => ({ scope: card.shadowRoot.querySelector('.decision-scope').textContent,
    goals: [...card.shadowRoot.querySelectorAll('.decision-house-goals .goal-line b')].map(b => b.textContent) }));
  expect(head).toEqual({ scope: 'RÄUME', goals: ['Entfeuchten', 'Frischluft (CO₂)'] });   // the Flur's cooling is listed, not aggregated
  expect(errors).toEqual([]);
});

// 16 (0.26.7.3): Freshy (IQ design) takes scope and rooms from the same canonical payload as Classic: the same rooms, the
// further rooms with their own need to air, a room that should wait marked as such, and "all rooms" only for such a decision.
const iqRooms = page => page.locator('#card').evaluate(card => ({ scope: card.shadowRoot.querySelector('.ai-scope').textContent,
  rooms: [...card.shadowRoot.querySelectorAll('.ai-room')].map(r => [r.querySelector('b').textContent, r.querySelector('small').textContent]) }));
for (const language of ['de', 'en']) {
  test(`16 (${language}): Classic and Freshy show the same decision rooms and the same further rooms`, async ({ page }) => {
    const payload = needPayload('continue', { action: 'Ventilate', house_aligned_action: 'ventilate' });
    await mountNeed(page, payload, language);
    const classic = (await goalRooms(page)).rows.map(r => r[0]);
    const classicScope = await page.locator('#card').evaluate(c => c.shadowRoot.querySelector('.decision-scope').textContent);
    const errors = await mountNeed(page, payload, language, false, 'iq');
    const iq = await iqRooms(page);
    expect(iq.rooms.map(r => r[0])).toEqual(classic);
    expect(iq.scope).toBe(classicScope);
    expect(errors).toEqual([]);
    // the house holds the further rooms back: Freshy says so, like Classic
    await mountNeed(page, needPayload('wait', { action: 'Ventilate', house_aligned_action: 'ventilate_later' }), language, false, 'iq');
    const waiting = language === 'de' ? 'Lüften möglich · noch warten' : 'Could air · wait for now';
    expect((await iqRooms(page)).rooms.slice(1)).toEqual([['Wohnzimmer', waiting], ['Flur', waiting]]);
  });
}

test('16: "house · all rooms" only when the decision has that scope', async ({ page }) => {
  for (const [active, total, scope] of [[5, 5, 'HAUS · ALLE RÄUME'], [3, 5, 'HAUS']]) {
    const payload = needPayload('continue', { action: 'Continue ventilating', active: true, open: true, house_aligned_action: 'continue_ventilating' });
    Object.assign(payload.recommendation, { presentation_scope: 'house', presentation_active_rooms: active, presentation_total_rooms: total });
    payload.recommendation.decision_brain.presentation_scope = 'house';
    for (const variant of ['classic', 'iq']) {
      await mountNeed(page, payload, 'de', false, variant);
      expect(await page.locator('#card').evaluate((c, v) => c.shadowRoot.querySelector(v === 'iq' ? '.ai-scope' : '.decision-scope').textContent, variant)).toBe(scope);
    }
  }
});

// 09f (0.26.7.3): the mould tiles name what their percentage is – room air, surface (estimated or from the mould indicator)
// – and show the risk level apart from it. Example: 59 % room air humidity and 67 % surface humidity.
for (const [source, word, wordEn] of [[undefined, 'geschätzt', 'estimated'], ['ha_mold_indicator', 'Schimmel-Indikator', 'mould indicator']]) {
  test(`09f: room air ${source || 'estimate'}: surface humidity and risk level are told apart`, async ({ page }) => {
    const payload = needPayload('continue', { action: 'Okay', house_aligned_action: 'okay', humidity: 59, surface_rh: 67, mould_level: 'Elevated',
      ...(source ? { surface_rh_source: source } : {}) });
    for (const language of ['de', 'en']) {
      await mountNeed(page, payload, language);
      await page.locator('#card').evaluate(c => { c._info = 'rooms'; c._render(); });
      await page.waitForTimeout(80);
      const tileText = await page.locator('#card').evaluate(c => c.shadowRoot.querySelector('article.room[data-room="wohnen"] .mould-mini').textContent);
      expect(tileText).toContain(language === 'de' ? 'SCHIMMELRISIKO' : 'MOULD RISK');
      expect(tileText).toContain(language === 'de' ? 'Erhöht' : 'Elevated');
      expect(tileText).toContain(language === 'de' ? `Oberfläche 67 % · ${word}` : `surface 67 % · ${wordEn}`);
      await page.locator('#card').evaluate(c => { c._info = 'room:wohnen'; c._render(); });
      await page.waitForTimeout(80);
      const tiles = await page.locator('#card').evaluate(c => ({ climate: c.shadowRoot.querySelector('[data-explain="climate"]').textContent,
        surface: c.shadowRoot.querySelector('[data-explain="surface_rh"]').textContent }));
      expect(tiles.climate).toContain(language === 'de' ? 'Raumluftfeuchte 59 %' : 'room air humidity 59 %');
      expect(tiles.surface).toContain('67 %');
      expect(tiles.surface).toContain(language === 'de' ? `Oberflächenfeuchte ${source ? 'vom Schimmel-Indikator' : 'geschätzt'} · Schimmelrisiko Erhöht`
        : `surface humidity ${source ? 'from the mould indicator' : 'estimated'}`);
    }
  });
}

// 07b (0.26.7.3): the room charts use the real measurement times: uneven gaps keep their width, and date/time marks in
// local time stay readable on a narrow card.
test('07b: the chart places points by their time and marks dates in local time, also at 360 px', async ({ page }) => {
  const at = (day, hour) => `2026-11-${String(day).padStart(2, '0')}T${String(hour).padStart(2, '0')}:00`;
  const hum = [[20, 10, 60], [20, 11, 61], [26, 22, 58], [27, 10, 62]].map(([d, h, v]) => ({ time: at(d, h), humidity_percent: v }));
  const temp = hum.map(r => ({ time: r.time, temperature_c: 21 }));
  const payload = needPayload('continue', { action: 'Okay', house_aligned_action: 'okay', humidity_history_14d: hum, temperature_history_14d: temp });
  for (const width of [1100, 360]) {
    await mountNeed(page, payload, 'de', false, 'classic', width);
    await page.locator('#card').evaluate(c => { c._info = 'room:wohnen'; c._render(); });
    await page.waitForTimeout(100);
    const chart = await page.locator('#card').evaluate(c => {
      const box = c.shadowRoot.querySelector('.history .chart');
      const xs = box.querySelector('path').getAttribute('d').split(/[ML]/).filter(Boolean).map(p => Number(p.split(',')[0]));
      const frame = box.getBoundingClientRect();
      const marks = [...box.querySelectorAll('.chart-times span')].filter(s => getComputedStyle(s).display !== 'none')
        .map(s => { const r = s.getBoundingClientRect(); return { text: s.textContent, left: r.left - frame.left, right: r.right - frame.left }; });
      return { xs, width: frame.width, marks };
    });
    expect(chart.xs[1] - chart.xs[0]).toBeLessThan(5);                  // one hour of seven days
    expect(chart.xs[2] - chart.xs[1]).toBeGreaterThan(350);              // six and a half days
    expect(chart.marks[0].text).toBe('20.11.');
    expect(chart.marks[chart.marks.length - 1].text).toBe('27.11.');
    expect(chart.marks.length).toBe(width === 360 ? 2 : 3);
    for (const m of chart.marks) expect(m.left >= -1 && m.right <= chart.width + 1).toBe(true);
    for (let i = 1; i < chart.marks.length; i++) expect(chart.marks[i].left).toBeGreaterThan(chart.marks[i - 1].right);
  }
});

// 15 (0.26.7.3): the card shows the backend's opening instruction as it is – window/door words, no entity IDs.
test('15: the decision card shows "Bad: Fenster öffnen" without contact IDs', async ({ page }) => {
  const payload = needPayload('ventilate', { action: 'Ventilate', house_aligned_action: 'ventilate' });
  Object.assign(payload.recommendation, { title: 'Jetzt lüften', instruction: 'Bad: Fenster öffnen · ca. 10 min', status: 'ventilate' });
  payload.recommendation.decision_brain = { headline: 'Jetzt lüften', action_line: 'Bad: Fenster öffnen · ca. 10 min', selected_rooms: ['Wohnzimmer'] };
  await mountNeed(page, payload, 'de');
  const text = await page.locator('#card').evaluate(c => c.shadowRoot.querySelector('.decision-card').textContent);
  expect(text).toContain('Bad: Fenster öffnen');
  expect(text).not.toMatch(/binary_sensor|Opening state/);
});

test('HACS review: a configured room icon is used only as an mdi name and stays attribute data', async ({ page }) => {
  const iconOf = key => page.locator('#card').evaluate((card, key) => {
    const icon = card.shadowRoot.querySelector(`article.room[data-room="${key}"] .room-icon ha-icon`);
    return { icon: icon.getAttribute('icon'), attrs: icon.getAttributeNames(), evil: !!card.shadowRoot.querySelector('#icon-evil') };
  }, key);
  const scenario = JSON.parse(JSON.stringify(SEMANTICS.ventilate_later));
  const key = Object.keys(scenario.rooms)[0];
  SEMANTICS.__icon = scenario;
  await mount(page, '__icon', 'classic');
  const fallback = (await iconOf(key)).icon;
  expect(fallback).toMatch(/^mdi:[a-z0-9-]+$/);
  for (const [configured, shown] of [
    ['mdi:flower-tulip-outline', 'mdi:flower-tulip-outline'],
    ['mdi:sofa" onmouseover="window.__pwned=1', fallback],
    ['mdi:x"></ha-icon><b id="icon-evil"></b><ha-icon icon="mdi:x', fallback],
    ['MDI:Sofa', fallback],
    ['hass:sofa', fallback],
  ]) {
    scenario.rooms[key].icon = configured;
    const errors = await mount(page, '__icon', 'classic');
    expect(await iconOf(key), configured).toEqual({ icon: shown, attrs: ['icon'], evil: false });
    expect(errors).toEqual([]);
  }
  expect(await page.evaluate(() => window.__pwned)).toBeUndefined();
  delete SEMANTICS.__icon;
});

// 1.0.1 (fix): Classic – no stroke above "Räume & Ziele anzeigen" inside the disclosure, closed or open, wide or compact;
// the frame, the arrow and opening and closing stay as they were
for (const width of [null, 360]) {
  test(`1.0.1: Classic shows no line above "Räume & Ziele anzeigen" – closed and open${width ? ` at ${width} px` : ''}; frame, arrow and toggle unchanged`, async ({ page }) => {
    const errors = await mountNeed(page, needPayload('continue', { action: 'Ventilate', house_aligned_action: 'ventilate' }), 'de', false, 'classic', width);
    const look = () => page.locator('#card').evaluate(card => {
      const list = card.shadowRoot.querySelector('.decision-goal-rooms'), cs = getComputedStyle(list), frame = list.closest('.decision-goal-overview').parentElement;
      return { line: `${cs.borderTopStyle} ${cs.borderTopWidth}`, open: list.open, arrow: getComputedStyle(list.querySelector(':scope > summary ha-icon')).transform,
        frame: getComputedStyle(frame).borderTopStyle !== 'none' || getComputedStyle(frame).boxShadow !== 'none' || getComputedStyle(frame).backgroundColor !== 'rgba(0, 0, 0, 0)' };
    });
    const closed = await look();
    expect(closed).toMatchObject({ line: 'none 0px', open: false, arrow: 'none', frame: true });
    await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.decision-goal-rooms > summary').click());
    await page.waitForTimeout(250);
    const open = await look();
    expect(open.line).toBe('none 0px');
    expect(open.open).toBe(true);
    expect(open.arrow).not.toBe('none');   // turned
    await page.locator('#card').evaluate(card => card.shadowRoot.querySelector('.decision-goal-rooms > summary').click());
    await page.waitForTimeout(250);
    expect((await look()).open).toBe(false);
    // the IQ dashboard keeps its own separator
    await mountNeed(page, needPayload('continue', { action: 'Ventilate', house_aligned_action: 'ventilate' }), 'de', false, 'iq', width);
    const iq = await page.locator('#card').evaluate(card => { const l = card.shadowRoot.querySelector('.decision-goal-rooms'); return l ? getComputedStyle(l).borderTopStyle : null; });
    expect(iq === null || iq === 'solid').toBe(true);
    expect(errors).toEqual([]);
  });
}
