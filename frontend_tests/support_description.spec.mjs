// 0.26.5.5 (owner request): a support diagnostic is sent only with a description of the problem –
// files without one cannot be assigned to a case. The backend refuses it as well.
import { test, expect } from '@playwright/test';
import { loadCard } from './harness.mjs';

test('the support diagnostic is sent only with a description of at least 10 characters', async ({ page }) => {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await loadCard(page, '<!doctype html><html><body><main id="m"></main></body></html>');
  const send = text => page.evaluate(async text => {
    const card = window.__card || (window.__card = document.createElement('freshairiq-card'));
    window.__alerts = []; window.__calls = [];
    window.alert = msg => window.__alerts.push(String(msg));
    card._hass = { states: {}, language: 'de', locale: { language: 'de' }, callApi: async (method, path, body) => { window.__calls.push([method, path, body]); return { accepted: true, cooldown_until: null, support_case_id: 'support-1' }; } };
    card._registerFieldTestClient = async () => {};
    card.shadowRoot.innerHTML = `<textarea id="diagnostics-message"></textarea><button id="diagnostics-send">x</button>`;
    card.shadowRoot.getElementById('diagnostics-message').value = text;
    card._supportCooldownUntil = null;
    await card._sendDiagnosticsToDeveloper();
    return { alerts: window.__alerts, calls: window.__calls };
  }, text);
  for (const text of ['', '   ', 'kaputt', '  123456789  ']) {
    const result = await send(text);
    expect(result.calls, JSON.stringify(text)).toEqual([]);
    expect(result.alerts[0]).toContain('ohne Beschreibung lässt sich die Diagnose nicht zuordnen');
  }
  const ok = await send('  Bad bleibt nach dem Lüften rot  ');
  expect(ok.calls).toEqual([['POST', 'freshairiq/support-diagnostics', { message: 'Bad bleibt nach dem Lüften rot' }]]);
  expect((await send('x'.repeat(4001))).calls).toEqual([]);
  expect(errors).toEqual([]);
});

// 1.0.1: download and sending are separate sections, each with its own button; the description belongs to sending only.
async function supportCard(page, language, { width = 412, height = 915, cooldown = 30 } = {}) {
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  await page.setViewportSize({ width, height });
  await loadCard(page, '<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body><main><freshairiq-card id="card"></freshairiq-card></main></body></html>');
  await page.evaluate(({ language, cooldown }) => {
    window.__calls = []; window.__alerts = []; window.__downloads = []; window.__hub = 'down';
    window.alert = msg => window.__alerts.push(String(msg));
    URL.createObjectURL = () => 'blob:x'; URL.revokeObjectURL = () => {};
    HTMLAnchorElement.prototype.click = function () { window.__downloads.push(this.download); };
    const card = document.getElementById('card');
    card.setConfig({});
    const status = { entity_id: 'sensor.freshairiq_status', state: 'ok', attributes: { freshairiq_transport: 'status_v2', freshairiq_entry_id: 'entry-1', status_text: 'ok',
      rooms: { bad: { key: 'bad', name: 'Bad', calculation_enabled: true, data_quality: 'ok', temperature: 21, humidity: 61, absolute_humidity: 11, action: 'Okay', potential_ml: 10, surface_rh: 70, mould_level: 'Low', active: false } },
      room_sort_order: ['bad'], diagnostics_upload: { support_cooldown_until: cooldown ? new Date(Date.now() + cooldown * 60e3).toISOString() : null } } };
    card.hass = { language, locale: { language }, states: { 'sensor.freshairiq_status': status },
      // window.__hub: 'down' (the Hub is unreachable – the local download does not depend on it), 'busy' (another send of
      // this installation runs: 409), 'wait' (the answer comes when window.__answer() is called)
      callApi: async (method, path, body) => { window.__calls.push([method, path, body]); if (path !== 'freshairiq/support-diagnostics') return { ok: 1 };
        if (window.__hub === 'wait') return new Promise(done => { window.__answer = () => done({ accepted: true, support_case_id: 'support-7', cooldown_until: new Date(Date.now() + 3600e3).toISOString() }); });
        const e = new Error('hub'); e.body = JSON.stringify(window.__hub === 'busy' ? { accepted: false, reason: 'support_in_progress' } : { error: 'support_upload_failed', detail: 'timeout', error_code: 'FAIQ-SUPPORT-UPLOAD-001' }); throw e; },
      callApiRaw: async () => ({ ok: true, headers: { get: () => 'application/zip' }, blob: async () => new Blob(['zip']) }) };
    card._registerFieldTestClient = async () => {};
    card._info = 'support'; card._render();
  }, { language, cooldown });
  await page.waitForTimeout(150);
  return errors;
}
const panel = page => page.locator('#card').evaluate(card => {
  const sr = card.shadowRoot, note = sr.querySelector('.support-note'), sections = [...sr.querySelectorAll('[data-support]')];
  const text = n => n.textContent.replace(/\s+/g, ' ').trim();
  return { note: note && text(note), mail: note && note.querySelector('a') && note.querySelector('a').getAttribute('href'),
    order: sections.map(s => s.dataset.support), noteFirst: !!note && sections.every(s => note.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING),
    export: text(sections[0]), send: text(sections[1]),
    exportHas: ['diagnostics-export', 'diagnostics-message', 'diagnostics-send'].map(id => !!sections[0].querySelector(`#${id}`)),
    sendHas: ['diagnostics-export', 'diagnostics-message', 'diagnostics-send'].map(id => !!sections[1].querySelector(`#${id}`)),
    feedback: !!sr.querySelector('#feedback-message') && !sections.some(s => s.contains(sr.querySelector('#feedback-message'))) };
});

