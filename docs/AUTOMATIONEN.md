# FreshAirIQ in eigenen Automationen nutzen

FreshAirIQ **entscheidet** – und schaltet von sich aus **keine** Geräte. Nur Rollos und Ablüfter kann FreshAirIQ selbst steuern, wenn du das je Raum ausdrücklich einschaltest (siehe „Automatische Steuerung ohne Blueprint“ unten). Alles andere – Lüfter an, Alexa-Ansage, Licht, Node-RED-Flow – legst du fest. Dafür gibt es drei Bausteine:

| Baustein | Wofür | Beispiel |
| --- | --- | --- |
| **Entitäten** (Sensoren je Raum und fürs Haus) | Zustand abfragen, auf Zustandswechsel reagieren | `sensor.schlafzimmer_aktion` wird `close` |
| **Ereignisse** `freshairiq_*` (ab 0.26.4.6) | Auf eine *Änderung* reagieren und gleich einen fertigen Text bekommen | Alexa sagt „Schlafzimmer: Bitte Fenster schließen.“ |
| **Aktion** `freshairiq.execute_intervention` | Eine von FreshAirIQ berechnete Maßnahme bewusst ausführen | Ablüfter im Bad einschalten |

> Die genauen Entitäts-IDs hängen von deinen Raumnamen und der Home-Assistant-Sprache ab. Du findest sie unter **Einstellungen → Geräte & Dienste → FreshAirIQ → Gerät (Raum) → Entitäten**. Die Beispiele unten verwenden typische deutsche IDs.

---

## 1. Entitäten

### Pro Raum

| Entität (Beispiel) | Zustände / Wert | Typische Nutzung |
| --- | --- | --- |
| `sensor.<raum>_aktion` | `ventilate` (lüften), `continue_ventilating`, `close`, `wait`, `do_not_ventilate`, `ventilate_for_cooling`, `okay`, `check_sensor`, `ventilate_indirectly` (Raum ohne eigenen Fenster-/Türkontakt: über Nachbarraum lüften), `open_fully` (reserviert); bei einem Raum ohne „In Berechnungen einbeziehen“ (interner Raumstatus `monitor_only`, Standard beim Import aus Home Assistant) ist der Zustand `unavailable` – auf `monitor_only` kann eine Automation nicht reagieren | **Wichtigster Trigger** pro Raum |
| `sensor.<raum>_empfehlung` | alle Werte der Aktion plus `ventilate_later` und `monitor_open` (Daueröffnung wird beobachtet) | Wirksame Empfehlung unter Berücksichtigung der Hausentscheidung |
| `binary_sensor.<raum>_schliessen_empfohlen` | `on` / `off` | Ansage „Fenster schließen“ |
| `binary_sensor.<raum>_feuchtequelle_aktiv` (ab 0.26.5.1) | `on` solange eine innere Feuchtequelle erkannt ist (Dusche, Bad, Kochen …); Attribute `source` (`shower`, `bath`, `sauna`, `cooking`, `washing_machine`, `dryer`, `ironing_station`, `laundry_drying` oder leer = nicht eindeutig), `confidence`, `rate_ml_min`, `generated_ml`, `started_at`, `last_ended_at`, `recovery` | Badlüfter nur nach dem Duschen; für Räume mit eingetragener Feuchtequelle aktiviert, sonst vorhanden, aber deaktiviert |
| `binary_sensor.<raum>_sonnenschutz_empfohlen` (ab 0.26.5.1) | `on` solange im Modus „Sommer kühlen“ Rollos gegen die Sonne geschlossen sein sollten; Attribute `covers_to_close` (zu schließende Rollos), `sunlit_covers` (Fenster mit direkter Sonne), `sun_soon_covers` (Sonne kommt innerhalb des Vorlaufs), `shaded_side_covers` (Fenster ohne Sonne), `sun_tracking` (Sonnenstand `sun.sun` verfügbar) | Rollos schließen, wenn die Sonne aufs Fenster scheint, und öffnen, wenn sie weg ist; für Räume mit zugeordneten Rollos aktiviert |
| `sensor.<raum>_schimmelrisiko` | `low`, `slightly_elevated`, `elevated`, `high`, `very_high` | Warnung, Entfeuchter |
| `sensor.<raum>_feuchtepotenzial` | ml | Bedingung „lohnt sich“ |
| `sensor.<raum>_geschatzte_oberflachenfeuchte` | % | Schimmel-Bedingung |

Ab 0.26.5.1 sind `…_aktion`, `…_empfehlung`, Schimmelrisiko und Lernstatus Auswahl-Sensoren (`device_class: enum` mit `options`). Im Automations-Editor erscheinen beim Auslöser „Zustand“ dadurch die übersetzten Zustände (z. B. „Schließen“) statt nur „beliebiger Zustand / nicht verfügbar / unbekannt“. Die Werte selbst sind unverändert.

Die Raum-Aktion trägt zusätzlich das komplette Raum-Ergebnis als Attribut `freshairiq_room_payload` (Begründungen, Prognose, Messwerte). In Templates: `{{ state_attr('sensor.bad_aktion', 'freshairiq_room_payload').recommendation_reasons }}`.

