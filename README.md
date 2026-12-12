<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/freshairiq-branding-official-en.png" alt="FreshAirIQ logo" width="200">
</p>

# FreshAirIQ

**English** · [Deutsch](https://github.com/rupascha/freshairiq/blob/main/README_DE.md)

FreshAirIQ shows you in Home Assistant when and where airing is worthwhile and what it will achieve – for single rooms, a floor or the whole home. While a window is open it shows how much moisture has already left the room and tells you when the window can be closed again.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_marketplace_en.png" alt="FreshAirIQ house map during an airing: living room and kitchen “Keep airing”, about 186 ml removed so far, 7 minutes left; the estimated air path runs in through the living room window, through the kitchen door and out of the kitchen window (demo data)" width="680">
</p>
<p align="center"><sub>The house map card of this release with demo data. The air path is an estimate from wind, facade and window state – not a measurement.</sub></p>

I build FreshAirIQ in my spare time and share it for free. If FreshAirIQ helps you in everyday life and you’d like to support my work, I’m happy about a coffee.

<p align="center">
  <a href="https://buymeacoffee.com/freshairiq"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/buy_me_a_coffee.png" alt="Buy me a coffee" width="220"></a> <a href="https://www.paypal.com/ncp/payment/UZ6EQYATFRB2G"><img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/paypal.png" alt="Support via PayPal" width="220"></a>
</p>

**Contents:** [Quick start](https://github.com/rupascha/freshairiq#quick-start-one-room) · [Three dashboard cards](https://github.com/rupascha/freshairiq#three-dashboard-cards) · [Features](https://github.com/rupascha/freshairiq#features) · [Requirements](https://github.com/rupascha/freshairiq#requirements) · [Installation](https://github.com/rupascha/freshairiq#installation-via-hacs-and-the-marketplace) · [Window contacts](https://github.com/rupascha/freshairiq#window-contacts-2-state-3-state--or-two-contacts-on-one-window) · [Diagnostics & privacy](https://github.com/rupascha/freshairiq#diagnostics--privacy) · [Project status](https://github.com/rupascha/freshairiq#project-status)

## Quick start: one room

1. **Install:** FreshAirIQ is in the HACS default list – search for **FreshAirIQ** in the Marketplace (Home Assistant 2026.11 or newer) or in HACS (older versions), download it and restart Home Assistant. Shortcut: [open FreshAirIQ in your Home Assistant](https://my.home-assistant.io/redirect/hacs_repository/?owner=rupascha&repository=freshairiq&category=integration). Other ways: [installation](https://github.com/rupascha/freshairiq#installation-via-hacs-and-the-marketplace).
2. **Set up one room:** **Settings → Devices & services → Add integration → FreshAirIQ**, then add the room (during setup or later via *Configure*). You need an indoor temperature sensor, a relative humidity sensor, the room volume (or length, width and height) and an outdoor reference – a local `weather.*` entity or one or more outdoor temperature sensors plus an outdoor humidity sensor.
   Window/door contacts are optional for the climate calculation: with them FreshAirIQ detects and evaluates an airing directly; a room without its own contact stays in the model and, configured that way, can be aired through a connected room. Also optional: a CO₂ sensor, actuators (covers, exhaust fans) and automatic diagnostics (only with your consent).
3. **See the first recommendation:** add one of the [three dashboard cards](https://github.com/rupascha/freshairiq#three-dashboard-cards) – the **house map**, **Classic** or **Freshy** – to a dashboard (*Edit dashboard → Add card*) or look at `sensor.<room>_action`.

Details: [window contacts](https://github.com/rupascha/freshairiq#window-contacts-2-state-3-state--or-two-contacts-on-one-window) · [automations](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONS.md) ([German](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONEN.md)) · [house map guide](https://github.com/rupascha/freshairiq/blob/main/docs/HOUSE_MAP_GUIDE.md) · [diagnostics & privacy](https://github.com/rupascha/freshairiq#diagnostics--privacy)

---

## Three dashboard cards

FreshAirIQ brings three cards. All of them show the same decisions from the integration – entities, recommendations, notifications and automations do not depend on the card you choose.

### House map – your home at a glance

`custom:freshairiq-house-card` is the centre of FreshAirIQ: it draws your rooms on your own floor plan, with each room’s recommendation, window and door states (open, tilted, closed, confirmation running), the estimated air path through open doors, sun and wind. A wide card shows the local weather beside the plan; during an airing the top left shows the moisture removed so far and the time left.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_sunny_en.png" alt="Wide house map with the weather beside the plan: current conditions, humidity, pressure, sun and wind (demo data)" width="720">
</p>

| | |
| --- | --- |
| <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_cross_ventilation_en.png" alt="Cross ventilation through the house (demo render)" width="300"> | <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_strong_wind_en.png" alt="Strong wind around the house" width="300"> |
| **Cross ventilation** – rooms airing together, with the estimated way the air takes | **Wind** – a modelled wind field around the house, calm to stormy, with gusts |
| <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_airing_en.png" alt="Active airing in the bathroom" width="300"> | <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_editor_90_locks_en.png" alt="Editor with lengths, angles, 90° and locks" width="300"> |
| **Active airing** – fresh air at the open window, removable moisture and time left | **Editor** – one wall at a time, 90° corners, locked lengths and angles |

- Every room shows its state: wait, air now, keep airing, close – with the reason one tap away. Honest window and door states; nothing is invented when data is missing.
- Floor plan proposal from your FreshAirIQ rooms, floor plan template (upload a picture, tap the rooms), floors as buttons; several cards can show different floors.
- Rooms measured one by one can be **fitted together** – preview first, nothing scaled, locked dimensions win:

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_join_before_en.png" alt="Rooms before fitting together" width="300">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/images/house_map_join_after_en.png" alt="Rooms after fitting together" width="300">
</p>

Guide: **[docs/HOUSE_MAP_GUIDE.md](https://github.com/rupascha/freshairiq/blob/main/docs/HOUSE_MAP_GUIDE.md)** · German guide: **[docs/HAUSKARTE.md](https://github.com/rupascha/freshairiq/blob/main/docs/HAUSKARTE.md)**

<sub>Pictures: rendered from the card code of this release with demo data (demo rooms, no real installation).</sub>

### Classic – the detailed card

The **Classic** view of the FreshAirIQ card (`custom:freshairiq-card`) is the detailed card: the recommendation with its reasons and thresholds, the live balance during an airing, room data (temperature, humidity, absolute humidity, water in the air, mould indicator, learning status), the ventilation log with export as PDF or CSV, history and the IQ2 learning views.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/01-house-ventilation.jpeg" alt="Classic card during a whole-home airing: “Do not close yet”, 3 minutes left, about 332 ml of moisture still removable (demo data)" width="380">
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/02-room-overview.jpeg" alt="Room overview of the Classic card" width="380">
</p>

### Freshy – experimental

The **FreshAirIQ IQ** view with the mascot **Freshy** is the only experimental card. Freshy makes the current situation easy to grasp at a glance: during an airing Freshy rides the wind, before night Freshy puts on a sleeping cap, at night Freshy sleeps. Its graphics and layout may still change from version to version. A coming revision will make Freshy more compact so that it shows only the information that matters right now. In the card editor you can switch between Classic and FreshAirIQ IQ at any time.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/00-freshy-dashboard.jpeg" alt="FreshAirIQ IQ view with Freshy (experimental)" width="420">
</p>

### Colours & theme

By default the cards keep their own dark FreshAirIQ design. With **Colours & theme → Home Assistant theme** in the card editor (YAML: `freshairiq_design: auto`; the older `theme: auto` still works, and a named Home Assistant theme in `theme:` – e.g. `theme: FrostedGlass` – now also makes the card follow that theme) they use background, border, radius, shadow, text and accent colours of your active Home Assistant theme – glass themes with a transparent background included. Coloured hints are adjusted to the theme's text colour so they stay readable on light and dark themes.

For your own styling (theme, card-mod, UIX) the card reads CSS variables such as `--freshairiq-card-background`, `--freshairiq-card-border-radius`, `--freshairiq-text-color`, `--freshairiq-secondary-text-color`, `--freshairiq-overlay-rgb` (tiles and lines, e.g. `255,255,255`), `--freshairiq-accent` and `--freshairiq-color-ventilate`, `-wait`, `-close`, `-ok`, `-alert`. Styles from card-mod and UIX are kept on every refresh.

---

## Features

Required for a calculated room: indoor temperature, relative humidity, room volume (or its dimensions) and an outdoor reference. Everything marked *optional* below works without extra hardware or adds to the result when you have it.

### Airing

FreshAirIQ gives every room, floor or the whole home one clear recommendation – **wait, air now, keep airing, close** – with its reasons and thresholds. When you air, you see how much moisture you have already let out, how much the room cools down and what reheating will probably cost. The cost is an estimate based on your heating type (heat pump, gas, heating oil, district heating or direct electric heating) and the energy price you set.

- Room, floor and whole-home airing, cross ventilation through connected rooms, rooms without their own window aired through a neighbour; night strategy and cooling by airing in summer.
- *Optional:* notifications to your mobile apps (when to air, when to close, airing complete, mould, sensor problems), with quiet night hours and only-when-home.

### Covers and sun protection

FreshAirIQ can raise your covers automatically when you open a window. In summer mode (“Summer cooling”), sun protection can close the covers before direct sun reaches the window and open them again once the window is in the shade. Both work where you have switched on automatic control for the room; automatic control can be paused at any time. Set-up: [automatic control](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONS.md#automatic-control-without-a-blueprint-02651).

### Views and ventilation log

- House map, Classic and Freshy (see above); room overview, 14-day history and water in the air per room.
- Ventilation log per airing and per day – export as PDF or CSV.

### Sensors and weather

- Outdoor reference from a local `weather.*` entity or your own sensors; several outdoor temperature sensors are averaged, a failed one is left out.
- *Optional:* window/door contacts (2-state, 3-state with tilt, or two contacts combined), opening delays, window orientation and wind, a reference sensor per window, several temperature or humidity sensors per room.
- *Optional:* CO₂, VOC/TVOC, PM2.5 (indoor and outdoor), pollen with veto, illuminance, Home Assistant’s mould indicator.

### IQ2 and forecasts

- Short-term forecast for 5–120 minutes and the efficient end of an airing; night forecast from occupancy, outdoor air and learned night patterns.
- **FreshAirIQ Intelligence 2.0 (IQ2)** learns each room’s physics, moisture buffering, airing strategies and your routines from suitable observations – it never changes your thresholds silently. Experience maturity and forecast quality are shown separately.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/03-intelligence-overview.jpeg" alt="IQ2 overview: water in the air, ventilation threshold, night forecast, 14-day history and learning progress" width="300">
  &nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/05-learning-home.jpeg" alt="IQ2 learning area “Your home”: room physics and moisture buffering" width="300">
  &nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/06-learning-forecast.jpeg" alt="IQ2 learning area “Forecasts & learning”: forecast check and shadow learning" width="300">
</p>

Learning has to become measurably better: FreshAirIQ checks its learned forecast against real outcomes and a frozen baseline model; independent airings on different days and the statistical uncertainty stay visible.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/04-model-quality.jpeg" alt="IQ2 model quality and diagnostics" width="380">
</p>

**How much better the IQ2 forecast is – and where the evidence ends.** In the published comparison ([docs/IQ2.md, section 5](https://github.com/rupascha/freshairiq/blob/main/docs/IQ2.md#5-vergleich-6--70--71--iq2), tool [`tools/iq2_compare.py`](https://github.com/rupascha/freshairiq/blob/main/tools/iq2_compare.py), anyone can re-run it) the forecast ran on 30 simulated houses with 6,054 airings in total. For the 15-minute horizon (3,840 cases) the mean absolute error of the net moisture change fell from 26.99 ml to 20.03 ml. These are synthetic houses, not field data. At 5 minutes the gain is smaller (12.06 → 11.18 ml), all models overestimate short horizons (IQ2 slightly more at 5 and 10 minutes), and the smallest simulated room has 14 m³ – smaller rooms, such as a bathroom of under 10 m³, lie outside the simulated range.

### Moisture and mould indicator

- Absolute humidity in g/m³ and the water in the room air in ml; throughout FreshAirIQ **minus = moisture removed**, **plus = moisture added**.
- Mould indicator: a conservative estimate of the surface humidity, or Home Assistant’s mould indicator if you choose one. Without a surface-temperature measurement at the building component FreshAirIQ **cannot determine or rule out real mould growth**.
- *Optional:* moisture sources such as showering or the dishwasher.

<p align="center">
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/07-water-balance.jpeg" alt="Water in the home air by room" width="380">
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/rupascha/freshairiq/main/docs/screenshots/08-mould-iq.jpeg" alt="Mould indicator per room" width="380">
</p>

### Presence and guests

- Residents linked to `person.*` or `device_tracker.*`; children and people without a tracker stay supported, optional presence sensors and a night hold for phones that are switched off.
- A quick guest mode adjusts the short-term and night forecasts at once.

### Automations and devices

- Room entities such as `sensor.<room>_action` and the events `freshairiq_room_action`, `freshairiq_house_recommendation`, `freshairiq_mould_risk` and `freshairiq_moisture_source` with a ready-to-speak sentence – for Node-RED, voice assistants or fans. Ready-made blueprints: [announce room recommendations](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/announce_room_action_en.yaml), [a fan follows the room](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/device_follows_room_action_en.yaml), [bathroom fan after showering](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/fan_after_moisture_source_en.yaml), [covers follow the sun protection](https://github.com/rupascha/freshairiq/blob/main/blueprints/automation/freshairiq/covers_follow_sun_protection_en.yaml) – import them via **Settings → Automations & scenes → Blueprints → Import blueprint** with the file's raw GitHub URL. Guide: **[docs/AUTOMATIONS.md](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONS.md)** ([German](https://github.com/rupascha/freshairiq/blob/main/docs/AUTOMATIONEN.md)).
- *Optional:* with automatic control FreshAirIQ also switches an exhaust fan after showering or following the recommendation.
- *Optional:* dehumidifiers, humidifiers, air purifiers and ventilation units are taken into account; an airing during which a dehumidifier ran is not used for learning.

### Diagnostics, feedback and support

- Feedback and bug reports straight from the card, with a feedback ID you can copy.
- Admins can send a support package to the FreshAirIQ diagnostics server with one tap.
- Automatic pseudonymized diagnostics only with your consent – see [Diagnostics & privacy](https://github.com/rupascha/freshairiq#diagnostics--privacy).

---

## Requirements

- Home Assistant **2026.8.0 or newer**
- The Home Assistant Marketplace (Home Assistant 2026.11 or newer) or HACS (older versions) for the recommended installation method
- For calculated rooms: indoor temperature, relative humidity and the room volume (or its dimensions); window/door contacts are optional (they let FreshAirIQ detect an airing directly)
- Outdoor reference: a local `weather.*` entity **or** outdoor temperature + outdoor relative humidity

## Installation via HACS and the Marketplace

[![Open your Home Assistant instance and open the FreshAirIQ repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=rupascha&repository=freshairiq&category=integration)

FreshAirIQ is officially part of the HACS default list since 11 December 2026 ([hacs/default#14118](https://github.com/hacs/default/pull/14118)). Adding a custom repository is no longer necessary. The button opens FreshAirIQ directly in your own Home Assistant – in the **Marketplace** from Home Assistant 2026.11, in **HACS** before. Without the button:

1. Open **Settings → Marketplace** (Home Assistant 2026.11+) or **HACS** (older versions).
2. Search for **FreshAirIQ**.
3. Download / install **FreshAirIQ**.
4. Restart Home Assistant.
5. Open **Settings → Devices & services → Add integration → FreshAirIQ**.
6. Complete the setup. Rooms, sensors, and additional options can also be configured later through **Devices & services** or the FreshAirIQ settings icon.

If the search does not find FreshAirIQ yet, your local catalog has not been refreshed since the inclusion; it updates itself regularly and after a restart of Home Assistant.

**Already installed?** Nothing to do: an installation added earlier as a custom repository keeps its configuration and data and continues to receive updates – no new installation, no new setup.

> FreshAirIQ can initially be added without a completed room setup. If required climate data is missing, calculations are withheld instead of inventing values.

## Manual installation

Download `freshairiq.zip` from the [latest release](https://github.com/rupascha/freshairiq/releases/latest) and extract it into `/config/custom_components/freshairiq` (the archive holds the files of that folder), or copy the complete `custom_components/freshairiq` folder there. Restart Home Assistant, then add FreshAirIQ under **Settings → Devices & services**.

## Window contacts: 2-state, 3-state – or two contacts on one window

FreshAirIQ detects the kind of window contact **automatically**:

- **2-state** (`binary_sensor`, open/closed) – read as a normal window.
- **3-state** (closed / tilted / open, e.g. a Homematic handle sensor) – FreshAirIQ learns *tilted* and *open* separately.

**You have two 2-state contacts on one window** (bottom = window turned open, top = window tilted)? Combine them in Home Assistant with a **template helper** into one 3-state sensor and give FreshAirIQ only that helper as the window contact.

| bottom contact | top contact | helper shows |
| --- | --- | --- |
| open | open or closed | `open` |
| closed | open | `tilted` |
| closed | closed | `closed` |
| unknown, unavailable or missing | any | `unknown` |
| any | unknown, unavailable or missing | `unknown` |

**Option A – in the UI (no YAML)**

1. **Settings → Devices & services → Helpers → Create helper → Template → Template sensor**.
2. Name, e.g. `Bedroom window`.
3. Paste into **State template** and replace both entity IDs with yours:

   ```jinja
   {% set bottom = states('binary_sensor.bedroom_window_bottom') %}
   {% set top = states('binary_sensor.bedroom_window_top') %}
   {% if bottom not in ['on', 'off'] or top not in ['on', 'off'] %}unknown
   {% elif bottom == 'on' %}open
   {% elif top == 'on' %}tilted
   {% else %}closed{% endif %}
   ```

4. Leave the unit empty and save.

**Option B – YAML (`configuration.yaml`)** – the same state template plus availability (only while both contacts report `on` or `off`) and an options list, so FreshAirIQ recognises the sensor as 3-state right away:

```yaml
template:
  - sensor:
      - name: "Bedroom window"
        unique_id: bedroom_window_state
        device_class: enum
        state: >
          {% set bottom = states('binary_sensor.bedroom_window_bottom') %}
          {% set top = states('binary_sensor.bedroom_window_top') %}
          {% if bottom not in ['on', 'off'] or top not in ['on', 'off'] %}unknown
          {% elif bottom == 'on' %}open
          {% elif top == 'on' %}tilted
          {% else %}closed{% endif %}
        availability: >
          {{ states('binary_sensor.bedroom_window_bottom') in ['on', 'off'] and states('binary_sensor.bedroom_window_top') in ['on', 'off'] }}
        attributes:
          options: "{{ ['closed', 'tilted', 'open'] }}"
```

Then restart Home Assistant or use **Developer tools → YAML → Template entities**.

**In FreshAirIQ:** edit the room and select **only the new helper** (`sensor.bedroom_window`) as the window/door contact – not the two single contacts as well, otherwise the window counts twice. With option B FreshAirIQ detects the three states immediately, with option A at the latest when the window is tilted for the first time.

---

## Diagnostics & privacy

FreshAirIQ keeps a limited technical diagnostic history locally. It is uploaded automatically to the FreshAirIQ diagnostics server (`diagnostics.freshairiq.com`, HTTPS) **only with your consent**; undecided or “No” means nothing is sent automatically. After the update the dashboard card asks admins once: “Share diagnostics?” – you can change the decision at any time under Settings → Privacy & diagnostics or Devices & services → FreshAirIQ → Configure. Once you agree, the default cadence is **“Daily”** and coarse **device/browser context** is included so Android, iOS, browser and rendering problems can be told apart; both can be changed.

Daily uploads happen at a fixed time per installation, spread over the whole day; before each upload the diagnostics server assigns a free slot. If the server cannot be reached, FreshAirIQ retries at most twice, 60 minutes apart; after the third failed attempt that package is dropped without a message and the next regular upload sends only newer data. A support package you send yourself counts as consent for that single upload and goes out at once.

Direct identifiers are removed or pseudonymized before upload. Diagnostics are intended for technical analysis, forecast/learning validation, and compatibility issues – not advertising or profiling. Free-text feedback is transmitted only when you explicitly submit it.

---

# Technical principles

FreshAirIQ is vendor-independent and works with Home Assistant entity semantics. Canonical ventilation physics is based on psychrometric quantities and remains separated from optional context sensors. Sensor latency, data quality, and measurement freshness are considered; unsuitable measurements should not become trusted learning evidence.

The project includes a Continuous Quality System with pure-logic tests, frontend/contract tests, release hygiene, and GitHub/HACS release gates. A release ZIP is only generated after the intended quality gates pass.

### When the checks run

- **Every release:** pushing a version tag starts [`release.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/release.yml). It first runs the full [`quality.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/quality.yml) – the Python suite with 100 % pure-logic line coverage, Python 3.14, the Home Assistant import checks, the real Home Assistant runtime tests with their coverage gate and the browser tests (Chromium, Android WebView, WebKit, Firefox) – checks that the tag matches `manifest.json`, and only then publishes the release with `freshairiq.zip`. Runs: [Release workflow](https://github.com/rupascha/freshairiq/actions/workflows/release.yml) · [releases](https://github.com/rupascha/freshairiq/releases).
- **On demand:** [`validate.yml`](https://github.com/rupascha/freshairiq/blob/main/.github/workflows/validate.yml) runs the same quality workflow for any branch when it is started by hand ([runs](https://github.com/rupascha/freshairiq/actions/workflows/validate.yml)). `quality.yml` has no trigger of its own, so a push to `main` does not run the test suite.
- **Every push, every pull request and daily:** [HACS validation](https://github.com/rupascha/freshairiq/actions/workflows/hacs.yml) and [hassfest](https://github.com/rupascha/freshairiq/actions/workflows/hassfest.yml).

A passed check or a coverage figure counts only with its run on the [Actions page](https://github.com/rupascha/freshairiq/actions). The gates themselves: [QUALITY_GATES_1.0.md](https://github.com/rupascha/freshairiq/blob/main/QUALITY_GATES_1.0.md).

### Local quality checks

```bash
python tools/quality_gate.py --profile local
python tools/build_release.py
```

### Updates

For Marketplace and HACS installations, published GitHub releases are the update source: the Marketplace and HACS install the installation archive `freshairiq.zip` of every release whose `hacs.json` names it (GitHub counts its downloads) and earlier releases from their source archive as before; `freshairiq.zip` can also be unpacked into `custom_components/freshairiq` by hand. The release tag and `custom_components/freshairiq/manifest.json` use the same version. Older releases can still be installed from the repository menu. Learning and history data are stored separately in Home Assistant storage and remain intact during normal updates.

### Removal

First remove the FreshAirIQ integration entry under **Settings → Devices & services**, then restart Home Assistant. For manual installations, `/config/custom_components/freshairiq` can then be removed.

---

## Project status

**FreshAirIQ · stable release**

FreshAirIQ is a stable release and under active development; feedback and bug reports are always welcome. Only the Freshy view is experimental. Forecasts and recommendations are decision aids for indoor climate and do not replace professional building, mould, health, or safety assessment.

Developed by **rupascha** for Home Assistant.
