// Where the FreshAirIQ card gets its data from (0.26.5.3).
//
// Live channel: the dashboard state is no longer carried by the attributes of
// the status sensor (every attribute change was a recorder row). The card
// subscribes to freshairiq/dashboard/subscribe and merges the pushed payload
// into the status entity it found, so the rest of the card reads it as before.
// Status sensors of older versions still carry the payload as attributes and
// keep working unchanged.
//
// Also: German wording of the status and reason texts of the integration, and the
// ventilation log export (PDF per airing or per day, CSV; user feedback 0.26.5.3).
// Loaded by freshairiq-card.js with the card version (?v=), like the English module.
export const reasonDE = value => {
    var _a, _b;
    const s = String(value || "");
    if (s.startsWith("Short-term 5-minute close check expects")) {
        const n = ((_a = s.match(/(\d+)\s*ml/)) === null || _a === void 0 ? void 0 : _a[1]) || "–";
        return `Kurzfristiger Schließcheck (5 min): voraussichtlich ${n} ml Feuchteabbau`;
    }
    if (s.startsWith("About") && s.includes("moisture can be removed")) {
        const n = ((_b = s.match(/About\s+(\d+)\s+ml/)) === null || _b === void 0 ? void 0 : _b[1]) || "–";
        return `Etwa ${n} ml Feuchtigkeit können entfernt werden`;
    }
    if (s.startsWith("Pollen load")) {
        return "Pollenbelastung liegt über dem eingestellten Grenzwert";
    }
    return ({ "Target reached or additional ventilation benefit is too low": "Ziel erreicht oder zusätzlicher Lüftungsnutzen zu gering", "Reference air no longer removes moisture": "Die Referenzluft nimmt keine nennenswerte Feuchtigkeit mehr auf", "Room goals were reached; the close is kept while humidity stays inside the hysteresis band": "Die Ziele dieses Raums wurden in dieser Lüftung erreicht; die Schließempfehlung bleibt innerhalb der Feuchte-Hysterese bestehen", "Room goals reached; the room is set to close once its goals are reached": "Die Ziele dieses Raums sind erreicht; für diesen Raum ist „Schließen, wenn die Ziele erreicht sind“ gewählt", "Room air is already dry; further airing would dry it out too much": "Die Raumluft ist bereits trocken; weiteres Lüften würde sie zu stark austrocknen", "Configured temperature limit for airing reached; close because of the temperature, not because enough moisture was removed": "Temperaturgrenze beim Lüften erreicht – Schließen wegen der Temperatur, nicht weil genug Feuchtigkeit entfernt wurde", "Reference air would add moisture": "Referenzluft würde zusätzliche Feuchtigkeit eintragen", "Potential exists, but ventilation threshold is not reached": "Potenzial vorhanden, Lüftungsschwelle noch nicht erreicht", "No meaningful ventilation demand": "Kein sinnvoller Lüftungsbedarf", "Missing or implausible measurements": "Messwerte fehlen oder sind unplausibel", "Room is visible but excluded from FreshAirIQ calculations": "Raum wird angezeigt, beeinflusst die Berechnungen aber nicht" }[s] || s);
};
// Today minus ``daysBack`` as YYYY-MM-DD in Home Assistant's time zone (the browser's when it is unknown or invalid).
export const ventLogDay = (hass, daysBack = 0) => {
    const zone = hass?.config?.time_zone, options = { year: "numeric", month: "2-digit", day: "2-digit" };
    let parts;
    try { parts = new Intl.DateTimeFormat("en-US", zone ? { ...options, timeZone: zone } : options).formatToParts(new Date()); }
    catch (_) { parts = new Intl.DateTimeFormat("en-US", options).formatToParts(new Date()); }
    const part = type => Number(parts.find(p => p.type === type).value);
    return new Date(Date.UTC(part("year"), part("month") - 1, part("day") - daysBack)).toISOString().slice(0, 10);
};
// 0.26.5.4: what sharing diagnostics is good for (admin hint while undecided).
export const consentHint = de => de
    ? { label: "Diagnosen teilen", title: "Diagnosen teilen?", text: "Damit lernen neue Räume schneller und Prognosen werden für alle genauer – aus echten Lüftungen vieler Häuser. Pseudonymisiert, ohne Namen oder Standort; ohne Zustimmung wird nichts gesendet. Festlegen unter Geräte & Dienste → FreshAirIQ → Konfigurieren → Verlauf, Lernen & Diagnose → Diagnose-Freigabe.", later: "Später", open: "Öffnen" }
    : { label: "Share diagnostics", title: "Share diagnostics?", text: "This lets new rooms learn faster and makes forecasts more accurate for everyone – from real airings of many homes. Pseudonymised, no names or location; nothing is sent without consent. Decide under Devices & services → FreshAirIQ → Configure → History, learning & diagnostics → Diagnostics sharing.", later: "Later", open: "Open" };
export const statusTextDE = value => {
    var _a, _b;
    const s = String(value || "");
    if (s === "Keep windows closed")
        return "Fenster geschlossen lassen";
    if (s.startsWith("Ventilate now")) {
        const n = ((_a = s.match(/(\d+)\s*ml/)) === null || _a === void 0 ? void 0 : _a[1]) || "–";
        return `Jetzt lüften · etwa ${n} ml entfernbar`;
    }
    if (s.startsWith("Ventilation running")) {
        const n = ((_b = s.match(/(\d+)\s*ml/)) === null || _b === void 0 ? void 0 : _b[1]) || "–";
        return s.includes("added") ? `Lüftung läuft · ${n} ml Feuchtigkeit eingetragen` : `Lüftung läuft · ${n} ml Feuchtigkeit entfernt`;
    }
    if (s.startsWith("Close "))
        return "Fenster jetzt schließen";
    if (s.startsWith("Check "))
        return "Raumsensoren prüfen";
    if (s.startsWith("Pollen load"))
        return "Pollenbelastung zu hoch · Lüften verschoben";
    if (s.startsWith("Summer cooling"))
        return "Sommerkühlung sinnvoll";
    return s;
};

const FAIQ_LIVE_SUBSCRIBE = "freshairiq/dashboard/subscribe";
const FAIQ_LIVE_RETRY_MS = 30000;

