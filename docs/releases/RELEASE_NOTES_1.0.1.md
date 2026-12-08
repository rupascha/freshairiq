# FreshAirIQ 1.0.1

*Deutsche Fassung weiter unten.*

Two community requests and a clearer support window. The dashboard and the house map show when the automation lock is
active and which entities hold it. The room action sensor names the entities whose history belongs to the room values,
for third-party cards. Downloading the diagnostics file and sending diagnostics to support are separate steps in both
support windows, and the house map shows a running moisture source, dehumidifier or exhaust fan right in the room. No
change to entity IDs, services, events, card options, forecasts or learning. Updating from 1.0.0 keeps your
configuration, learned values, statistics, ventilation history and settings.

## Automation lock on the start view (harryp)
- While the automation lock is active, the start view of the dashboard (classic and IQ) and the status bar of the house
  map show "Automation lock active" with a lock symbol and the names of the entities holding it (their entity IDs when
  they have no name). With several sources only the active ones are named.
- The hint follows the lock at once, also while no airing runs, and disappears when the lock is off, unavailable or
  missing. Only the lock of the card's own FreshAirIQ entry counts.

## Entity IDs for third-party cards (Osorkon)
- The room payload of the room action sensor (`freshairiq_room_payload`) gains `temperature_entity_id` and
  `absolute_humidity_entity_id`. All other fields and states are unchanged.
- `temperature_entity_id` is the room's temperature sensor when exactly one is configured and exists; with several
  sensors (the room value is aggregated) or none it is `null`, so a card never opens one sensor's history for the
  aggregated temperature.
- `absolute_humidity_entity_id` is the room's own absolute humidity entity, found in the entity registry – also after you
  renamed it; `null` while it is disabled or missing. Both IDs stay in this local entity; nothing is sent anywhere.

## Support: download and sending are separate
- Both support windows (dashboard card and house map) have the same sections in the same order: first "Download
  diagnostics file" – works without a description and the file is not sent to support – then "Send diagnostic data to
  support" with the required problem description (10 to 4,000 characters) and the privacy note, then feedback.
- Above the forms: FreshAirIQ support reviews your report personally and cannot reply through this window; for a
  question or an answer write to support@freshairiq.com (a mail link).
- The download also works with an empty description, during the 60-minute sending lock and when the diagnostics server
  cannot be reached. Support ID, cooldown, success and error messages are unchanged.

## House map: what runs in a room
- A detected moisture source, a running dehumidifier and a running exhaust fan each show their symbol in their room –
  all three at once if needed; the dehumidifier has a new, square symbol. A symbol disappears with the next update once
  the device stops.
- The symbols keep clear of names, readings, doors and windows and stay inside the room, also in small and L-shaped
  rooms (smaller there if needed); taps go through to the room.
- Active symbols pulse gently. With "reduce motion" or the card's animation switched off they stay still and visible.

## Phone notifications replace each other (GitHub #36)
- With the Home Assistant Companion app (`notify.mobile_app_*`), a newer "ventilate", "cool" or "close" message for a
  room – and its reminder – replaces the previous one on the phone instead of piling up. Other rooms, the house
  recommendation and other FreshAirIQ installations keep their own notification; warnings and status messages are
  never replaced. Other notify services, notify entities and groups receive the same message as before.

# FreshAirIQ 1.0.1 – Deutsch

Zwei Wünsche aus der Community und ein klareres Support-Fenster. Dashboard und Hauskarte zeigen, wann die
Automationssperre aktiv ist und welche Entitäten sie auslösen. Der Aktionssensor eines Raums nennt die Entitäten, deren
Verlauf zu den Raumwerten gehört – für Karten anderer Anbieter. Diagnosedatei herunterladen und Diagnosedaten an den
Support senden sind in beiden Support-Fenstern getrennte Schritte, und die Hauskarte zeigt eine aktive Feuchtequelle,
einen laufenden Entfeuchter oder Ablüfter direkt im Raum. Keine Änderung an Entity-IDs, Diensten, Ereignissen,
Kartenoptionen, Prognosen oder Lernen. Beim Update von 1.0.0 bleiben Konfiguration, Lernwerte, Statistiken,
Lüftungsverlauf und Einstellungen erhalten.

