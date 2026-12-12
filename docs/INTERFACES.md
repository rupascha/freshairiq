# Schnittstellen und Contracts (Stand 2026-10-16)

Status: **verifiziert** = am Code beider Seiten bzw. per Test geprüft; **offen** = Gegenprüfung fehlt.

## HA-Entities und Events (Integration → Nutzer-Automationen)
| Contract | Werte / Payload | Status |
|---|---|---|
| `sensor.<raum>_aktion` | `ACTION_STATE_MAP`: ventilate, continue_ventilating, close, wait, do_not_ventilate, ventilate_for_cooling, okay, check_sensor, **ventilate_indirectly**, **open_fully** (reserviert, ohne Erzeuger); `monitor_only` ist nur interner Raumstatus (`data_quality`) eines nicht einbezogenen Raums – die Raumsensoren sind dann `unavailable` | verifiziert (Test `test_arbeitsauftrag_20261014_actions.py` prüft alle produktiven Erzeuger gegen Sensor/Event/Frontend/Übersetzung) |
| `sensor.<raum>_empfehlung` (`house_aligned_action`) | Aktionswerte + `ventilate_later`, **`monitor_open`** | verifiziert |
| `freshairiq_room_action` (schema 1) | Rohstrom: feuert bei jeder Änderung von `room.action`, still nach Neustart, kein Cooldown | unverändert |
| **`freshairiq_room_recommendation`** (schema 1, neu 2026-10-16) | feuert bei Änderung von `house_aligned_action`; Felder wie room_action + `recommendation`, `previous_recommendation`, `recommendation_label`, `message` | verifiziert (Unit); Live-HA offen |
| `freshairiq_house_recommendation`, `freshairiq_mould_risk`, `freshairiq_notification` | siehe `docs/AUTOMATIONEN.md` | unverändert |
| Blueprints | triggern auf `freshairiq_room_action` | unverändert; neues Event dokumentiert, Blueprint nicht umgestellt |
| Dashboard-Live-Kanal (0.26.5.3) | Websocket `freshairiq/dashboard/subscribe` (optional `entry_id`) → Ergebnis, dann Ereignisse mit dem Dashboard-Zustand (bis 0.26.5.2 die Attribute des Statussensors, Inhalt unverändert), nur bei Änderung; Abo folgt dem Config-Entry über Reloads; Statussensor: `freshairiq_live_api: dashboard_ws_v1` + Zusammenfassung | verifiziert (HA-Runtime + Browser) |
| Ablüfter-Automatik (0.26.5.4) | Raum-Ergebnis + `freshairiq_room_action`/`freshairiq_room_recommendation`: `fan_automation` (`mode`, `state`, `owned`, `command`, `command_state`, `user_action_needed`; im Raum-Ergebnis zusätzlich `blocked`, `command_at`, `reason`, `off_pending_since`, `label`, `label_key`; ab 0.26.5.5 Zustände `shared`/`external` und `follow_up_until`, `runtime_limit_at`), `reference_path` (`default`/`opening`/`neighbour_room`), ab 0.26.5.5 optional `reference_unit_issue` (`{role, unit}`, nur wenn ein Referenz-Feuchtesensor eine andere Einheit als % meldet), `configured_actuators.exhaust_fan_control`; `action`-Codes unverändert, `category` = `status`, wenn FreshAirIQ die Aktion selbst ausführt; `freshairiq_notification` `type: fan_auto` (Status), Haus-Ereignis `house_close`/`house_ventilate` mit `category: status`, `fan_automation_only: true`; Diagnose-Satz `fan_automation_trace` (Raum-Key, Modus, Befehl, Grund, Ergebnis; keine Entity-IDs; Hub speichert vollständig, kompakter Export ohne dieses Feld) | verifiziert (HA-Runtime + Browser) |
| Luftaustausch-Anzeige (0.26.5.4) | Raum-Ergebnis `air_exchange` nur während einer Lüftung (sonst `null`): `exchanged_percent`, `minutes_to_95`, `rate_per_min`, `estimate`; reine Anzeige (Karte: Raumkachel + geöffneter Raum), kein Einfluss auf Empfehlungen; über den Live-Kanal, nicht in `freshairiq_room_payload` (`VOLATILE_ROOM_KEYS`); in Diagnose-Räumen enthalten | verifiziert (HA-Runtime + Browser) |
| Schimmelrisiko-Grenzen (0.26.6.0, 8. Build) | Optionen `mould_slight_surface_rh` (Standard 60), `mould_elevated_surface_rh` (70), `mould_warn_surface_rh` (80), `mould_critical_surface_rh` (90) – geschätzte Oberflächenfeuchte in %, streng aufsteigend (`invalid_mould_order`); `mould_level` (`Low`/`Slightly elevated`/`Elevated`/`High`/`Very high`) unverändert als Wertebereich, Stufengrenzen jetzt einstellbar; Diagnose-Export und Einstellungsvertrag enthalten die neuen Schlüssel | pytest + HA-Runtime-Test |