export const FAIQ_LIVE_METHODS = {
    // IQ2 (0.26.7.1): what the forecast tile of a running airing says besides its main value (the forecast net change
    // of the room air): what the humidity target still needs and how well the forecast is calibrated. null = an
    // older payload without the IQ2 fields (the earlier wording is kept then).
    _iq2ForecastParts(st) {
        if (st.forecast_net_room_change_ml == null) return null;
        const parts = [], target = st.forecast_to_target_ml, range = st.forecast_interval_ml;
        if (target != null) parts.push(Number(target) >= 1 ? `bis zum Feuchteziel noch ≈ ${Math.round(Number(target))} ml` : "Feuchteziel erreicht");
        if (Array.isArray(range) && range.length === 2) parts.push(`Erwartungsbereich ${Math.round(range[0])} … ${Math.round(range[1])} ml`);
        else if (st.forecast_quality_state === "collecting") parts.push("Prognosegüte wird kalibriert");
        return parts;
    },
    // N2 (0.26.7.1): a season card names observed days, the minimum amount and the missing coverage separately – 60 days
    // alone never complete a season (observations near the season's start AND end are required as well)
    _seasonCardHtml(x, icon) {
        const n = Number(x.observed_days || 0), min = Number(x.min_days || 60);
        const missing = [n < min ? `Mindestmenge ${n}/${min} Tage` : "Mindestmenge erreicht"];
        if (!x.optimized && n > 0 && x.covers_start === false) missing.push("Saisonbeginn nicht beobachtet");
        if (!x.optimized && n > 0 && x.covers_end === false) missing.push("Saisonende noch nicht beobachtet");
        const text = x.optimized ? "Vollständig durchlaufen und ausreichend belegt" : n > 0 ? missing.join(" · ") : "Noch keine Beobachtungstage";
        return `<div class="season-card ${x.optimized ? "done" : ""}"><ha-icon icon="${escFeedback(icon)}"></ha-icon><b>${escFeedback(x.label || x.key)}</b> <strong>${n} Beobachtungstage</strong><i title="Mindestmenge"><em style="width:${Math.min(100, n / min * 100)}%"></em></i><small>${text}</small></div>`;
    },
    // R07 (0.26.7.2): IQ time tile – a countdown only while one is honest; past the target time with air that still
    // helps the airing is reassessed every cycle (no "0 min"), a negative value is the intended overrun at a close
    _iqTime(st) {
        const r = st.remaining_duration_min;
        const remaining = Number(r) || 0;
        // N1 (0.26.7.1): "0 min" is shown only for a real close; a zero or unknown remaining time of a running airing is
        // "being reassessed" – never "target reached" from None → 0 or a clamped value
        // the integration names why no remaining time can be given; the card shows it and computes no time of its own
        const why = st.remaining_duration_state === "reassessing" && st.remaining_duration_reason ? escFeedback(String(st.remaining_duration_reason).replace(/^(Restzeit nicht bestimmbar|Remaining time cannot be determined) – /, "")) : "Lüftung wirkt weiter";
        if (r == null || st.remaining_duration_state === "reassessing" || (remaining === 0 && st.remaining_duration_state !== "close")) return "<b>wird neu bewertet</b><small>" + why + "</small>";
        return `<b>${remaining > 0 ? `${Math.ceil(remaining)} min` : remaining < 0 ? `+${Math.ceil(Math.abs(remaining))} min` : "0 min"}</b><small>${remaining > 0 ? "bis Ziel" : remaining < 0 ? "über Ziel" : "jetzt schließen"}</small>`;
    },
    _statusEntity() {
        const raw = this._statusEntityRaw();
        const attrs = raw && raw.attributes;
        if (!attrs || !attrs.freshairiq_live_api || attrs.rooms != null) return raw;
        const entryId = attrs.freshairiq_entry_id || null;
        this._ensureLive(entryId);
        const live = this._live;
        // 0.26.5.4 (audit S13): without a live channel the status sensor and the room entities still
        // carry the status and the rooms - shown with a notice instead of an empty card
        if (!live || live.entryId !== entryId) return this._liveFailed ? this._liveDegraded(raw) : null; // first payload still on its way
        const merged = this._liveMerged;
        if (merged && merged.raw === raw && merged.payload === live.payload) return merged.state;
        const state = Object.assign({}, raw, { attributes: Object.assign({}, attrs, live.payload) });
        this._liveMerged = { raw, payload: live.payload, state };
        return state;
    },
    _liveDegraded(raw) {
        const cached = this._liveDegradedState;
        if (cached && cached.raw === raw) return cached.state;
        const state = Object.assign({}, raw, { attributes: Object.assign({}, raw.attributes, { freshairiq_live_unavailable: true }) });
        this._liveDegradedState = { raw, state };
        return state;
    },
    _liveNotice() {
        // audit F04: a payload of another (e.g. replaced) FreshAirIQ entry does not count as a working live channel
        const raw = this._statusEntityRaw(), entryId = (raw && raw.attributes && raw.attributes.freshairiq_entry_id) || null;
        if (!this._liveFailed || (this._live && this._live.entryId === entryId)) return "";
        const text = this._uiLanguage() === "de"
            ? "Live-Verbindung zu FreshAirIQ gestört – eingeschränkte Anzeige aus den Sensoren, neuer Versuch läuft"
            : "Live connection to FreshAirIQ disrupted – limited view from the sensors, retrying";
        return `<div class="live-notice" role="status" style="margin:0 0 8px;padding:6px 10px;border-radius:10px;font-size:12px;color:#ffcf8a;background:rgba(255,180,95,.09);border:1px solid rgba(255,180,95,.35)">${text}</div>`;
    },
    _ensureLive(entryId) {
        const connection = this._hass && this._hass.connection;
        if (!connection || typeof connection.subscribeMessage !== "function") { this._liveFailed = true; return; }
        const key = entryId || "";
        if (this._liveSub && this._liveSub.key === key && this._liveSub.connection === connection) return;
        // 1.1.1: a new Home Assistant connection object (same entry): the old subscription, its ready watch and retry pause
        // end here and whatever the old connection still delivers is ignored; its last payload only bridges the gap like
        // on a reconnect (open windows keep their content) and goes as soon as the new connection refuses
        if (this._liveConn !== connection) {
            if (this._liveConn) { this._stopLive(); this._liveRetryAt = 0; this._liveQuickRetry = false; }
            this._liveConn = connection;
        }
        if (this._liveRetryAt && Date.now() < this._liveRetryAt) return;
        this._stopLive();
        const sub = { key, connection, unsub: null, closed: false };
        this._liveSub = sub;
        const message = { type: FAIQ_LIVE_SUBSCRIBE };
        if (entryId) message.entry_id = entryId;
        // 1.1.1: Home Assistant makes a subscription again after a reconnect but drops it without a word when that fails
        // (after a restart FreshAirIQ often is not loaded yet); the card makes it again itself and sees the failure
        connection.subscribeMessage(payload => this._onLivePayload(sub, payload), message, { resubscribe: false })
            .then(unsub => {
                if (sub.closed) { unsub(); return; }
                sub.unsub = unsub;
                this._watchLiveReady(connection);
            })
            .catch(err => {
                if (this._liveSub !== sub) return;
                this._liveSub = null;
                this._liveFailed = true;
                if (!err || err.code !== 3) this._live = null;   // 1.1.1: FreshAirIQ refused; the last payload is no current value
                // 1.1.1: the connection came back before this rejection arrived, so its "ready" is already over; one
                // new attempt at once instead of waiting for the retry pause
                const back = err && err.code === 3 && connection.connected === true && !this._liveQuickRetry;
                this._liveQuickRetry = back;
                this._liveRetryAt = back ? 0 : Date.now() + FAIQ_LIVE_RETRY_MS;
                clearTimeout(this._liveRetryTimer);
                this._liveRetryTimer = back ? null : setTimeout(() => { this._liveRetryTimer = null; this._liveChanged(); }, FAIQ_LIVE_RETRY_MS);
                if (!back) this._watchLiveReady(connection);
                this._liveChanged(); // the limited view at once, not after the retry pause
            });
    },
    // 1.1.1 (render failures, used by freshairiq-card.js): a failed live update keeps the open window with its last
    // content, scroll and inputs and shows the notice in it; a window that cannot be drawn is remembered for "Try again"
    _keepWindow(error, view, phase) {
        const open = phase === "live refresh" && this.shadowRoot && this.shadowRoot.querySelector(".subdialog, .dialog-scroll");
        if (open) { this._showRenderNotice(error, view, false, open); return true; }
        this._renderRecovery = { info: this._info, dialogOpen: this._dialogOpen, infoStack: (this._infoStack || []).slice() };
        return false;
    },
    _placeRenderNotice(body, into) {
        const host = body ? into || this.shadowRoot.querySelector(".card") : null;
        if (body && !host) return;
        if (host) {
            const old = host.querySelector(":scope > .faiq-render-notice");
            if (old) old.remove();
            const holder = document.createElement("template");
            holder.innerHTML = body;
            host.prepend(holder.content);
        }
        const button = (host || this.shadowRoot).querySelector(".faiq-render-retry");
        if (button) button.addEventListener("click", e => {
            e.stopPropagation();
            const back = this._renderRecovery;
            this._renderRecovery = null;
            if (back) { this._info = back.info; this._dialogOpen = back.dialogOpen; this._infoStack = back.infoStack; }
            this._render();
        });
    },
    _renderNoticeGone() {
        const notice = this.shadowRoot && this.shadowRoot.querySelector(".subdialog > .faiq-render-notice, .dialog-scroll > .faiq-render-notice");
        if (notice) notice.remove();
    },
    // 1.1.1: an open window is patched in place like for a live push; a full render would rebuild it
    _liveChanged() {
        if (!this.isConnected) return;
        if (this._info || this._dialogOpen) this._queueLiveRefresh();
        else this._queueRender();
    },
    // 1.1.0 (community: "Connection lost", code 3): a subscription lost with the connection is made again as soon as
    // Home Assistant reports the connection ready, not only after the retry pause; once, and never for a removed card
    _watchLiveReady(connection) {
        if (this._liveReady || typeof connection.addEventListener !== "function") return;
        const ready = () => {
            this._unwatchLiveReady();
            if (this._liveSub) this._stopLive();   // 1.1.1: the subscription ended with the old connection
            this._liveRetryAt = 0;
            this._liveChanged();
        };
        connection.addEventListener("ready", ready);
        this._liveReady = { connection, ready };
    },
    _unwatchLiveReady() {
        const watch = this._liveReady;
        this._liveReady = null;
        if (watch) { try { watch.connection.removeEventListener("ready", watch.ready); } catch (_) { /* connection already gone */ } }
    },
    _stopLive() {
        this._unwatchLiveReady();
        clearTimeout(this._liveRetryTimer); this._liveRetryTimer = null;
        const sub = this._liveSub;
        this._liveSub = null;
        if (!sub) return;
        sub.closed = true;
        if (sub.unsub) { try { sub.unsub(); } catch (_) { /* connection already gone */ } }
    },
    _onLivePayload(sub, payload) {
        if (this._liveSub !== sub || !payload || typeof payload !== "object") return;
        this._live = { entryId: sub.key || null, payload };
        this._liveFailed = false; this._liveQuickRetry = false;
        clearTimeout(this._liveRetryTimer); this._liveRetryTimer = null;   // 1.1.1: no late render from an earlier failure
        this._liveChanged();
    },
};

