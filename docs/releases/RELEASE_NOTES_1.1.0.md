# FreshAirIQ 1.1.0

*Deutsche Fassung weiter unten.*

Mould protection with your own surface sensors and a reorganised settings area. Every setting, stored value, entity ID,
service, YAML option, card option and ventilation rule stays as it was. Updating from 1.0.x keeps your configuration,
learned values, statistics, ventilation history and settings.

## Mould protection with surface sensors (GitHub #37)
- A room can use a surface humidity sensor (for example a template sensor) or one or more wall surface temperature
  sensors. FreshAirIQ shows the source it really used, the surface humidity and the level in the room details.
- A sensor only counts as Home Assistant's mould indicator when it really is one. A template sensor stays an external
  surface value, with or without a unique ID; the ventilation decision (for example "Do not air" at high outdoor PM2.5)
  does not change because of it.
- The overview shows the same maximum surface humidity as the room details.
- The exposure of the last 24 hours is a rolling window: minutes that fall out of it no longer count, minutes inside it
  all count. A wall sensor sample counts once per real report of the sensor.
- History and advice use the same unrounded 75 % limit.
- Source, value and level of the mould protection appear in the diagnostic history, the local export and the support
  package – without entity IDs.

## Settings: one place for each task
- The main menu follows the order basics → dependent options → fine-tuning: Outdoor air & weather, House & residents,
  Rooms, Airing & closing, Mould protection, Air quality & cross ventilation, Devices & automations, Notifications,
  Energy & heating costs, History, learning & diagnostics, Maintenance & reset, Advanced.
- **Rooms → Edit room** opens a room with its own pages: Room data & sensors, Airing & closing, Mould protection,
  Windows & doors, Devices & automations, Ventilation goals. Each page saves only its own fields; the other pages keep
  their values. **All room settings** still opens the complete form.
- A new room only needs name, temperature, humidity and size; contacts, passive rooms and the import from Home Assistant
  stay available.
- The exhaust fan's device, control, run-on and lock are on one page. A room shows its effective minimum temperature
  with its origin, for example "16 °C · house standard" or "14 °C · room value".
- Pages name what is missing, for example an exhaust fan control without a fan or sun protection without covers.
- Rarely used parameters are under **Advanced**.
- The dashboard hints name the exact place in the settings, for example *Configure → Airing & closing → Ventilation
  threshold* or *Configure → History, learning & diagnostics → Diagnostics sharing*.

## Safer saving
- A settings page saves only what you changed on it. Two settings dialogs open at the same time no longer overwrite each
  other; if both changed the same value, the second dialog shows the current values again with a note.
- A form with a missing entry (for example the room size) keeps everything you entered.
- Restoring the default values keeps your sensors, people, notification targets, the automation lock and your diagnostics
  decision; resetting the learning keeps the measured mould history.
- A room's cover direction follows the house setting unless you choose a different one for the room.
- An exhaust fan FreshAirIQ switched on is switched off when its room is removed, unless another room still needs it.
- The floor plan editor reports a save that could not be written and keeps your drawing.
- PM2.5 and pollen sensors are now chosen under Air quality, right beside their blocks and limits.

# FreshAirIQ 1.1.0 – Deutsch

Schimmelschutz mit eigenen Oberflächensensoren und ein neu geordneter Einstellungsbereich. Alle Einstellungen,
gespeicherten Werte, Entitäts-IDs, Dienste, YAML-Optionen, Kartenoptionen und Lüftungsregeln bleiben, wie sie waren.
Das Update von 1.0.x behält Konfiguration, gelernte Werte, Statistik, Lüftungsverlauf und Einstellungen.

## Schimmelschutz mit Oberflächensensoren (GitHub #37)
- Ein Raum kann einen Sensor für die Oberflächenfeuchte (zum Beispiel einen Template-Sensor) oder einen oder mehrere
  Wand-Oberflächentemperatursensoren nutzen. FreshAirIQ zeigt in den Raumdetails die wirklich genutzte Quelle, die
  Oberflächenfeuchte und die Stufe.