## Hauskarte (optional, 0.26.5.4) – Integration ↔ Karte
| Contract | Inhalt | Status |
|---|---|---|
| WS `freshairiq/house_map/get` | `{house_map_api:"house_map_v1", entry_id, revision, layout\|null, error_code, stored, issues[], reconcile{missing,orphaned}, rooms[{key,name,floor,volume,height,length,width,window_orientation}], levels[], underlays{floor:{width,height,calibrated}}}` | HA-Runtime-Test + Browser-Mock |
| WS `freshairiq/house_map/propose` (`missing_only?`) | `{layout, quality, issues}` – deterministisch, nicht gespeichert | HA-Runtime-Test |
| WS `freshairiq/house_map/save` (`layout`, `base_revision`) | nur Admin; Fehler `revision_conflict`, `invalid_layout` (Fehlercodes), `too_large` (> 400 000 Zeichen); Ergebnis `{revision, issues}` | HA-Runtime-Test |
| Layout-Schema v1, optionale Felder (0.26.6.0, 2. Build) | Öffnung `door_hinge` (`left`/`right`, vom Rauminneren zur Wand gesehen), `door_swing` (`in`/`out`); Raum `locked_walls` (Kantenindizes, Längensperre im Editor); 12. Build: Raum `locked_corners` (Eckindizes, Winkelsperre im Editor; Normalisierung wie `locked_walls`: gültige ganze Indizes, dedupliziert, sortiert, leer entfällt) – Zusammenfügen (`joinRooms`, JS) verschiebt Räume nur starr, gemeinsame Wände danach ≥ `MIN_SHARED_WALL`, Türen darauf verbinden beide Räume in JS (`openingLink`) und Python (`house_layout.validate`/Nachbarn), Fixture `frontend_tests/fixtures/house_join_rooms.json` wird von pytest (`test_house_join_rooms_026600.py`) und Browser geteilt; 13. Build: Wandnormalen (JS `outwardNormal`, Python `outward_normal`/`edge_bearing`) gelten für beide Polygonrichtungen (CW-Fixture `house_join_rooms_cw.json`, pytest + Browser); Kontaktzustand einer Öffnung je Sensor über alle Räume (`house_airflow.sensor_states`, Karte gleich), Öffnung darf Kontakte anderer Räume tragen; Vorschlag: gemeinsamer Kontakt nur bei Türart (Kontaktart `door`, `contact_passage_doors`, HA-`device_class` door/garage_door) gezeichnete Tür, sonst einmal als Fenster gezeichnet, keine Verbindung (`propose(..., contact_classes)`); UI-Hotfix: Öffnung `interior: true` (vom Editor als Innentür/Durchgang gesetzt) – ohne gemeinsame Wand Fehler `E_OPENING_INTERIOR` (Speichern blockiert); Kartenoption `floor` (Startetage je Karteninstanz, eigener Speicherschlüssel). 7. Build: Live-Payload zusätzlich `outdoor_temperature`, `outdoor_humidity` (additiv); Kartenoption `weather_sensors` (Entity-IDs) für die Wetterecke. Ungültige Werte entfallen beim Normalisieren, fehlende Felder = bisherige Darstellung; Warnungen `W_OPENING_NOT_SHARED`, `W_CONNECTION_NO_WALL` blockieren nicht | pytest (`test_house_door_attributes_026600b.py`, `test_house_shared_walls_026600.py`) + Browser |
| WS `freshairiq/house_map/underlay_get` (`floor_id`) | `{house_map_api, underlay\|null}`; `underlay = {floor_id, mime, data (base64), width, height, scale_m_per_px\|null, calibration\|null, walls[[x0,y0,x1,y1]], close_px, opacity}` (Bildpixel) | HA-Runtime-Test |
| WS `freshairiq/house_map/underlay_save` (`underlay`) | nur Admin; nur PNG/JPEG/WebP (Signatur geprüft), ≤ 3 000 000 Base64-Zeichen, 16–4000 px; Fehler `invalid_underlay` mit `E_UNDERLAY_*`; Ergebnis `{underlays}` | Pure- + HA-Runtime-Test |
| WS `freshairiq/house_map/underlay_delete` (`floor_id`) | nur Admin; Ergebnis `{underlays}` | HA-Runtime-Test |
| WS `freshairiq/house_map/subscribe` | Push `{house_map_api, entry_id, revision, wind{…}, rooms{key:{contacts{entity:{state,pending,three_state,delay_s}}, orientations, exhaust_fan, mechanical_exhaust_active}}, airflow\|null, layout_usable}` nur bei Änderung | HA-Runtime-Test |
| Layout-Schema v1 | `building{north_deg,units,north_confirmed}`, `floors[]`, `rooms[{id,room_key,floor_id,polygon[[x,y]],provenance}]`, `openings[{id,room_id,edge,offset,width_m,kind,mechanics,contacts}]`, `connections[{id,a,b,kind,contacts?,confirmed}]`; Store `freshairiq.house_layout.<entry>` | Pure-Tests 100 % |
| Raumaktion | ausschließlich `rooms[*].house_aligned_action`/`action` aus `freshairiq/dashboard/subscribe` (gleiche Quelle wie Dashboard/Push/Events) | Browser-Test |
| Atmosphäre/Klima (0.26.6.0, 8. Build) | nur lesend: `weather_now` (`condition`, `raining`, `snowing`, `thunder`) aus `freshairiq/dashboard/subscribe`, HA-Entity `sun.sun` (`elevation`, `azimuth`, falls vorhanden), Raumfelder `temperature`, `humidity`, `humidity_trend_pct_h`, `data_quality`, `mould_level`, `moisture_source_active`, `configured_actuators.mechanical_exhaust_active`; ohne Wert keine Darstellung | Browser-Test |
| Windfeld/Feuchte-Anzeige (0.26.6.0, 9./10. Build) | nur lesend: `wind` aus `freshairiq/house_map/subscribe` (`from_deg`, `speed_ms`, `gust_ms` falls gemeldet, `available`), `airflow`; `weather_now` (`condition`, `raining`, `thunder`) und `sun.sun` für die Windstimmung. „Jetzt entfernbar“ und Zeit über `removableNow` aus freshairiq-card.js (`potential_total_ml`, `live_balance_ml`, `recommended_duration_min`, `remaining_duration_min`) – identisch zur FreshAirIQ-Karte; das Zusatzfeld `theoretical_potential_total_ml` des 9. Builds ist wieder entfernt | Browser-Vergleichstest + HA-Test |
| Hotfix (9) – 11. Build | `wind.reason` neu `no_speed` (Richtung vorhanden, Geschwindigkeit fehlt/Einheit unbekannt → `available: false`, Airflow `topology_only`); `removableNow` liefert vorzeichenrichtig `amount` (+ entfernt/entfernbar, − eingetragen/würde eingetragen) und zählt Sitzungen bis zur Endmessung (`active`, wie Backend); `_iqFacts` ist die gemeinsame Entscheidung (Warte-/Nacht-/Pollenhalt) für IQ-Ansicht und Hauskarte; Einströmung der Hauskarte aus `airflow.openings[].pressure ≥ 0,3`, Auslass nur über gerichteten `airflow.paths`-Eintrag | pytest + HA-Test + Browser-Vergleich |
| Diagnose/Hub | Grundriss und Live-Hypothese **nicht** im Diagnose-Export (Positivlisten unverändert) → Diagnostics-HA/Hub nicht betroffen | Code verifiziert |