export const FAIQ_EXPORT_METHODS = {
    // 0.26.5.4 (community): how much of the room air the running airing has
    // replaced and how long it takes to 95 % under the current conditions.
    // Display only - no goal, no influence on any recommendation.
    _airExchangeLine(r) {
        const a = r && r.active && r.air_exchange;
        if (!a) return "";
        const de = this._uiLanguage() === "de";
        const pct = Math.max(0, Math.round(Number(a.exchanged_percent) || 0));
        const rest = a.minutes_to_95;
        const tail = pct >= 95 || rest === 0
            ? (de ? "praktisch vollständig" : "practically complete")
            : rest === null || rest === undefined ? "" : (de ? `bis 95 % noch ca. ${Math.max(1, Math.round(rest))} min` : `about ${Math.max(1, Math.round(rest))} min to 95 %`);
        const estimate = a.estimate ? (de ? " · Schätzung" : " · estimate") : "";
        return `<div class="muted air-exchange">${de ? "Luftaustausch" : "Air exchange"} ${pct} %${tail ? ` · ${tail}` : ""}${estimate}</div>`;
    },
    // 0.26.7.2 (support diagnosis 21.11.): the period as calendar dates in Home Assistant's time zone, the one the export
    // endpoint uses (at 00:20 in Berlin "to" is already the new day); a date the user chose stays during live updates,
    // one left untouched follows the current day (only "from" changed before midnight: "to" is the new day after it)
    _ventLogRange() {
        const kept = this._ventLogChosen || {};
        return { start: kept.start || ventLogDay(this._hass, 30), end: kept.end || ventLogDay(this._hass) };
    },
    _keepVentLogRange(field, id) {
        this._ventLogChosen = { ...(this._ventLogChosen || {}), [field]: this.shadowRoot?.getElementById(id)?.value || "" };
    },
    _ventLogExtras() {
        const de = this._uiLanguage() === "de";
        return `<label style="display:flex;align-items:center;gap:6px;font-size:12px;min-height:32px;order:-1;flex-basis:100%"><input type="checkbox" id="ventlog-daily"${this._ventLogDaily ? " checked" : ""}><span>${de ? "Pro Tag zusammenfassen" : "Summarise per day"}</span></label><button class="quick-forecast" id="ventlog-csv"><ha-icon icon="mdi:file-delimited-outline"></ha-icon><b>${de ? "Als CSV" : "As CSV"}</b><span>${de ? "für Tabellen" : "for spreadsheets"}</span></button>`;
    },
    async _exportVentilationLog(format = "pdf") {
        const csv = format === "csv";
        const button = this.shadowRoot?.getElementById(csv ? "ventlog-csv" : "ventlog-export");
        const original = button?.innerHTML;
        const de = this._uiLanguage() === "de";
        try {
            const entryId = this._settingsEntryId();
            if (!entryId) throw new Error("FreshAirIQ-Konfiguration nicht gefunden");
            const start = this.shadowRoot?.getElementById("ventlog-start")?.value || "";
            const end = this.shadowRoot?.getElementById("ventlog-end")?.value || "";
            const daily = !!this.shadowRoot?.getElementById("ventlog-daily")?.checked;
            this._ventLogDaily = daily;
            if (button) button.innerHTML = csv
                ? `<ha-icon icon="mdi:progress-clock"></ha-icon><b>${de ? "CSV wird erstellt" : "Creating CSV"}</b><span>${de ? "bitte warten" : "please wait"}</span>`
                : this._tx('<ha-icon icon="mdi:progress-clock"></ha-icon><b>PDF wird erstellt</b><span>bitte warten</span>');
            const query = `start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}${daily ? "&group=day" : ""}${csv ? "&format=csv" : ""}`;
            const payload = await this._hass.callApi("GET", `freshairiq/ventilation-log/${entryId}?${query}`);
            let blob;
            if (csv) {
                blob = new Blob([payload.csv || ""], { type: "text/csv;charset=utf-8" });
            } else {
                const raw = atob(payload.pdf_base64 || "");
                const bytes = new Uint8Array(raw.length);
                for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
                blob = new Blob([bytes], { type: "application/pdf" });
            }
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a"); a.href = url; a.download = payload.filename || `FreshAirIQ-Lueftungsprotokoll.${csv ? "csv" : "pdf"}`; a.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (err) {
            console.error("FreshAirIQ ventilation log export failed", err);
            const info = this._rememberSupportError(err, csv ? "FAIQ-CSV-EXPORT-001" : "FAIQ-PDF-EXPORT-001");
            window.alert(this._supportErrorText(info));
        } finally { if (button && original) button.innerHTML = original; }
    },
};