- Als Schimmelindikator von Home Assistant gilt ein Sensor nur, wenn er wirklich einer ist. Ein Template-Sensor bleibt
  ein externer Oberflächenwert, mit oder ohne Unique ID; die Lüftungsentscheidung (zum Beispiel „Nicht lüften“ bei hohem
  PM2.5 draußen) ändert sich dadurch nicht.
- Die Übersicht zeigt dieselbe höchste Oberflächenfeuchte wie die Raumdetails.
- Die Belastung der letzten 24 Stunden ist ein gleitendes Fenster: Minuten, die herausfallen, zählen nicht mehr,
  Minuten darin zählen vollständig. Ein Wandsensor-Wert zählt einmal je echter Meldung des Sensors.
- Verlauf und Hinweis nutzen dieselbe ungerundete 75-%-Grenze.
- Quelle, Wert und Stufe des Schimmelschutzes stehen im Diagnoseverlauf, im lokalen Export und im Supportpaket – ohne
  Entitäts-IDs.

## Einstellungen: ein Ort je Aufgabe
- Das Hauptmenü folgt der Reihenfolge Grundlagen → abhängige Optionen → Feinabstimmung: Außenluft & Wetter, Haus &
  Bewohner, Räume, Lüften & Schließen, Schimmelschutz, Luftqualität & Querlüftung, Geräte & Automationen,
  Benachrichtigungen, Energie & Heizkosten, Verlauf, Lernen & Diagnose, Wartung & Zurücksetzen, Erweitert.
- **Räume → Raum bearbeiten** öffnet einen Raum mit eigenen Seiten: Raumdaten & Sensoren, Lüften & Schließen,
  Schimmelschutz, Fenster & Türen, Geräte & Automationen, Lüftungsziele. Jede Seite speichert nur ihre eigenen Felder;
  die anderen Seiten behalten ihre Werte. **Alle Raumeinstellungen** öffnet weiterhin das vollständige Formular.
- Ein neuer Raum braucht nur Name, Temperatur, Luftfeuchte und Größe; Kontakte, passive Räume und der Import aus Home
  Assistant bleiben möglich.
- Gerät, Steuerung, Nachlauf und Sperre des Ablüfters stehen auf einer Seite. Ein Raum zeigt seine wirksame
  Mindesttemperatur mit Herkunft, zum Beispiel „16 °C · Hausstandard“ oder „14 °C · Raumwert“.
- Seiten nennen, was fehlt, zum Beispiel eine Ablüfter-Steuerung ohne Ablüfter oder Sonnenschutz ohne Rollläden.
- Selten genutzte Parameter liegen unter **Erweitert**.
- Die Hinweise im Dashboard nennen den genauen Ort in den Einstellungen, zum Beispiel *Konfigurieren → Lüften &
  Schließen → Lüftungsschwelle* oder *Konfigurieren → Verlauf, Lernen & Diagnose → Diagnose-Freigabe*.

## Sicheres Speichern
- Eine Einstellungsseite speichert nur, was du auf ihr geändert hast. Zwei gleichzeitig geöffnete Einstellungsdialoge
  überschreiben sich nicht mehr; haben beide denselben Wert geändert, zeigt der zweite Dialog die aktuellen Werte mit einem
  Hinweis erneut.
- Ein Formular mit fehlender Angabe (zum Beispiel der Raumgröße) behält alles, was du eingegeben hast.
- „Standardwerte wiederherstellen“ behält deine Sensoren, Personen, Benachrichtigungsziele, die Automatik-Sperre und deine
  Diagnose-Entscheidung; „Lerndaten zurücksetzen“ behält den gemessenen Schimmelverlauf.
- Die Rollo-Richtung eines Raums folgt dem Hausstandard, bis du für den Raum ausdrücklich eine andere wählst.
- Ein von FreshAirIQ eingeschalteter Ablüfter wird beim Entfernen seines Raums ausgeschaltet, sofern kein anderer Raum ihn
  noch braucht.
- Der Grundriss-Editor meldet ein Speichern, das nicht geschrieben werden konnte, und behält deine Zeichnung.
- PM2.5- und Pollensensoren wählst du jetzt unter Luftqualität, direkt bei ihren Sperren und Grenzwerten.
