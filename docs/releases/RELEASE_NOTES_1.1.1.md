# FreshAirIQ 1.1.1

*Deutsche Fassung weiter unten.*

**FreshAirIQ is now in the HACS default list** (since 11 December 2026). Search for FreshAirIQ in HACS or – from Home
Assistant 2026.11 – in the Marketplace and install it; adding a custom repository is no longer necessary. Existing
installations need neither a new installation nor a new setup.

A maintenance release. Every setting, stored value, entity ID, service, YAML option, card option and ventilation rule
stays as it was. Updating from 1.1.0 keeps your configuration, learned values, statistics and ventilation history.

## Live values arrive again after a restart
- The dashboard card and the house map renew their live connection themselves when Home Assistant is reachable again.
  After a restart in which the browser reconnected before FreshAirIQ was ready, both cards could stay on their last
  values until the page was reloaded – for example the house map readings until the next morning.
- A short connection loss no longer leaves an extra waiting time of 30 seconds behind.
- When Home Assistant hands the dashboard card a new connection, the card moves its live values over to it at once and
  no longer keeps listening to the old one.
- While a room sensor is briefly unavailable during airing, the house balance keeps the measured amount of that room
  instead of showing 0 ml.

## Windows stay open
- The house map no longer closes an open room window or the menu when another floor gets a new action; it switches
  the floor after you close the window.
- The house map menu no longer lists "Removable moisture" a second time; the moisture button at the top left of the plan
  opens the same window as before.
- If a live update of the dashboard card fails, the open window stays where it was and shows the error code. If a
  window cannot be shown at all, "Try again" opens it again.

## Covers: your change counts
- If you move a cover yourself while its window is open – by app, automation, voice assistant or the button on the
  wall – FreshAirIQ no longer moves it back when the window closes, and sun protection does not close it right away.
  This also applies when you only press "open" on a cover that is already open. The next time the window opens,
  everything works as usual. Lock-out protection for doors is unchanged.

## Diagnostics: nothing recorded gets lost
Only if you take part in the automatic diagnostics.
- If the Diagnostics Hub cannot be reached, FreshAirIQ still tries three times per regular send. Afterwards the
  recorded data is no longer given up: the next regular send delivers it. Your daily or weekly choice stays.
- Larger backlogs (for example after a week without connection) are sent in several smaller packages, oldest first,
  each at a time the hub assigns. Recordings that share a timestamp or were written later with an older time are no
  longer skipped.
- Switching the automatic diagnostics off pauses them completely, also if no send ever succeeded: data recorded
  meanwhile is never sent automatically later, not even as a count or statistic.
- The local diagnostics history may now use up to 200 MB (was 100 MB) and keeps 30 days; when space runs out, data the
  hub already has goes first and recorded ventilations last.
- A short sensor outage right after a restart no longer counts as a sensor error in the diagnostics.

## Smaller changes
- The room settings menu has a fixed title again ("Room settings"); the room name is shown below it. Some Home
  Assistant versions showed a missing translation there.
- For your own cards: the room action sensor lists the configured external sensors of the room by type
  (`freshairiq_room_payload.external_sensor_entity_ids`). This attribute is not written to the recorder and is not part
  of the diagnostics.

# FreshAirIQ 1.1.1 – Deutsch

**FreshAirIQ steht jetzt in der HACS-Standardliste** (seit dem 11. Dezember 2026). In HACS oder – ab Home Assistant
2026.11 – im Marketplace nach FreshAirIQ suchen und installieren; ein benutzerdefiniertes Repository ist nicht mehr
nötig. Bestehende Installationen brauchen weder eine Neuinstallation noch eine neue Einrichtung.

Ein Wartungsupdate. Alle Einstellungen, gespeicherten Werte, Entity-IDs, Dienste, YAML-Optionen, Kartenoptionen und
Lüftungsregeln bleiben unverändert. Beim Update von 1.1.0 bleiben Konfiguration, gelernte Werte, Statistiken und
Lüftungsverlauf erhalten.

## Live-Werte kommen nach einem Neustart wieder an
- Dashboard-Karte und Hauskarte erneuern ihre Live-Verbindung selbst, sobald Home Assistant wieder erreichbar ist. Nach
  einem Neustart, bei dem sich der Browser verband, bevor FreshAirIQ bereit war, konnten beide Karten bis zum Neuladen
  der Seite auf ihren letzten Werten stehen bleiben – etwa die Messwerte der Hauskarte bis zum nächsten Morgen.