Ab 0.26.5.3 enthält das Raum-Ergebnis keine Zähler mehr, die sich bei jedem Rechenlauf ändern, damit der Recorder nur bei echten Änderungen schreibt: statt des Alters der Messwerte (`frame_age_*_s`, `measurement_frame_max_age_s`) stehen die Meldezeiten der Sensoren darin (`frame_temp_reported_at`, `frame_humidity_reported_at`, `frame_reference_temp_reported_at`, `frame_reference_humidity_reported_at`, `measurement_frame_oldest_at`), `last_measurement_at` ist die letzte Meldung der Raumsensoren, statt `humidity_high_duration_min` steht `humidity_high_since` darin, `moisture_source_window_min` entfällt. Solange keine Feuchtequelle aktiv ist (und keine Nachlaufphase läuft), zeigen die Detektorwerte (`moisture_source_rate_ml_min`, `…_ah_rise_g_m3`, `…_observed_change_ml_window`, `…_generated_ml_window`) die Werte der letzten Quelle; das gilt ebenso für die Attribute `rate_ml_min`, `generated_ml`, `source` und `confidence` von `binary_sensor.<raum>_feuchtequelle_aktiv`. Die Sensoren „Nachtprognose“ (50-mL-Schritte), „Feuchtebilanz heute“ (10-mL-Schritte) und „Prognose Temperaturänderung“ (erst ab 0,2 °C Änderung) melden in sinnvollen Schritten; Rechnung, Dashboard und Ereignisse nutzen weiter die vollen Werte. Der Statussensor trägt nur noch eine kurze Zusammenfassung; die Dashboard-Daten bekommen Karte und Panel über den Live-Kanal.

### Fürs ganze Haus

| Entität | Inhalt |
| --- | --- |
| `sensor.freshairiq_status` | Hausstatus: `okay`, `ventilate`, `ventilation_running`, `close_windows`, `wait`, `pollen_warning`, `cooling_recommended`, `sensor_error`, `critical_mould`, … |
| `sensor.freshairiq_empfohlene_luftungsdauer` | Minuten |
| `sensor.freshairiq_entfernbare_feuchtigkeit` | ml |
| `binary_sensor.freshairiq_querluftung` | Querlüftung erkannt |

**Wichtig:** Die Raum-Aktion beschreibt, was *für diesen Raum allein* physikalisch sinnvoll ist. Die Haus-Empfehlung kann trotzdem „warten“ sagen (z. B. Regen in 10 Minuten, nachts geschlossen halten). Für Ansagen an Mitbewohner ist deshalb meist das **Haus-Ereignis** (Abschnitt 2) die bessere Quelle; für Geräte im Raum (Ablüfter) das **Raum-Ereignis**.

---

## 2. Ereignisse (ab 0.26.4.6)

FreshAirIQ feuert Ereignisse auf dem Home-Assistant-Event-Bus – nur bei **Änderungen**. Nach einem Neustart wird der aktuelle Zustand still übernommen; alte Ansagen werden nicht wiederholt. Die Texte kommen in der Home-Assistant-Sprache.

**Ab 0.26.5.3: `category` in jedem Ereignis.** `action` = du sollst etwas tun (lüften, schließen, Lüfter an/aus), `status` = nur Information (weiterlüften, warten, beendet), `warning` = Risiko oder Störung (Schimmel steigt, Sensor prüfen). In Node-RED genügt damit ein Filter auf `category`, statt Texte wie „warten“ oder „weiter“ auszusortieren.

**Ab 0.26.5.4: automatisch gesteuerte Ablüfter.** Schaltet FreshAirIQ den Lüfter eines Raums selbst (Raum-Einstellung „Ablüfter automatisch“ → „Nach Lüftungsempfehlung“ oder „Nach Feuchtequelle“), ist ein „Schließen/Lüfter ausschalten“ oder „Lüften“ für diesen Lüfter keine Aufgabe für dich: `action` bleibt unverändert (`close`, `ventilate` …), aber `category` ist dann `status` und `action_label`/`message` sagen, was die Automatik tut (z. B. „Lüftungsziel erreicht – FreshAirIQ beendet die Lüftung“). Neu im Raum-Ergebnis, in `freshairiq_room_action` und `freshairiq_room_recommendation` ist `fan_automation` (ohne Entity-IDs): `mode` (`recommendation`/`moisture_source`), `state` (`recommended`, `requested` = Befehl gesendet, noch nicht bestätigt, `running`, `waiting` = Pause nach einem abgeschlossenen Lauf, `stopping`, `source`, `follow_up` = Nachlauf, `completed`, `manual` = von Hand eingeschaltet, `manual_off` = von Hand ausgeschaltet, `failed` = Befehl nicht ausgeführt, `idle`), `owned` (FreshAirIQ hat ihn eingeschaltet), `command`/`command_state` (`pending`/`confirmed`/`failed`) und `user_action_needed`. Push-Meldungen für solche Lüfter kommen als Statusmeldung (`freshairiq_notification` mit `type: fan_auto`, Haus-Push `iq_fan_auto`) und entfallen, wenn „Statusmeldungen ausgeben“ aus ist; ein von Hand eingeschalteter Lüfter oder ein fehlgeschlagener Befehl bleibt eine Aufgabe (`action`). Das Raum-Ergebnis nennt mit `reference_path` (`default`, `opening`, `neighbour_room`), mit welcher Luft verglichen wird. Die Steuerung „Nach Lüftungsempfehlung“ schaltet erst aus, wenn „Schließen“ 30 s lang bestehen bleibt (eindringende Feuchte, Höchstlaufzeit, Abschalten der Automatik oder von Hand wirken sofort), und startet nach einem selbst beendeten Lauf frühestens nach der Anti-Pendel-Zeit (15 min) wieder, außer bei aktiver Feuchtequelle oder kritischem CO₂. Ein Raum ohne Fensterkontakt, aber mit Ablüfter, behält `action: ventilate_indirectly`; `action_label` lautet dann „Bitte Ablüfter einschalten“ und das Raum-Ergebnis trägt `action_hint` („Ablüfter einschalten“, nur solange der Lüfter aus ist). Ein von FreshAirIQ selbst ausgeschalteter Lüfter (`state: completed`, z. B. Höchstlaufzeit) meldet „Automatische Lüftung abgeschlossen“ statt „Lüfter ausschalten“.