for (const [language, words] of [
  ['de', { note: 'Der FreshAirIQ-Support prüft deine Meldung persönlich. Über dieses Fenster können wir dir nicht antworten. Wenn du eine Frage hast oder eine Antwort möchtest, schreib an support@freshairiq.com.',
    export: ['Diagnosedatei herunterladen', 'Du kannst die Datei ohne Beschreibung herunterladen. Die Datei wird nicht an den Support gesendet.', 'Diagnosedateiherunterladen'],
    send: ['Diagnosedaten an den Support senden', 'Fehlerbeschreibung (für den Versand erforderlich)', 'verschlüsselt'] }],
  ['en', { note: 'FreshAirIQ support reviews your report personally. We cannot reply to you through this window. If you have a question or would like an answer, write to support@freshairiq.com.',
    export: ['Download diagnostics file', 'You can download the file without a description. The file is not sent to support.', 'Diagnostics filedownload'],
    send: ['Send diagnostic data to support', 'Problem description (required for sending)', 'encrypted'] }],
]) {
  test(`1.0.1 (${language}): the dashboard support window – note first, download, then sending with the required description`, async ({ page }) => {
    const errors = await supportCard(page, language);
    const p = await panel(page);
    expect(p.note).toBe(words.note);
    expect(p.mail).toBe('mailto:support@freshairiq.com');
    expect(p.order).toEqual(['export', 'send']);
    expect(p.noteFirst).toBe(true);
    for (const w of words.export) expect(p.export).toContain(w);
    for (const w of words.send) expect(p.send).toContain(w);
    expect(p.export).not.toMatch(/Fehlerbeschreibung|Problem description/);
    expect(p.exportHas).toEqual([true, false, false]);
    expect(p.sendHas).toEqual([false, true, true]);
    expect(p.feedback).toBe(true);    // feedback keeps its own section
    expect(errors).toEqual([]);
  });
}

test('1.0.1: the download works with an empty description and without the Hub; sending needs a description; a failed send keeps it', async ({ page }) => {
  const errors = await supportCard(page, 'de', { cooldown: 0 });
  const card = page.locator('#card');
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-export').click());
  await expect.poll(() => page.evaluate(() => window.__downloads.length)).toBe(1);
  expect(await page.evaluate(() => window.__downloads[0])).toMatch(/^FreshAirIQ-diagnostics-.*\.zip$/);
  expect(await page.evaluate(() => window.__alerts)).toEqual([]);
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-send').click());
  await expect.poll(() => page.evaluate(() => window.__alerts.length)).toBe(1);
  expect(await page.evaluate(() => window.__alerts[0])).toContain('ohne Beschreibung lässt sich die Diagnose nicht zuordnen');
  // typed, then the focus moves on and a live update arrives: the description stays
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').focus());
  await page.keyboard.type('Bad bleibt rot');
  await card.evaluate(c => { c.shadowRoot.getElementById('diagnostics-message').blur(); c._liveViewSnapshot = null; c._liveHtmlCache = {}; c._refreshOpenViewsLive(); });
  expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value)).toBe('Bad bleibt rot');
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-send').click());
  await expect.poll(() => page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics').length)).toBe(1);
  await expect.poll(() => page.evaluate(() => window.__alerts.length)).toBe(2);   // the Hub is unreachable: the error is shown
  expect(await page.evaluate(() => window.__alerts[1])).toContain('FAIQ-SUPPORT-UPLOAD-001');
  await card.evaluate(c => { c._liveViewSnapshot = null; c._liveHtmlCache = {}; c._refreshOpenViewsLive(); c._render(); });
  expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value)).toBe('Bad bleibt rot');
  expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-send').disabled)).toBe(false);
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-export').click());
  await expect.poll(() => page.evaluate(() => window.__downloads.length)).toBe(2);
  expect(errors).toEqual([]);
});

