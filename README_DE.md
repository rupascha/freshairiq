<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/freshairiq-branding-official.png" alt="FreshAirIQ-Logo" width="200">
</p>

# FreshAirIQ

[English](https://github.com/rupascha/freshairiq/blob/main/README.md) · **Deutsch**

FreshAirIQ zeigt dir in Home Assistant, wann und wo sich Lüften lohnt und was es bringt – für einzelne Räume, eine Etage oder das ganze Zuhause. Während ein Fenster offen ist, siehst du, wie viel Feuchtigkeit schon hinaus ist, und FreshAirIQ sagt dir, wann das Fenster wieder zu kann.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_marketplace_de.png" alt="FreshAirIQ-Hauskarte während einer Lüftung: Wohnen und Küche „Weiterlüften“, bisher etwa 186 ml entfernt, noch 7 Minuten; der geschätzte Luftweg führt durch das Wohnzimmerfenster hinein, durch die Küchentür und aus dem Küchenfenster hinaus (Demo-Daten)" width="680">
</p>
<p align="center"><sub>Die Hauskarte dieser Version mit Demo-Daten. Der Luftweg ist eine Schätzung aus Wind, Fassade und Fensterzustand – keine Messung.</sub></p>

Ich entwickle FreshAirIQ in meiner Freizeit und stelle es kostenlos zur Verfügung. Wenn dir FreshAirIQ im Alltag hilft und du meine Arbeit unterstützen möchtest, freue ich mich über einen Kaffee.

<p align="center">
  <a href="https://buymeacoffee.com/freshairiq"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/buy_me_a_coffee.png" alt="Spendiere mir einen Kaffee (Buy me a coffee)" width="220"></a> <a href="https://www.paypal.com/ncp/payment/UZ6EQYATFRB2G"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/paypal.png" alt="Mit PayPal unterstützen" width="220"></a>
</p>

**Inhalt:** [Schnellstart](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#schnellstart-ein-raum) · [Drei Dashboard-Karten](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#drei-dashboard-karten) · [Funktionen](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#funktionen) · [Voraussetzungen](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#voraussetzungen) · [Installation](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#installation-mit-hacs-und-dem-marketplace) · [Fensterkontakte](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#fensterkontakte-2-zustand-3-zustand--oder-zwei-kontakte-an-einem-fenster) · [Diagnose & Datenschutz](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#diagnose--datenschutz) · [Projektstatus](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#projektstatus)

## Schnellstart: ein Raum

1. **Installieren:** FreshAirIQ steht in der HACS-Standardliste – im Marketplace (Home Assistant 2026.11 oder neuer) oder in HACS (ältere Versionen) nach **FreshAirIQ** suchen, herunterladen und Home Assistant neu starten. Abkürzung: [FreshAirIQ in deinem Home Assistant öffnen](https://my.home-assistant.io/redirect/hacs_repository/?owner=rupascha&repository=freshairiq&category=integration). Andere Wege: [Installation](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#installation-mit-hacs-und-dem-marketplace).
2. **Einen Raum einrichten:** **Einstellungen → Geräte & Dienste → Integration hinzufügen → FreshAirIQ**, dann den Raum anlegen (bei der Einrichtung oder später über *Konfigurieren*). Du brauchst einen Innentemperatursensor, einen Sensor für die relative Luftfeuchte, das Raumvolumen (oder Länge, Breite und Höhe) und eine Außenreferenz – eine lokale `weather.*`-Entität oder einen oder mehrere Außentemperatursensoren und einen Außenfeuchtesensor.
   Fenster- und Türkontakte sind für die Klimaberechnung optional: Mit ihnen erkennt und bewertet FreshAirIQ eine Lüftung direkt; ein Raum ohne eigenen Kontakt bleibt im Modell und kann, so eingerichtet, über einen verbundenen Raum gelüftet werden. Ebenfalls optional: ein CO₂-Sensor, Aktoren (Rollläden, Ablüfter) und die automatische Diagnose (nur mit deiner Zustimmung).
3. **Erste Empfehlung ansehen:** eine der [drei Dashboard-Karten](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#drei-dashboard-karten) – **Hauskarte**, **Classic** oder **Freshy** – zu einem Dashboard hinzufügen (*Dashboard bearbeiten → Karte hinzufügen*) oder `sensor.<raum>_aktion` ansehen.

Details: [Fensterkontakte](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#fensterkontakte-2-zustand-3-zustand--oder-zwei-kontakte-an-einem-fenster) · [Automationen](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONEN.md) · [Anleitung Hauskarte](https://github.com/rupascha/freshairiq/blob/main/docs/HAUSKARTE.md) · [Diagnose & Datenschutz](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#diagnose--datenschutz)

---

## Drei Dashboard-Karten

FreshAirIQ bringt drei Karten mit. Alle zeigen dieselben Entscheidungen der Integration – Entitäten, Empfehlungen, Benachrichtigungen und Automationen hängen nicht davon ab, welche Karte du nutzt.

### Hauskarte – dein Zuhause auf einen Blick

`custom:freshairiq-house-card` ist das Herzstück von FreshAirIQ: Sie zeichnet deine Räume auf deinen eigenen Grundriss, mit der Empfehlung jedes Raums, dem Zustand von Fenstern und Türen (offen, gekippt, geschlossen, Bestätigung läuft), dem geschätzten Luftweg durch offene Türen, Sonne und Wind. Eine breite Karte zeigt das lokale Wetter neben dem Grundriss; während einer Lüftung stehen oben links die bisher entfernte Feuchtigkeit und die Restzeit.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_sunny_de.png" alt="Breite Hauskarte mit dem Wetter neben dem Grundriss: aktuelle Lage, Luftfeuchte, Luftdruck, Sonne und Wind (Demo-Daten)" width="720">
</p>

| | |
| --- | --- |
| <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_cross_ventilation_de.png" alt="Querlüftung durch das Haus (Demo-Darstellung)" width="300"> | <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_strong_wind_de.png" alt="Starker Wind um das Haus" width="300"> |
| **Querlüftung** – Räume lüften gemeinsam, mit dem geschätzten Weg der Luft | **Wind** – ein modelliertes Windfeld um das Haus, von still bis stürmisch, mit Böen |
| <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_airing_de.png" alt="Laufende Lüftung im Bad" width="300"> | <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_editor_90_locks_de.png" alt="Editor mit Längen, Winkeln, 90° und Sperren" width="300"> |
| **Laufende Lüftung** – Frischluft am offenen Fenster, entfernbare Feuchtigkeit und Restzeit | **Editor** – Wand für Wand, 90°-Ecken, gesperrte Längen und Winkel |

- Jeder Raum zeigt seinen Zustand: warten, jetzt lüften, weiterlüften, schließen – die Begründung ist einen Tipp entfernt. Ehrliche Fenster- und Türzustände; fehlen Daten, wird nichts erfunden.
- Grundrissvorschlag aus deinen FreshAirIQ-Räumen, Grundrissvorlage (Bild hochladen, Räume antippen), Etagen als Schaltflächen; mehrere Karten können verschiedene Etagen zeigen.
- Einzeln vermessene Räume lassen sich **zusammenfügen** – erst eine Vorschau, nichts wird skaliert, gesperrte Maße haben Vorrang:

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_join_before_de.png" alt="Räume vor dem Zusammenfügen" width="300">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_join_after_de.png" alt="Räume nach dem Zusammenfügen" width="300">
</p>

Anleitung: **[docs/HAUSKARTE.md](https://github.com/rupascha/freshairiq/blob/main/docs/HAUSKARTE.md)**

<sub>Bilder: mit dem Kartencode dieser Version und Demo-Daten erzeugt (Demo-Räume, keine echte Installation).</sub>

### Classic – die ausführliche Karte

Die Ansicht **Classic** der FreshAirIQ-Karte (`custom:freshairiq-card`) ist die ausführliche Karte: die Empfehlung mit Gründen und Schwellen, die Live-Bilanz während einer Lüftung, Raumdaten (Temperatur, Luftfeuchte, absolute Feuchte, Wasser in der Raumluft, Schimmelindikator, Lernstand), das Lüftungsprotokoll mit Export als PDF oder CSV, der Verlauf und die Lernansichten von IQ2.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/01-house-ventilation.jpeg" alt="Classic-Karte während einer Hauslüftung (Demo-Daten)" width="380">
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/02-room-overview.jpeg" alt="Raumübersicht der Classic-Karte" width="380">
</p>

### Freshy – experimentell

Die Ansicht **FreshAirIQ IQ** mit dem Maskottchen **Freshy** ist die einzige experimentelle Karte. Freshy macht die aktuelle Lage auf einen Blick verständlich: Beim Lüften reitet Freshy auf dem Wind, vor der Nacht setzt Freshy eine Schlafmütze auf, nachts schläft Freshy. Grafik und Aufbau können sich noch von Version zu Version ändern. Eine kommende Überarbeitung macht Freshy kompakter, sodass nur noch die Informationen erscheinen, die gerade wichtig sind. Im Karteneditor kannst du jederzeit zwischen Classic und FreshAirIQ IQ wechseln.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/00-freshy-dashboard.jpeg" alt="Ansicht FreshAirIQ IQ mit Freshy (experimentell)" width="420">
</p>

### Farben & Design

Standardmäßig behalten die Karten ihr eigenes dunkles FreshAirIQ-Design. Mit **Farben & Design → Home-Assistant-Design** im Karteneditor (YAML: `freshairiq_design: auto`; das ältere `theme: auto` funktioniert weiter, und ein benanntes Home-Assistant-Design in `theme:` – z. B. `theme: FrostedGlass` – lässt die Karte ebenfalls diesem Design folgen) übernehmen sie Hintergrund, Rahmen, Radius, Schatten, Text- und Akzentfarben deines aktiven Home-Assistant-Designs – auch Glas-Designs mit transparentem Hintergrund. Farbige Hinweise werden an die Textfarbe des Designs angepasst und bleiben auf hellen und dunklen Designs lesbar.

Für eigenes Styling (Design, card-mod, UIX) liest die Karte CSS-Variablen wie `--freshairiq-card-background`, `--freshairiq-card-border-radius`, `--freshairiq-text-color`, `--freshairiq-secondary-text-color`, `--freshairiq-overlay-rgb` (Kacheln und Linien, z. B. `255,255,255`), `--freshairiq-accent` und `--freshairiq-color-ventilate`, `-wait`, `-close`, `-ok`, `-alert`. Stile aus card-mod und UIX bleiben bei jeder Aktualisierung erhalten.

---

## Funktionen

Für einen berechneten Raum nötig: Innentemperatur, relative Luftfeuchte, Raumvolumen (oder seine Maße) und eine Außenreferenz. Alles, was unten *optional* heißt, funktioniert ohne zusätzliche Hardware oder ergänzt das Ergebnis, wenn du sie hast.

### Lüften

FreshAirIQ gibt jedem Raum, jeder Etage oder dem ganzen Zuhause eine klare Empfehlung – **warten, jetzt lüften, weiterlüften, schließen** – mit Gründen und Schwellen. Beim Lüften siehst du, wie viel Feuchtigkeit du schon hinausgelüftet hast, wie stark sich der Raum abkühlt und was das Wiederaufheizen voraussichtlich kostet. Die Kosten sind eine Schätzung auf Basis deiner Heizungsart (Wärmepumpe, Gas, Heizöl, Fernwärme oder elektrische Direktheizung) und des eingestellten Energiepreises.

- Raum-, Etagen- und Hauslüftung, Querlüftung über verbundene Räume, Räume ohne eigenes Fenster werden über einen Nachbarraum gelüftet; Nachtstrategie und Kühlen durch Lüften im Sommer.
- *Optional:* Benachrichtigungen an deine Mobile-Apps (wann lüften, wann schließen, Lüftung fertig, Schimmel, Sensorprobleme), mit Nachtruhe und nur bei Anwesenheit.

### Rollläden und Sonnenschutz

FreshAirIQ kann deine Rollläden beim Fensteröffnen automatisch hochfahren. Im Sommermodus („Sommer kühlen“) kann der Sonnenschutz die Rollläden schon vor direkter Sonne am Fenster schließen und wieder öffnen, wenn das Fenster im Schatten liegt. Beides arbeitet dort, wo du für den Raum die automatische Steuerung eingeschaltet hast; die automatische Steuerung lässt sich jederzeit pausieren. Einrichtung: [Automatische Steuerung](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONEN.md#automatische-steuerung-ohne-blueprint-ab-02651).

### Ansichten und Lüftungsprotokoll

- Hauskarte, Classic und Freshy (siehe oben); Raumübersicht, 14-Tage-Verlauf und Wasser in der Raumluft je Raum.
- Lüftungsprotokoll je Lüftung und je Tag – Export als PDF oder CSV.

### Sensoren und Wetter

- Außenreferenz aus einer lokalen `weather.*`-Entität oder eigenen Sensoren; mehrere Außentemperatursensoren werden gemittelt, ein ausgefallener bleibt außen vor.
- *Optional:* Fenster- und Türkontakte (2-Zustand, 3-Zustand mit Kippstellung oder zwei kombinierte Kontakte), Öffnungsverzögerung, Fensterausrichtung und Wind, ein Referenzsensor je Fenster, mehrere Temperatur- oder Feuchtesensoren je Raum.
- *Optional:* CO₂, VOC/TVOC, PM2,5 (innen und außen), Pollen mit Sperre, Helligkeit, der Schimmelindikator von Home Assistant.

### IQ2 und Prognosen

- Kurzfristprognose für 5–120 Minuten und das effiziente Ende einer Lüftung; Nachtprognose aus Belegung, Außenluft und gelernten Nachtmustern.
- **FreshAirIQ Intelligence 2.0 (IQ2)** lernt aus geeigneten Beobachtungen die Physik jedes Raums, die Feuchtepufferung, Lüftungsstrategien und deine Gewohnheiten – deine Schwellen ändert es nie stillschweigend. Erfahrungsreife und Prognosequalität werden getrennt angezeigt.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/03-intelligence-overview.jpeg" alt="IQ2-Übersicht: Wasser in der Luft, Lüftungsschwelle, Nachtprognose, 14-Tage-Verlauf und Lernfortschritt" width="300">
  &nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/05-learning-home.jpeg" alt="IQ2-Lernbereich „Dein Zuhause“: Raumphysik und Feuchtepufferung" width="300">
  &nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/06-learning-forecast.jpeg" alt="IQ2-Lernbereich „Prognosen & Lernen“: Prognoseprüfung und Schattenlernen" width="300">
</p>

Lernen muss messbar besser werden: FreshAirIQ prüft seine gelernte Prognose an echten Ergebnissen und an einem eingefrorenen Basismodell; unabhängige Lüftungen an verschiedenen Tagen und die statistische Unsicherheit bleiben sichtbar.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/04-model-quality.jpeg" alt="IQ2-Modellqualität und Diagnose" width="380">
</p>

**Wie viel besser die IQ2-Prognose ist – und wo der Nachweis endet.** Im veröffentlichten Vergleich ([docs/IQ2.md, Abschnitt 5](https://github.com/rupascha/freshairiq/blob/main/docs/IQ2.md#5-vergleich-6--70--71--iq2), Werkzeug [`tools/iq2_compare.py`](https://github.com/rupascha/freshairiq/blob/main/tools/iq2_compare.py), von jedem nachrechenbar) lief die Prognose auf 30 simulierten Häusern mit insgesamt 6.054 Lüftungen. Für den 15-Minuten-Horizont (3.840 Fälle) sank der mittlere absolute Fehler der Netto-Feuchteänderung von 26,99 ml auf 20,03 ml. Das sind synthetische Häuser, keine Felddaten. Bei 5 Minuten ist der Gewinn kleiner (12,06 → 11,18 ml), alle Modelle überschätzen kurze Horizonte (IQ2 bei 5 und 10 Minuten etwas stärker), und der kleinste simulierte Raum hat 14 m³ – kleinere Räume wie ein Bad unter 10 m³ liegen außerhalb des simulierten Bereichs.

### Feuchte und Schimmelindikator

- Absolute Feuchte in g/m³ und das Wasser in der Raumluft in ml; überall in FreshAirIQ gilt **minus = Feuchtigkeit entfernt**, **plus = Feuchtigkeit hinzugekommen**.
- Schimmelindikator: eine vorsichtige Schätzung der Oberflächenfeuchte oder der Schimmelindikator von Home Assistant, wenn du einen auswählst. Ohne Messung der Oberflächentemperatur am Bauteil kann FreshAirIQ **echten Schimmelbefall weder feststellen noch ausschließen**.
- *Optional:* Feuchtequellen wie Duschen oder die Spülmaschine.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/07-water-balance.jpeg" alt="Wasser in der Hausluft nach Räumen" width="380">
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/de/08-mould-iq.jpeg" alt="Schimmelindikator je Raum" width="380">
</p>

### Anwesenheit und Gäste

- Bewohner mit `person.*` oder `device_tracker.*` verknüpft; Kinder und Personen ohne Tracker bleiben berücksichtigt, optionale Präsenzsensoren und ein Nachthalt für nachts ausgeschaltete Handys.
- Ein schneller Gästemodus passt Kurzfrist- und Nachtprognose sofort an.

### Automationen und Geräte

- Raum-Entitäten wie `sensor.<raum>_aktion` und die Ereignisse `freshairiq_room_action`, `freshairiq_house_recommendation`, `freshairiq_mould_risk` und `freshairiq_moisture_source` mit einem fertigen Satz zum Vorlesen – für Node-RED, Sprachassistenten oder Lüfter. Fertige Blueprints: [Raumempfehlungen ansagen](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/announce_room_action.yaml), [ein Lüfter folgt dem Raum](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/device_follows_room_action.yaml), [Badlüfter nach dem Duschen](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/fan_after_moisture_source.yaml), [Rollläden folgen dem Sonnenschutz](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/covers_follow_sun_protection.yaml) – Import über **Einstellungen → Automationen & Szenen → Blueprints → Blueprint importieren** mit der Raw-GitHub-Adresse der Datei. Anleitung: **[docs/AUTOMATIONEN.md](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONEN.md)**.
- *Optional:* Mit der automatischen Steuerung schaltet FreshAirIQ auch einen Ablüfter nach dem Duschen oder nach der Empfehlung.
- *Optional:* Luftentfeuchter, Luftbefeuchter, Luftreiniger und Lüftungsgeräte werden berücksichtigt; eine Lüftung, während der ein Luftentfeuchter lief, geht nicht ins Lernen ein.

### Diagnose, Feedback und Support

- Feedback und Fehlermeldungen direkt aus der Karte, mit einer Feedback-ID zum Kopieren.
- Admins können mit einem Tipp ein Supportpaket an den FreshAirIQ-Diagnoseserver senden.
- Automatische pseudonymisierte Diagnose nur mit deiner Zustimmung – siehe [Diagnose & Datenschutz](https://github.com/rupascha/freshairiq/blob/main/README_DE.md#diagnose--datenschutz).

---

## Voraussetzungen

- Home Assistant **2026.8.0 oder neuer**
- Der Home-Assistant-Marketplace (Home Assistant 2026.11 oder neuer) oder HACS (ältere Versionen) für die empfohlene Installation
- Für berechnete Räume: Innentemperatur, relative Luftfeuchte und das Raumvolumen (oder seine Maße); Fenster- und Türkontakte sind optional (mit ihnen erkennt FreshAirIQ eine Lüftung direkt)
- Außenreferenz: eine lokale `weather.*`-Entität **oder** Außentemperatur + relative Außenluftfeuchte

## Installation mit HACS und dem Marketplace

[![Öffne deine Home-Assistant-Instanz und das FreshAirIQ-Repository im Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=rupascha&repository=freshairiq&category=integration)

FreshAirIQ ist seit dem 11. Dezember 2026 offiziell in der HACS-Standardliste enthalten ([hacs/default#14118](https://github.com/hacs/default/pull/14118)). Das manuelle Hinzufügen eines benutzerdefinierten Repositorys ist nicht mehr erforderlich. Die Schaltfläche öffnet FreshAirIQ direkt in deinem eigenen Home Assistant – ab Home Assistant 2026.11 im **Marketplace**, davor in **HACS**. Ohne die Schaltfläche:

1. **Einstellungen → Marketplace** (Home Assistant 2026.11+) oder **HACS** (ältere Versionen) öffnen.
2. Nach **FreshAirIQ** suchen.
3. **FreshAirIQ** herunterladen bzw. installieren.
4. Home Assistant neu starten.
5. **Einstellungen → Geräte & Dienste → Integration hinzufügen → FreshAirIQ** öffnen.
6. Die Einrichtung durchführen. Räume, Sensoren und weitere Optionen lassen sich auch später über **Geräte & Dienste** oder das FreshAirIQ-Einstellungssymbol einrichten.

Findet die Suche FreshAirIQ noch nicht, wurde dein lokaler Katalog seit der Aufnahme noch nicht aktualisiert; er aktualisiert sich regelmäßig selbst und nach einem Neustart von Home Assistant.

**Bereits installiert?** Nichts zu tun: Eine früher als benutzerdefiniertes Repository hinzugefügte Installation behält Konfiguration und Daten und erhält weiterhin Updates – keine Neuinstallation, keine neue Einrichtung.

> FreshAirIQ lässt sich zunächst auch ohne fertige Raumeinrichtung hinzufügen. Fehlen nötige Klimadaten, werden Berechnungen zurückgehalten statt Werte zu erfinden.

## Manuelle Installation

Lade `freshairiq.zip` aus dem [neuesten Release](https://github.com/rupascha/freshairiq/releases/latest) herunter und entpacke es nach `/config/custom_components/freshairiq` (das Archiv enthält die Dateien dieses Ordners), oder kopiere den vollständigen Ordner `custom_components/freshairiq` dorthin. Starte Home Assistant neu und füge FreshAirIQ unter **Einstellungen → Geräte & Dienste** hinzu.

## Fensterkontakte: 2-Zustand, 3-Zustand – oder zwei Kontakte an einem Fenster

FreshAirIQ erkennt die Art des Fensterkontakts **automatisch**:

- **2-Zustand** (`binary_sensor`, offen/geschlossen) – wird als normales Fenster gelesen.
- **3-Zustand** (geschlossen / gekippt / offen, z. B. ein Homematic-Fenstergriffsensor) – FreshAirIQ lernt *gekippt* und *offen* getrennt.

**Du hast zwei 2-Zustand-Kontakte an einem Fenster** (unten = Fenster gedreht geöffnet, oben = Fenster gekippt)? Fasse sie in Home Assistant mit einem **Template-Helfer** zu einem 3-Zustand-Sensor zusammen und gib FreshAirIQ nur diesen Helfer als Fensterkontakt.

| Kontakt unten | Kontakt oben | Helfer zeigt |
| --- | --- | --- |
| offen | offen oder geschlossen | `open` |
| geschlossen | offen | `tilted` |
| geschlossen | geschlossen | `closed` |
| unbekannt, nicht verfügbar oder fehlt | beliebig | `unknown` |
| beliebig | unbekannt, nicht verfügbar oder fehlt | `unknown` |

**Variante A – in der Oberfläche (ohne YAML)**

1. **Einstellungen → Geräte & Dienste → Helfer → Helfer erstellen → Template → Template-Sensor**.
2. Name, z. B. `Schlafzimmerfenster`.
3. In **Zustandstemplate** einfügen und beide Entitäts-IDs durch deine ersetzen:

   ```jinja
   {% set bottom = states('binary_sensor.schlafzimmer_fenster_unten') %}
   {% set top = states('binary_sensor.schlafzimmer_fenster_oben') %}
   {% if bottom not in ['on', 'off'] or top not in ['on', 'off'] %}unknown
   {% elif bottom == 'on' %}open
   {% elif top == 'on' %}tilted
   {% else %}closed{% endif %}
   ```

4. Die Einheit leer lassen und speichern.

**Variante B – YAML (`configuration.yaml`)** – dasselbe Zustandstemplate plus Verfügbarkeit (nur solange beide Kontakte `on` oder `off` melden) und eine Optionsliste, damit FreshAirIQ den Sensor sofort als 3-Zustand erkennt:

```yaml
template:
  - sensor:
      - name: "Schlafzimmerfenster"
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

Danach Home Assistant neu starten oder **Entwicklerwerkzeuge → YAML → Template-Entitäten** neu laden.

**In FreshAirIQ:** den Raum bearbeiten und **nur den neuen Helfer** (`sensor.schlafzimmerfenster`) als Fenster-/Türkontakt auswählen – nicht zusätzlich die beiden Einzelkontakte, sonst zählt das Fenster doppelt. Mit Variante B erkennt FreshAirIQ die drei Zustände sofort, mit Variante A spätestens beim ersten Kippen des Fensters.

---

## Diagnose & Datenschutz

FreshAirIQ führt lokal einen begrenzten technischen Diagnoseverlauf. Er wird **nur mit deiner Zustimmung** automatisch an den FreshAirIQ-Diagnoseserver (`diagnostics.freshairiq.com`, HTTPS) übertragen; unentschieden oder „Nein“ bedeutet, dass nichts automatisch gesendet wird. Nach dem Update fragt die Dashboard-Karte Admins einmal: „Diagnose teilen?“ – die Entscheidung lässt sich jederzeit unter Einstellungen → Datenschutz & Diagnose oder Geräte & Dienste → FreshAirIQ → Konfigurieren ändern. Nach der Zustimmung gilt standardmäßig der Rhythmus **„Täglich“**, und ein grober **Geräte-/Browserkontext** wird mitgesendet, damit sich Android-, iOS-, Browser- und Darstellungsprobleme unterscheiden lassen; beides ist änderbar.

Tägliche Übertragungen erfolgen zu einer festen Uhrzeit je Installation, über den ganzen Tag verteilt; vor jeder Übertragung teilt der Diagnoseserver einen freien Platz zu. Ist der Server nicht erreichbar, versucht FreshAirIQ es höchstens zweimal im Abstand von 60 Minuten erneut; nach dem dritten fehlgeschlagenen Versuch wird dieses Paket ohne Meldung verworfen, und die nächste reguläre Übertragung sendet nur neuere Daten. Ein Supportpaket, das du selbst sendest, gilt als Zustimmung für genau diese Übertragung und geht sofort hinaus.

Direkte Kennungen werden vor der Übertragung entfernt oder pseudonymisiert. Die Diagnose dient technischer Analyse, der Prüfung von Prognosen und Lernen sowie Kompatibilitätsproblemen – nicht Werbung oder Profilbildung. Freitext-Feedback wird nur übertragen, wenn du es ausdrücklich absendest.

---

# Technische Grundsätze

FreshAirIQ ist herstellerunabhängig und arbeitet mit der Entitätslogik von Home Assistant. Die maßgebliche Lüftungsphysik beruht auf psychrometrischen Größen und bleibt von optionalen Kontextsensoren getrennt. Sensorverzögerung, Datenqualität und Aktualität der Messwerte werden berücksichtigt; ungeeignete Messungen sollen nicht zu verlässlichen Lernbelegen werden.

Das Projekt enthält ein kontinuierliches Qualitätssystem mit Tests der reinen Logik, Frontend- und Vertragstests, Release-Hygiene und GitHub-/HACS-Release-Prüfungen. Ein Release-ZIP entsteht erst, wenn die vorgesehenen Qualitätsprüfungen bestanden sind.

### Wann die Prüfungen laufen

- **Bei jedem Release:** Ein Versions-Tag startet [`release.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/release.yml). Es führt zuerst das vollständige [`quality.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/quality.yml) aus – die Python-Testsuite mit 100 % Zeilenabdeckung der reinen Logik, Python 3.14, die Home-Assistant-Importprüfungen, die echten Home-Assistant-Laufzeittests mit ihrer Abdeckungsprüfung und die Browsertests (Chromium, Android WebView, WebKit, Firefox) –, prüft, dass der Tag zu `manifest.json` passt, und veröffentlicht erst dann das Release mit `freshairiq.zip`. Läufe: [Release-Workflow](https://github.com/rupascha/freshairiq/actions/workflows/release.yml) · [Releases](https://github.com/rupascha/freshairiq/releases).
- **Auf Abruf:** [`validate.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/validate.yml) führt denselben Qualitäts-Workflow für einen beliebigen Branch aus, wenn er von Hand gestartet wird ([Läufe](https://github.com/rupascha/freshairiq/actions/workflows/validate.yml)). `quality.yml` hat keinen eigenen Auslöser; ein Push auf `main` startet die Testsuite also nicht.
- **Bei jedem Push, jedem Pull Request und täglich:** [HACS-Prüfung](https://github.com/rupascha/freshairiq/actions/workflows/hacs.yml) und [hassfest](https://github.com/rupascha/freshairiq/actions/workflows/hassfest.yml).

Eine bestandene Prüfung oder eine Abdeckungszahl gilt nur mit ihrem Lauf auf der [Actions-Seite](https://github.com/rupascha/freshairiq/actions). Die Prüfregeln selbst: [QUALITY_GATES_1.0.md](https://github.com/rupascha/freshairiq/blob/main/QUALITY_GATES_1.0.md).

### Lokale Qualitätsprüfungen

```bash
python tools/quality_gate.py --profile local
python tools/build_release.py
```

### Updates

Für Installationen über Marketplace und HACS sind die veröffentlichten GitHub-Releases die Update-Quelle: Marketplace und HACS installieren das Installationsarchiv `freshairiq.zip` jedes Releases, dessen `hacs.json` es nennt (GitHub zählt seine Downloads), und frühere Releases wie bisher aus ihrem Quellarchiv; `freshairiq.zip` lässt sich auch von Hand nach `custom_components/freshairiq` entpacken. Release-Tag und `custom_components/freshairiq/manifest.json` tragen dieselbe Version. Ältere Releases lassen sich weiterhin über das Repository-Menü installieren. Lern- und Verlaufsdaten liegen getrennt im Speicher von Home Assistant und bleiben bei normalen Updates erhalten.

### Entfernen

Entferne zuerst den FreshAirIQ-Integrationseintrag unter **Einstellungen → Geräte & Dienste** und starte Home Assistant neu. Bei manueller Installation kann danach `/config/custom_components/freshairiq` gelöscht werden.

---

## Projektstatus

**FreshAirIQ · stabile Version**

FreshAirIQ ist eine stabile Version und wird aktiv weiterentwickelt; Feedback und Fehlermeldungen sind jederzeit willkommen. Nur die Freshy-Ansicht ist experimentell. Prognosen und Empfehlungen sind Entscheidungshilfen für das Raumklima und ersetzen keine fachliche Beurteilung von Gebäude, Schimmel, Gesundheit oder Sicherheit.

Entwickelt von **rupascha** für Home Assistant.