### `freshairiq_room_action` – Raum-Aktion hat sich geändert

Ab 0.26.5.1 bleibt ein einmal gemeldetes „Schließen“ für die laufende Lüftung bestehen, bis die nächsten 5 Minuten die Schließschwelle um mindestens 25 % übertreffen oder das Fenster geschlossen wird. Ein Wechsel „Weiterlüften“ ↔ „Schließen“ im Takt von 30 s kommt dadurch nicht mehr vor.

| Feld | Beispiel | Bedeutung |
| --- | --- | --- |
| `room_key` | `schlafzimmer` | Interner Raum-Schlüssel (stabil) |
| `room_name` | `Schlafzimmer` | Dein Raumname |
| `action` / `previous_action` | `close` / `continue_ventilating` | Gleiche Codes wie `sensor.<raum>_aktion` |
| `category` | `action` | `action` / `status` / `warning` (ab 0.26.5.3) |
| `message` | `Schlafzimmer: Bitte Fenster schließen.` | **Fertiger Satz für Alexa/TTS** |
| `action_label` | `Bitte Fenster schließen` | Nur die Handlung |
| `reasons` | `["Raumluftfeuchte 64 % …"]` | Bis zu 4 Begründungen |
| `humidity`, `temperature`, `surface_rh` | `64`, `21.4`, `78` | Messwerte |
| `potential_ml`, `recommended_duration_min` | `120`, `9` | Nutzen und Dauer |
| `mould_level` | `high` | Wie `sensor.<raum>_schimmelrisiko` |
| `ventilation_active` | `false` | Läuft eine Lüftung (Fenster/Tür offen)? |
| `ventilation_measures_active` | `true` | Fenster offen **oder** Ablüfter an **oder** Dusche/Erholungsphase erkannt |
| `floor`, `data_quality`, `entry_id`, `schema_version` | | Kontext |

### `freshairiq_house_recommendation` – Haus-Empfehlung hat sich geändert

| Feld | Beispiel |
| --- | --- |
| `kind` / `previous_kind` | `ventilate`, `wait`, `continue`, `close`, `okay`, `prepare`, `pollen_wait` (Außenluft belastet: Pollen und/oder Feinstaub, ab 0.26.4.7), `sensor` |
| `category` | `action` (`ventilate`, `close`, `start`, `prepare`), `warning` (`sensor`), sonst `status` |
| `status` | wie `sensor.freshairiq_status` |
| `title`, `instruction`, `summary` | Texte der Empfehlung |
| `message` | `Jetzt ist ein guter Zeitpunkt zum Lüften. Wohnzimmer und Bad öffnen` |
| `room_keys`, `room_names` | betroffene Räume |
| `duration_min`, `estimated_removed_ml`, `reasons`, `night_strategy`, `severity` | Details |

### `freshairiq_mould_risk` – Schimmelrisiko eines Raums hat sich geändert

Alle Felder von `freshairiq_room_action`, dazu `previous_mould_level` und `rising` (`true` = Risiko steigt). `mould_level`, `surface_rh` und `surface_rh_source` (`wall_sensor`, `ha_mold_indicator`, `external_sensor`, `internal_estimate`) stammen aus dem Schimmelschutz des Raums. Mit `ventilation_measures_active` kannst du selbst entscheiden, ob eine Warnung während des Duschens sinnvoll ist.

Ab 0.26.5.3:
- `message` spricht über das Schimmelrisiko („Büro: Schimmelrisiko hoch · Oberflächenfeuchte 82 %.“, beim Sinken „… gesunken auf erhöht …“). Vorher stand hier versehentlich der Aktionssatz des Raums („Büro: Bitte Lüfter ausschalten.“); er bleibt als `action_message` erhalten.
- `category`: `warning`, wenn das Risiko steigt, sonst `status`.
- Ein Anstieg wird sofort gemeldet, ein Absinken erst, wenn die niedrigere Stufe 10 Minuten anhält. Pendelt die Oberflächenfeuchte um eine Stufengrenze, kommt also nicht mehr alle 30 Sekunden ein Ereignis. Der Sensor `sensor.<raum>_schimmelrisiko` zeigt weiterhin den aktuellen Wert.

### `freshairiq_room_recommendation` – wirksame Raum-Empfehlung hat sich geändert (ab 2026-10-16)

Feuert, wenn sich `sensor.<raum>_empfehlung` (`house_aligned_action`) ändert – auch dann, wenn die rohe Raum-Aktion gleich bleibt (Beispiel: Haus wartet → jetzt lüften: `ventilate_later` → `ventilate`). `freshairiq_room_action` feuert in diesem Fall bewusst **nicht**; sein Verhalten bleibt unverändert.