## Diagnose-Upload (Integration ↔ Hub)
| Contract | Detail | Status |
|---|---|---|
| Zeitplan | daily/weekly: individueller Slot (Sekunde) 00:30–06:00 **HA-Lokalzeit**, aus `installation_id`; Fehler/Retry nach 06:00 → nächste Nacht; Mode `errors` & manuelle Sendung sofort | verifiziert (Simulation); Lastwirkung am Hub offen |
| Retry | exponentiell 5 min…6 h + individueller Versatz ≤ 25 %; `Retry-After` (429/503) als Untergrenze | Client verifiziert; **Hub sendet bei 429 keinen `Retry-After`** (Gegenseite offen) |
| Pseudonymisierung | Labels nur als ganze Tokens; FAIQ-/HUB-Codes und 0.x-/20xx-Versionen geschützt; IPs/Entities/E-Mails redigiert | verifiziert (Unit) |
| Feedback-Cooldown (F29) | Hub `/v1/feedback` 429 `detail.retry_after_seconds` ↔ `cooldown.hub_retry_after` | verifiziert (bestehende Tests) |
| Lüftungsdatensatz (Hub 0.3.3.90) | Hub zieht bei jeder Analyse aus `completed_sessions` je Raum-Lüftung einen Datensatz (Prognose inkl. `learning_effectiveness.forecast_args`, Messung, Vergleich, Kontext aus `rooms`/`house`/`learning.rooms`/`configuration_snapshot`, Verlauf aus den Routine-Records); Export JSON Lines `GET /admin/api/exports/ventilation-dataset`, `GET /v1/read/ventilation-dataset`. Integration unverändert – alle Felder werden schon gesendet | verifiziert (Hub-Tests mit Integration-Feldnamen) |
| Passiver Formeltest (Integration 0.26.5.5, Hub 0.3.3.94) | Integration friert beim Öffnen im Startkontext `shadow` ein (`cross_ventilated`, `integration_version`, Formel-IDs) und schreibt beim Abschluss je Raum-Lüftung `shadow_forecast` ins Abschlussereignis und in `forecast_validation_history[].room_results[]` (`comparison_schema_version` 1, `production_formula_id` `start-curve-v2-horizon-forecast-r1`, `candidate_formula_id` `humidity-hybrid-2026-10-31-r1`, `freshairiq_version_at_start`, `start_context_version`, `prediction_horizon_min`, `production_/candidate_predicted_removed_ml`, `measured_removed_ml`, `production_/candidate_abs_error_ml`, `null_abs_error_ml` (Nullmodell „immer 0 ml“), `opening_learning_quarantined` (markiert, nicht ausgeschlossen), `paired_valid`, `exclusion_reason`); Status/Diagnose-Record `forecast_shadow_comparison` (gepaarte MAE, `null_mae_ml`, `candidate_beats_null`/`production_beats_null`, `quarantined_pairs`, `null_samples`, `other_formula_pairs`/`other_formula_samples` (andere Formelrevisionen getrennt, nie in den Kopfzahlen), Fenster 30 × 24 h vor jetzt, Gewinn, Ausschlüsse, Evidenzregeln inkl. `requires_beating_null_model`, `auto_activation: false`). Hub: neue Paarfelder liegen in `session.shadow_forecast`; `shadow_comparison` übernimmt die festen Schlüssel von 0.3.3.94. Transport: Formel-IDs vor Label-Pseudonymisierung geschützt, Version liegt unter `*_version*`-Pfad (Hub-IP-Scan). Hub: Datensatzfeld `shadow_comparison` (`method: live_shadow`, ältere Sessions `available: false`), Summary `shadow_pairs`/`shadow_excluded`, Export-Kompaktierung behält `forecast_shadow_comparison`. Diagnostics HA unbeteiligt | verifiziert (Pure-, HA-Laufzeit-, Hub-Upload→NDJSON-Tests) |
| Prognosequalität (Hub 0.3.3.91, Diagnostics HA 0.5.4) | Hub wertet vergleichbare Lüftungen des Datensatzes aus (`GET /admin/api/forecast-quality`, `GET /v1/read/forecast-quality`); die HA-Admin-Karte lädt sie über `GET /api/freshairiq_diagnostics/forecast-quality/{entry_id}` beim Öffnen von „Lernen“ (≤ 1×/5 min). Integration unverändert | verifiziert (Hub-, HA-Laufzeit- und Browser-Tests) |
| Ausgangsmodell (Integration 0.26.5.4, Hub 0.3.3.92) | Integration sendet je Lüftung `learning_observation` (`observed_rate_per_min`, `usable`, `start_ah`, `end_ah`, `source_ah`, `elapsed_min`, `rate_before`, `samples_before`; Formel/Regeln wie `update_learning`). Hub berechnet daraus `GET /admin/api/start-model` (Format `freshairiq-start-model-candidate`, Zellen Lüftungsart × Größe `<15`/`15-30`/`30-60`/`>=60`/`all`, `recommended`). Übernahme nur per Release: `tools/apply_start_model.py` → `start_model_data.START_MODEL` (Format `freshairiq-start-model` v1); Startwerte wirken nur für Räume/Lüftungsarten ohne Lernprobe | verifiziert (Vertragstest mit echtem Hub-Kandidaten `tests/fixtures/hub_start_model_candidate.json`) |

## Hub-Quellen (externe Eingänge → To-do)
| Quelle | Contract | Status |
|---|---|---|
| GitHub (öffentlich `rupascha/freshairiq`) | `/issues?state=all&sort=updated`, PRs ausgefiltert, Kommentare je Issue (30), Issue-Status steuert To-do; vom Owner eröffnete Issues sind To-dos (seit 2026-10-16), Owner-Kommentare nicht | Code verifiziert; Live-Abruf in dieser Umgebung nicht möglich |
| Reddit | `search.json` (anonym) oder app-only OAuth (`REDDIT_CLIENT_ID/SECRET`) über `oauth.reddit.com`; Fehler mit HTTP-Status in Quellenstatus | Mock-Contract verifiziert; Reddit-API-Contract aus Fachwissen, **nicht gegen aktuelle offizielle Doku/Live geprüft** |
| Support-Mail (E03) | IMAP TLS `imap.ionos.de:993`, SELECT readonly, UID SEARCH, BODY.PEEK[]; Cursor UIDVALIDITY+UID in `HubRuntimeSetting.support_mail_cursor` | Mock-Contract verifiziert; eigenes IONOS-Postfach bestätigt (2026-10-16); Live-Lauf offen bis Secrets gesetzt |
| Diagnostics-HA | rendert `external_sources[]` generisch über `label/status/error` | verifiziert (Code) |

## Offene Gegenprüfungen
- Live-Hub: Quellenstatus Reddit/GitHub, Bestand `external_reports` (F40-Altlasten) – kein Zugriff.
- Echte HA 2026.8/2026.9 (lokal nur 2026.10.1 unter Python 3.14 geprüft).
- iOS-App/WKWebView, Fully Kiosk, HACS-Client (nicht verfügbar; WebKit-Engine via Playwright in CI geprüft).

