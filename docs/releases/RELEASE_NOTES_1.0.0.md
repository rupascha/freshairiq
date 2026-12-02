# FreshAirIQ 1.0.0

*Deutsche Fassung weiter unten.*

The first stable release, after 0.26.7.2. A CO₂ airing whose CO₂ hardly falls any more now ends with "Close" (GitHub
#31), and a room that has reached its minimum airing temperature waits instead of opening for CO₂ alone. A phone that
already received a room push no longer gets it again only because the reason text changed (GitHub #33). The classic
start card lists every room that needs air, and drying laundry is recognised from a slow, steady rise in humidity.
Automatic diagnostics go out at a fixed time of day from the diagnostics server, a running dehumidifier is shown and keeps
that airing out of learning (GitHub #34), and the automation lock takes several entities. The settings explain
themselves better in German and English, and the README starts with what FreshAirIQ does. No change to entity IDs,
services, events or card options; one new, optional setting; forecasts and learning stay as they are. Updating from
0.26.7.2 keeps your configuration, learned values, statistics, ventilation history and settings.

## CO₂ airing: close when further airing hardly lowers CO₂ (#31)
- With a CO₂ release level (for example 600 ppm, warning threshold 1000 ppm) a CO₂ airing could keep saying "Keep
  ventilating" for as long as the window stayed open when CO₂ levelled off above the release level.
- Now the CO₂ readings are checked the same way as the humidity benefit: the first CO₂ report after opening is the base,
  every later real report judges the interval since the previous one, from its real length. After two consecutive
  intervals with little benefit – CO₂ neither falls faster than 20 ppm/min nor rises faster than 10 ppm/min, and the
  release level is not reached within 2 minutes – the CO₂ hold ends, after the room's minimum duration and only between
  the release level and the warning threshold.
- Example: 690 → 688 ppm keeps "Keep ventilating"; 686 ppm can give "Close" – whether the reports came 20 and 25 seconds
  apart or 2 and 7 minutes apart. The same value reported three times can confirm a plateau.
- A refresh without a new report and a silent sensor add nothing; a long gap alone resets nothing. A clear fall or a
  clear rise ends the series. An unavailable sensor, another sensor or a new airing start a new one.
- If the airing was only for CO₂, the room closes with the reason "Further airing hardly lowers CO₂ any more – close
  although the CO₂ target of 600 ppm is not reached yet". The CO₂ goal stays visible as not reached; CO₂ asks for air
  again only from the warning threshold. Floors and the whole home use the same close per room.
- Only an airing that CO₂ asked for is judged this way. Airing by hand at a steady 690 ppm (warning threshold 1000 ppm)
  never closes for CO₂ and never shows a missed CO₂ target.
- Protection limits, critical CO₂, mould protection, a humidity goal the air still serves, cooling, moisture sources and
  the "keep drying" strategy keep the window open. There is still no maximum airing time.

## No repeated room push while only the reason changes (#33)
- When one phone accepted a room push and another could not be reached, the first phone got the push again with every
  evaluation in which the reason text changed (for example the removable amount of water). Now the push of the same room,
  action and recommendation is one message: phones that accepted it get nothing more, only the missing one is tried
  again – within 30 minutes of the first attempt. The cooldown and new recommendations work as before. A push that was
  still open when you update from 0.26.7.2 is continued, not sent again.
- Updating directly from 0.26.7.1: a new recommendation after "Ventilate → Wait → Ventilate" reaches both phones exactly
  once, even when an older push had only reached one of them.

## Automatic diagnostics at a fixed time of day
- With your consent, the daily diagnostics no longer go out at night only: the diagnostics server assigns every
  installation its own permanent time, spread over the whole day, and FreshAirIQ sends at that time every day. The time
  is shown in your local time in the support panel; it stays the same after restarts. A day missed while Home
  Assistant was off is not caught up. Weekly diagnostics still ask for a free slot before sending.
- Existing installations switch over by themselves after the update: the old 03:00 time ends, settings and the
  installation stay, and no extra package is sent. If the server cannot be reached at first – or does not offer the
  daily times yet – FreshAirIQ sends nothing daily and asks again every hour, without a restart.
- If Home Assistant starts after today's time, today is skipped; the next send is tomorrow at the same time.
- The setting is simply called "Daily" again (it was "Daily at night"); value and frequency are unchanged.
- If the server cannot be reached, FreshAirIQ tries again after 60 minutes, at most twice, also after a restart or a
  change to or from daylight saving time. After the third failed attempt that package is dropped without any message;
  the next regular upload sends a new one. Nothing of your local history is lost.
- An upload interrupted by a restart is completed with the same package, so every record reaches the analysis once; an
  upload only counts as sent when the server confirms the whole package.
- Withdrawing the consent stops the automatic upload at once, also in the middle of a send. Sending a support package
  yourself and feedback work as before.
- Every attempt is noted before anything is sent, so a restart or a full disk can never lead to a fourth attempt or to
  a package analysed twice. If the server is busy with analyses, it gives a later slot; that is no failed attempt.
- If the answer to the last attempt is lost, FreshAirIQ asks the server whether that package arrived; a dropped package
  is never shown as sent and is not sent again later – also when every attempt failed before anything was uploaded.
- Nothing is sent before the package is safely stored; if the stored package is lost, FreshAirIQ asks the server about it
  instead of building a second one from the same records.
- If the server withdraws the daily time, FreshAirIQ books a new one first and then completes the same package.
- A temporary read error of the stored diagnostics state no longer replaces the daily time or the registration.

## CO₂ at the minimum airing temperature
- A room that has reached its minimum airing temperature, whose windows and doors are confirmed closed and that is not
  being aired, no longer asks to open only because of CO₂. It waits, and the room, floor, home and main recommendation name
  the temperature limit as the reason. No opening push is sent for it.
- CO₂ value, warning and goal stay visible. Critical CO₂, critical surface humidity, humidity and cooling keep their own
  recommendations. Open, tilted, unknown or unavailable contacts never trigger this wait, and another room that needs air
  can still be chosen.

## Drying laundry
- With the moisture source "Drying laundry" set for a room, FreshAirIQ now also recognises laundry that dries slowly: a
  steady rise of the absolute humidity over a longer time without a heat source, from the real sensor reports – also with
  battery sensors that report irregularly, with or without an inner door contact. A single jump, noise or the humidity
  that walls release after an airing are not taken for laundry. The fast detection of showers, baths and cooking stays as
  it is.
- While a moisture source is active in a room, that room's repeat cooldown does not hold back its recommendation (room,
  home and push). When the source ends, only the rest of the regular cooldown applies, counted from the real end of the
  last airing.

## Settings that explain themselves
- The minimum temperature is now called "Minimum room temperature while airing – home default" and "… – this room", and
  says how the home default, an empty room field, 0 and a room value work.
- All visible setup and option texts were checked against what the settings really do, in German and English: the
  surface factor is described the right way round, cut-off German help texts are complete, the CO₂ release level is told
  apart from the warning and critical thresholds, and planned duration, minimum duration, stabilisation and repeat
  cooldown are kept apart. Values, defaults and forms are unchanged.

## House map and room overview
- The house map follows every change of its width and height at once: the weather background, the wind and the plan keep
  one size, without side stripes and without a jump when the next data arrive – also on the wide card with the side
  column.
- During an airing the moisture tile shows the amount in the first line and the time below it ("⏱ 5 min left",
  "⏱ 88 min over target"). On narrow phones the weather tile moves below it when both do not fit side by side and returns
  when there is room again.
- "Rooms → Room overview" of the Classic card shows the floors in the order chosen under "Sort areas", also while the
  overview is open.

## Fans and diagnostics
- During the automation lock, FreshAirIQ's own fans that are switched on while the lock is active are switched off too.
- Withdrawing the diagnostics consent or switching reporting off also stops the sending of error reports kept locally;
  they are redacted like the automatic diagnostics.

## Dehumidifier (#34)
- The room views show „Entfeuchter läuft“ / "Dehumidifier running" while the room's dehumidifier runs; FreshAirIQ does
  not suggest switching it on then.
- If the dehumidifier runs during a window airing – even briefly, or already when the window opens, also before
  FreshAirIQ evaluated the room for the first time – that airing is not used for learning. It still appears in the
  display and the ventilation log; the next airing without it learns as usual. A humidifier that stays on and only
  starts drying for a moment counts as well.

## Several outdoor temperature sensors
- Setup and configuration accept several outdoor temperature sensors; FreshAirIQ uses their mean (each converted to °C
  first). If one fails, the others are used; if all fail, the weather entity as before (value and time). A single sensor
  chosen before stays as it is. Repair notices list every chosen sensor.

## Rooms imported from Home Assistant (#35)
- An imported room starts with "Include in FreshAirIQ calculations" off. The import dialog now says so: the room stays
  visible, but its FreshAirIQ room sensors show "Unavailable" until you turn the switch on – now or later under "Edit
  room". Your Home Assistant sensors keep working.

## Clearer messages
- Cooling messages no longer speak of "summer cooling" and say whether moisture comes in or goes out, with its sign.
- Window instructions read "Bad: Fenster öffnen" instead of technical contact names such as "… Opening state".
- The mould tile names what its percentage is: surface humidity (estimated or from the mould indicator) next to the room
  air humidity, with the risk level apart.

## Dashboard and feedback
- The house map in automatic mode opens on the floor where something needs to be done.
- The room charts follow the real measurement times and show dates.
- The IQ design (Freshy) lists the same rooms as the classic view, including further rooms that should wait.
- The feedback ID can be copied with one tap; an unsent feedback text survives a reload of the page.
- Back from a room returns the room list to exactly the same place, also after a longer tap on the room.

## Automation lock with several entities (simon42 #343)
- „Benachrichtigungen & Energie → Automationssperre“ now takes several entities (input_boolean, switch, binary_sensor,
  timer, schedule). A single entity chosen before is kept and preselected; an empty selection removes the lock.
- The lock is active while at least one entity is on, true, active or paused; a missing, unknown or unavailable entity
  does not lock. Fans and covers react the same way as before, only FreshAirIQ's own fans are switched off.
- The status entity "Automationssperre" is switched on with the first chosen entity and follows a changed choice at
  once. With several entities it also lists which of them are active.
- New: „Lüftungsmeldungen ebenfalls pausieren“ (off by default). While the lock is active, the usual ventilation
  messages for rooms, the whole home, reminders and the night strategy pause. Sensor and mould warnings, the dashboard
  and diagnostics go on. After the lock, FreshAirIQ reports only the current situation and catches nothing up.

## Dashboard and house map
- The room overview no longer jumps back when it is updated right after scrolling (iPhone, iPad).
- The house map no longer redraws on every frame when its width changes with the labels (Safari).
- The room entities no longer write a recorder entry at midnight only because the 14-day statistics moved on. Without
  the live connection the room view loads them on demand; unknown values show as "not available".
- On narrow phones (360 px) the floor name and the "Rooms" button of the house map no longer overlap.
- After updating with an automation lock chosen, its status entity is ready at the first start, without a reload.

## Security fixes from the HACS review
- Support packages and feedback can only be sent by Home Assistant administrators.
- A support package is redacted like the automatic diagnostics: no room or floor names, entity IDs or exact device
  models.
- Unusual weather states and room icons can no longer change the card's markup; valid icons are shown as before.

## Classic start card: every room that needs air
- "Rooms & goals" now also lists further rooms that should be aired ("Ventilate" or "Ventilate for cooling"), each once
  and in the room order – also while another room is already being aired and also before their goal data arrives.
- A room the house holds back shows "Could air · wait for now". Rooms that wait, have a sensor problem or are structure
  rooms are left out. The counter matches the rows, in German and English. The house decision, the combined goals, the
  forecast and cross ventilation still follow the selected rooms.

## Two contacts on one window
- The template example in the README and both automation guides first checks that both contacts report `on` or `off`.
  Otherwise – unknown, unavailable or a missing entity – it reports `unknown` instead of "closed". The YAML
  availability is limited to valid `on`/`off` values. If you use the old example, replace your state template.

## README and evidence
- The README opens with the full FreshAirIQ artwork in its language and starts with what FreshAirIQ does, a demo
  picture, a quick start for one room (indoor temperature, relative humidity, room volume or dimensions, an outdoor reference; window contacts, CO₂, actuators and automatic diagnostics
  are optional; the first recommendation shows on one of the three dashboard cards: house map, Classic or Freshy) and a
  short note on how to support the project.
- The feature list is short and starts with airing: how much moisture has already been let out, how much the room
  cools down and what reheating will probably cost (an estimate from heating type and the energy price you set). It
  names covers that open with the window, sun protection that closes covers ahead of direct sun in summer mode and the
  ventilation log export as PDF or CSV.
- The IQ2 forecast comparison is summarised with its limits (30 simulated houses, 6,054 airings; 15-minute error
  26.99 → 20.03 ml) and linked to docs/IQ2.md and tools/iq2_compare.py. The README says when release tests, manual
  checks, HACS validation and hassfest run, with links to the public runs.
- QUALITY_GATES_1.0.md: the description of when tests and the Home Assistant edge check run is corrected.

---

# FreshAirIQ 1.0.0 – Deutsch

Die erste stabile Version nach 0.26.7.2. Eine CO₂-Lüftung, bei der das CO₂ kaum noch sinkt, endet jetzt mit „Schließen“
(GitHub #31), und ein Raum an seiner Mindesttemperatur beim Lüften wartet, statt nur wegen CO₂ zu öffnen. Ein Handy, das
eine Raum-Benachrichtigung schon erhalten hat, bekommt sie nicht noch einmal, nur weil sich der Begründungstext ändert
(GitHub #33). Die klassische Startkarte nennt jeden Raum, der Luft braucht, und trocknende Wäsche wird an einem langsamen,
gleichmäßigen Feuchteanstieg erkannt. Automatische Diagnosen gehen zu einer festen Tageszeit vom Diagnoseserver aus, ein
laufender Entfeuchter wird angezeigt und hält diese Lüftung aus dem Lernen heraus (GitHub #34), und die Automationssperre
nimmt mehrere Entitäten. Die Einstellungen erklären sich auf Deutsch und Englisch besser, und die README beginnt mit dem,
was FreshAirIQ macht. Keine Änderung an Entity-IDs, Diensten, Ereignissen oder Kartenoptionen; eine neue, optionale
Einstellung; Prognosen und Lernen bleiben, wie sie sind. Beim Update von 0.26.7.2 bleiben Konfiguration, Lernwerte,
Statistiken, Lüftungsverlauf und Einstellungen erhalten.

## CO₂-Lüftung: schließen, wenn weiteres Lüften das CO₂ kaum noch senkt (#31)
- Mit einem CO₂-Freigabewert (zum Beispiel 600 ppm bei 1.000 ppm Warnschwelle) konnte eine CO₂-Lüftung „Weiterlüften“
  sagen, solange das Fenster offen blieb, wenn sich das CO₂ oberhalb des Freigabewerts einpendelte.
- Jetzt werden die CO₂-Meldungen so geprüft wie der Feuchte-Nutzen: Die erste CO₂-Meldung nach dem Öffnen ist die Basis,
  jede spätere echte Meldung bewertet den Abschnitt seit der vorigen, nach seiner echten Länge. Nach zwei aufeinander
  folgenden Abschnitten mit geringem Nutzen – das CO₂ fällt nicht schneller als 20 ppm/min, steigt nicht schneller als
  10 ppm/min, und der Freigabewert wird nicht innerhalb von 2 Minuten erreicht – endet das Halten für CO₂, nach der
  Mindestdauer des Raums und nur zwischen Freigabewert und Warnschwelle.
- Beispiel: 690 → 688 ppm bleibt bei „Weiterlüften“; 686 ppm kann „Schließen“ ergeben – egal ob die Meldungen 20 und 25
  Sekunden oder 2 und 7 Minuten auseinander lagen. Derselbe Wert dreimal gemeldet kann ein Plateau bestätigen.
- Eine Aktualisierung ohne neue Meldung und ein stummer Sensor tragen nichts bei; eine lange Pause allein setzt nichts
  zurück. Ein deutlicher Abfall oder Anstieg beendet die Reihe. Ein nicht verfügbarer Sensor, ein anderer Sensor oder
  eine neue Lüftung beginnen eine neue.
- War die Lüftung nur für CO₂, schließt der Raum mit dem Grund „Weiteres Lüften senkt CO₂ kaum noch – Schließen, obwohl
  das CO₂-Ziel von 600 ppm noch nicht erreicht ist“. Das CO₂-Ziel bleibt als nicht erreicht sichtbar; CO₂ fordert
  erst ab der Warnschwelle wieder Luft an. Etagen und das ganze Zuhause übernehmen das Schließen je Raum.
- Nur eine Lüftung, die CO₂ angefordert hat, wird so bewertet. Lüften von Hand bei gleichbleibend 690 ppm (Warnschwelle
  1.000 ppm) schließt nie wegen CO₂ und zeigt nie ein verfehltes CO₂-Ziel.
- Schutzgrenzen, kritisches CO₂, Schimmelschutz, ein Feuchteziel, dem die Luft noch hilft, Kühlung, Feuchtequellen und
  die Strategie „Weiterentfeuchten“ halten das Fenster offen. Eine maximale Lüftungsdauer gibt es weiterhin nicht.

## Keine wiederholte Raum-Benachrichtigung, wenn sich nur der Grund ändert (#33)
- Hatte ein Handy eine Raum-Benachrichtigung angenommen und ein anderes war nicht erreichbar, bekam das erste die
  Benachrichtigung bei jeder Auswertung erneut, in der sich der Begründungstext änderte (zum Beispiel die abführbare
  Wassermenge). Jetzt ist die Benachrichtigung desselben Raums, derselben Aktion und derselben Empfehlung eine
  Nachricht: Handys, die sie angenommen haben, bekommen nichts mehr, nur das fehlende wird erneut versucht – innerhalb von
  30 Minuten nach dem ersten Versuch. Sperrzeit und neue Empfehlungen funktionieren wie bisher. Eine Benachrichtigung,
  die beim Update von 0.26.7.2 noch offen war, wird fortgesetzt, nicht neu gesendet.
- Direktes Update von 0.26.7.1: Eine neue Empfehlung nach „Lüften → Warten → Lüften“ erreicht beide Handys genau einmal,
  auch wenn eine ältere Benachrichtigung nur eines von ihnen erreicht hatte.

## Automatische Diagnosen zu einer festen Tageszeit
- Mit deiner Zustimmung gehen die täglichen Diagnosen nicht mehr nur nachts hinaus: Der Diagnoseserver weist jeder
  Installation eine eigene, feste Uhrzeit über den ganzen Tag verteilt zu, und FreshAirIQ sendet jeden Tag zu dieser
  Zeit. Die Uhrzeit steht in deiner Ortszeit im Support-Bereich und bleibt nach Neustarts gleich. Ein Tag, an dem Home
  Assistant aus war, wird nicht nachgeholt. Wöchentliche Diagnosen fragen vor dem Senden weiter nach einem freien Platz.
- Bestehende Installationen stellen sich nach dem Update selbst um: Die alte Zeit 03:00 endet, Einstellungen und
  Installation bleiben, und es wird kein zusätzliches Paket gesendet. Ist der Server zunächst nicht erreichbar – oder
  bietet er die Tageszeiten noch nicht an –, sendet FreshAirIQ nichts täglich und fragt stündlich erneut, ohne Neustart.
- Startet Home Assistant nach der heutigen Uhrzeit, entfällt heute; gesendet wird morgen zur selben Zeit.
- Die Einstellung heißt wieder einfach „Täglich“ (vorher „Täglich nachts“); Wert und Häufigkeit sind unverändert.
- Ist der Server nicht erreichbar, versucht FreshAirIQ es nach 60 Minuten erneut, höchstens zweimal, auch nach einem
  Neustart oder einem Wechsel von oder zur Sommerzeit. Nach dem dritten Fehlversuch wird dieses Paket ohne Meldung
  verworfen; das nächste reguläre Senden schickt ein neues. Nichts aus deinem lokalen Verlauf geht verloren.
- Ein durch einen Neustart unterbrochenes Senden wird mit demselben Paket abgeschlossen, sodass jeder Datensatz die
  Auswertung einmal erreicht; ein Senden zählt erst als erledigt, wenn der Server das ganze Paket bestätigt.
- Wenn du die Zustimmung zurückziehst, stoppt das automatische Senden sofort, auch mitten in einem Versand. Ein
  Support-Paket selbst senden und Feedback funktionieren wie bisher.
- Jeder Versuch wird notiert, bevor etwas gesendet wird, sodass ein Neustart oder ein voller Speicher nie zu einem
  vierten Versuch oder einem doppelt ausgewerteten Paket führen kann. Ist der Server mit Auswertungen beschäftigt, gibt er
  einen späteren Platz; das ist kein Fehlversuch.
- Geht die Antwort auf den letzten Versuch verloren, fragt FreshAirIQ beim Server nach, ob das Paket angekommen ist; ein
  verworfenes Paket wird nie als gesendet angezeigt und später nicht erneut gesendet – auch wenn jeder Versuch scheiterte,
  bevor etwas hochgeladen wurde.
- Nichts wird gesendet, bevor das Paket sicher gespeichert ist; geht das gespeicherte Paket verloren, fragt FreshAirIQ
  beim Server danach, statt aus denselben Datensätzen ein zweites zu bauen.
- Zieht der Server die Tageszeit zurück, bucht FreshAirIQ zuerst eine neue und schließt dann dasselbe Paket ab.
- Ein vorübergehender Lesefehler des gespeicherten Diagnosezustands ersetzt die Tageszeit oder die Registrierung nicht
  mehr.

## CO₂ an der Mindesttemperatur beim Lüften
- Ein Raum, der seine Mindesttemperatur beim Lüften erreicht hat, dessen Fenster und Türen bestätigt geschlossen sind und
  der gerade nicht gelüftet wird, fordert nicht mehr nur wegen CO₂ zum Öffnen auf. Er wartet, und Raum, Etage, Zuhause und
  Hauptempfehlung nennen die Temperaturgrenze als Grund. Für ihn wird keine Öffnungs-Benachrichtigung gesendet.
- CO₂-Wert, Warnung und Ziel bleiben sichtbar. Kritisches CO₂, kritische Oberflächenfeuchte, Feuchte und Kühlung behalten
  ihre eigenen Empfehlungen. Offene, gekippte, unbekannte oder nicht verfügbare Kontakte lösen dieses Warten nie aus, und
  ein anderer Raum, der Luft braucht, bleibt wählbar.

## Wäsche trocknen
- Ist für einen Raum die Feuchtequelle „Wäsche trocknen“ eingestellt, erkennt FreshAirIQ jetzt auch langsam trocknende
  Wäsche: einen gleichmäßigen Anstieg der absoluten Feuchte über längere Zeit ohne Wärmequelle, aus den echten
  Sensormeldungen – auch mit Batteriesensoren, die unregelmäßig melden, mit oder ohne Innentürkontakt. Ein einzelner
  Sprung, Rauschen oder die Feuchte, die Wände nach einer Lüftung abgeben, gelten nicht als Wäsche. Die schnelle Erkennung
  von Dusche, Badewanne und Kochen bleibt, wie sie ist.
- Solange in einem Raum eine Feuchtequelle aktiv ist, hält die Wiederholungssperre dieses Raums seine Empfehlung nicht
  zurück (Raum, Zuhause und Benachrichtigung). Endet die Quelle, gilt nur noch der Rest der regulären Sperre, gerechnet ab
  dem tatsächlichen Ende der letzten Lüftung.

## Einstellungen, die sich selbst erklären
- Die Mindesttemperatur heißt jetzt „Mindesttemperatur beim Lüften – Hausstandard“ und „… – dieser Raum“ und erklärt,
  wie Hausstandard, leeres Raumfeld, 0 und ein Raumwert wirken.
- Alle sichtbaren Einrichtungs- und Optionstexte wurden auf Deutsch und Englisch mit dem verglichen, was die
  Einstellungen wirklich tun: Der Oberflächenfaktor ist richtig herum beschrieben, abgeschnittene deutsche Hilfetexte sind
  vollständig, der CO₂-Freigabewert ist klar von Warn- und kritischer Schwelle getrennt, und geplante Dauer, Mindestdauer,
  Stabilisierung und Wiederholungssperre sind auseinandergehalten. Werte, Vorgaben und Formulare sind unverändert.

## Hauskarte und Raumübersicht
- Die Hauskarte folgt jeder Änderung ihrer Breite und Höhe sofort: Wetterhintergrund, Wind und Grundriss behalten eine
  Größe, ohne seitliche Streifen und ohne Sprung beim nächsten Datenpaket – auch auf der breiten Karte mit Seitenspalte.
- Während einer Lüftung zeigt die Feuchtekachel die Menge in der ersten Zeile und die Zeit darunter („⏱ noch 5 Min.“,
  „⏱ 88 Min. über Ziel“). Auf schmalen Handys rückt die Wetterkachel darunter, wenn beide nicht nebeneinander passen, und
  wieder daneben, sobald Platz ist.
- „Räume → Raumübersicht“ der Classic-Karte zeigt die Etagen in der unter „Bereiche sortieren“ gewählten Reihenfolge,
  auch während die Übersicht offen ist.

## Lüfter und Diagnosen
- Während der Automationssperre werden FreshAirIQs eigene Lüfter, die bei aktiver Sperre eingeschaltet werden, ebenfalls
  ausgeschaltet.
- Wer die Diagnose-Zustimmung zurückzieht oder das Senden abschaltet, stoppt damit auch das Senden lokal aufbewahrter
  Fehlerberichte; sie werden wie die automatischen Diagnosen anonymisiert.

## Entfeuchter (#34)
- Die Raumansichten zeigen „Entfeuchter läuft“, solange der Entfeuchter des Raums läuft; FreshAirIQ schlägt dann nicht
  vor, ihn einzuschalten.
- Läuft der Entfeuchter während einer Fensterlüftung – auch kurz, oder schon beim Öffnen, auch bevor FreshAirIQ den Raum
  zum ersten Mal ausgewertet hat –, wird diese Lüftung nicht zum Lernen verwendet. Sie erscheint weiter in der Anzeige und
  im Lüftungsprotokoll; die nächste Lüftung ohne Entfeuchter lernt wie gewohnt. Ein Luftbefeuchter, der eingeschaltet
  bleibt und nur kurz zu entfeuchten beginnt, zählt ebenfalls.

## Mehrere Außentemperatursensoren
- Einrichtung und Konfiguration nehmen mehrere Außentemperatursensoren an; FreshAirIQ verwendet ihren Mittelwert (jeder
  zuerst in °C umgerechnet). Fällt einer aus, werden die anderen verwendet; fallen alle aus, wie bisher die
  Wetter-Entität (Wert und Zeit). Ein vorher gewählter einzelner Sensor bleibt, wie er ist. Reparaturhinweise nennen jeden
  gewählten Sensor.

## Aus Home Assistant importierte Räume (#35)
- Ein importierter Raum beginnt mit ausgeschaltetem „In Berechnungen einbeziehen“. Der Importdialog sagt das jetzt: Der
  Raum bleibt sichtbar, aber seine FreshAirIQ-Raumsensoren zeigen „Nicht verfügbar“, bis du den Schalter einschaltest –
  jetzt oder später unter „Raum bearbeiten“. Deine Home-Assistant-Sensoren arbeiten weiter.

## Klarere Meldungen
- Kühlmeldungen sprechen nicht mehr von „Sommerkühlung“ und sagen mit Vorzeichen, ob Feuchte herein- oder hinausgeht.
- Fensteranweisungen lauten „Bad: Fenster öffnen“ statt technischer Kontaktnamen wie „… Opening state“.
- Die Schimmelkachel nennt, was ihr Prozentwert ist: Oberflächenfeuchte (geschätzt oder vom Schimmelindikator) neben der
  Raumluftfeuchte, die Risikostufe getrennt davon.

## Dashboard und Feedback
- Die Hauskarte öffnet im Automatikmodus auf der Etage, auf der etwas zu tun ist.
- Die Raumdiagramme folgen den echten Messzeiten und zeigen Datumsangaben.
- Das IQ-Design (Freshy) nennt dieselben Räume wie die klassische Ansicht, einschließlich weiterer Räume, die warten
  sollen.
- Die Feedback-ID lässt sich mit einem Tipp kopieren; ein nicht gesendeter Feedbacktext übersteht ein Neuladen der Seite.
- „Zurück“ aus einem Raum führt die Raumliste genau an dieselbe Stelle, auch nach längerem Tippen auf den Raum.

## Automationssperre mit mehreren Entitäten (simon42 #343)
- „Benachrichtigungen & Energie → Automationssperre“ nimmt jetzt mehrere Entitäten (input_boolean, switch,
  binary_sensor, timer, schedule). Eine vorher gewählte einzelne Entität bleibt erhalten und vorausgewählt; eine leere
  Auswahl entfernt die Sperre.
- Die Sperre ist aktiv, solange mindestens eine Entität an, wahr, aktiv oder pausiert ist; eine fehlende, unbekannte oder
  nicht verfügbare Entität sperrt nicht. Lüfter und Beschattungen reagieren wie bisher, nur FreshAirIQs eigene Lüfter
  werden ausgeschaltet.
- Die Statusentität „Automationssperre“ wird mit der ersten gewählten Entität eingeschaltet und folgt einer geänderten
  Auswahl sofort. Bei mehreren Entitäten nennt sie auch, welche davon aktiv sind.
- Neu: „Lüftungsmeldungen ebenfalls pausieren“ (standardmäßig aus). Während die Sperre aktiv ist, pausieren die üblichen
  Lüftungsmeldungen für Räume, das ganze Zuhause, Erinnerungen und die Nachtstrategie. Sensor- und Schimmelwarnungen, das
  Dashboard und die Diagnosen laufen weiter. Nach der Sperre meldet FreshAirIQ nur die aktuelle Lage und holt nichts
  nach.

## Dashboard und Hauskarte
- Die Raumübersicht springt nicht mehr zurück, wenn sie direkt nach dem Scrollen aktualisiert wird (iPhone, iPad).
- Die Hauskarte zeichnet nicht mehr in jedem Bild neu, wenn sich ihre Breite mit den Beschriftungen ändert (Safari).
- Die Raum-Entitäten schreiben um Mitternacht keinen Recorder-Eintrag mehr, nur weil die 14-Tage-Statistik
  weitergerückt ist. Ohne Live-Verbindung lädt die Raumansicht sie bei Bedarf; unbekannte Werte erscheinen als „nicht
  verfügbar“.
- Auf schmalen Handys (360 px) überlappen sich Etagenname und „Räume“-Schaltfläche der Hauskarte nicht mehr.
- Nach einem Update mit gewählter Automationssperre ist ihre Statusentität beim ersten Start bereit, ohne Neuladen.

## Sicherheitskorrekturen aus der HACS-Prüfung
- Support-Pakete und Feedback können nur noch Home-Assistant-Administratoren senden.
- Ein Support-Paket wird wie die automatischen Diagnosen anonymisiert: keine Raum- oder Etagennamen, Entity-IDs oder
  genauen Gerätemodelle.
- Ungewöhnliche Wetterzustände und Raumsymbole können das Markup der Karte nicht mehr verändern; gültige Symbole werden
  wie bisher angezeigt.

## Klassische Startkarte: jeder Raum, der Luft braucht
- „Räume & Ziele“ nennt jetzt auch weitere Räume, die gelüftet werden sollten („Lüften“ oder „Zum Kühlen lüften“), jeden
  einmal und in der Raumreihenfolge – auch während schon ein anderer Raum gelüftet wird und auch bevor ihre Zieldaten
  eintreffen.
- Ein Raum, den das Haus zurückhält, zeigt „Lüften möglich · noch warten“. Räume, die warten, ein Sensorproblem haben oder
  Strukturräume sind, bleiben weg. Der Zähler passt zu den Zeilen, auf Deutsch und Englisch. Hausentscheidung,
  gemeinsame Ziele, Prognose und Querlüftung folgen weiter den ausgewählten Räumen.

## Zwei Kontakte an einem Fenster
- Das Template-Beispiel in der README und in beiden Automationsanleitungen prüft zuerst, ob beide Kontakte `on` oder
  `off` melden. Andernfalls – unbekannt, nicht verfügbar oder eine fehlende Entität – meldet es `unknown` statt
  „geschlossen“. Die YAML-Verfügbarkeit ist auf gültige `on`/`off`-Werte begrenzt. Wenn du das alte Beispiel verwendest,
  ersetze dein State-Template.

## README und Belege
- Die README beginnt mit der vollständigen FreshAirIQ-Grafik in ihrer Sprache und mit dem, was FreshAirIQ macht, einem
  Demobild, einem Schnellstart für einen Raum (Innentemperatur, relative Luftfeuchte, Raumvolumen oder -maße, eine
  Außenreferenz; Fensterkontakte, CO₂, Aktoren und automatische Diagnosen sind optional; die erste Empfehlung erscheint
  auf einer der drei Dashboard-Karten: Hauskarte, Classic oder Freshy) und einem kurzen Hinweis, wie man das Projekt
  unterstützen kann.
- Die Funktionsliste ist kurz und beginnt mit dem Lüften: wie viel Feuchte schon hinausgelassen wurde, wie stark der Raum
  abkühlt und was das Nachheizen voraussichtlich kostet (eine Schätzung aus Heizungsart und dem eingestellten
  Energiepreis). Sie nennt Beschattungen, die mit dem Fenster öffnen, Sonnenschutz, der im Sommermodus vor direkter Sonne
  schließt, und den Export des Lüftungsprotokolls als PDF oder CSV.
- Der IQ2-Prognosevergleich ist mit seinen Grenzen zusammengefasst (30 simulierte Häuser, 6.054 Lüftungen;
  15-Minuten-Fehler 26,99 → 20,03 ml) und mit docs/IQ2.md und tools/iq2_compare.py verlinkt. Die README sagt, wann
  Release-Tests, manuelle Prüfungen, HACS-Validierung und hassfest laufen, mit Links zu den öffentlichen Läufen.
- QUALITY_GATES_1.0.md: Die Beschreibung, wann Tests und die Home-Assistant-Vorabprüfung laufen, ist korrigiert.