Alle Felder von `freshairiq_room_action` (ohne `previous_action`), dazu `recommendation` / `previous_recommendation` (Codes wie `sensor.<raum>_empfehlung`) und `recommendation_label`; `message` enthält den fertigen Satz zur wirksamen Empfehlung (z. B. „Schlafzimmer: Daueröffnung wird beobachtet.“).

### `freshairiq_moisture_source` – innere Feuchtequelle beginnt oder endet (ab 0.26.5.1)

Feuert, wenn FreshAirIQ in einem Raum eine innere Feuchtequelle erkennt (`phase: started`) und wenn sie beendet ist (`phase: ended`, nach etwa 6 ruhigen Minuten). Felder: `room_key`, `room_name`, `floor`, `phase`, `source` (Code wie oben oder `null`), `source_label` („Dusche“), `message` („Bad: Dusche erkannt.“), `confidence`, `rate_ml_min`, `generated_ml`, `started_at`, `ended_at`, `humidity`, `action`. Die Erkennung braucht einige Minuten deutlichen Feuchteanstieg; die allgemeinen Lüftungsempfehlungen (z. B. Vorlüftung am Abend) lösen dieses Ereignis nicht aus.

### `freshairiq_fan_automation` – Status der automatischen Lüftersteuerung hat sich geändert (ab 0.26.5.4)

Nur für Räume mit „Automatische Steuerung“ des Ablüfters. Feuert, wenn sich Zustand, Befehlsergebnis oder Handlungsbedarf der Lüftersteuerung ändert – auch wenn die Raum-Aktion gleich bleibt (Beispiel: Empfehlung bleibt „Lüften“, der Lüfter geht von `requested` über `running` zu `failed`). Nach einem Neustart still. Felder: `room_key`, `room_name`, `floor`, `category` (`action`, wenn du etwas tun musst, sonst `status`), `state` / `previous_state` (`recommended`, `requested`, `running`, `partial`, `waiting`, `stopping`, `source`, `follow_up`, `completed`, `failed`, `manual`, `manual_off`, `idle`; ab 0.26.5.5 `shared` – gemeinsamer Lüfter, den FreshAirIQ über einen anderen Raum steuert –, `external` – eine andere Automation steuert ihn gerade), `mode`, `owned`, `command`, `command_state` (`pending`, `confirmed`, `partial`, `failed`), `user_action_needed`, bei mehreren Lüftern `fans_on`, `fans_total`, `group_incomplete`, `label`, `message` („Bad: Nicht alle Ablüfter sind angesprungen – bitte die übrigen prüfen.“), `action`, `house_aligned_action`. Keine Entity-IDs.

Ab 0.26.5.5 enthält das Raum-Ergebnis `fan_automation` zusätzlich `follow_up_until` (Ende der Nachlaufzeit, solange sie läuft) und `runtime_limit_at` (spätestes automatisches Aus durch die Höchstlaufzeit) – feste Zeitpunkte, die sich nicht jede Minute ändern. Mit der Raum-Einstellung „Andere Automation steuert den Lüfter“ (Schalter, Helfer oder Timer, z. B. für Alexa nach dem Trockner) überlässt FreshAirIQ die Lüfter dieser Automation, solange sie an ist, und schaltet sie nie aus.

**Ab 0.26.7.0: globale Automationssperre.** Unter Benachrichtigungen & Energie → „Automationssperre“ lässt sich eine Entität wählen (z. B. `input_boolean.urlaub`; Schalter, Binärsensor, Timer oder Zeitplan gehen auch). Solange sie an ist, löst FreshAirIQ keine automatische Geräteaktion aus: keine Rollos, kein Einschalten eines Ablüfters. Einen Lüfter, den FreshAirIQ selbst eingeschaltet hat, schaltet es einmal aus (das Ergebnis wird verfolgt); von Hand oder von anderen Automationen geschaltete Geräte bleiben unberührt. Empfehlungen, Warnungen, Meldungen und Diagnose laufen weiter – `fan_automation.state` ist dann `locked` (bzw. `stopping`, solange das eigene Ausschalten läuft), der Lüfter ist also wieder deine Aufgabe. Nach dem Aufheben bewertet FreshAirIQ die Lage neu; aufgestaute Befehle gibt es nicht. Eine nicht verfügbare oder gelöschte Sperr-Entität sperrt nicht. Die Statusentität `binary_sensor.<…>_automationssperre` („Automationssperre“, Attribute `lock_entity`, `lock_entity_state`, `configured`) können eigene Automationen abfragen – FreshAirIQ kann fremde Automationen nicht selbst anhalten. **Ab 0.26.7.3:** Es lassen sich mehrere Entitäten wählen (z. B. Urlaub, Kurzabwesenheit, Party); gesperrt ist, solange eine davon `on`, `true`, `active` oder `paused` ist, und die Sperre endet erst, wenn keine mehr aktiv ist. Unbekannte, nicht verfügbare oder gelöschte Quellen zählen als inaktiv. Eine früher gespeicherte Einzel-Entität wird übernommen. Bei mehreren Quellen zeigt die Statusentität zusätzlich `lock_entities`, `active_lock_entities` und `lock_entity_states`; sie wird beim ersten Speichern einer Quelle aktiviert (eine von dir deaktivierte bleibt aus), und ein Quellenwechsel wirkt sofort. Optional „Lüftungsmeldungen ebenfalls pausieren“ (Standard: aus): Während der Sperre gibt es dann keine normalen Lüftungsmeldungen für Raum, Haus, Erinnerungen und Nachtstrategie und keine zugehörigen `freshairiq_notification`-Ereignisse; Sensor- und Schimmelwarnungen, Dashboard und Diagnose laufen weiter. Nach dem Ende der Sperre kommt nur die aktuelle Lage, verpasste Meldungen werden nicht nachgeholt.