## Automationssperre auf der Startansicht (harryp)
- Solange die Automationssperre aktiv ist, zeigen die Startansicht des Dashboards (Klassisch und IQ) und die
  Statusleiste der Hauskarte „Automationssperre aktiv“ mit Schloss-Symbol und den Namen der auslösenden Entitäten (ohne
  Namen ihre Entity-IDs). Bei mehreren Quellen werden nur die aktiven genannt.
- Der Hinweis folgt der Sperre sofort, auch wenn gerade keine Lüftung läuft, und verschwindet, wenn die Sperre aus,
  nicht verfügbar oder nicht vorhanden ist. Es zählt nur die Sperre des eigenen FreshAirIQ-Eintrags der Karte.

## Entity-IDs für Karten anderer Anbieter (Osorkon)
- Die Raumdaten des Aktionssensors (`freshairiq_room_payload`) enthalten zusätzlich `temperature_entity_id` und
  `absolute_humidity_entity_id`. Alle anderen Felder und Zustände bleiben unverändert.
- `temperature_entity_id` ist der Temperatursensor des Raums, wenn genau einer eingerichtet ist und existiert; bei
  mehreren Sensoren (der Raumwert ist zusammengefasst) oder keinem ist es `null` – eine Karte öffnet so nie den Verlauf
  eines einzelnen Sensors für die zusammengefasste Temperatur.
- `absolute_humidity_entity_id` ist die eigene Entität für die absolute Feuchte des Raums, gefunden über die
  Entitätsregistrierung – auch nach einer Umbenennung; `null`, solange sie deaktiviert ist oder fehlt. Beide IDs bleiben
  in dieser lokalen Entität; nichts wird irgendwohin gesendet.

## Support: Herunterladen und Senden sind getrennt
- Beide Support-Fenster (Dashboard-Karte und Hauskarte) haben dieselben Abschnitte in derselben Reihenfolge: zuerst
  „Diagnosedatei herunterladen“ – geht ohne Beschreibung, die Datei wird nicht an den Support gesendet – dann
  „Diagnosedaten an den Support senden“ mit der erforderlichen Fehlerbeschreibung (10 bis 4.000 Zeichen) und dem
  Datenschutzhinweis, danach Feedback.
- Über den Formularen: Der FreshAirIQ-Support prüft deine Meldung persönlich und kann über dieses Fenster nicht
  antworten; für Fragen oder eine Antwort schreib an support@freshairiq.com (als Mail-Link).
- Das Herunterladen geht auch mit leerem Feld, während der 60-Minuten-Versandsperre und wenn der Diagnoseserver nicht
  erreichbar ist. Support-ID, Sperre, Erfolgs- und Fehlermeldungen bleiben, wie sie sind.

## Hauskarte: was in einem Raum läuft
- Eine erkannte Feuchtequelle, ein laufender Entfeuchter und ein laufender Ablüfter zeigen je ihr Symbol im eigenen Raum
  – bei Bedarf alle drei gleichzeitig; der Entfeuchter hat ein neues, eckiges Symbol. Hört ein Gerät auf, verschwindet
  sein Symbol mit der nächsten Aktualisierung.
- Die Symbole halten Namen, Messwerte, Türen und Fenster frei und bleiben im Raum, auch in kleinen und L-förmigen Räumen
  (dort bei Bedarf kleiner); ein Tippen erreicht weiterhin den Raum.
- Aktive Symbole pulsieren dezent. Mit „Bewegung reduzieren“ oder ausgeschalteter Kartenanimation bleiben sie ruhig und
  sichtbar.

## Handy-Mitteilungen ersetzen sich (GitHub #36)
- Mit der Home-Assistant-Companion-App (`notify.mobile_app_*`) ersetzt eine neuere Mitteilung „Lüften“, „Kühlen“ oder
  „Schließen“ für einen Raum – und ihre Erinnerung – die vorherige auf dem Handy, statt sich zu stapeln. Andere Räume,
  die Hausempfehlung und andere FreshAirIQ-Installationen behalten ihre eigene Mitteilung; Warnungen und
  Statusmeldungen werden nie ersetzt. Andere Benachrichtigungsdienste, Notify-Entitäten und Gruppen erhalten die
  Mitteilung wie bisher.