// 0.26.5.5: house map card and "Darstellung: Hauskarte" (freshairiq-card-house.js). Awaited here so it is
// ready before freshairiq-card.js defines its elements; a failure never blocks the card.
try {
    await import(new URL(`./freshairiq-card-house.js${new URL(import.meta.url).search}`, import.meta.url).href);
} catch (error) {
    console.error("FreshAirIQ house map registration failed", error);
}
// 0.26.5.5: passive test of a new moisture formula, a section in "Wie gut FreshAirIQ aktuell vorhersagt" – now the
// section "Experimentell" with the status of the adopted base formula.
// Hotfix (31.10.): a failed download no longer hides the section silently – it stays visible with the reason.
try {
    await import(new URL(`./freshairiq-card-shadow.js${new URL(import.meta.url).search}`, import.meta.url).href);
} catch (error) {
    console.error("FreshAirIQ section \"Experimentell\" failed", error);
    customElements.whenDefined("freshairiq-card").then(() => shadowLoadFailed(customElements.get("freshairiq-card"), error));
}
export function shadowLoadFailed(cls, error) {
    const proto = cls && cls.prototype;
    if (!proto || proto.__faiqShadow || typeof proto._learningPanel !== "function") return;
    proto.__faiqShadow = "failed";
    const learningPanel = proto._learningPanel;
    proto._learningPanel = function (st) {
        const html = learningPanel.call(this, st);
        const end = this._info === "learning:quality" && typeof html === "string" ? html.lastIndexOf("</section>") : -1;
        if (end < 0) return html;
        const en = typeof this._uiLanguage === "function" && this._uiLanguage() === "en";
        const reason = String((error && error.message) || error || "").replace(/[&<>"']/g, " ").slice(0, 160);
        const text = en
            ? ["Experimental", "The note on the adopted base formula could not be loaded on this device. Please reload the page (in the app: pull down or restart the app).", "Error code FAIQ-UI-SHADOW-001"]
            : ["Experimentell", "Der Hinweis zur übernommenen Grundformel konnte auf diesem Gerät nicht geladen werden. Bitte die Seite neu laden (in der App: nach unten ziehen oder die App neu starten).", "Fehlercode FAIQ-UI-SHADOW-001"];
        return html.slice(0, end) + `<div class="learning-overview-note faiq-shadow-test faiq-shadow-failed" role="alert" style="overflow-wrap:anywhere"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span><b>${text[0]}</b><br>${text[1]}<br><small>${text[2]}${reason ? ` · ${reason}` : ""}</small></span></div>` + html.slice(end);
    };
}

// U03 (0.26.7.1): unsent feedback drafts, per integration entry and feedback type; a draft is deleted only after the
// Hub confirmed it. 05c (0.26.7.3): also kept over a full reload – in this browser session (sessionStorage), per Home
// Assistant login, integration entry and feedback type; the dashboard card and the house map share it.
const FAIQ_FEEDBACK_DRAFTS = new Map();
const FAIQ_FEEDBACK_TYPES = ["bug", "improvement", "other"];
const escFeedback = v => String(v ?? "").split("&").join("&amp;").split("<").join("&lt;").split(">").join("&gt;").split('"').join("&quot;").split("'").join("&#039;");
const loadFeedbackDraft = key => {
    try { const v = JSON.parse(sessionStorage.getItem(key) || "null"); return v && typeof v === "object" ? v : {}; } catch (_) { return {}; }
};
const keepFeedbackDraft = d => {
    const texts = Object.fromEntries(FAIQ_FEEDBACK_TYPES.filter(t => d.texts[t]).map(t => [t, String(d.texts[t])]));
    try {
        if (Object.keys(texts).length || d.type !== "bug") sessionStorage.setItem(d.key, JSON.stringify({ type: d.type, texts }));
        else sessionStorage.removeItem(d.key);
    } catch (_) { /* storage off or full: the draft stays in memory */ }
};
// The feedback form of the dashboard card (mixed into the card like FAIQ_LIVE_METHODS).
// 1.0.1 (#37): the mould protection of a room in the dashboard and the house map's room window – surface value and its source,
// the governing measuring point, the room humidity target, exposure, trend, condensation, thermal bridge and the advice
const MOULD_TEXT = {
    de: { title: "Schimmelschutz", surface: "Oberflächenfeuchte", src: { wall_sensor: "Wandfühler", ha_mold_indicator: "Schimmelindikator", external_sensor: "Oberflächen-Sensor", internal_estimate: "interne Schätzung" },
        quality: { measured: "gemessene Wandtemperatur", external: "extern gemeldeter Oberflächenwert", estimated: "geschätzte Wandtemperatur", unknown: "kein gültiger Raumwert" },
        point: "maßgebliche Messstelle", wall: "Wand", target: "Raumfeuchte-Ziel", target_text: "höchstens {v} % – hält die Oberfläche bei 75 %", estimate: "Schätzung", unknown: "unbekannt",
        level: "Schimmelrisiko", levels: { "Very high": "sehr hoch", High: "hoch", Elevated: "erhöht", "Slightly elevated": "leicht erhöht", Low: "niedrig" },
        fallback: { wall_sensor_failed: "{e} fällt aus ({i}) – die nächste Messstelle gilt", walls_unavailable: "kein gültiger Wandwert ({e}: {i})", external_unavailable: "Oberflächen-Sensor nicht nutzbar ({i})" },
        issue: { missing: "fehlt", unavailable: "nicht verfügbar", invalid: "kein gültiger Wert", wrong_unit: "falsche Einheit", out_of_range: "außerhalb 0–100 %", not_mold_indicator: "kein Feuchte-Sensor", room_humidity_sensor: "ist der Raumfeuchtesensor" },
        condensation: "Kondensationsgefahr: die Oberfläche hat den Taupunkt ({v} °C) erreicht.", h24: "Letzte 24 h", d14: "14 Tage", above: "{d} über 75 %", events: "{n}× überschritten",
        days: "an {n} Tagen", no_history: "noch keine Messhistorie", trend: { rising: "Trend steigend", falling: "Trend fallend", steady: "Trend gleichbleibend", insufficient_history: "noch zu wenig Verlauf für einen Trend" },
        gaps: "{n} Messlücken (Ausfall oder Neustart) – nicht mitgezählt", bridge: "Möglicher Hinweis auf eine Wärmebrücke: {e} war an mehreren Tagen auffällig kalt.",
        advice: { air_out: "Stoßlüften – {r} ist trockener und trocknet die Wand.", air_out_fan: "Ablüfter laufen lassen – {r} ist trockener und trocknet die Wand.",
            air_out_connection: "Über den verbundenen Raum lüften – {r} ist trockener und trocknet die Wand.", air_on: "Weiter lüften – {r} ist trockener und trocknet auch die Wand.", ok: "Unter dem Schutzziel – nichts zu tun.", unknown: "Ohne gültigen Oberflächenwert keine Empfehlung." },
        act: { close: "Jetzt schließen", wait: "Warten", ventilate_later: "Später lüften", do_not_ventilate: "Nicht lüften", check_sensor: "Sensor prüfen", okay: "In Ordnung", monitor_only: "Beobachten",
            ventilate: "Lüften", continue_ventilating: "Weiter lüften", ventilate_for_cooling: "Zum Kühlen lüften", ventilate_indirectly: "Indirekt lüften", open_fully: "Ganz öffnen", monitor_open: "Offen lassen" },
        hold: { temperature_limit: "Die Mindesttemperatur ist erreicht.", goals_reached: "Die Raumziele sind erreicht.", summer_warming: "Die Außenluft kühlt nicht mehr.", too_dry: "Die Raumluft ist bereits trocken.",
            closing: "Weiteres Lüften bringt der Raumluft kaum noch etwas.", outdoor_blocked: "Die Außenluft ist belastet (Feinstaub oder Pollen).", outdoor_humid: "{R} ist nicht trockener als die Raumluft.",
            wait: "Lüften lohnt sich für die Raumluft noch nicht.", house_wait: "Das Haus wartet auf ein besseres Lüftungsfenster.", check_sensor: "Die Raummesswerte sind unsicher.",
            no_demand: "Die Raumluft braucht gerade keine Lüftung.", no_benefit: "{R} trocknet die Wand gerade nicht." },
        ref: { outdoor: "die Außenluft", neighbour: "die Nebenraumluft", reference: "die Referenzluft" },
        damp: "Die Wand bleibt feucht.", wet: "An der Wand kann Feuchte kondensieren.",
        remedy: { dehumidify: "Entfeuchten senkt die Feuchte an der Wand.", dehumidifier: "Den Entfeuchter nutzen – er senkt die Feuchte an der Wand.", warm: "Moderat temperieren – die Oberfläche ist sehr kalt.", check_cold_spot: "Die kalte Stelle prüfen: Messpunkt oder mögliche Wärmebrücke." },
        points: "Messstellen", risk: "Risiko und Datenqualität – kein Nachweis von Schimmel." },
    en: { title: "Mould protection", surface: "Surface humidity", src: { wall_sensor: "Wall sensor", ha_mold_indicator: "Mold indicator", external_sensor: "Surface sensor", internal_estimate: "internal estimate" },
        quality: { measured: "measured wall temperature", external: "externally reported surface value", estimated: "estimated wall temperature", unknown: "no valid room value" },
        point: "governing measuring point", wall: "wall", target: "Room humidity target", target_text: "at most {v} % – keeps the surface at 75 %", estimate: "estimate", unknown: "unknown",
        level: "Mould risk", levels: { "Very high": "very high", High: "high", Elevated: "elevated", "Slightly elevated": "slightly elevated", Low: "low" },
        fallback: { wall_sensor_failed: "{e} fails ({i}) – the next measuring point counts", walls_unavailable: "no valid wall value ({e}: {i})", external_unavailable: "surface sensor not usable ({i})" },
        issue: { missing: "missing", unavailable: "unavailable", invalid: "no valid value", wrong_unit: "wrong unit", out_of_range: "outside 0–100 %", not_mold_indicator: "not a humidity sensor", room_humidity_sensor: "is the room humidity sensor" },
        condensation: "Condensation risk: the surface has reached the dew point ({v} °C).", h24: "Last 24 h", d14: "14 days", above: "{d} above 75 %", events: "exceeded {n}×",
        days: "on {n} days", no_history: "no measured history yet", trend: { rising: "trend rising", falling: "trend falling", steady: "trend steady", insufficient_history: "not enough history for a trend yet" },
        gaps: "{n} gaps in the data (outage or restart) – not counted", bridge: "Possible sign of a thermal bridge: {e} was remarkably cold on several days.",
        advice: { air_out: "Air out briefly – {r} is drier and dries the wall.", air_out_fan: "Let the exhaust fan run – {r} is drier and dries the wall.",
            air_out_connection: "Air via the connected room – {r} is drier and dries the wall.", air_on: "Keep airing – {r} is drier and dries the wall too.", ok: "Below the protection target – nothing to do.", unknown: "No advice without a valid surface value." },
        act: { close: "Close now", wait: "Wait", ventilate_later: "Air later", do_not_ventilate: "Do not air", check_sensor: "Check sensor", okay: "Okay", monitor_only: "Monitor",
            ventilate: "Air out", continue_ventilating: "Keep airing", ventilate_for_cooling: "Air for cooling", ventilate_indirectly: "Air indirectly", open_fully: "Open fully", monitor_open: "Leave open" },
        hold: { temperature_limit: "The minimum temperature is reached.", goals_reached: "The room goals are reached.", summer_warming: "The outdoor air no longer cools.", too_dry: "The room air is already dry.",
            closing: "Further airing hardly helps the room air any more.", outdoor_blocked: "The outdoor air is polluted (fine dust or pollen).", outdoor_humid: "{R} is not drier than the room air.",
            wait: "Airing does not pay off for the room air yet.", house_wait: "The house waits for a better airing window.", check_sensor: "The room readings are uncertain.",
            no_demand: "The room air needs no airing right now.", no_benefit: "{R} does not dry the wall right now." },
        ref: { outdoor: "the outdoor air", neighbour: "the air of the neighbouring room", reference: "the reference air" },
        damp: "The wall stays damp.", wet: "Moisture may condense on the wall.",
        remedy: { dehumidify: "Dehumidifying lowers the humidity at the wall.", dehumidifier: "Use the dehumidifier – it lowers the humidity at the wall.", warm: "Temper moderately – the surface is very cold.", check_cold_spot: "Check the cold spot: measuring point or a possible thermal bridge." },
        points: "Measuring points", risk: "Risk and data quality – no proof of mould." },
};
// The value, risk level and source of the mould protection really used (#37) replace the room's own figures wherever a
// card shows them, so every view names the same result; a room without it keeps its fields.
export function mouldView(r) {
    const m = r && r.mould_protection;
    if (!m || typeof m !== "object") return r;
    return Object.assign({}, r, { surface_rh: m.surface_rh ?? null, mould_level: m.mould_level || "Unknown", surface_rh_source: m.source || "unknown" });
}
// The reference air named in the advice is the one really used; an unknown origin stays "reference air".
function mouldRef(a, L, text) {
    const r = L.ref[a.reference] || L.ref.reference;
    return String(text || "").replace("{r}", r).replace("{R}", r.charAt(0).toUpperCase() + r.slice(1));
}
export function mouldAdvice(a, L, dehumidifier) {
    if (!a || !a.code) return "";
    if (a.code === "air_out") {
        const key = ["continue_ventilating", "monitor_open"].includes(a.action) ? "air_on" : a.path === "fan" || a.path === "connection" ? `air_out_${a.path}` : "air_out";
        return mouldRef(a, L, L.advice[key]);
    }
    if (a.code === "ok" || a.code === "unknown") return L.advice[a.code];
    const hold = mouldRef(a, L, L.hold[a.hold]);
    const head = [L.act[a.action] ? (hold ? `${L.act[a.action]}: ${hold}` : `${L.act[a.action]}.`) : hold, a.reason === "condensation" ? L.wet : L.damp].filter(Boolean).join(" ");
    return [head, ...[a.code, ...(a.extra || [])].map(k => L.remedy[k === "dehumidify" && dehumidifier ? "dehumidifier" : k] || "")].filter(Boolean).join(" ");
}
export function mouldProtectionHtml(r, language, states, compact = false) {
    const m = r && r.mould_protection;
    if (!m || typeof m !== "object") return "";
    const de = language === "de", L = MOULD_TEXT[de ? "de" : "en"], e = escFeedback;
    const known = v => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
    const num = (v, d = 1) => Number(v).toLocaleString(de ? "de-DE" : "en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
    const name = id => (((states || {})[id] || {}).attributes || {}).friendly_name || id;
    const fill = (text, map) => Object.entries(map).reduce((t, [k, v]) => t.split(`{${k}}`).join(v), text);
    const dur = min => { const h = Math.floor(min / 60), mm = Math.round(min % 60); return h ? `${h} h ${mm} min` : `${mm} min`; };
    const a = m.advice || {}, x = m.exposure || {}, f = m.fallback;
    const source = `${L.src[m.source] || L.unknown} · ${L.quality[m.data_quality] || ""}`;
    const level = `${L.level}: ${L.levels[m.mould_level] || L.unknown}`;
    const target = known(m.target_rh) ? `${fill(L.target_text, { v: num(m.target_rh, 0) })}${m.target_kind === "estimated" ? ` (${L.estimate})` : ""}` : L.unknown;
    const advice = mouldAdvice(a, L, a.dehumidifier_configured);
    if (compact) return `<div class="mould-protection compact"><small>${e(source)} · ${e(L.target)}: ${e(target)}${advice ? ` · ${e(advice)}` : ""}</small></div>`;
    const governing = m.governing_entity && m.source === "wall_sensor" ? `${e(name(m.governing_entity))}${known(m.surface_temperature_c) ? ` · ${L.wall} ${num(m.surface_temperature_c)} °C` : ""}` : known(m.surface_temperature_c) ? `${L.wall} ≈ ${num(m.surface_temperature_c)} °C (${L.estimate})` : "";
    const span = (observed, above, extra) => Number(observed) > 0 ? `${fill(L.above, { d: dur(Number(above) || 0) })}${extra}` : L.no_history;
    const rows = [
        `<b>${e(L.surface)}:</b> ${known(m.surface_rh) ? `${num(m.surface_rh, 0)} %` : L.unknown} · ${e(source)}`,
        `<b>${e(level)}</b>`,
        governing ? `<b>${e(L.point)}:</b> ${governing}` : "",
        f ? `<span class="mould-fallback">${e(fill(L.fallback[f.reason] || f.reason, { e: name(f.entity || ""), i: L.issue[f.issue] || f.issue || "" }))}</span>` : "",
        `<b>${e(L.target)}:</b> ${e(target)}`,
        m.condensation ? `<b class="mould-alert">${e(fill(L.condensation, { v: num(m.dew_point_c) }))}</b>` : "",
        `<b>${e(L.h24)}:</b> ${e(span(x.observed_24h_min, x.above_24h_min, ` · ${fill(L.events, { n: Number(x.events_24h) || 0 })}`))}`,
        `<b>${e(L.d14)}:</b> ${e(span(x.observed_14d_min, x.above_14d_min, ` ${fill(L.days, { n: Number(x.days_above_14d) || 0 })}`))} · ${e(L.trend[x.trend] || "")}`,
        Number(x.gaps_14d) ? `<small>${e(fill(L.gaps, { n: Number(x.gaps_14d) }))}</small>` : "",
        m.thermal_bridge_hint ? `<b class="mould-alert">${e(fill(L.bridge, { e: (m.thermal_bridge_entities || []).map(name).join(", ") }))}</b>` : "",
        advice ? `<b class="mould-advice">${e(advice)}</b>` : "",
    ].filter(Boolean).map(row => `<div>${row}</div>`).join("");
    const points = (m.points || []).map(p => `<li>${e(name(p.entity))}: ${known(p.temperature_c) ? `${num(p.temperature_c)} °C → ${known(p.surface_rh) ? `${num(p.surface_rh, 0)} %` : "–"}` : e(L.issue[p.issue] || p.issue || L.unknown)}</li>`).join("");
    return `<section class="mould-protection" data-mould-source="${e(m.source || "")}"><div class="tiny">${e(L.title)}</div>${rows}${points ? `<details><summary>${e(L.points)}</summary><ul>${points}</ul></details>` : ""}<small>${e(L.risk)}</small></section>`;
}
// the source of a shown surface value, as the room tiles name it (German; the card's English layer translates it)
const MOULD_SRC = { wall_sensor: ["Wandfühler", "vom Wandfühler"], ha_mold_indicator: ["Schimmel-Indikator", "vom Schimmel-Indikator"], external_sensor: ["Oberflächen-Sensor", "vom Oberflächen-Sensor"], unknown: ["unbekannt", "unbekannt"] };
export const FAIQ_FEEDBACK_METHODS = {
    _mouldProtectionHtml(r, compact = false) { return mouldProtectionHtml(r, this._uiLanguage(), (this._hass || {}).states, compact); },
    _mouldView(r) { return mouldView(r); },
    _mouldSrc(r, short) { return (MOULD_SRC[r.surface_rh_source] || ["geschätzt", "geschätzt"])[short ? 0 : 1]; },
    async _sendFeedback(feedbackSend) {
        // R03: the send context is fixed before the request – entry, type, exact text and revision of the draft that was
        // sent, and the draft object itself. Only that draft, still unchanged, is cleared on success.
        // B2 (0.26.7.1): receipt, cooldown and button state belong to the entry that was sent; another entry shown when the
        // answer arrives keeps its own state (its own server/entry cooldown stays valid).
        const entryId=this._settingsEntryId(); const box=this.shadowRoot.getElementById("feedback-message"); const type=this.shadowRoot.getElementById("feedback-type")?.value||"bug"; const sentRaw=box?.value||""; const message=sentRaw.trim();
        const resultEl=()=>this.shadowRoot && this.shadowRoot.getElementById("feedback-result"); const sameEntry=()=>String(this._settingsEntryId()||"-")===String(entryId);
        const show=text=>{ const el=sameEntry()?resultEl():null; if(el) el.textContent=text; };
        if (!entryId || message.length < 3) { show(this._tx("Bitte eine Beschreibung mit mindestens 3 Zeichen eingeben.")); return; }
        const draftRef = this._feedbackDraft().entry; const rev = draftRef.revs[type] || 0;
        if (draftRef.sending) return;   // a second click on the same draft while it is on its way (double click, redrawn button)
        draftRef.sending = true;
        feedbackSend.disabled=true; show(this._tx("Wird sicher an den Diagnose-Hub übertragen …"));
        let locked = false;
        try { const response=await this._hass.callApi("POST", `freshairiq/feedback/${entryId}`, {type,message,client_context:this._fieldTestClientContext()}); if(response?.error) throw new Error(response.error); if (response?.cooldown_until) { draftRef.cooldownUntil = response.cooldown_until; locked = true; }
            if (response?.feedback_id) {
                draftRef.receipt = { id: String(response.feedback_id) };
                // 05c: only the confirmed revision of the sent type is cleared; another type edited meanwhile and a newer
                // edit of the same type stay
                if ((draftRef.revs[type] || 0) === rev && (draftRef.texts[type] || "") === sentRaw) {
                    draftRef.texts[type] = ""; draftRef.scroll[type] = 0; keepFeedbackDraft(draftRef);
                    const now=this.shadowRoot && this.shadowRoot.getElementById("feedback-message");
                    if (now && sameEntry() && draftRef.type === type && now.value === sentRaw) now.value = "";
                }
            }
            const el = sameEntry() ? resultEl() : null;
            if (el) el.innerHTML = escFeedback(`${this._uiLanguage() === "de" ? "Gesendet" : "Sent"} · Feedback-ID ${response.feedback_id||"–"} · ${this._t("feedback.sent_next")}`) + (response?.feedback_id ? this._feedbackCopyButton() : ""); }
        catch(err) {
            let parsed = null; const body = err?.body || err?.message || "";
            try { parsed = typeof body === "string" ? JSON.parse(body) : body; } catch (_) { parsed = null; }
            // 1.0.1: another send of this entry is still on its way (second window, double click): named, the draft kept
            if (parsed?.reason === "feedback_in_progress" || err?.status_code === 409) show(this._uiLanguage() === "de" ? "Feedback wird bereits gesendet. Dein Text bleibt erhalten." : "Feedback is already being sent. Your text is kept.");
            else if (parsed?.reason === "cooldown" || err?.status_code === 429) {
                const mins = Math.max(1, Math.ceil(Number(parsed?.retry_after_seconds || 900) / 60));
                draftRef.cooldownUntil = parsed?.cooldown_until || new Date(Date.now() + mins * 60000).toISOString();
                locked = true;
                show(this._t("feedback.cooldown_next", { mins }));
            } else show(`${this._tx("Senden fehlgeschlagen")}: ${this._formatApiError(err, this._tx("Bitte Verbindung zum Diagnose-Hub prüfen."))}`);
        } finally {
            draftRef.sending = false;
            // only the buttons of the entry now shown, with that entry's own state
            const shownCooldown = sameEntry() ? locked : this._feedbackCooldownMinutes() > 0;
            const shownLocked = shownCooldown || (!sameEntry() && Boolean(this._feedbackDraft().entry.sending));
            const btn = (this.shadowRoot && this.shadowRoot.getElementById("feedback-send")) || feedbackSend;
            for (const b of new Set([feedbackSend, btn])) {
                if (b !== btn && !sameEntry()) continue;   // the old button of the sent entry is no longer shown
                b.disabled = shownLocked;
                if (shownCooldown) { const mins = this._feedbackCooldownMinutes(); b.innerHTML = `<ha-icon icon="mdi:timer-sand"></ha-icon> ${escFeedback(this._t("feedback.cooldown_button", { mins: mins || 15 }))}`; }
                b.dataset.mins = String(shownCooldown ? this._feedbackCooldownMinutes() || 15 : 0);
            }
            this._paintFeedbackSend();   // counts down from here and frees the button at the end
        }
    },
    // 1.0.1: the feedback button of a window (dashboard card, house map): its label and the feedback lock – the local and
    // the server's end of the cooldown – on one timer: the remaining minutes count down, at the end it frees itself unless a
    // send is on its way; the fields are left as they are
    _feedbackSendLabel(mins) {
        return `<ha-icon icon="mdi:${mins ? "timer-sand" : "send-outline"}"></ha-icon> ${mins ? escFeedback(this._t("feedback.cooldown_button", { mins })) : "Meldung senden"}`;
    },
    _feedbackLock() {
        const d = this._feedbackDraft().entry, mins = this._feedbackCooldownMinutes({ diagnostics_upload: this._supportUpload() }), left = (Date.parse(d.cooldownUntil) || 0) - Date.now();
        clearTimeout(this._feedbackTimer);
        if (left > 0) this._feedbackTimer = setTimeout(() => this._paintFeedbackSend(), (left % 60000 || 60000) + 50);
        return { mins, sending: Boolean(d.sending) };
    },
    _paintFeedbackSend() {
        const lock = this._feedbackLock(), b = this.shadowRoot && this.shadowRoot.getElementById("feedback-send");
        if (!b) { clearTimeout(this._feedbackTimer); return lock; }
        b.disabled = lock.sending || lock.mins > 0;
        if (lock.sending || b.dataset.mins === String(lock.mins)) return lock;
        const was = Number(b.dataset.mins || 0), tpl = document.createElement("template"), result = this.shadowRoot.getElementById("feedback-result");
        b.dataset.mins = String(lock.mins);
        tpl.innerHTML = this._feedbackSendLabel(lock.mins);
        this._localizeLegacyFragment(tpl.content);
        b.replaceChildren(tpl.content);
        if (result && (was || lock.mins)) result.innerHTML = this._feedbackResultHtml(this._feedbackDraft(), lock.mins);
        return lock;
    },
    // B2 (0.26.7.1): the feedback cooldown of the entry shown (entry draft store; server value from the status payload)
    _feedbackCooldownMinutes(st = null) {
        const d = this._feedbackDraft().entry;
        const stamps = [d.cooldownUntil, st && st.diagnostics_upload && st.diagnostics_upload.feedback_cooldown_until]
            .map(v => (v ? new Date(v).getTime() : NaN)).filter(Number.isFinite);
        const until = stamps.length ? Math.max(...stamps) : NaN;
        if (Number.isFinite(until)) d.cooldownUntil = new Date(until).toISOString();
        return Number.isFinite(until) && until > Date.now() ? Math.max(1, Math.ceil((until - Date.now()) / 60000)) : 0;
    },
    // U03 (0.26.7.1): the draft of this entry – chosen type, its text, the receipt of the last accepted feedback.
    _feedbackDraft() {
        const user = String((this._hass && this._hass.user && this._hass.user.id) || "-");
        const key = `${user}:${String(this._settingsEntryId() || "-")}`;
        if (!FAIQ_FEEDBACK_DRAFTS.has(key)) {
            const stored = loadFeedbackDraft(`freshairiq-feedback:${key}`), texts = {};
            for (const t of FAIQ_FEEDBACK_TYPES) if (typeof (stored.texts || {})[t] === "string") texts[t] = stored.texts[t].slice(0, 10000);
            FAIQ_FEEDBACK_DRAFTS.set(key, { key: `freshairiq-feedback:${key}`, type: FAIQ_FEEDBACK_TYPES.includes(stored.type) ? stored.type : "bug",
                texts, scroll: {}, receipt: null, revs: {}, sending: false, cooldownUntil: null });
        }
        const d = FAIQ_FEEDBACK_DRAFTS.get(key);
        return { entry: d, type: d.type, text: d.texts[d.type] || "", receipt: d.receipt };
    },
    _feedbackResultText(draft, mins) {
        const r = draft && draft.receipt;
        if (r && r.id) return `${this._uiLanguage() === "de" ? "Gesendet" : "Sent"} · Feedback-ID ${r.id}${mins ? ` · ${this._t("feedback.cooldown_next", { mins })}` : ""}`;
        return mins ? this._t("feedback.cooldown_next", { mins }) : this._t("feedback.cooldown_hint");
    },
    // 05b (0.26.7.3): the visible feedback ID with a button that copies it
    _feedbackResultHtml(draft, mins) {
        return escFeedback(this._feedbackResultText(draft, mins)) + (draft && draft.receipt && draft.receipt.id ? this._feedbackCopyButton() : "");
    },
    _feedbackCopyButton() {
        const de = this._uiLanguage() === "de";
        return ` <button type="button" class="feedback-copy" data-feedback-copy aria-label="${de ? "Feedback-ID kopieren" : "Copy feedback ID"}">${de ? "ID kopieren" : "Copy ID"}</button>`;
    },
    async _copyFeedbackId(button) {
        const id = (this._feedbackDraft().receipt || {}).id;   // the ID of the entry shown now
        if (!id) return;
        let copied = false;
        try { await navigator.clipboard.writeText(id); copied = true; } catch (_) {
            const area = document.createElement("textarea");
            area.value = id; area.setAttribute("readonly", ""); area.style.cssText = "position:fixed;opacity:0;left:0;top:0";
            (this.shadowRoot || document.body).appendChild(area); area.select();
            try { copied = document.execCommand("copy"); } catch (__) { copied = false; }
            area.remove();
        }
        const de = this._uiLanguage() === "de";
        button.textContent = copied ? (de ? "Kopiert ✓" : "Copied ✓") : `${de ? "Bitte von Hand kopieren" : "Please copy by hand"}: ${id}`;
        button.dataset.copied = copied ? "1" : "0";
    },
    // 1.0.1: the diagnostics support form of a window (dashboard card, house map) – the description (kept through focus
    // changes, live updates and failed sends) and a send in flight; label, button and click follow one sending lock: that
    // send, the live data's and the last answer's cooldown (the send itself: freshairiq-card.js)
    _supportForm() { return this._supportFormState || (this._supportFormState = { message: "", sending: false }); },
    _supportUpload() { return ((this._statusEntity() || {}).attributes || {}).diagnostics_upload || {}; },
    _supportLock() {
        const f = this._supportForm(), left = Math.max(Date.parse(this._supportCooldownUntil) || 0, Date.parse(this._supportUpload().support_cooldown_until) || 0) - Date.now();
        clearTimeout(f.timer);
        if (left > 0) f.timer = setTimeout(() => this._paintSupportSend(), Math.min(left, 60000) + 50);   // counts down, frees the button at the end
        return { sending: f.sending, mins: left > 0 ? Math.ceil(left / 60000) : 0, busy: f.sending || left > 0 };
    },
    _paintSupportSend() {
        const lock = this._supportLock(), b = this.shadowRoot && this.shadowRoot.getElementById("diagnostics-send");
        if (!b) { clearTimeout(this._supportForm().timer); return lock; }
        const tpl = document.createElement("template");
        tpl.innerHTML = this._supportSendLabel(lock);
        this._localizeLegacyFragment(tpl.content);
        b.disabled = lock.busy;
        b.replaceChildren(tpl.content);
        return lock;
    },
    _bindSupportForm() {
        this.shadowRoot.getElementById("diagnostics-message")?.addEventListener("input", e => { const f = this._supportForm(); f.message = e.target.value; f.rev = (f.rev || 0) + 1; });
        this.shadowRoot.getElementById("diagnostics-send")?.addEventListener("click", e => { e.stopPropagation(); this._sendDiagnosticsToDeveloper(); });
    },
    _bindFeedbackDraft() {
        const box = this.shadowRoot && this.shadowRoot.getElementById("feedback-message");
        const select = this.shadowRoot && this.shadowRoot.getElementById("feedback-type");
        const result = this.shadowRoot && this.shadowRoot.getElementById("feedback-result");
        if (result && !result.dataset.copyBound) {
            result.dataset.copyBound = "1";
            result.addEventListener("click", ev => {
                const button = ev.target && ev.target.closest ? ev.target.closest("[data-feedback-copy]") : null;
                if (button) { ev.stopPropagation(); this._copyFeedbackId(button); }
            });
        }
        if (!box || !select || box.dataset.draftBound) return;
        box.dataset.draftBound = "1";
        const { entry } = this._feedbackDraft();
        if (box.value !== (entry.texts[entry.type] || "")) box.value = entry.texts[entry.type] || "";
        if (entry.scroll[entry.type]) box.scrollTop = entry.scroll[entry.type];
        box.addEventListener("input", () => { entry.texts[entry.type] = box.value; entry.revs[entry.type] = (entry.revs[entry.type] || 0) + 1; keepFeedbackDraft(entry); });
        box.addEventListener("scroll", () => { entry.scroll[entry.type] = box.scrollTop; }, { passive: true });
        select.addEventListener("change", () => {
            const next = FAIQ_FEEDBACK_TYPES.includes(select.value) ? select.value : "bug";
            entry.texts[entry.type] = box.value;   // each type keeps its own draft; switching back shows it again
            entry.type = next;
            box.value = entry.texts[next] || "";
            box.scrollTop = entry.scroll[next] || 0;
            keepFeedbackDraft(entry);
        });
    },
};