### Welches Signal wofür? (Aktion, Empfehlung, Haus, Benachrichtigung)

| Signal | Bedeutung | Auslösung / Neustart / Cooldown | Typische Nutzung |
| --- | --- | --- | --- |
| `action` (`sensor.<raum>_aktion`, `freshairiq_room_action`) | Raum-Handlung **nach** Abgleich mit der finalen Hausentscheidung für die dort genannten Räume (Lüften/Weiterlüften/Schließen); die ursprüngliche Raumphysik steht dann im Raum-Payload als `canonical_action` | sofort bei jeder Änderung, kein Cooldown; nach Neustart still übernommen | Geräte im Raum steuern |
| `house_aligned_action` (`sensor.<raum>_empfehlung`, `freshairiq_room_recommendation`) | wirksame Empfehlung inkl. Haus-Warten (`ventilate_later`) und toleriertem Dauerlüften (`monitor_open`) | sofort bei Änderung, kein Cooldown; nach Neustart still übernommen | Ansagen pro Raum |
| `freshairiq_house_recommendation` | eine zusammenhängende Empfehlung fürs ganze Haus | bei Änderung von Art/Räumen/Anweisung (ab 0.26.5.3 ohne den laufenden Minuten-Countdown – „noch ca. 18 min“ löst kein neues Ereignis mehr aus); nach Neustart still | Ansagen an alle |
| `freshairiq_notification` | genau die Push-Texte (Information **und** Handlungsaufforderung, Art in `type`) | höchstens einmal pro Benachrichtigungs-Abstand (Standard 90 min) je Art/Raum | Telegram, Alexa |

Seit 2026-10-16 hält die Hausentscheidung eine bereits ausgegebene Schließempfehlung, solange der gemeinsame 5-Minuten-Ertrag nur knapp um die Schwelle schwankt (Hysterese 125 %); harte Schließgründe wirken weiterhin sofort. Seit 0.26.7.0 gibt es keine maximale Lüftungsdauer mehr: FreshAirIQ schließt nur, wenn die Außen-/Referenzluft nicht mehr trocknet (feuchter oder höchstens 0,4 g/m³ trockener) oder die selbst eingestellte Temperaturgrenze beim Lüften erreicht ist.

### `freshairiq_notification` – jede FreshAirIQ-Meldung als Ereignis (ab 0.26.4.9)

Genau die Texte, die FreshAirIQ als Push aufs Handy schicken würde – **auch wenn Handy-Benachrichtigungen ausgeschaltet sind oder kein notify-Dienst eingetragen ist**. Ideal für Alexa-Ansagen, Telegram-Gruppen oder Node-RED. Gleiche Meldungen kommen höchstens einmal pro Benachrichtigungs-Abstand (Standard 90 min).

| Feld | Beispiel | Bedeutung |
| --- | --- | --- |
| `type` | `ventilate`, `close`, `cool`, `mould`, `sensor`, `learning`, `complete`, `night`, `house_ventilate`, `house_close`, `house_wait`, `house_continue`, … | Art der Meldung (`house_*` = Empfehlung fürs ganze Haus) |
| `category` | `action` / `status` / `warning` | ab 0.26.5.3; Statusmeldungen lassen sich unter Benachrichtigungen → „Statusmeldungen ausgeben“ abschalten |
| `reminder` | `true` | nur bei einer Erinnerung an eine noch offene Aktion (ab 0.26.5.3) |
| `room_key`, `room_name` | `bad`, `Bad` | Betroffener Raum (bei Haus-Meldungen leer) |
| `title` | `FreshAirIQ · Bad · Jetzt lüften` | Titel wie beim Push; ab 0.26.5.5 mit der Aktion (`· Jetzt schließen`, `· Kühlen`, `· Lüfter ausschalten`, `· Erinnerung: …`), Statusmeldungen ohne Aktion |
| `message` | `Jetzt lüften. Alternativ den Lüfter einschalten.`<br>`Warum:`<br>`• Raumluftfeuchte 70 % ist zu hoch (Grenze 68 %)` | Text wie beim Push; ab 0.26.5.5 mehrzeilig: Empfehlung, „Warum:“ mit höchstens drei Gründen, dann Details |
| `speech` | `Bad: Jetzt lüften. Alternativ den Lüfter einschalten. Warum: Raumluftfeuchte 70 % ist zu hoch (Grenze 68 %).` | **Fertiger Satz für Alexa/TTS** (immer eine Zeile) |
| `kind`, `room_keys` | `ventilate`, `["bad"]` | nur bei Haus-Meldungen |
| `night_quiet_hours` | `true` | Ruhezeit laut FreshAirIQ-Einstellung – selbst entscheiden, ob angesagt wird |
| `created_at` | ISO-Zeit | |

Ab 0.26.5.3:
- Raum-Meldungen folgen der mit dem Haus abgestimmten Empfehlung: kein „Bitte lüften“, während das Haus bewusst wartet, und kein „Bitte schließen“, solange die Hauslüftung den Raum gemeinsam offen hält.
- Kein „Bitte schließen“, solange ein offen verbundener Raum noch sinnvoll lüftet (Einstellungen → Zuhause & Räume → Offene Verbindungen).
- Kein „Lüfter ausschalten“, solange ein anderer Raum denselben Lüfter noch braucht.
- „Erinnerung an offene Aktion“ (5–60 min, Standard aus) wiederholt eine noch nicht erledigte Aktion mit „Erinnerung:“ davor.