## v0.26.6.1 – Querlüftungspaare, Mold Indicator, Editor-Arbeitsbereich

| Contract | Inhalt | Prüfung |
|---|---|---|
| Optionen `cross_ventilation_pairs`, `cross_zone_connections` | gespeichert nur als Raum-Keys `a+b,c+d`; Eingabe Keys oder eindeutige Raumnamen (`cross_pairs.parse`, Trennzeichen `,` `;` Zeilenumbruch); Fehlercode `cross_pairs_invalid` mit `{error_detail}`; Laufzeit (Empfehlung, `_cross_ventilation_active`, Hausstrategie) über dieselbe Auflösung; Migration beim Laden | `tests/test_cross_pairs_026601.py`, `ha_tests/test_cross_pairs_names_026601.py`, `ha_tests/test_cov_options_flow.py` |
| Raumfeld `mold_indicator` | optionale Entity (Selector `integration: mold_indicator`, Domain `sensor`); gültig nur registrierte Plattform `mold_indicator` (oder unregistriert), Zustand endlich 0–100, Einheit `%`; `RoomInput.surface_rh_helper` ersetzt die interne Oberflächen-RH in `evaluate_room` | `tests/test_mold_indicator_026601.py`, `ha_tests/test_mold_indicator_runtime_026601.py`, Seed in `ha_tests/test_clearable_fields_026503.py` |
| Raum-Payload (nur mit Helfer) | `surface_rh_source` (`ha_mold_indicator`/`internal_estimate`), `surface_rh_source_entity`, bei Fallback `surface_rh_source_issue` (`missing`, `unavailable`, `wrong_unit`, `invalid`, `out_of_range`, `not_mold_indicator`); ohne Helfer unverändert (Golden Master identisch) | dito |
| Diagnose | Raum-Records `surface_rh_source` (Standard `internal_estimate`) und ggf. `surface_rh_source_issue`; keine Helfer-Entity-ID | `ha_tests/test_mold_indicator_runtime_026601.py` |
| Hauskarten-Editor | öffnet in `.faiq-editor-workspace` (Shadow Root der Hauskarte, `popover="manual"`, Vollbild); Editor-Element und `data-a`-Aktionen unverändert, zusätzlich `panel_toggle`; Grundriss-Schema unverändert | `frontend_tests/house.spec.mjs` (v0.26.6.1) |


## v0.26.7.0 – Hauskarte (Wetterwelt, Räume, Etagen), Automationssperre

| Schnittstelle | Richtung | Inhalt | Prüfung |
|---|---|---|---|
| Option `automation_lock_entity` | Nutzer → Integration | 0.26.7.3: Liste eindeutiger Entity-IDs (input_boolean/switch/binary_sensor/timer/schedule) oder leer; ein alter Einzelwert wird gelesen; in `NATIVE_OPTION_KEYS` | `ha_tests/test_automation_lock_026700.py` (Optionsseite setzen/leeren, Mehrfachauswahl) |
| Option `automation_lock_pauses_notifications` (0.26.7.3, additiv) | Nutzer → Integration | bool, Standard aus; bei aktiver Sperre keine regulären Lüftungsmeldungen und `freshairiq_notification`-Ereignisse (Raum, Haus, Erinnerungen, Nacht); Sensor-/Schimmelwarnungen ausgenommen | `ha_tests/test_cov_notifications.py`, `tests/test_automation_lock_026700.py` |
| `binary_sensor.*_automation_lock` (neu, additiv) | Integration → Nutzer-Automationen | an = mindestens eine Quelle aktiv; Attribute `configured`, `lock_entity`, `lock_entity_state` (erste Quelle); ab zwei Quellen zusätzlich `lock_entities`, `active_lock_entities`, `lock_entity_states`; standardmäßig nur mit Sperr-Entität aktiviert | HA-Test Statusentität |
| `fan_automation.state` | Integration → Events/Karte | zusätzlicher Wert `locked` (Label-Key `automation_lock`), `stopping` mit `automation_lock_off` während des eigenen Ausschaltens; `user_action_needed` unverändert | `tests/test_automation_lock_026700.py` |
| Hauskarte ↔ HA | Karte liest | `weather.*` (Zustand/Attribute), `weather/subscribe_forecast` (hourly/daily, geteilt, nur bei Anzeige), `sun.sun`, optional `sensor.moon_phase`; Wind weiter aus `house_map/subscribe` | Playwright `0.26.7.0 …` |
| Hauskarte ↔ Integration | Karte liest | Raumfelder `realistic_potential_ml`, `potential_horizon_min`, `result_ml`, `session_*` (vorhanden, unverändert); Summe = `removableNow` der Classic-Karte | Playwright Feuchte nach Räumen |
| Diagnostics HA / Hub | – | keine Änderung (neue Option und Entität sind nicht Teil des Upload-Vertrags) | Hub-/Diagnostics-HA-Suiten |

## v0.26.7.0 Nachbesserung – neue additive Felder (Diagnose-Schema 15 unverändert)
| Feld (Raum) | Werte | Konsument |
|---|---|---|
| `moisture_source_detection` | `device`, `signature`, `generic`, `balance`, `null` | Hub `source_behaviour.detection`, Diagnostics-HA-Karte |
| `dishwasher_phase` | `washing`, `drying`, `door_open`, `finished`, `after_evaporation`, `idle`, `null` | Hub `source_behaviour.dishwasher_phases` |
| `behaviour_actionable`, `behaviour_actionable_followed`, `behaviour_unactionable`, `behaviour_ignored_streak` | ganze Zahlen ≥ 0 | Hub (Evidenz, unplausible Zähler) |
| `notification_adaptation` | `{version, active, reason, samples, follow_rate_pct, reminder_interval_min, max_reminders, summarize, …}` | Hub (`behaviour_adaptation_active`) |
| Sitzung `shadow_forecast.successor_*` | Formel-ID, Status `shadow_only_uncalibrated`, Eingang, Vorhersage, Fehler | Hub-Lüftungsdatensatz `shadow_comparison` |
Gegenstücke: Diagnostics Hub 0.3.3.95, Diagnostics-HA 0.5.7. Ältere Gegenseiten ignorieren die Felder (additiv), ältere Exporte werden im Hub als `fields_present: false` geführt.