for (const [language, label, busy] of [['de', 'Noch 30 Min. gesperrt', 'Diagnose wird bereits gesendet'], ['en', 'Locked for 30 more min', 'Diagnostics are already being sent']]) {
  test(`1.0.1 (${language}): an active sending lock from the live data – opened after a reload: remaining time, button off, no send; download and description stay; freed at the end`, async ({ page }) => {
    await page.clock.install();
    const errors = await supportCard(page, language, { cooldown: 30 });
    const card = page.locator('#card');
    const send = () => card.evaluate(c => { const b = c.shadowRoot.getElementById('diagnostics-send'); return { disabled: b.disabled, text: b.textContent.replace(/\s+/g, ' ').trim() }; });
    expect((await send()).disabled).toBe(true);
    expect((await send()).text).toContain(label);
    await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').focus());
    await page.keyboard.type('Bad bleibt nach dem Lüften rot');
    await card.evaluate(c => { c.shadowRoot.getElementById('diagnostics-send').click(); c._sendDiagnosticsToDeveloper(); });
    await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-export').click());
    await expect.poll(() => page.evaluate(() => window.__downloads.length)).toBe(1);
    expect(await page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics'))).toEqual([]);
    expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value)).toBe('Bad bleibt nach dem Lüften rot');
    await page.clock.runFor(10 * 60e3 + 1000);
    expect((await send()).text).toContain(language === 'de' ? 'Noch 20 Min. gesperrt' : 'Locked for 20 more min');
    await page.clock.runFor(21 * 60e3);
    expect(await send()).toEqual({ disabled: false, text: expect.stringMatching(language === 'de' ? /^Diagnosedaten ?an Support senden$/ : /^Diagnostic data ?send to support$/i) });
    // a send of this installation already runs (another window): the Hub is not asked twice
    await page.evaluate(() => { window.__hub = 'busy'; });
    await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-send').click());
    await expect.poll(() => page.evaluate(() => window.__alerts.length)).toBe(1);
    expect(await page.evaluate(() => window.__alerts[0])).toBe(busy);
    expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value)).toBe('Bad bleibt nach dem Lüften rot');
    expect(errors).toEqual([]);
  });
}

