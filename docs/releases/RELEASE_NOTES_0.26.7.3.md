# FreshAirIQ 0.26.7.3

Hotfix after 0.26.7.2. A CO₂ airing whose CO₂ hardly falls any more now ends with "Close" (GitHub #31), a phone that
already received a room push no longer gets it again only because the reason text changed (GitHub #33), the classic
start card lists every room that needs air, the two-contact window example no longer reports "closed" when a
contact is lost, automatic diagnostics go out at a fixed time of day from the diagnostics server, a running dehumidifier
is shown and keeps that airing out of learning (GitHub #34), and the automation lock takes several entities.
The README now starts with what FreshAirIQ does, a quick start for one room and the evidence behind its claims. No
change to entity IDs, services, events or card options; one new, optional setting; forecasts and learning stay as they
are.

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
- The README starts with what FreshAirIQ does, a demo picture, a quick start for one room (indoor temperature, relative
  humidity, room volume or dimensions, an outdoor reference; window contacts, CO₂, actuators and automatic diagnostics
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