## v0.26.7.0 finaler Hotfix – Prognosefelder (additiv)
| Feld (Raum) | Bedeutung |
|---|---|
| `forecast_optimal_close_in_min` / `_reason` | bei laufender Lüftung `null` (kein Prognose-Schließzeitpunkt); sonst wie bisher, nie mehr `max_duration` |
| `forecast_physical_end_in_min` / `_reason` | physikalischer Endpunkt der Prognose (nur Diagnose), unverändert berechnet |
| Shadow `production_formula_id` | `start-curve-v3-horizon-forecast-r3` (Revision wegen IQ2: gepuffertes Exponentialmodell; r2 = F11-C bleibt für ältere Datensätze gültig); Hub speichert die ID als Text, keine Änderung nötig |

## v0.26.7.1 – IQ2 (additiv)
| Feld | Ort | Bedeutung |
|---|---|---|
| `forecast_net_room_change_ml`, `forecast_outdoor_transport_ml`, `forecast_to_target_ml`, `forecast_interval_ml` | Raum, Haus (Status-Attribute, Dashboard-Live, Diagnose-Allowlist) | getrennte Prognosegrößen im eingestellten Horizont; `null` = unbekannt (nie 0 als Ersatz) |
| `forecast_quality` (Raum), `forecast_quality_state`, `forecast_scored_airings` (Haus) | wie oben | `collecting` / `calibrated`, Zahl der bewerteten Lüftungen, Zielabdeckung |
| `iq2` | Raum | `{model, active, level, mode, rate_per_min, moisture_air_share, thermal_air_share, room_airings}` |
| `time_state`, `time_remaining_min` | Raum | `close`, `countdown`, `minimum`, `reassessing`; `null` ohne laufende Lüftung |
| `goals_reached_now`, `goals_in_band` | Raum | Zielstand des Raummodells in diesem Zyklus |
| Raumspeicher `iq2`, `session_goals_reached`; Hausspeicher `iq2_house` | Storage (Version unverändert) | IQ2-Lernstand (Schema 1), Zielhistorie der laufenden Lüftung |
| Sitzung `iq2`, `learning_observation.rate_inversion` | Sitzungsdatensatz | Bericht der Lüftung; `"exponential"` = exakte Rückrechnung (Werte von `observed_rate_per_min` sind dadurch größer als zuvor bei gleicher Lüftung) |
| Raumoption `close_strategy` | Konfiguration | `goals_reached` (Standard) oder `keep_drying`; ein gespeichertes `continue_while_drying` gilt als Standard |

Gegenstücke unverändert: Diagnostics Hub 0.3.3.98 liest `observed_rate_per_min` tolerant (Zahl), Diagnostics HA 0.5.6
liest keines der neuen Felder. Ältere Karten ohne die Felder zeigen die bisherige Darstellung; neuere Karten zeigen
bei einem älteren Payload keine erfundene Restzeit und die bisherige zielbegrenzte Prognose.

## v0.26.7.3 – Upload-Termine für automatische Diagnosen