Hat ein Raum einen Ablüfter, enthalten Lüft- und Schimmel-Meldungen den Zusatz „Alternativ den Lüfter einschalten“. Eine laufende Lüftung („Lüftung läuft · weiter beobachten“) wird ab 0.26.4.9 nicht mehr als Push verschickt – sie verlangt nichts vom Nutzer; als Ereignis (`house_continue`) steht sie weiter zur Verfügung.

> Die Ereignisse bleiben im lokalen Home Assistant. Sie werden **nicht** an den Diagnostics Hub übertragen.

Ausprobieren: **Entwicklerwerkzeuge → Ereignisse → „Ereignis abonnieren“** → `freshairiq_room_action` eintragen → Fenster öffnen/schließen.

---

## 3. Beispiele

### Alexa sagt an, wenn ein Fenster geschlossen werden soll

```yaml
alias: FreshAirIQ – Alexa Fenster schließen
mode: queued
triggers:
  - trigger: event
    event_type: freshairiq_room_action
    event_data:
      action: close
actions:
  - action: notify.alexa_media_wohnzimmer      # dein Echo-Gerät (Alexa Media Player)
    data:
      message: "{{ trigger.event.data.message }}"
      data:
        type: announce
```

### Ablüfter im Bad einschalten, solange FreshAirIQ Lüften empfiehlt

```yaml
alias: FreshAirIQ – Ablüfter Bad
mode: restart
triggers:
  - trigger: event
    event_type: freshairiq_room_action
    event_data:
      room_key: bad
conditions: []
actions:
  - if: "{{ trigger.event.data.action in ['ventilate', 'continue_ventilating'] }}"
    then:
      - action: switch.turn_on
        target: { entity_id: switch.ablufter_bad }
    else:
      - action: switch.turn_off
        target: { entity_id: switch.ablufter_bad }
```

Alternativ führt `freshairiq.execute_intervention` die Maßnahme aus, die FreshAirIQ für den Raum berechnet hat (z. B. konfigurierter Ablüfter oder Beschattung):

```yaml
- action: freshairiq.execute_intervention
  data:
    room_key: bad
```

### Haus-Empfehlung an alle ansagen (statt Push aufs Handy)

```yaml
alias: FreshAirIQ – Haus-Empfehlung ansagen
triggers:
  - trigger: event
    event_type: freshairiq_house_recommendation
conditions:
  - "{{ trigger.event.data.kind in ['ventilate', 'close'] }}"
  - condition: time
    after: "08:00:00"
    before: "21:30:00"
actions:
  - action: notify.alexa_media_kueche
    data:
      message: "{{ trigger.event.data.message }}"
      data: { type: announce }
```

### Fertige Blueprints

Im Repository unter `blueprints/automation/freshairiq/`:

* `announce_room_action.yaml` – **Raum-Empfehlung ansagen**: Räume aus einer Liste wählen, Empfehlungen (z. B. „Fenster schließen“) und Ruhezeit festlegen, Ausgabe wählen (Alexa, Sprachausgabe, Telegram …).
* `device_follows_room_action.yaml` – **Lüfter folgt der Raum-Empfehlung**: Raum und Gerät auswählen; das Gerät läuft, solange FreshAirIQ Lüften empfiehlt, und nicht, während das Fenster offen ist.
* `fan_after_moisture_source.yaml` – **Lüfter nach Feuchtequelle (z. B. Duschen)** (ab 0.26.5.1): Sensor „Feuchtequelle aktiv“ und Gerät wählen; das Gerät startet, sobald eine Dusche o. Ä. erkannt wird, und läuft nach dem Ende noch eine Nachlaufzeit (Standard 10 min), höchstens aber die Höchstlaufzeit (Standard 60 min). Optional nur bestimmte Quellen. Die abendliche Vorlüftung schaltet den Lüfter nicht.
* `covers_follow_sun_protection.yaml` – **Rollos gegen die Sonne (Sommer kühlen)** (ab 0.26.5.1): Sensor „Sonnenschutz empfohlen“ wählen (optional nur bestimmte Rollos). Im Modus „Sommer kühlen“ schließen die Rollos der Fenster, auf die die Sonne gleich scheint – standardmäßig 15 Minuten vorher –, sobald ein warmer Tag zu erwarten ist (Vorhersage-Höchstwert ab 25 °C, Raum über der Komfort-Zieltemperatur oder schon warm) und es nicht dicht bewölkt ist; sie öffnen wieder, wenn die Sonne diese Fenster verlassen hat – nicht schon, weil der Raum abgekühlt ist. Optional: nach Sonnenuntergang geschlossen lassen. Voraussetzung: Himmelsrichtung der Fenster und Rollo-Zuordnung in der Raumeinrichtung; ohne Himmelsrichtung oder ohne `sun.sun` entscheiden nur Wärme und Helligkeit.

Den Raum wählst du jeweils über seinen FreshAirIQ-Sensor „Aktion“ – einen internen Raum-Schlüssel musst du nicht kennen.

**Grundlage wählen (ab 0.26.5.1):** Beide Blueprints fragen, worauf sie reagieren sollen:

* **Hausentscheidung (wie in der Karte)** – folgt `freshairiq_room_recommendation`. Werden mehrere Räume gemeinsam gelüftet, heißt es so lange „Weiter lüften“, bis das Haus schließen soll; Ansagen kommen also nicht früher als in der Karte. Standard beim Ansage-Blueprint.
* **Raumlokal (nur dieser Raum)** – folgt `freshairiq_room_action`, also dem, was für diesen Raum allein sinnvoll wäre; reagiert früher. Standard beim Lüfter-Blueprint (bisheriges Verhalten).

Bereits importierte Blueprints aktualisiert Home Assistant nicht von selbst: Blueprint erneut importieren (gleiche URL, „überschreiben“) und danach in der Automation die Grundlage wählen.

**Nach einem Neustart (ab 0.26.5.4):** Die beiden Geräte-Blueprints („Lüfter folgt der Raum-Empfehlung“, „Lüfter nach Feuchtequelle“) gleichen das Gerät beim Start von Home Assistant einmal mit dem aktuellen Stand ab – Ereignisse melden nur Änderungen. Der Lüfter-Blueprint wartet dafür bis zu 5 Minuten auf das erste FreshAirIQ-Ergebnis und schaltet das Gerät dann passend ein oder aus; der Feuchtequellen-Blueprint startet den Lüfter, wenn beim Start schon eine Feuchtequelle läuft, und schaltet einen Lüfter, der während der Nachlaufzeit weiterlief (Home Assistant vergisst laufende Timer beim Neustart), nach der restlichen Nachlaufzeit aus – aber nur, wenn die Feuchtequelle gültig „aus“ meldet und laut FreshAirIQ erst vor weniger als Nachlaufzeit + 10 Minuten endete. Ein Lüfter ohne eine solche Quelle (z. B. von Hand eingeschaltet) bleibt unberührt; mit Quellenfilter muss die beendete Quelle bekannt sein. Dasselbe gilt nach „Automationen neu laden“. Der Ansage-Blueprint sagt beim Start nichts an.

Import: **Einstellungen → Automationen & Szenen → Blueprints → Blueprint importieren** und die Raw-URL der Datei auf GitHub einfügen.

### Automatische Steuerung ohne Blueprint (ab 0.26.5.1)

Für Rollos und Ablüfter brauchst du keinen Blueprint: unter **Einstellungen → Geräte & Dienste → FreshAirIQ → Raum bearbeiten** kann FreshAirIQ sie selbst steuern. Alles ist standardmäßig **aus**; nutze für dasselbe Gerät nicht gleichzeitig einen Blueprint.

* **Je Fenster/Tür** (Öffnungseinstellungen, dort ordnest du auch die Rollos zu): **„Rollo öffnen, wenn dieses Fenster/diese Tür geöffnet wird“** – beim Öffnen (auch Kippen) fährt das Rollo ganz hoch, beim Schließen zurück in die vorherige Position. Hat jemand das Rollo zwischendurch bewegt, bleibt es, wie es ist. Die Position wird auch über einen Neustart von Home Assistant gemerkt.
* **Durchgangstür** („Durchgang“ aktiviert): Das Rollo schließt nie, solange der Kontakt nicht „geschlossen“ meldet (auch nicht bei unbekanntem Zustand). In Räumen mit automatischer Rollo-Steuerung wird ein Schließen durch andere (Taster, Szene, Automation) gestoppt und das Rollo wieder geöffnet – Schutz davor, auf Balkon oder Terrasse ausgesperrt zu werden.
* **Je Raum, Abschnitt „Automatische Steuerung“:**
  * **„Rollos automatisch gegen die Sonne schließen“** – wie der Blueprint „Rollos gegen die Sonne“: nur im Modus „Sommer kühlen“, nur Fenster mit direkter Sonne; geöffnet wird wieder, wenn die Sonne weg ist – aber nur Rollos, die FreshAirIQ selbst geschlossen hat. Ist das Fenster gerade offen und „Rollo öffnen …“ aktiv, schließt das Rollo erst, wenn das Fenster zu ist.
  * **„Ablüfter automatisch schalten“** – *Nach Feuchtequelle* (wie der Blueprint „Lüfter nach Feuchtequelle“, mit Nachlaufzeit) oder *Nach Lüftungsempfehlung* (an, solange Lüften empfohlen wird und kein Fenster offen ist), jeweils mit Höchstlaufzeit. FreshAirIQ schaltet nur aus, was es selbst eingeschaltet hat; schaltest du den Lüfter aus, bleibt er aus, bis der Anlass vorbei ist.

### Node-RED

* **Ansagen:** Node `events: all` mit *Event Type* `freshairiq_notification`. Ansagetext: `msg.payload.event.speech`; Raum: `msg.payload.event.room_key`; Art: `msg.payload.event.type`. Damit ersetzt du deinen eigenen „Fenster schließen“-/„Lüfter an“-Flow, ohne dass Pushs aufs Handy gehen (Handy-Benachrichtigungen in FreshAirIQ einfach ausgeschaltet lassen).
* **Ereignisse:** Node `events: all` mit *Event Type* `freshairiq_room_action` (bzw. `freshairiq_house_recommendation`). Die Daten stehen in `msg.payload.event` – z. B. `msg.payload.event.message` für die Ansage, `msg.payload.event.room_key` und `msg.payload.event.action` für den Switch-Node.
* **Lüfter schalten:** Trigger auf `freshairiq_room_action` mit `action` = `ventilate` (bzw. `house_aligned_action` = `ventilate`, wenn die Hausentscheidung berücksichtigt werden soll), danach `fan.turn_on`; aus bei `close`/`okay`.
* **Zustände:** Node `events: state` auf `sensor.<raum>_aktion`; `msg.payload` ist der Code (`close`, `ventilate`, …).