test('1.0.1: a send in flight keeps the button off through live updates and redraws – one request, one support ID', async ({ page }) => {
  const errors = await supportCard(page, 'de', { cooldown: 0 });
  const card = page.locator('#card');
  await page.evaluate(() => { window.__hub = 'wait'; });
  await card.evaluate(c => { c.shadowRoot.getElementById('diagnostics-message').value = 'Bad bleibt nach dem Lüften rot'; c.shadowRoot.getElementById('diagnostics-send').click(); });
  await expect.poll(() => page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics').length)).toBe(1);
  const state = () => card.evaluate(c => { const b = c.shadowRoot.getElementById('diagnostics-send'); return { disabled: b.disabled, text: b.textContent.replace(/\s+/g, ' ').trim() }; });
  expect(await state()).toEqual({ disabled: true, text: expect.stringContaining('Diagnose wird gesendet') });
  await card.evaluate(c => { c._liveViewSnapshot = null; c._liveHtmlCache = {}; c._refreshOpenViewsLive(); });
  expect((await state()).disabled).toBe(true);
  await card.evaluate(c => c._render());
  expect((await state()).disabled).toBe(true);
  await card.evaluate(c => { c.shadowRoot.getElementById('diagnostics-send').click(); c._sendDiagnosticsToDeveloper(); });
  expect(await page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics').length)).toBe(1);
  expect(await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value)).toBe('Bad bleibt nach dem Lüften rot');
  await page.evaluate(() => window.__answer());
  await expect.poll(() => page.evaluate(() => window.__alerts.join(' '))).toContain('Support-ID: support-7');
  expect(await page.evaluate(() => window.__alerts.length)).toBe(1);
  expect(await state()).toEqual({ disabled: true, text: expect.stringContaining('Noch 60 Min. gesperrt') });
  expect(await page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics').length)).toBe(1);
  await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-export').click());
  await expect.poll(() => page.evaluate(() => window.__downloads.length)).toBe(1);
  expect(errors).toEqual([]);
});

// 320 × 640 and 320 × 300 stand for the area left beside an opened on-screen keyboard (the browser has none)
for (const height of [640, 300]) {
  test(`1.0.1: the dashboard support window at 320 px (height ${height}, keyboard open) – full texts, scrolls, closes`, async ({ page }) => {
    const errors = await supportCard(page, 'de', { width: 320, height, cooldown: 0 });
    const card = page.locator('#card');
    const look = await card.evaluate(c => {
      const sr = c.shadowRoot, box = sr.querySelector('.subdialog');
      const cut = [...sr.querySelectorAll('.support-note, [data-support] b, [data-support] span')].filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.textContent);
      const buttons = ['diagnostics-export', 'diagnostics-send'].map(id => sr.getElementById(id).getBoundingClientRect());
      return { cut, overflowX: box.scrollWidth - box.clientWidth, overflowY: box.scrollHeight - box.clientHeight, inside: buttons.every(r => r.left >= 0 && r.right <= 320), scrolls: getComputedStyle(box).overflowY };
    });
    expect(look.cut).toEqual([]);
    expect(look.overflowX).toBeLessThanOrEqual(0);
    expect(look.overflowY).toBeGreaterThan(2);
    expect(look.inside).toBe(true);
    expect(['auto', 'scroll']).toContain(look.scrolls);
    // the description gets the focus; WebKit may scroll it into view only after focus() returned – then the user scrolls on
    await card.locator('#diagnostics-message').focus();
    const focused = () => card.evaluate(c => c.shadowRoot.activeElement && c.shadowRoot.activeElement.id);
    expect(await focused()).toBe('diagnostics-message');
    const frames = () => card.evaluate(c => new Promise(done => {
      const sr = c.shadowRoot, box = sr.querySelector('.subdialog'), field = sr.getElementById('diagnostics-message'), seen = [];
      const take = () => {
        const b = box.getBoundingClientRect(), f = field.getBoundingClientRect();
        seen.push({ top: box.scrollTop, end: box.scrollTop + box.clientHeight - box.scrollHeight, shown: f.bottom > b.top && f.top < b.bottom });
        if (seen.length < 4) requestAnimationFrame(take); else done(seen);
      };
      requestAnimationFrame(take);
    }));
    const settled = seen => seen.every(s => s.top === seen[0].top);
    await expect.poll(async () => { const seen = await frames(); return settled(seen) && seen.every(s => s.shown); }).toBe(true);
    await card.locator('.subdialog').hover();
    await page.mouse.wheel(0, 4000);
    await expect.poll(async () => { const seen = await frames(); return settled(seen) && Math.abs(seen[0].end) <= 2; }).toBe(true);
    const after = await frames();
    expect(after.every(s => Math.abs(s.end) <= 2)).toBe(true);
    expect(settled(after)).toBe(true);
    expect(await focused()).toBe('diagnostics-message');
    const close = await card.evaluate(c => { const r = c.shadowRoot.getElementById('info-close').getBoundingClientRect(); return r.top >= 0 && r.bottom <= window.innerHeight; });
    expect(close).toBe(true);
    await card.evaluate(c => c.shadowRoot.getElementById('info-close').click());
    await expect.poll(() => card.evaluate(c => !!c.shadowRoot.querySelector('.submodal'))).toBe(false);
    expect(errors).toEqual([]);
  });
}

// 1.0.1 (fix): the window is closed and opened again while a diagnostic is on its way – after the confirmation the new field
// is emptied when it still holds the sent text; text typed meanwhile stays
for (const [label, extra] of [['unchanged', ''], ['a line break added', '\n'], ['typed on', ' – und im Flur auch']]) {
  test(`1.0.1: a confirmed diagnostic empties the reopened field only while it holds the sent text (${label})`, async ({ page }) => {
    const errors = await supportCard(page, 'de', { cooldown: 0 });
    const card = page.locator('#card');
    await page.evaluate(() => { window.__hub = 'wait'; });
    await card.evaluate(c => { const t = c.shadowRoot.getElementById('diagnostics-message'); t.value = 'Bad bleibt nach dem Lüften rot'; t.dispatchEvent(new Event('input')); c.shadowRoot.getElementById('diagnostics-send').click(); });
    await expect.poll(() => page.evaluate(() => window.__calls.filter(c => c[1] === 'freshairiq/support-diagnostics').length)).toBe(1);
    await card.evaluate(c => { c._info = null; c._dialogOpen = false; c._render(); });
    await card.evaluate(c => { c._info = 'support'; c._render(); });
    const field = () => card.evaluate(c => c.shadowRoot.getElementById('diagnostics-message').value);
    expect(await field()).toBe('Bad bleibt nach dem Lüften rot');
    if (extra) {
      await card.evaluate(c => { const t = c.shadowRoot.getElementById('diagnostics-message'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); });
      await page.keyboard.insertText(extra);
    }
    await page.evaluate(() => window.__answer());
    await expect.poll(() => page.evaluate(() => window.__alerts.join(' '))).toContain('Support-ID: support-7');
    expect(await field()).toBe(extra ? `Bad bleibt nach dem Lüften rot${extra}` : '');
    await card.evaluate(c => c._render());
    expect(await field()).toBe(extra ? `Bad bleibt nach dem Lüften rot${extra}` : '');
    expect(errors).toEqual([]);
  });
}

// 1.0.1 (fix): the dashboard support window ends after the feedback – the block repeating the e-mail address and the automatic
// diagnostics upload below it is gone (the setting stays in Data & learning); the clickable note at the top stays
for (const [language, gone] of [['de', ['Support per E-Mail', 'Automatische Diagnoseübertragung', 'Nächster Termin', 'Aktuell:']], ['en', ['Support by email', 'Automatic diagnostics upload', 'Next slot', 'Current:']]]) {
  test(`1.0.1 (${language}): the dashboard support window ends with the feedback; note, export, send and feedback still work`, async ({ page }) => {
    const errors = await supportCard(page, language, { cooldown: 0 });
    const card = page.locator('#card');
    const look = await card.evaluate(c => {
      const panel = c.shadowRoot.querySelector('.settings-panel'), groups = [...panel.querySelectorAll(':scope > section')], last = groups[groups.length - 1];
      return { text: panel.textContent, last: !!last.querySelector('#feedback-send') && !!last.querySelector('#feedback-result'), afterLast: !!last.nextElementSibling,
        mail: panel.querySelector('.support-note a').getAttribute('href'), mails: (panel.textContent.match(/support@freshairiq\.com/g) || []).length, contact: !!panel.querySelector('.support-contact') };
    });
    expect(look).toMatchObject({ last: true, afterLast: false, mail: 'mailto:support@freshairiq.com', mails: 1, contact: false });
    for (const word of gone) expect(look.text).not.toContain(word);
    await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-export').click());
    await expect.poll(() => page.evaluate(() => window.__downloads.length)).toBe(1);
    await card.evaluate(c => c.shadowRoot.getElementById('diagnostics-send').click());
    await expect.poll(() => page.evaluate(() => window.__alerts.length)).toBe(1);                   // the description is required
    await card.evaluate(c => { const t = c.shadowRoot.getElementById('feedback-message'); t.value = 'Ein Fehler im Grundriss'; t.dispatchEvent(new Event('input')); c.shadowRoot.getElementById('feedback-send').click(); });
    await expect.poll(() => page.evaluate(() => window.__calls.filter(x => String(x[1]).startsWith('freshairiq/feedback')).length)).toBe(1);
    expect(errors).toEqual([]);
  });
}

// 1.0.1 (#37): the dashboard's mould section and room details – surface humidity, its source, the coldest point, the dynamic
// room humidity target, exposure, trend, condensation, a possible thermal bridge and the advice; never presented as mould found
const PROTECTION = { source: 'wall_sensor', data_quality: 'measured', surface_rh: 86.1, mould_level: 'Very high', surface_temperature_c: 14.0, surface_temperature_kind: 'measured',
  governing_entity: 'sensor.wand_ecke', fallback: { reason: 'wall_sensor_failed', entity: 'sensor.wand_fenster', issue: 'unavailable' }, target_rh: 47.9, target_kind: 'measured', protection_rh: 75,
  dew_point_c: 12.9, condensation: true, points: [{ entity: 'sensor.wand_ecke', temperature_c: 14.0, surface_rh: 86.1, issue: null }, { entity: 'sensor.wand_fenster', temperature_c: null, surface_rh: null, issue: 'unavailable' }],
  exposure: { above_24h_min: 200, observed_24h_min: 1440, events_24h: 2, above_14d_min: 720, observed_14d_min: 20000, events_14d: 9, days_above_14d: 4, gaps_14d: 1, coverage_14d: 0.99, trend: 'rising', above_since: null },
  thermal_bridge_entities: ['sensor.wand_ecke'], thermal_bridge_hint: true,
  advice: { code: 'check_cold_spot', action: 'do_not_ventilate', hold: 'outdoor_blocked', reason: 'condensation', extra: ['dehumidify'], target_rh: 47.9, airing_blocked: true, dehumidifier_configured: true } };
for (const [language, words] of [
  ['de', ['Schimmelschutz', 'Oberflächenfeuchte: 86 % · Wandfühler · gemessene Wandtemperatur', 'Schimmelrisiko: sehr hoch', 'maßgebliche Messstelle: DS18B20 A · Wand 14,0 °C', 'DS18B20 B fällt aus (nicht verfügbar)',
    'Raumfeuchte-Ziel: höchstens 48 %', 'Kondensationsgefahr', 'Letzte 24 h: 3 h 20 min über 75 % · 2× überschritten', '14 Tage: 12 h 0 min über 75 % an 4 Tagen · Trend steigend',
    '1 Messlücken', 'Wärmebrücke', 'Nicht lüften: Die Außenluft ist belastet (Feinstaub oder Pollen). An der Wand kann Feuchte kondensieren.', 'Die kalte Stelle prüfen',
    'Den Entfeuchter nutzen', 'kein Nachweis von Schimmel']],
  ['en', ['Mould protection', 'Surface humidity: 86 % · Wall sensor · measured wall temperature', 'Mould risk: very high', 'governing measuring point: DS18B20 A · wall 14.0 °C', 'DS18B20 B fails (unavailable)',
    'Room humidity target: at most 48 %', 'Condensation risk', 'Last 24 h: 3 h 20 min above 75 % · exceeded 2×', 'trend rising', 'thermal bridge',
    'Do not air: The outdoor air is polluted (fine dust or pollen). Moisture may condense on the wall.', 'Check the cold spot', 'Use the dehumidifier', 'no proof of mould']],
]) {
  test(`1.0.1 (${language}): the room details and the mould section show the mould protection with source, target, exposure and advice`, async ({ page }) => {
    const errors = await supportCard(page, language, { cooldown: 0 });
    const card = page.locator('#card');
    const shown = info => card.evaluate((c, [info, mp]) => {
      const s = c._hass.states['sensor.freshairiq_status'];
      s.attributes.rooms.bad = { ...s.attributes.rooms.bad, action: 'Do not ventilate', house_aligned_action: 'do_not_ventilate', surface_rh: 62, mould_level: 'Slightly elevated', mould_protection: mp };
      c._hass.states['sensor.wand_ecke'] = { entity_id: 'sensor.wand_ecke', state: '14', attributes: { friendly_name: 'DS18B20 A' } };
      c._hass.states['sensor.wand_fenster'] = { entity_id: 'sensor.wand_fenster', state: 'unavailable', attributes: { friendly_name: 'DS18B20 B' } };
      c._invalidateEntityCaches(); c._info = info; c._render();
      const block = c.shadowRoot.querySelector('.mould-protection'), tile = c.shadowRoot.querySelector('[data-explain="surface_rh"]');
      return { block: block ? block.textContent.replace(/\s+/g, ' ') : null, tile: tile ? tile.textContent.replace(/\s+/g, ' ') : null,
        rows: [...c.shadowRoot.querySelectorAll('.breakdown-row')].map(r => r.textContent.replace(/\s+/g, ' ')) };
    }, [info, PROTECTION]);
    const details = await shown('room:bad');
    for (const w of words) expect(details.block, w).toContain(w);
    expect(details.block).not.toMatch(/Stoßlüften|Air out briefly/);
    // the room tile names the same result as the block: 86 %, from the wall sensor, very high – not the room's own 62 %
    expect(details.tile).toContain('86 %');
    expect(details.tile).toContain(language === 'de' ? 'vom Wandfühler' : 'from the wall sensor');
    expect(details.tile.toLowerCase()).toContain(language === 'de' ? 'sehr hoch' : 'very high');
    expect(details.tile).not.toContain('62 %');
    const overview = await shown('mould');
    expect(overview.block).toContain(language === 'de' ? 'Raumfeuchte-Ziel' : 'Room humidity target');
    expect(overview.rows.join(' ')).toContain('86 %');
    expect(overview.rows.join(' ')).not.toContain('62 %');
    // a room with the internal estimate only: the target marked as an estimate; a missing value never reads as 0
    const estimate = await card.evaluate((c, mp) => { const s = c._hass.states['sensor.freshairiq_status'];
      s.attributes.rooms.bad.mould_protection = { ...mp, source: 'internal_estimate', data_quality: 'estimated', surface_temperature_kind: 'estimated', target_kind: 'estimated', target_rh: null, condensation: null,
        governing_entity: null, fallback: null, points: [], thermal_bridge_hint: false, advice: { code: 'unknown', extra: [] }, surface_rh: null, mould_level: null,
        exposure: { ...mp.exposure, observed_24h_min: 0, above_24h_min: 0, observed_14d_min: 0, above_14d_min: 0 } };
      c._invalidateEntityCaches(); c._info = 'room:bad'; c._render();
      return [c.shadowRoot.querySelector('.mould-protection').textContent.replace(/\s+/g, ' '), c.shadowRoot.querySelector('[data-explain="surface_rh"]').textContent.replace(/\s+/g, ' ')]; }, PROTECTION);
    expect(estimate[0]).toContain(language === 'de' ? 'Oberflächenfeuchte: unbekannt' : 'Surface humidity: unknown');
    expect(estimate[0]).toContain(language === 'de' ? 'Raumfeuchte-Ziel: unbekannt' : 'Room humidity target: unknown');
    expect(estimate[0]).toContain(language === 'de' ? 'Letzte 24 h: noch keine Messhistorie' : 'Last 24 h: no measured history yet');
    expect(estimate[0]).not.toMatch(/: 0 %|0 min (über|above)/);
    expect(estimate[1]).toContain('– %');
    expect(estimate[1]).not.toMatch(/\b0 %/);
    // the advice names the airing path and the reference air really used; an unknown origin stays "reference air"
    const advised = advice => card.evaluate((c, [mp, advice]) => { const s = c._hass.states['sensor.freshairiq_status'];
      s.attributes.rooms.bad.mould_protection = { ...mp, advice: { ...mp.advice, extra: [], ...advice } };
      c._invalidateEntityCaches(); c._info = 'room:bad'; c._render();
      return c.shadowRoot.querySelector('.mould-protection').textContent.replace(/\s+/g, ' '); }, [PROTECTION, advice]);
    const de = language === 'de';
    const fan = await advised({ code: 'air_out', action: 'ventilate_indirectly', hold: null, path: 'fan', reference: 'neighbour' });
    expect(fan).toContain(de ? 'Ablüfter laufen lassen – die Nebenraumluft ist trockener' : 'Let the exhaust fan run – the air of the neighbouring room is drier');
    expect(fan).not.toMatch(/Stoßlüften|Air out briefly|Außenluft|outdoor air/);
    const linked = await advised({ code: 'air_out', action: 'ventilate_indirectly', hold: null, path: 'connection' });
    expect(linked).toContain(de ? 'Über den verbundenen Raum lüften – die Referenzluft ist trockener' : 'Air via the connected room – the reference air is drier');
    expect(linked).not.toMatch(/Stoßlüften|Air out briefly/);
    expect(await advised({ code: 'air_out', action: 'ventilate', hold: null, path: 'window', reference: 'outdoor' })).toContain(de ? 'Stoßlüften – die Außenluft ist trockener' : 'Air out briefly – the outdoor air is drier');
    const humid = await advised({ code: 'dehumidify', action: 'do_not_ventilate', hold: 'outdoor_humid', reference: 'neighbour' });
    expect(humid).toContain(de ? 'Nicht lüften: Die Nebenraumluft ist nicht trockener als die Raumluft.' : 'Do not air: The air of the neighbouring room is not drier than the room air.');
    expect(humid).not.toMatch(/Außenluft|outdoor air|Feinstaub|fine dust/);
    const neutral = await advised({ code: 'dehumidify', action: 'do_not_ventilate', hold: null });
    expect(neutral).toContain(de ? 'Nicht lüften. An der Wand kann Feuchte kondensieren.' : 'Do not air. Moisture may condense on the wall.');
    expect(neutral).not.toMatch(/Feinstaub|fine dust|feuchter als|not drier|belastet|polluted/);
    expect(errors).toEqual([]);
  });
}

// 1.0.1 (fix): "Feedback ist alle 15 Minuten möglich." and the running countdown sit inside the feedback section, indented like
// the form above and fully readable on a phone (320 and 360 px, German and English, also with larger text) – no horizontal scroll
for (const language of ['de', 'en']) for (const width of [320, 360]) {
  test(`1.0.1 (fix, ${language}, ${width} px): the feedback hint and its countdown are indented and fully visible`, async ({ page }) => {
    const errors = await supportCard(page, language, { width, height: 740, cooldown: 0 });
    const card = page.locator('#card');
    const measure = (bigger = false) => card.evaluate((c, bigger) => {
      const sr = c.shadowRoot, result = sr.getElementById('feedback-result'), group = result.closest('section'), copy = group.querySelector('.settings-field-copy');
      let st = sr.getElementById('zz-big'); if (bigger && !st) { st = document.createElement('style'); st.id = 'zz-big'; st.textContent = '#feedback-result{font-size:17px!important;line-height:1.35!important}'; sr.appendChild(st); }
      result.scrollIntoView({ block: 'center' });
      const g = group.getBoundingClientRect(), range = document.createRange(); range.selectNodeContents(result);
      const lines = [...range.getClientRects()].filter(r => r.width > 0), copyRange = document.createRange(); copyRange.selectNodeContents(copy.querySelector('b'));
      const panel = result.closest('.settings-panel') || group.parentElement;
      return { text: result.textContent.trim(), left: Math.min(...lines.map(r => r.left)) - g.left, right: g.right - Math.max(...lines.map(r => r.right)),
        bottom: g.bottom - Math.max(...lines.map(r => r.bottom)), top: Math.min(...lines.map(r => r.top)) - g.top, align: Math.abs(Math.min(...lines.map(r => r.left)) - copyRange.getClientRects()[0].left),
        lines: new Set(lines.map(r => Math.round(r.top))).size, scroll: [panel.scrollWidth - panel.clientWidth, document.documentElement.scrollWidth - document.documentElement.clientWidth, result.scrollWidth - result.clientWidth] };
    }, bigger);
    const check = (m, text) => {
      expect(m.text).toBe(text);
      expect(m.left, 'indented like the form').toBeGreaterThanOrEqual(10);
      expect(m.align, 'aligned with the form content').toBeLessThanOrEqual(1);
      expect(m.right, 'inside on the right').toBeGreaterThanOrEqual(10);
      expect(m.bottom, 'room below').toBeGreaterThanOrEqual(10);
      expect(m.top).toBeGreaterThan(0);
      expect(m.scroll.every(v => v <= 0), `no horizontal scrolling ${m.scroll}`).toBe(true);
    };
    const idle = language === 'de' ? 'Feedback ist alle 15 Minuten möglich.' : 'Feedback can be sent once every 15 minutes.';
    check(await measure(), idle);
    const big = await measure(true);
    check(big, idle);
    expect(big.lines).toBeGreaterThanOrEqual(2);                                    // larger text wraps instead of being cut
    // the countdown of a sent feedback (server cooldown of this entry) – the same place, the 15 minute rule unchanged
    await card.evaluate(c => { const s = c._hass.states['sensor.freshairiq_status']; s.attributes.diagnostics_upload = { ...s.attributes.diagnostics_upload, feedback_cooldown_until: new Date(Date.now() + 14 * 60e3 + 30e3).toISOString() };
      const st = c.shadowRoot.getElementById('zz-big'); if (st) st.remove(); c._invalidateEntityCaches(); c._render(); });
    const countdown = await measure();
    check(countdown, language === 'de' ? 'Feedback ist nur alle 15 Minuten möglich. Nächstes Feedback in 15 Min.' : 'Feedback can only be sent once every 15 minutes. Next feedback in 15 min.');
    expect(await card.evaluate(c => c.shadowRoot.getElementById('feedback-send').disabled)).toBe(true);
    expect(errors).toEqual([]);
  });
}

// 1.1.0 (CLEAN(6) finding): the overview's maximum uses the same effective surface values as the mould section and the room
// details – a single room at 93 % on its wall sensor reads 93 % there too (not the estimate behind the airing decision)
for (const language of ['de', 'en']) {
  test(`1.1.0 (${language}): the mould overview maximum is the wall sensor's 93 %`, async ({ page }) => {
    const errors = await supportCard(page, language, { cooldown: 0 });
    const card = page.locator('#card');
    const look = await card.evaluate((c, mp) => {
      const s = c._hass.states['sensor.freshairiq_status'];
      s.attributes.max_surface_rh = 62;
      s.attributes.rooms.bad = { ...s.attributes.rooms.bad, surface_rh: 62, mould_level: 'Slightly elevated', mould_protection: mp };
      c._invalidateEntityCaches(); c._info = null; c._render();
      const tile = c.shadowRoot.querySelector('.decision-impact[data-info="mould"]');
      const overview = tile && tile.textContent.replace(/\s+/g, ' ');
      c._info = 'room:bad'; c._render();
      const detail = c.shadowRoot.querySelector('[data-explain="surface_rh"]').textContent.replace(/\s+/g, ' ');
      c._info = 'mould'; c._render();
      return { overview, detail, rows: [...c.shadowRoot.querySelectorAll('.breakdown-row')].map(r => r.textContent.replace(/\s+/g, ' ')).join(' ') };
    }, { ...PROTECTION, surface_rh: 93.0, mould_level: 'Very high' });
    expect(look.overview).toMatch(/max\. 93 %/);
    expect(look.overview).toMatch(/1 (auffällig|elevated)/);
    expect(look.detail).toContain('93 %');
    expect(look.rows).toContain('93 %');
    for (const text of Object.values(look)) expect(text).not.toContain('62 %');
    expect(errors).toEqual([]);
  });
}