| Feld / Endpunkt | Ort | Bedeutung |
|---|---|---|
| `POST /v1/diagnostics/slot` | Hub 0.3.3.99 | Bearer wie Chunk-Upload; Body `request_id`, optional `schedule_id` (eine widerrufene Zuteilung: 409 `schedule_revoked`) und `batch_id` (ein Batch mit Analyseplatz erhält sofort einen Termin); Antwort `slot_id`, `upload_at`, `valid_until` (UTC), `immediate`, `reused`; alle Minuten belegt: 429 + `Retry-After` |
| `POST /v1/diagnostics/schedule` | Hub 0.3.3.99 | Bearer; dauerhafte Tageszuteilung je Installation: `schedule_id`, `daily_minute_utc` (0–1439), `next_upload_at` (ISO-8601, UTC), `reused`; wiederholte Anfragen liefern dieselbe Zuteilung; ältere Hubs: 404 (der Client nutzt dann die lokale Tageszeit) |
| `GET /v1/status?batch_id=…` | Hub 0.3.3.99 | optional: `batch` mit `batch_id`, `status`, `received_chunks`, `chunk_count`, `complete` nur für einen Batch der angemeldeten Installation (sonst `null`); ohne Inhalte |
| `X-FreshAirIQ-Batch-ID` | Chunk-Upload | ein neuer Batch sichert sich vor dem Lesen des Bodys einen Analyseplatz; voll: 429 `analysis_queue_full` (mit späterem `slot` bzw. `Retry-After`); Body und Header müssen denselben Batch nennen (sonst 409); Batch einer anderen Installation: 409 `batch_foreign` |
| `X-FreshAirIQ-Slot-ID` | Chunk-Upload | Termin der automatischen Diagnose; ohne Header (ältere Clients, manueller Versand) gilt nur die Lastgrenze. 409 `slot_unknown`/`slot_expired`, 429 `hub_busy` mit späterem `slot` oder `Retry-After` |
| Store `upload_request_id`, `upload_slot`, `open_batch` (`batch_id`, `chunk_ids`, `acked`), `consecutive_failures`, `next_retry_at`, `upload_settled_at` | Integration | offene automatische Übertragung, Termin, Fehlversuche (Erstversuch und höchstens zwei Wiederholungen im Abstand von 60 Minuten, Frist in UTC; danach endet der Versand still – seit 1.1.1 ohne Datensätze zu verwerfen, siehe unten); Cursor und Erfolg erst nach `complete: true` des Hubs für dieselbe `batch_id` |
| Store `freshairiq.diagnostics_open_batch.<entry_id>` | Integration | Chunks des offenen Batches; nach einem Neustart wird derselbe Batch vervollständigt |
| Status `next_scheduled_upload`, `next_upload_slot`, `upload_slot_valid_until`, `upload_pending`, `open_transmission`, `last_dropped_upload` | `diagnostics_upload` | additiv; Karten zeigen den nächsten Termin |
| Store `daily_schedule` (`schedule_id`, `daily_minute_utc`, `next_upload_at`), `upload_attempt` (`number`, `at`), `dropped_record_cursor` | Integration | Tageszuteilung des Hubs (in UTC geplant; der tägliche Versand startet erst, wenn sie gespeichert ist; eine verpasste Zeit wird nicht nachgeholt); Versuch vor jedem Netzwerkversuch gespeichert (auch einer nötigen Registrierung); `dropped_record_cursor` nur bis 1.1.0 (Grenze eines verworfenen Pakets; ab 1.1.1 migriert, keine Empfangsbestätigung) |
| Store `package_bound_at` (bis 1.1.0); Raum-Speicher `dehumidifier_run_at` | Integration | Zeit des ersten Versuchs eines noch nicht gebauten Pakets (Datensatzgrenze beim Verwerfen, ab 1.1.1 entfernt); letzte Start-/Endzeit eines Entfeuchterlaufs (Zuordnung zum physischen Öffnen) |
| Konfiguration `outdoor_temperature` | Einstellungen | eine Entity-ID (wie bisher) oder eine Liste; Mittelwert gültiger Werte in °C |
| `sessionStorage` `freshairiq-feedback:<user>:<entry>` | Karte, Hauskarte | Feedback-Entwurf (`type`, `texts` je Typ) für die Browser-Sitzung |
| Status `daily_upload_time` | `diagnostics_upload` | additiv; zugeteilte Tageszeit in der Ortszeit von Home Assistant (HH:MM), nur im Modus „Täglich“ |
| Raum `dehumidifier_running`, `learning_dehumidifier_run` | Raum-Payload | additiv (Issue #34); läuft der Entfeuchter des Raums (switch/fan: an; humidifier: an und, wenn gemeldet, `drying`); die laufende Lüftung wird wegen eines Entfeuchterlaufs nicht gelernt |
| `GET /api/freshairiq/room-history/{entry_id}` | Integration | zusätzlich `history_14d` je Raum (oder `null`), für ein Dashboard ohne Live-Kanal; ohne Recorder-Abfrage |
| Option `diagnostics_reporting_mode: daily` | Einstellungen | Anzeige „Täglich“ / "Daily"; Wert und Frequenz unverändert |
| `POST /api/freshairiq/support-diagnostics`, `POST /api/freshairiq/feedback/{entry_id}` | Integration | nur Home-Assistant-Administratoren (sonst 403, ohne Benutzer 401); Supportpaket mit `build_analysis_export()` redigiert |

Gegenstück: Diagnostics Hub 0.3.3.99 (vorher 0.3.3.98; `UPLOAD_MAX_PARALLEL` gilt für alle API-Prozesse; ohne Termin-Endpunkt antwortet ein älterer Hub 404, die Integration lädt dann wie bisher).

## v1.1.1 – Vollständiger Diagnosetransport, Messqualitätsvertrag, D7 (additiv; Diagnose-Schema 15, Upload-Schema 2)

Automatischer Versand und manueller Export sind getrennt: Der manuelle Export (Browser) bleibt auf 24 MiB / 120000
Datensätze begrenzt; seine Statistik (Metadaten) wird weiter jedem Batch mitgegeben. Die Datensätze eines Batches wählt
der automatische Versand dagegen aus den Tagesdateien nach der bestätigten lokalen Position (Schreibreihenfolge: Tagesdatei,
dann Zeile; gestreamt, je Batch höchstens 24 MiB bzw. 120000 Datensätze, je regulärem Versand höchstens 8 Batches mit je
eigenem Upload-Termin). Position und Hub-Cursor rücken nur mit einem Batch vor, den der Hub als `complete: true` meldet
(empfangen und geprüft; das bedeutet nicht, dass die Analyse abgeschlossen ist).

Lokale Position (Hotfix 1.1.1, nur im Store, nie im Wire-Vertrag): `transport_progress` je vorhandener Tagesdatei
`{"bytes", "tail", "tail_len"}` – Byte-Offset nach der letzten bestätigten Zeile, verankert durch deren SHA-256-Präfix und
Länge. Kein Zeitstempel entscheidet mehr über „bestätigt“: Datensätze mit gleichem Zeitstempel, nachträglich mit älterer
Zeit geschriebene Datensätze und Zeitzonenwechsel gehen nicht verloren. Eine umgeschriebene Datei (Kompaktierung,
Reparatur) wird über die Ankerzeile wiedergefunden, fehlt sie, wird die Datei erneut gelesen (der Hub dedupliziert).
Einträge entfallen mit ihrer Datei; Umfang höchstens eine Zeile je aufbewahrter Tagesdatei. Der offene Batch trägt die
Position nach ihm (`open_batch.progress_after`); sie wird erst nach `complete: true` übernommen. Der Hub-Cursor
(`cursor_before`/`cursor_after` = `record_cursor(records[-1])`, Chunk-Kette, Transport-ID aus dem bereinigten Inhalt)
bleibt unverändert; die Chunks wählen nicht ein zweites Mal nach seiner Zeit.

| Feld / Endpunkt | Ort | Bedeutung |
|---|---|---|
| `metadata.transport.completeness` | Chunk-Metadaten | `contract_version` 1; `selection` `cursor`; `batch_records`, `batch_sessions`; `unconfirmed_records`, `unconfirmed_sessions`, `unconfirmed_bytes` (dieser Batch und der Rest, Bytes der JSONL-Zeilen); `remaining_after_batch`; `backlog_complete_in_batch`; `read_errors`; `failed_cycles` (beendete Versände seit der letzten Zustellung); `known_gaps` (höchstens 20); nur bestimmbare Werte: `confirmed_until` (Zeit des Hub-Cursors, also des zuletzt bestätigten Datensatzes in Schreibreihenfolge – kein Zeitpunkt, bis zu dem alles bestätigt ist), `oldest_available_at`, `oldest_unconfirmed_at`, `backlog_age_seconds` fehlen, wenn unbekannt (nie `null` als Ersatz). Hotfix: `not_consented_records` entfällt (keine Angabe über Daten eines Zeitraums ohne Einwilligung) |
| `known_gaps[].cause` | Chunk-Metadaten | `retention_rotation`, `storage_limit` (lokal entfernt, nie bestätigt; mit `unconfirmed_records`/`unconfirmed_sessions`, `day`, `from`, `until`, ggf. `compacted`), `corrupted_records`, `transfer_failed` (Rückstand, kein Verlust; `cycles`), `server_rejected` (vom Hub dauerhaft abgelehnt; `code`, `records`, `sessions`), `oversized_record` (allein größer als ein Chunk), `historical_cursor_gap` (`status` `resent`, `recovering`, `recovered_bounded`), `no_consent` (Zeitraum ohne Einwilligung, wird nie nachgesendet), `not_running` / `recording_interrupted` (über 60 Minuten ohne Datensatz innerhalb des Batches; `not_running`, wenn danach ein Start-Basisdatensatz folgt); reserviert: `export_limit`, `no_observation_basis` |
| `metadata.transport.full_retained_history` | Chunk-Metadaten | `true` nur noch, wenn der Batch den gesamten unbestätigten Rückstand enthält; ein begrenzter Batch weist sich nicht mehr als vollständige 30-Tage-Historie aus |
| `metadata.field_test.observation.truncation_causes` | Export, Chunk-Metadaten | Liste: `export_byte_limit`, `export_record_limit`, `corrupted_records`, `retention_rotation`, `storage_limit` (Entfernungen der letzten 30 Tage); beschreibt das Exportfenster, nicht die Hub-Historie |
| `metadata.test_dossier.retention_7d` | Export, Chunk-Metadaten | `contract_version` 2 (Hotfix; 1 meldete ein abgelaufenes Fenster ohne Aktivität fälschlich als beobachtet), `eligible`, `observed`, `observation_complete`, `status`; mit Kohorte zusätzlich `cohort_kind` (`new_installation`, `existing_installation`), `cohort_started_at`, `window_start_at`, `window_end_at` (UTC). D7 = Aktivität (ein Analysezyklus der Integration, kein Upload) zwischen 168 und unter 192 Stunden nach Kohortenbeginn. Status: `not_measured` (keine Kohorte), `not_measurable_yet` (vor dem Fenster), `in_window` (Fenster läuft), `retained` (Aktivität im Fenster: `observed`/`observation_complete`/`retained` `true`), `not_retained` (nur mit Nachweis für das ganze Fenster: Entladen der Integration vor Fensterbeginn und nächste Aktivität erst nach Fensterende; `retained` `false`, `observation_basis` `unloaded_through_window`), `insufficient_observation` (Fenster abgelaufen ohne Nachweis – Ausfall, Neustart, fehlende Evidenz – oder Fenster in einem Zeitraum ohne Einwilligung; `observed`/`observation_complete` `false`, kein `retained`, `reason` `no_observation_basis` bzw. `no_consent`). Evidenz von Vertrag 1 bleibt gültig: eine positive D7 bleibt `retained`, ein abgelaufenes Fenster ohne Aktivität wird `insufficient_observation`. `beta_funnel.retained_7d_signal` und Folgequoten bleiben unverändert |
| `metadata.test_dossier.measurement_contracts` | Export, Chunk-Metadaten | abgeschlossene Sessions des Exportfensters: `sessions`, `by_contract` (`"1"`, `"unknown"` für Sessions ohne Vertrag), `gate_passed`, `gate_failed` |
| `completed_sessions[].measurement_contract_version` | Diagnose-Record, Lüftungsprotokoll | 1 = mindestens zwei echte Wertänderungen (Temperatur, Feuchte oder beides) des stärksten verfügbaren logischen Klimasensors zwischen physischem Öffnen und erkanntem Schließen, nie über Sensoren addiert, getrennte Abschlussmessung. Fehlt bei älteren Sessions (= unbekannt, wird nicht nachträglich gesetzt) |
| `completed_sessions[].measurement_gate_kind` | dto. | `value_changes_strongest_logical_sensor` oder `stored_session_counters` (Session aus einem Speicher ohne Wertverfolgung je Sensor) |
| `completed_sessions[].measurement_evidence` | dto. | `required_value_changes`, `gate_relevant_changes`, `temperature_changes`, `humidity_changes`, `gate_passed`, `final_measurement`, `final_temperature_feedback`, `final_humidity_feedback`; wenn bekannt `logical_climate_sensors`, `available_climate_sensors`, `sensor_reports` (alle Berichte der Lüftung), `gate_sensor_reports`, `unchanged_reports` (Berichte ohne Wertänderung des Gate-Sensors); keine Entity-IDs |
| `completed_sessions[].learning_exclusion_reasons` | dto. | `contract_version` 1; Listen je Verwendung `physical_learning`, `opening_learning`, `forecast_calibration`, `forecast_validation`, `moisture_measurement` mit `measurement_no_changes`, `measurement_too_few_changes`, `final_measurement_missing`, `historical_evidence_incomplete`, `cover_protection`, `moisture_source_active`, `reference_conditions_unsuitable`, `dehumidifier_active`, `learning_reset_during_session`, `learning_model_rejected`, `opening_mode_quarantined`, `prediction_not_comparable`, `outcome_not_learned`, `no_forecast`, `measurement_invalid`; bestehende Freitexte bleiben |
| `support_incident.sensor_diagnosis` | Diagnose-Record | `schema_version` 1, `state` (`startup_initialization`, `sensor_recovery`, `persistent`), `issue_kinds`, `sensor_recovery_active`, `required_sources_unavailable`, `outdoor_data_quality`; nicht Teil des Fingerprints. Während der Sensor-Recovery-Schonzeit (90 s, danach zwei gültige Zyklen) entsteht kein `FAIQ-SENSOR-DATA-001`-Incident; Code, Fingerprint und Replay-Snapshot sonst unverändert |
| Store `open_batch` + `kind`, `more`, `cycle`, `omitted`, `progress_after`; `transport_contract_version`, `transport_progress`, `transport_gaps`, `transport_failed_cycles`, `transport_completeness`, `transport_recovery` (`ranges`, `progress`, `cursor`; bisher `from`/`until`/`cursor`, weiter gelesen), `transport_suspects`, `transport_rejection_systemic`, `upload_continuation`, `automatic_reporting_since`, `reporting_on_at`, `reporting_paused_at`, `consent_gaps` | Integration | nach dem dritten Fehlversuch endet der Versand; der offene Batch bleibt und wird im nächsten regulären Versand erst mit `GET /v1/status` geprüft (`complete`: zugestellt, nichts erneut gesendet; `null`: alle Chunks erneut; `receiving`: ab dem bestätigten Stand; `error`: neu gebaut). Vom Hub mit 400/413/422 abgelehnte Datensätze werden einmal zurückgehalten; lehnt der Hub auch den Batch ohne sie ab, ist es kein Datensatzproblem und es wird nichts verworfen |
| Status `transport_completeness` | `diagnostics_upload` | additiv; letzter Vertragsstand ohne `known_gaps` |
| `record_removals.json`, `retention_7d.json` | `.storage/freshairiq_diagnostics` | Entfernungen (höchstens 64) und D7-Evidenz (Kohortenbeginn, erste Aktivität im Fenster; Hotfix: `stopped_at` beim Entladen der Integration vor einem offenen Fenster, entfällt mit der nächsten Aktivität davor; `d7_absence` `{stopped_at, resumed_at}`). Kein Dauer-Monitoring, keine Sensorabfrage |

Speicher: 30 Tage, höchstens 200 MiB JSONL (bisher 100 MiB). Mit aktivem automatischem Versand entfernt die
Größengrenze zuerst vollständig bestätigte Tage (nach lokaler Position, nicht nach Zeitstempel), dann Routine-`idle_sample`-Zeilen
noch nicht vollständig bestätigter Tage (die Ankerzeile der Position bleibt), zuletzt diese Tage (der aktive Tag nie); jede
Entfernung steht in `record_removals.json`, unbestätigt gezählt nur Zeilen hinter der Position und außerhalb eines Zeitraums
ohne Einwilligung. Ohne automatischen Versand wie bisher die ältesten Tage.

Einwilligungszeitraum (Hotfix): `automatic_reporting_since` hält fest, dass automatisches Melden schon einmal aktiv war
(erste Einwilligung: die vorher aufgezeichnete Historie geht mit dem ersten Versand; danach gilt jede Abschaltung als
Widerruf). Das Abschalten beginnt `reporting_paused_at` unabhängig davon, ob je ein Versand gelang – bei einer
Optionsänderung zu diesem Zeitpunkt, sonst (Neustart, verlorene Speicherung) zum letzten Zeitpunkt, an dem Melden sicher
aktiv war (`reporting_on_at`, wird nur mit ohnehin anfallenden Speicherungen geschrieben; Heartbeat), nie später. Das
Wiedereinschalten schließt den Zeitraum in `consent_gaps` (höchstens 64; mehr werden mit dem Zwischenraum vereinigt,
nie verkürzt; Zeiträume älter als die Aufbewahrung plus zwei Tage gehen in einen führenden Zeitraum ab 1970 auf). Kein
automatischer Batch, Wiederherstellungs-Batch oder Neubau enthält Datensätze dieser Zeiträume; auch die Fenster-Statistik,
die Benachrichtigungsversuche, `oldest_available_at` und D7 der Batch-Metadaten lassen sie aus. Ein offener Batch
eines manuellen Versands während der Abschaltung wird beim Wiedereinschalten verworfen und neu gebaut; ein laufender
automatischer Versand sendet nach dem Abschalten keinen weiteren Chunk. Ein ausdrücklich ausgelöster manueller Versand
bleibt auch bei abgeschaltetem Melden möglich. Stores ohne diesen Verlauf, abgeschaltet nach einer Teilnahme: Pause ab
dem letzten Heartbeat, sonst ab `diagnostics_first_seen_at`.

Migration (einmalig, auch bei gleicher Version 1.1.1, über `transport_contract_version`): `dropped_record_cursor` und
`dropped_record_bound_at` gelten nicht als Empfang; die Datensätze nach dem letzten bestätigten Cursor werden erneut
gewählt. Hat eine spätere Zustellung den Cursor schon über eine Verwerfung gehoben (`upload_settled_at` vor dem
Cursor), liefert ein begrenzter Wiederherstellungs-Batch die noch lokalen Datensätze eines Versandintervalls vor der
Verwerfung (27 h, wöchentlich 7 Tage + 3 h; `cursor_before.record_id` = `recovery`; bewegt den Cursor nicht). Ältere
Verwerfungen sind nicht rekonstruierbar; bereits bestätigte Datensätze können in diesem Fenster ein zweites Mal ankommen.

Migration der lokalen Position (Hotfix, einmalig je Store ohne `transport_progress`, unabhängig von der Version): ein
noch offener Batch wird zuerst mit dem Hub abgeglichen und abgeschlossen. Danach gelten Tagesdateien vor dem Cursor-Tag
minus einem Tag als bestätigt; ab dort endet die Position vor dem ersten Datensatz (Schreibreihenfolge), der nicht vor
der Cursor-Zeit liegt – dieser, Datensätze gleicher Zeit und alles danach Geschriebene (auch mit älterer Zeit) gehen
erneut. Datensätze davor, die der Zeitstempel-Cursor übergangen haben kann (gleiche Zeit wie ein Nachbar in den letzten
acht Zeilen, oder älter als ein zuvor geschriebener), werden als begrenzte Wiederherstellung gesendet (höchstens 20
Zeitbereiche, bei Sessions ab Beginn minus 10 Minuten, damit die Kurve vollständig ist; `historical_cursor_gap`
`recovering` → `recovered_bounded`). Nicht rekonstruierbar: bereits lokal entfernte Datensätze sowie übergangene
Routine-Zeilen mit gleichem Zeitstempel weiter auseinander als acht Zeilen.

Deduplizierung im Hub 1.0.0 (unverändert): Lüftungsdatensätze über `sample_id` = Hash(Installation, `event_id`) –
eine Session kommt nie doppelt; Chunks über `chunk_id`; Batch-Berichte und Befund-Vorkommen zählen je Batch (mehrere
Batches eines Versands erzeugen mehrere Berichte).

### Noch offene Hub-/Diagnostics-HA-Erweiterung (nicht Teil dieser Version)

| Bereich | Feldpfad | Erweiterung |
|---|---|---|
| Transportvollständigkeit | `batch.metadata_json → transport.completeness` | Hub liest den Vertrag (`contract_version` 1) je Installation (neuester Batch), zeigt Rückstand, Alter und `known_gaps`; unbekannte Felder fehlen (kein `null`) |
| Messqualitätsvertrag | `completed_sessions[].measurement_contract_version` | `store/lifecycle.py` setzt `measurement_contract` aus der Session statt fest `unknown`; ohne Feld bleibt `unknown` |
| D7 | `test_dossier.retention_7d` | `store/field_metrics.py`: `retention_7d.measured` aus `observation_complete` (`contract_version` 2; `insufficient_observation` zählt nicht als gemessen), getrennt nach `cohort_kind`; ohne Feld weiter `measured: false` |
| Lüftungsevidenz über Batches | `ventilation_samples.curve` | `_previous_records` nutzt nur den unmittelbar vorherigen Batch; eine Session, die drei Batches überspannt, verliert den Kurvenanfang. Erweiterung: Kurvenpunkte aus allen Batches bis `started_at − 10 min` |
| Endgültige Speicherung | – | eine Bestätigung „analysiert/als Lüftungsdatensatz gespeichert“ bietet der Hub nicht an; `complete` bestätigt Empfang und Prüfung |
| Diagnostics HA | `diagnostics_upload.transport_completeness` | optionale Anzeige des Rückstands; ohne Erweiterung unverändert |