- Eine kurze Verbindungsunterbrechung hinterlässt keine zusätzliche Wartezeit von 30 Sekunden mehr.
- Übergibt Home Assistant der Dashboard-Karte eine neue Verbindung, wechseln ihre Live-Werte sofort dorthin; die alte
  Verbindung wird nicht mehr weiter abgehört.
- Fällt während des Lüftens ein Raumsensor kurz aus, behält die Hausbilanz die gemessene Menge dieses Raums, statt 0 ml
  anzuzeigen.

## Fenster bleiben offen
- Die Hauskarte schließt ein geöffnetes Raumfenster oder das Menü nicht mehr, wenn eine andere Etage eine neue Aktion
  bekommt; sie wechselt die Etage, nachdem du das Fenster geschlossen hast.
- Das Menü der Hauskarte führt „Entfernbare Feuchtigkeit“ nicht mehr doppelt; der Feuchte-Button oben links auf dem
  Plan öffnet dasselbe Fenster wie bisher.
- Schlägt eine Live-Aktualisierung der Dashboard-Karte fehl, bleibt das geöffnete Fenster stehen und zeigt den
  Fehlercode. Lässt sich ein Fenster gar nicht anzeigen, öffnet „Erneut versuchen“ es wieder.

## Rollläden: deine Änderung zählt
- Bewegst du einen Rollladen bei offenem Fenster selbst – per App, Automation, Sprachassistent oder Wandtaster –, fährt
  FreshAirIQ ihn beim Schließen des Fensters nicht mehr zurück, und der Sonnenschutz schließt ihn nicht sofort. Das
  gilt auch, wenn du bei einem bereits offenen Rollladen nur „Öffnen“ drückst. Beim nächsten Öffnen des Fensters läuft
  alles wie gewohnt. Der Aussperrschutz an Türen bleibt unverändert.

## Diagnose: nichts Aufgezeichnetes geht verloren
Nur wenn du an der automatischen Diagnose teilnimmst.
- Ist der Diagnostics Hub nicht erreichbar, versucht FreshAirIQ es je regulärem Versand weiterhin dreimal. Danach
  werden die aufgezeichneten Daten nicht mehr aufgegeben: Der nächste reguläre Versand liefert sie nach. Deine Wahl
  „Täglich“ oder „Wöchentlich“ bleibt.
- Größere Rückstände (etwa nach einer Woche ohne Verbindung) gehen in mehreren kleineren Paketen hinaus, die ältesten
  zuerst, jeweils zu einem vom Hub zugeteilten Zeitpunkt. Aufzeichnungen mit gleichem Zeitstempel oder nachträglich mit
  älterer Zeit geschriebene werden nicht mehr übersprungen.
- Schaltest du die automatische Diagnose aus, pausiert sie vollständig, auch wenn noch nie ein Versand gelungen ist:
  In dieser Zeit aufgezeichnete Daten werden auch später nie automatisch gesendet, auch nicht als Anzahl oder Statistik.
- Der lokale Diagnoseverlauf darf jetzt bis zu 200 MB belegen (bisher 100 MB) und hält 30 Tage; wird der Platz knapp,
  gehen zuerst Daten, die der Hub schon hat, und zuletzt aufgezeichnete Lüftungen.
- Ein kurzer Sensorausfall direkt nach einem Neustart zählt in der Diagnose nicht mehr als Sensorfehler.

## Kleinere Änderungen
- Das Menü der Raumeinstellungen hat wieder einen festen Titel („Raumeinstellungen“); der Raumname steht darunter.
  Einige Home-Assistant-Versionen zeigten dort eine fehlende Übersetzung.
- Für eigene Karten: Der Aktionssensor eines Raums nennt die konfigurierten externen Sensoren nach Art
  (`freshairiq_room_payload.external_sensor_entity_ids`). Das Attribut wird nicht im Recorder gespeichert und ist nicht
  Teil der Diagnose.

<!-- freshairiq-fixes
{
  "schema": 1,
  "fixes": [
    {
      "type": "improvement",
      "support_codes": [],
      "github_issues": [],
      "feedback_ids": [],
      "fingerprints": [],
      "note": "Automatic diagnostics deliver every recorded, consented record; completeness contract, measurement contract and D7 retention."
    }
  ]
}
-->