---

## 4. Häufige Fragen aus der Praxis

### Zwei Kontakte an einem Fenster (unten = offen, oben = gekippt)

FreshAirIQ versteht **Drei-Zustands-Kontakte** (`closed` / `tilted` / `open`) und lernt gekippt und offen getrennt. Fasse die beiden Kontakte mit einem Template-Sensor zu einem Fensterzustand zusammen und trage **nur diesen** als Fensterkontakt des Raums ein:

```yaml
template:
  - sensor:
      - name: "Schlafzimmer Fenster"
        unique_id: schlafzimmer_fenster_zustand
        device_class: enum
        state: >
          {% set bottom = states('binary_sensor.schlafzimmer_fenster_unten') %}
          {% set top = states('binary_sensor.schlafzimmer_fenster_oben') %}
          {% if bottom not in ['on', 'off'] or top not in ['on', 'off'] %}unknown
          {% elif bottom == 'on' %}open
          {% elif top == 'on' %}tilted
          {% else %}closed{% endif %}
        availability: >
          {{ states('binary_sensor.schlafzimmer_fenster_unten') in ['on', 'off'] and states('binary_sensor.schlafzimmer_fenster_oben') in ['on', 'off'] }}
        attributes:
          options: "{{ ['closed', 'tilted', 'open'] }}"
```

Ohne YAML geht es auch über **Einstellungen → Geräte & Dienste → Helfer → Helfer erstellen → Template → Template-Sensor** (nur das Zustandstemplate einfügen); FreshAirIQ erkennt den Sensor dann spätestens beim ersten Kippen als Drei-Zustands-Kontakt. Schritt für Schritt: [README_DE.md](../README_DE.md).

Logik: Erst prüft das Template, ob beide Kontakte `on` oder `off` melden – sonst (unbekannt, nicht verfügbar, Entität fehlt) gibt es `unknown` aus und nie „geschlossen“. Dann gilt: unten offen → Fenster **offen** (beim Drehen öffnen sich beide Kontakte); nur oben offen → **gekippt**; beide zu → **geschlossen**. Die Option „Durchgangstür“ bitte für solche Helfer **nicht** aktivieren.

### Räume ohne eigenes Fenster (Flur, Gäste-WC, Waschküche, Abstellraum)

* **Mit Ablüfter (Limodor):** Raum normal anlegen, Volumen eintragen, den Lüfter unter *Optionale Geräte → Ablüfter / mechanische Lüftung* zuordnen. FreshAirIQ erkennt Lüftung über den laufenden Lüfter und lernt den mechanischen Luftwechsel getrennt.
* **Mit Türkontakt zum Flur:** Den Türkontakt als „Fenster/Tür“ eintragen und als **Referenzluft dieser Tür** die Sensoren des Raums dahinter (z. B. Flur) wählen – Referenzen werden pro Öffnung festgelegt.
* **Flur selbst:** Er hat keine eigene Außenöffnung. Ohne Türkontakte gibt es keine eigene Lüftungsempfehlung; seine Feuchte zählt aber zur Wasserbilanz des Hauses, und FreshAirIQ kann passive Mitlüftung anzeigen, wenn benachbarte Räume gelüftet werden (nur Anzeige, ohne Einfluss auf die Bilanz). Gibt es Türkontakte zu den Zimmern, bekommt jede Tür als Referenz die Sensoren des jeweiligen Zimmers. Sind mehrere offen, rechnet FreshAirIQ vorsichtig mit der feuchtesten Quelle.
* **Abstellraum mit Gefrierschrank:** Wenn er nur zur Beobachtung dienen soll: *In Berechnungen einbeziehen* ausschalten (Raum bleibt sichtbar, beeinflusst aber nichts).

### Schimmelwarnung während des Duschens

Ab 0.26.4.6 sendet FreshAirIQ keine Schimmel-Push-Nachricht mehr, solange im Raum etwas gegen die Feuchte arbeitet: Fenster offen, Ablüfter an, Dusche oder deren Erholungsphase erkannt (dafür im Raum die Feuchtequelle „Dusche“ angeben). Bleibt die Oberflächenfeuchte danach hoch, kommt die Warnung – dann ist Handeln wirklich nötig.

## Empfehlung passend zur Hausentscheidung (ab 0.26.4.7)

Der Sensor **Aktion** eines Raums beschreibt, was physikalisch für diesen Raum allein sinnvoll wäre. Der zusätzliche Sensor **Empfehlung** (`sensor.<raum>_empfehlung`) berücksichtigt die Entscheidung für das ganze Haus: Wartet das Haus bewusst (besseres Lüftungsfenster später, Pollen/Feinstaub, Nachtstrategie), zeigt er `ventilate_later` („Lüften möglich · noch warten“) statt `ventilate`. Toleriert das Haus eine lange, thermisch stabile Öffnung („Daueröffnung wird beobachtet“), zeigt er für diese Räume `monitor_open` statt `close`. Für Ansagen und Lüfter-Automationen ist meist dieser Sensor die bessere Wahl. Im Ereignis `freshairiq_room_action` steht derselbe Wert im Feld `house_aligned_action`; ändert sich nur dieser Wert, feuert `freshairiq_room_recommendation`.
