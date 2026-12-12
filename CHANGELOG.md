## 1.1.1

Hotfix for delayed live values, windows that closed by themselves, the room menu title and the cover restore after a
manual change. No change to stored options, entity IDs, services, events, YAML, card options or ventilation rules.

### Live values
- Dashboard and house map cards subscribe without Home Assistant's own resubscribe and renew both channels themselves
  when the connection is ready again. After a restart that reconnected before FreshAirIQ was loaded, the silent
  resubscribe failure left the cards on their last values until the page was reloaded.
- A "Connection lost" that arrives after the connection is back starts one new subscription at once; the retry pause of
  a failed attempt no longer renders the card after the channel is live again. A refused subscription drops the last
  live payload and shows the limited view with its notice.
- Dashboard card: a new Home Assistant connection object for the same entry ends the old live subscription, its ready
  watch and retry pause and subscribes exactly once on the new connection, also while every sensor state stays the same;
  late pushes, results and errors of the old connection are ignored and its payload is not shown as current.
- House live balance: a running session whose room sensor is briefly unavailable keeps its measured balance in the
  house sum, as in the room, instead of showing 0 ml.

### Windows
- House map: an automatic floor change waits while a room window or the menu is open and follows after closing.
- House map menu: the "Removable moisture" entry is gone; the same window opens from the moisture button at the top left.
- Dashboard card: a failed live update keeps the open window (scroll, stack, inputs) and shows the error code inside
  it; a window that cannot be drawn falls back to the dashboard and "Try again" opens it again.

### Covers
- A window session in which the cover was moved or commanded by someone else (app, automation, voice, device buttons)
  ends without moving the cover back and without an immediate sun-protection close. FreshAirIQ's own commands carry
  their own context; `call_service` events with direct or resolved targets are checked, so an "open" for a cover that
  is open already counts too. The next window session is handled as usual.

### Diagnostics
- Automatic diagnostics no longer lose records: a send ends after its third failed attempt (still at most three
  attempts, 60 minutes apart, per regular send) but keeps its records for the next regular send; the open batch is
  checked with the hub first (`GET /v1/status`) and resumed, sent again or rebuilt. Daily and weekly cadence unchanged.
- The automatic send selects its records from the daily files after its confirmed local position (write order, kept
  per daily file and stored only once the hub confirmed the batch; the hub's record cursor stays the wire contract),
  independent of the 24 MiB / 120000-record limit of the browser export (unchanged); bounded batches of at most 24 MiB,
  up to eight per regular send, each with its own upload slot. Records sharing a timestamp across a batch boundary
  and records written later with an older time are no longer passed over; a store that knows only the timestamp
  cursor gets its position once and a bounded recovery of what that cursor may have passed over. The batch metadata keeps the export window statistics and adds
  `transport.completeness` (contract 1: unconfirmed records/sessions, backlog age, known gaps with their cause);
  `full_retained_history` is true only when the batch holds the whole backlog.
- Records the hub refuses for good (400/413/422) are held back once and reported as a gap; a record larger than a
  chunk is left out with evidence; neither blocks later sessions. A refusal that is no record problem keeps the data.
- Boundaries of packages dropped by earlier releases are no confirmation: their records are sent again while still
  stored; a cursor already moved past a drop gets one bounded recovery batch (one send interval).
- Switching automatic diagnostics off notes the period also when no send ever succeeded (a failed first send, no
  send yet, a partial batch, a restart while off); it is never sent automatically later, also not after consenting
  again, neither its records nor statistics, notification attempts or D7 derived from it. A running automatic send
  stops before its next chunk. Periods without consent are kept bounded without ever being shortened.
- Local history: 30 days, now at most 200 MiB (was 100 MiB). With automatic diagnostics on, the size limit removes
  confirmed days first, then routine idle samples, then unconfirmed days (never the current day); every removal is
  kept as evidence. The export observation lists `truncation_causes`.
- Completed sessions carry `measurement_contract_version` 1, `measurement_gate_kind`, `measurement_evidence` and
  `learning_exclusion_reasons` (per use); the measurement gate itself, learning and every threshold are unchanged.
- Measured 7-day retention `test_dossier.retention_7d` (contract 2: activity 168 to under 192 hours after the cohort
  start, kept in `retention_7d.json`); an expired window without activity is `insufficient_observation`, not
  `not_retained`, unless an unload of the integration before the window and its next activity after it show that it
  did not run; `retained_7d_signal` stays the early return signal.
- A sensor state within the coordinator's sensor-recovery grace (for example every room without values right after a
  restart while outdoor values are valid) is no support incident any more; a lasting outage still is, with the same
  code and fingerprint. Support incidents carry `sensor_diagnosis`.

### Other
- FreshAirIQ is in the HACS default list since 11 December 2026 (hacs/default#14118). README (DE/EN) and
  `HACS_BETA_SETUP.md` describe the installation by search in HACS or the Marketplace; no custom repository is needed,
  existing installations stay as they are.
- Options: the room menu and the room reconfigure step have the static title "Room settings" / "Raumeinstellungen";
  the room name moved into the description (menu titles get no placeholders).
- Room action sensor: `freshairiq_room_payload.external_sensor_entity_ids` lists the configured external sensors per
  meaning (temperature, humidity, CO2, VOC, PM2.5, illuminance, wall temperature, surface humidity, references).
  Local attribute only, excluded from the recorder; not part of diagnostics or the live channel.

## 1.1.0

Mould protection with surface sensors (GitHub #37) and a reorganised options flow. No change to stored options, entity
IDs, services, events, YAML, card options or ventilation rules.

### Mould protection
- `surface_source.sensor_origin`: the registry platform decides; without a registry entry only a state carrying both
  `dewpoint` and `estimated_critical_temp` counts as `mold_indicator`, everything else as unregistered (external
  surface value). The decision does not depend on it.
- Exposure hour rows carry covered segments; `_last_24h` cuts the window at its real start (legacy rows prorated).
- `cold_points_step` counts a wall sample once per `last_reported` change, at the reported time.
- `advice` uses the unrounded `above_target` of the history.
- `compact_summary` (source, surface RH, level, fallback) in the trend records, the legacy compaction, the local export
  and the support package; no entity IDs.
- Dashboard overview: the maximum uses the effective `surface_rh` of rooms with `data_quality === "ok"`.

### Options flow
- Main menu: outdoor, home_setup, rooms, ventilation_settings, mould, air_quality_settings, devices_settings,
  notifications, energy, data_learning_settings, maintenance, model (Advanced), finish. Former menu step IDs stay
  reachable.
- Rooms: `room_select` → `room_menu` with the pages `room_basics`, `room_ventilation`, `room_mould`, `room_openings`,
  `room_devices`, `room_priorities`. A page merges only its own fields into the stored room and runs the shared
  `_normalise_room` validation. `edit_room_select` keeps the complete form.
- Room sections regrouped (exhaust fan device, control, run-on and lock together); sections accept fields sent in their
  former section and refuse unknown keys.
- House pages `closing`, `mould`, `learning`, `model`; `shading` on its own page; `missing` placeholders on air quality,
  notifications and room pages; effective minimum temperature with origin on the room menu.
- Dashboard hints name the exact settings path (threshold, VOC, PM2.5, illuminance, diagnostics sharing).

### Fixes in this build
- Brand images: only `brand/icon.png` (256 × 256) and `brand/icon@2x.png` (512 × 512) ship; logo and dark theme fall
  back to them in Home Assistant (hassfest reported the identical copies).
- Room pages: a section left out of a submission keeps its stored values (`_submitted_room`); an emptied field in a sent
  section is removed. Sections sent in the layout before 1.1.0 still clear the fields they held then. Validation errors
  show the submitted values again (add, import, sub-entry create and import, all room settings, outdoor air).
- A stored room-wide `reference_temperature` / `reference_humidity` pair stays the room's fallback when another page is
  saved; no editor writes a new one.
- Parallel dialogs: every options step starts from the stored state; a save applies only what was changed in the shown
  form (rooms by field, areas and open connections as sets); the same field changed elsewhere, or a changed heating system
  or operating profile behind a details page, shows the form again with `changed_elsewhere`. The opening form is bound to
  the contact's entity ID (`contact_removed` when it is gone); an area is removed only while it is still free
  (`level_in_use`).
- Mould protection: only the entity registry or Home Assistant's own `mold_indicator` platform proves a Mold Indicator;
  attributes do not. Exposure hours run on UTC (`…Z` keys), days on the local calendar; older local hour keys are read on.
- Covers: a room without its own direction inherits the house setting (`house` in the opening form); only an explicit
  choice is stored. The cover learning limit is one shared value (`cover_guard.learning_limit`, 0 % valid).
- Exhaust fans FreshAirIQ started for a removed room (options or sub-entry, also across a reload or restart) are switched
  off once no remaining room needs, holds or locks them.
- House map: layout and template writes report a failed write (`write_failed`); file, memory and revision stay. Unknown
  schema versions and broken collections are refused before normalising; a stored unknown format is not overwritten.
- Restoring the defaults keeps assignments and consent (`RESET_PROTECTED_OPTION_KEYS`); resetting the learning keeps
  `mould_exposure` and `surface_points`.
- PM2.5 and pollen sensors moved to Air quality → Outdoor air beside their blocks and limits (still entry data).
- Saving from an older form: fields the user left as shown take the current stored value before the step validates
  (`rebase_input`); the merged state is validated again before writing (`changed_elsewhere_invalid`). A retried form
  keeps what another dialog saved meanwhile. The native reconfiguration writes only the fields changed in its form, with
  the same conflict and validity checks. Rejected forms (opening contact, outdoor air at setup and reconfiguration) show
  the submitted draft.
- Areas: a new order applies to the areas the form showed (by stored id); areas added meanwhile stay; moving differently
  in two dialogs shows the current order with `changed_elsewhere`. Removing an area taken meanwhile is refused visibly
  also when no free area is left.
- Mould history: an hour bucket is kept while its real interval reaches into the 24 hours (older local hours in
  half-hour time zones).
- Parallel dialogs across validation errors: a field the user changed in the shown form stays a draft when the form
  comes back with an error, other fields take what another dialog saved meanwhile; an own change against a newer stored
  value stays a conflict. The opening form re-reads only its own room and contact.
- Room sub-entry: two wizards with the same name each create their room (`technikraum`, `technikraum_2`); an area
  removed while the wizard was open returns to the area choice (`level_removed`) and writes nothing; the same area stays
  refused until another one is chosen, and the draft (opening values of kept contacts, priorities) is kept.
- Mould protection advice: `advice` gets the cause the room's decision really applied (`hold_cause`: `air_quality` for
  an applied PM2.5 or pollen block, `reference_humid` for humid reference air, otherwise neutral) and names the reference air (`reference`: outdoor, neighbour, reference) and the
  airing path (`path`: window, fan, connection); the card wording follows both. Rooms carry `reference_kind`.
- Surface hours are stored with their UTC offset; both 02:00 hours of the autumn clock change keep their value. Hours
  stored without an offset are kept and read as local time.
- Exposure: an hour with more than `MAX_SEGMENTS` stretches keeps its time in at most 60 minute bins, bounded observed
  spans and up to `MAX_EVENTS` exact exceedance times; the minute cut by the rolling 24 hours counts only its part inside
  the window. Minute bins stored without spans count whole minutes only. Older compacted hours filter their exceedance
  times exactly.
- Close reasons, the close push, `freshairiq_notification` and its speech text name the reference air used ("Referenzluft"
  when its origin is not known).
- House "no airing needed" beside a room that cools: the house text speaks for drying and names the room
  (`local_cooling_room_keys`); house kind, room actions and push settings are unchanged.
- Mould warnings (push, `freshairiq_notification`, `freshairiq_mould_risk`) use value, level and source of
  `mould_protection` (`surface_rh_source` in the event); rooms without it keep their own figures; a missing value is not
  shown as a number.
- Notify calls wait for the service result (`blocking=True`, 30 s); an error is recorded for that recipient only and
  retried within the existing limits. Sent rows carry `delivery: service_accepted`.
- House push: delivery windows belong to the house recommendation phase (`house_recommendation_phase`, kind and rooms):
  an expired window opens no new one for the same phase (`house_delivery_expired_signature`), a new wording keeps the
  window and its recipients, air → wait → air starts a new phase. No sent row, no cooldown on expiry; markers and
  running windows written before are taken over.
- House push phase: kind and set of rooms; another room order (also of a stored phase) is the same phase, the event
  keeps the order. A house window written before the phases is bound at the first evaluation with a house
  recommendation, also with pushes off: by kind and rooms of its signature, not its text, while the house
  recommendation handled before it is still the last one (first attempt, recipients, expiry kept); a window of another
  recommendation is dropped, so a later phase never takes it over (also after a restart).
- Exposure: compacted hours keep bounded spans above the target (`a`); the cut minute counts the time above after the
  window start by them. Compacted hours stored without them count only the time above that cannot lie before the cut.

## 1.0.1

Two community requests, separate download and sending in both support windows and the running devices on the house map.
No change to entity IDs, services, events, card options, forecasts or learning; additive keys in the room action
sensor's `freshairiq_room_payload`.

### Automation lock on the start view (harryp)
- `freshairiq-card.js` `_automationLockHint`: the automation lock status entity is found by `freshairiq_entity_key ===
  "automation_lock"` and the card's `freshairiq_entry_id` (indexed states first, a full lookup at most every 30 s, then
  tracked as a relevant state); shown below the top bar of the classic and the IQ start view while `on`, with
  `active_lock_entities` (several sources) or `lock_entity` named by friendly name, else entity ID. Off, unavailable,
  missing or another entry's lock: nothing. New text key `lock.active`.
- House map: `freshairiq-house-view.js` `automationLock` / `lockChip`; the house card follows the lock in `set hass`
  (redraw when lock or sources change) and shows the chip in the status bar.

### Sensor IDs in the room action sensor (Osorkon)
- `sensor.RoomSensor._history_entity_ids`: `freshairiq_room_payload` gains `temperature_entity_id` (the configured
  `CONF_ROOM_TEMPERATURE` normalised with `climate_sources.entity_ids()`; only exactly one source that has a state or a
  registry entry, else `null`) and `absolute_humidity_entity_id` (entity registry, domain `sensor`, platform
  `freshairiq`, unique ID `{entry_id}_{room_key}_absolute_humidity`; the current entity ID after a rename, `null` while
  disabled or missing). Only in the attributes of the local action entity – not in the live channel, diagnostics or
  telemetry. The payload stays unrecorded.

### Support windows
- Dashboard card (support panel) and house map (`freshairiq-house-view.js` `supportBody`, called by `_supportBody`):
  the note on personal handling with a `mailto:` link first (`_supportNote`, shared), then the section "Download
  diagnostics file" with `#diagnostics-export` only, then "Send diagnostic data to support" with the required
  description (`#diagnostics-message`, 10–4,000 characters after `trim()`), the privacy note and `#diagnostics-send`,
  then feedback in its own section. Shared DE/EN text keys `support.note`, `support.export_*`, `support.send_title`,
  `support.message`, `support.privacy`, `support.placeholder`; the house map's own support keys that these replace are
  removed, as is the CSS of the side-by-side buttons.
- Export (local ZIP with JSON fallback), sending (`freshairiq/support-diagnostics`, cooldown, support ID) and feedback
  (`freshairiq/feedback/{entry_id}`) are unchanged; the download needs no description and works during the cooldown and
  without the hub.

### House map: moisture source, dehumidifier, exhaust fan
- `freshairiq-house-view.js` `activeMarks`: per room the symbols for `moisture_source_active === true`,
  `dehumidifier_running === true` and `configured_actuators.mechanical_exhaust_active === true`, placed inside the room
  and clear of the label (`_tagRows` records its box), door swings, open sashes and walls – a row above the label, else
  below, else the nearest free place, smaller in tight rooms. `markSvg` draws the moisture source as before and the new
  dehumidifier symbol; the exhaust fan keeps `fanSvg`. The steam of a moisture source starts at its symbol.
- CSS: `markpulse` (opacity) for active symbols, paused with the card, none with `data-still` or
  `prefers-reduced-motion`; `pointer-events: none`. Labels `Entfeuchter läuft` / `Dehumidifier running`.

### Fixes in this build and GitHub #36
- Support (both windows): the description lives in the form state (`_supportForm`, `freshairiq-card-data.js`) and survives
  focus changes, live updates, failed sends and reopening; a send in flight keeps the button off through redraws. Label,
  button and click follow one sending lock (`_supportLock`: the send in flight, `diagnostics_upload.support_cooldown_until`
  of the live data and `cooldown_until` of the answer) – an active lock shows its remaining minutes right after a reload,
  sends nothing and frees the button when it ends. The download stays available.
- `telemetry_reports.async_submit_support_diagnostics`: one manual send per diagnostics client – the lock is taken before
  the first await and released after the send including the stored cooldown, on failure or cancellation; a parallel
  request gets HTTP 409 `{"accepted": false, "reason": "support_in_progress"}` before the Hub is asked (shown as
  "Diagnose wird bereits gesendet" / "Diagnostics are already being sent").
- Automation lock: resolved for the loaded config entry only and looked up again at once when the entity is new, renamed
  or gone (no 30 s wait); the dashboard card follows lock, sources and their names with the HA update itself. Long names
  and entity IDs wrap at 320 px.
- House map symbols: the last resort stays inside the room – smaller symbols around the state dot (kept clear like the
  label), never outside the outline; tested in a 1 × 1.5 m room at 320 px.
- `coordinator_room._monitor_only_room_result`: `dehumidifier_running` and `configured_actuators.mechanical_exhaust_active`
  with the same device checks as a calculated room (display only). The golden master was re-recorded for these two keys
  in monitor-only rooms; persisted state and all other outputs are unchanged.
- GitHub #36: `notification_policy.companion_tag` / `room_push_tag` / `house_push_tag`; the tag travels the recipient chain
  to `_send_target` and is set as `data.tag` only for direct `notify.mobile_app_*` services – one per config entry and room
  for ventilate, cool and close (and their reminders), one for the house recommendation (ventilate, pollen wait, close).
  Warnings, status messages, summarised reminders, `notify.send_message`, other services and groups are unchanged.
- `quality.yml`: PyYAML in `core-quality` and `python-compatibility` (`tests/test_release_publish_100.py`).

### Tests
- `ha_tests/test_cov_setup_and_platforms.py`: the two payload IDs, rename, disabled entity, missing and several sources.
- `frontend_tests/support_description.spec.mjs`, `house.spec.mjs`: separate sections DE/EN, complete texts at 320 px
  with and without keyboard, scrolling and closing, download without description, during the cooldown and without the
  hub (replaces the side-by-side test); lock chip live; symbols live per room, all three at once, placement at 320,
  412 and 1000 px, taps through to the room, pulse and reduced motion.
- `frontend_tests/live.spec.mjs`: the lock hint live in the classic and the IQ view, DE/EN.

## 1.0.0

First stable release after 0.26.7.2 (0.26.7.3 was not published; its changes are part of this release): the CO₂
plateau close (GitHub #31), repeated room pushes while the reason text changes (GitHub #33), further rooms under "Räume & Ziele" on the classic start card (simon42 #339), the two-contact window
example, automatic diagnostics at a permanent daily time assigned by the diagnostics hub (GitHub #34 also: a running
dehumidifier) and several sources for the automation lock (simon42 #343). No change to entity IDs, services, events or card options; one new
option (`automation_lock_pauses_notifications`, default off);
forecast and learning model are unchanged. Additive room memory: `co2_reports` (the open CO₂ series of the running airing)
and `co2_goal_missed`. Also in this release: CO₂ waits at the minimum airing temperature, drying laundry is detected from a
longer humidity trend, clearer setting texts in German and English, the live moisture tile and the floor order of the room
overview; additive payload key `level_sort_order`.

### CO₂ plateau close (#31)
- `coordinator_room._track_co2_plateau`: the first CO₂ report after opening (`measurement_frame.state_reported_at`) is the
  base; every later report with a later timestamp judges the interval since the last valid report once, from its real
  length (ppm/min). `goals.co2_airing_exhausted`: little benefit inside `co2_release_ppm` <= CO₂ < `co2_warn`, no fall
  faster than 20 ppm/min, no rise faster than 10 ppm/min, release level not reached within 2 min. Two consecutive such
  intervals (`CO2_CONFIRMATIONS`) release the hold after `min_duration_min`; an effective fall or a clear rise ends the
  series; an invalid value, another sensor or another airing discard it. No minimum or maximum spacing, no time window.
- `model.RoomInput.co2_plateau`: ends the hold band (`_co2_state`) and blocks the goals-reached close; a CO₂-only airing
  closes with `CO2_PLATEAU_CLOSE_KIND` / `CO2_PLATEAU_CLOSE_REASON` unless critical CO₂, mould protection, a source,
  cooling, `keep_drying` or a humidity goal the drier air still serves keeps it open; fans only release the hold. The
  physical close reasons keep their priority.
- The CO₂ latch is cleared on the plateau, so CO₂ asks for air again only from `co2_warn`; the goal row keeps the release
  level as open target (`co2_goal_missed`). Floor and house keep the room's close (`consolidation`) and name it
  (`close_wording.close_cause`, push text in `language_confidence.ROOM_CLOSE_TEXT`, English in `text_en*`).
- Only an airing with a real CO₂ need is judged: the hold band started at the warning threshold (`co2_lead_latched`) or
  an already released series. A manual airing at a constant 690 ppm (warning 1000 ppm) never forms a series, never closes
  for CO₂ and never shows a missed target of 600 ppm.
- Time stamps are checked before they are compared (`_aware`): a naive or invalid session start or report time from
  older data suspends the CO₂ check of that airing (no series, no release) and the coordinator update goes on; a stored
  report time that cannot be compared starts the series at its base again.
- Golden master re-recorded: the room memory of the CO₂ rooms during their airings gains `co2_reports`; all published
  data identical.

### Room push: no repeat while only the reason text changes (#33)
- `notification_policy.push_message`: a room recommendation is one message while room, action (`event`) and
  recommendation episode (`action_notified_at`) stay; its ledger signature no longer contains the text. A new reason
  text keeps the recipients that accepted it and the first attempt; only open recipients are tried again, within the
  30-minute retry window counted from the first attempt. Cooldown, retry window and new recommendations as before;
  messages tied to no recommendation keep their text signature. Reproduced with v0.26.7.2 and the first 0.26.7.3 build
  (recipient A got the push on every evaluation).
- Update: `delivery_ledger(..., adopt=True)` takes over the open ledger 0.26.7.2 wrote for the same key and episode (its
  text signature) under the new signature, with its accepted recipients and first attempt – A gets nothing more, B one
  push within the original retry window, none after it. Checked with a ledger written by the v0.26.7.2 code.
- A ledger is taken over under a changed signature only when it names the current recommendation (episode). A
  0.26.7.1 ledger has no episode: it is kept only with the same signature and when it was not written before the
  current recommendation began; a provably new recommendation (another episode, or one that began after the last
  attempt) discards the old delivery history of that room action, also with the same text. Direct update from
  0.26.7.1: after the old partial delivery and "Ventilate → Wait → Ventilate" both phones get the new recommendation
  exactly once. Quiet hours, recipient filters and the original retry window are unchanged.

### Automatic diagnostics: spread over the day, slot from the hub
- `diagnostic_transport`: the daily/weekly upload time is a stable second of the whole local day per installation
  (was 00:30–06:00); a time missed while Home Assistant was off is taken up after the restart. `upload_due`,
  `daily_upload_time`, `last_daily_upload_time`, `next_daily_upload_time`, `next_upload_check`; `retry_after_seconds`,
  `upload_slot`, `slot_phase`; `OUTAGE_RETRY_SECONDS` (1 h), `OUTAGE_MAX_ATTEMPTS` (3).
- `telemetry` / `telemetry_slots` (new mixin, keeps `telemetry.py` within the line limit): a due automatic upload gets a
  stable `request_id` and asks `POST /v1/diagnostics/slot` first (no diagnostic data); export and upload start only
  once the slot is open, chunks carry `X-FreshAirIQ-Slot-ID`. Slot, pending upload (`upload_request_id`) and failed
  attempts are kept in the existing store; after a restart the client continues, a missed slot is asked for again.
- The open batch is stored with its `batch_id` and chunk IDs (`open_batch`, chunks in the own store
  `freshairiq.diagnostics_open_batch.<entry>`); an interrupted send – also after a restart – completes the same batch,
  confirmed chunks are answered by the hub's idempotent receive. `last_record_cursor` and `last_success_at` move only
  when the hub reports the batch as complete for the same `batch_id`; with `complete: false` (a restored hub database,
  a lost confirmation) the stored batch is sent again with the same chunk IDs. Success and cursor are stored before the
  local batch file is removed (before, an interruption after chunk 1 plus a restart brought 9 of 10 records to the
  analysis).
- Hub unreachable, timeout, a slot refused again after one renewal, or an error without a time hint: a failed attempt.
  Each automatic diagnosis has its first attempt and at most two retries, 60 minutes apart; the deadline is computed and
  compared in UTC (a DST change neither shortens nor stretches it). A valid slot, a later slot offered by the hub and
  `Retry-After` are planned waiting. The third failed attempt drops the open package, its slot and retry silently – no
  push, dashboard or Home Assistant message – and stores the send as finished (`upload_settled_at`) without recording a
  success; also after a restart it does not start again. The next regular send builds a new package; the local history
  stays and the hub expires the incomplete batch.
- Consent is checked again after preparing the export and right before every chunk POST, including the retry after a
  401; a withdrawal ends the open automatic send and its timer. A hub without slots (before 0.3.3.99, HTTP 404/405)
  receives the upload as before. Manual support send and feedback keep their interfaces.
- Status: `next_scheduled_upload` (slot, retry or next daily time), `next_upload_slot`, `upload_slot_valid_until`,
  `upload_pending`, `open_transmission`, `last_dropped_upload`; the support panels of both cards show the next time.
  The option `daily` is shown as „Täglich“ / "Daily" (was „Täglich nachts“ / "Daily at night"); value and frequency
  are unchanged.
- Counterpart: Diagnostics Hub 0.3.3.99 (slot endpoint, shared upload limit, load check before reading a chunk).

- The attempt is stored before anything is sent (`upload_attempt`: number and UTC time; waiting for a reserved slot is
  no attempt); without a stored marker nothing goes out (`store_failed`). After a restart or a failed write an attempt
  whose outcome was never stored counts as failed – the third one ends the send without sending again, and the drop is
  stored once storage works again. The local batch file is removed only after the state is stored (`_batch_obsolete`);
  a failed `_save_state()` keeps batch ID, chunks and progress for the resume and is written again with the next check.
  Success is reported only when the hub confirmed the complete batch and cursor and success are stored.
- Retry deadlines, timer candidates, slot windows and the daily send time are compared as absolute instants
  (`_same_time_basis` normalises to UTC; a daily time inside the skipped spring hour is the real instant one hour later).
  Failure on 25.10.2026 02:30 CEST: no attempt at 02:45 CEST, due at 02:30 CET.

### Permanent daily time from the hub
- Daily mode books the installation's time once with `POST /v1/diagnostics/schedule` (authenticated; `schedule_id`,
  `daily_minute_utc`, `next_upload_at`) and stores it (`daily_schedule`). The daily send waits until it is stored, then
  runs every day at the same UTC minute (shown in Home Assistant's local time, status `daily_upload_time`). A time missed
  while Home Assistant was off is not caught up (no collection of missed days at a restart); booked again only when the
  assignment is missing or revoked (409 `schedule_revoked` on the slot request, which then carries `schedule_id`).
  Without a valid stored assignment nothing is sent daily: a failed booking – also 404/405 of a hub without the route –
  is asked again an hour later, without a restart (timer). A time that passed before Home Assistant started is skipped
  (slot 14:35, start 14:55: the next send is the next day's); a send begun before the restart goes on with its stored
  retry. Weekly and error modes and manual support stay as they were.
- Existing installations switch over at the first start after the update: the old daily timer stops before the booking,
  a send that only waited for its old (e.g. 03:00) time or one-time slot is replaced, a begun one keeps its package and
  retry counter; installation ID, registration and settings stay. The first send under the assignment comes no earlier
  than 20 hours after the last one, so the switch adds no upload and no analysis; an unreachable hub only delays it.
- A due daily send is opened together with moving the assignment to the next day, in one save before any network
  attempt; a needed registration is part of the attempt and is stored before it goes out. The onboarding grace gives
  back the attempt of a registration-only run.
- An unclear outcome of the last attempt asks the hub for the exact batch (`GET /v1/status?batch_id=…`); a batch it
  accepted completely moves the cursor on. A dropped package is never reported as sent; its progress is kept apart
  (`dropped_record_cursor`) and its records are not sent again with the next regular send. When all three attempts already
  fail at the slot request, its record boundary is the last record up to the first attempt (`package_bound_at`); the
  records are read once, at the drop, never while waiting for a slot. The local ventilation log and the cursor of the
  last successful send stay as they are. Without readable local records at the drop the time bound stays
  (`dropped_record_bound_at`); it is applied to the same export the next package is built from, so a failed read sends
  nothing and keeps the bound stored, and only records up to and including it are skipped (also after a write error
  or a restart).
- The first chunk goes out only once the package file, its batch ID and the state are stored; a failed write is a failed
  attempt without a send. A stored batch whose package file is gone is settled with the hub's status of that batch:
  complete there takes over the stored cursor, unknown there builds the package again, an unclear answer is a failed
  attempt – never a new batch from the same records.
- 409 `schedule_revoked`: a new assignment is booked and stored first; the open package and its retry counter stay, no
  chunk goes out meanwhile, and the slot request goes on with the new `schedule_id` (also after the first confirmed chunk).
- A failed read of the diagnostics store (I/O error, unlike a missing store) no longer counts as an empty store: nothing
  is written over it – also not at stop or reload –, nothing is booked or registered, and the read is tried again with
  every check; then the same time, token, open package and retry counter go on.
- Counterpart: Diagnostics Hub 0.3.3.99 – daily assignments (table `diagnostic_daily_schedules`, spread over 24 hours
  by occupation per hour and minute and the measured load, minute limit, atomic), analysis places reserved before the
  body is read (`diagnostic_admissions`, header `X-FreshAirIQ-Batch-ID`), batch status for the client.

### Dehumidifier (GitHub #34)
- The room's dehumidifier is listened to: switch and fan count when `on`; a humidifier when `on` and – if it reports an
  activity – `drying` (`idle` is not running). Room views show „Entfeuchter läuft“ / "Dehumidifier running" while it
  runs (room payload `dehumidifier_running`); no hint to switch it on while it runs.
- A run during a window airing – also a short on/off between two evaluations (noted at the state event) and a device
  already running when the window opens – keeps the whole airing out of the learned model, IQ2 and the learning-relevant
  forecast validation (`session_dehumidifier_seen`, kept until the airing is completed and over a restart; room field
  `learning_dehumidifier_run`). Display and ventilation log stay; the next airing without it learns again.
- The run is tied to the physical opening: every start and end of a run is stored with its time (`dehumidifier_run_at`),
  and a new airing counts a run at or after its physical opening – also an on/off or a stop before the first room
  evaluation. `_async_source_changed` is a Home Assistant callback again (immediate refresh and contact confirmation).
- The time of a run is the time its activity changed (`last_updated`): a humidifier that stays `on` and only switches its
  action idle → drying → idle after the opening counts as well, also before the first room evaluation.

### Automation lock: several sources, optional message pause (simon42 #343)
- „Benachrichtigungen & Energie → Automationssperre“ takes several entities (`EntitySelector`, `multiple`); the option
  key stays `automation_lock_entity` and now holds a unique list. An old single value is read and preselected; an empty
  selection removes the lock. Domains: input_boolean, switch, binary_sensor, timer, schedule.
- `actuator_control.lock_entities()`, `automation_lock_state()`, `configured_automation_lock()`: one evaluation for
  controller, status entity and notifications. `on`, `true`, `active` and `paused` lock; missing, `unknown` and
  `unavailable` sources count as inactive; the lock ends only when no source is active.
- `binary_sensor.*_automation_lock`: unique ID and the single attributes stay (`configured`, `lock_entity`,
  `lock_entity_state` = first source); with several sources also `lock_entities`, `active_lock_entities`,
  `lock_entity_states`. The first saved source enables the entity once if the integration had disabled it (a disable by
  the user stays); a saved change of the sources rebinds the listeners of controller and status entity at once.
- New option „Lüftungsmeldungen ebenfalls pausieren“ (`automation_lock_pauses_notifications`, default off): while the
  lock is active the regular ventilation pushes and their `freshairiq_notification` events for room, house, reminders and
  night strategy pause, also on the separate house and night paths. Sensor and mould warnings, dashboard
  recommendations and diagnostics go on. After the lock only the current situation is reported; nothing is caught up.

### Diagnostics Hub 0.3.3.99: analysis places before reading
- A new batch (`X-FreshAirIQ-Batch-ID`) secures a place before its body is read; queued/analysed batches and admitted
  ones still being received count together against `UPLOAD_QUEUE_LIMIT`, atomically across processes. A full queue
  answers 429 with a later slot and `Retry-After` (`analysis_queue_full`), which the client treats as reserved waiting.
  The resume needs the same installation and batch ID; an old, incomplete batch lets no new one through.
- Clients without the batch header (before 0.26.7.3) take the same place once their batch ID is read, before anything is
  stored, so old and new clients share one limit (each waiting, running or admitted batch counted once).
- RAM pressure and a missing upload permit are checked before a place is taken: a refused upload holds no place; a
  begun batch keeps its place and resumes.

### Dashboard and house map
- Room overview (E08): a render of the same view takes the list position from the old DOM, also before its scroll event
  fired (WebKit jumped back 120 px on a live update); a delayed restore re-applies only a position WebKit dropped (0) and
  never overwrites a newer one. The room anchor on a view change and the WebKit restore stay.
- Room overview (E08): the room anchor is measured without the press effect (`.clickable:active`, scale .985). A tap held
  until release left the room scaled when its click fired, so every Back put the list 1 px higher (reproduced in
  Chromium and the Android WebView; regression test with a held press).
- House map: a plan width that changes with its labels refits once instead of redrawing every frame (WebKit never became
  idle; UI01/UI02 ran into the 30 s limit).
- Room action entity: the per-room `history_14d` travels over the live channel only (`VOLATILE_ROOM_KEYS`), so the local
  day change no longer writes a recorder row for the room. Without the live channel the room view loads it from the
  existing room history API (`history_14d`, no recorder query); unknown values show as unavailable, not as zero.
- House map: at 360 px the floor button („Obergeschoss“) and the „Räume“/menu buttons no longer overlap; the bar wraps.
- The automation lock status entity of an update is enabled before the platforms are set up (no reload; the first
  setup succeeds).
- House map, 17b: in "auto" the card opens on the floor with the most relevant action that already exists, after the
  first complete match of plan and live recommendation (also when the plan arrives after the rooms, and when the card is
  opened again); an active manual lock is kept. `focusDecision` moved to `freshairiq-house-panels.js`.
- Room charts, 07b: points are placed by their real measurement time (uneven gaps keep their width); start, middle and
  end carry date/time marks in local time; on narrow cards the middle mark is left out.
- Mould tiles, 09f: the percentage is named by its source – room air humidity, surface humidity estimated or from Home
  Assistant's mould indicator (`surface_rh_source`) – and the risk level stands apart from it.
- Freshy, 16: scope and chosen rooms come from the canonical payload as in Classic; further rooms with their own need to
  air are listed after them and marked when they should wait; "house · all rooms" only when the house decision covers
  every room.
- Feedback, 05b/05c: a button copies the shown feedback ID (with a confirmation; the ID of the entry shown). Drafts are
  kept in the browser session per Home Assistant login, entry and type (`freshairiq-feedback:<user>:<entry>`), shared by
  the dashboard card and the house map, restored after a reload, kept on a failed send; a confirmed send clears exactly
  the version sent.

- House map: a width change of any size refits map, weather background, wind and plan in the next render (changes up to
  24 px were ignored, so the weather layers kept the old size when the card grew from 348 to 371 px); a height-only change
  of the window (rotating, browser bars) refits the weather sky as well, without side stripes. The wide card measures the
  real `.map` width when the side column is shown or hidden and refits until the size is stable – no jump of the plan with
  the next data packet (WebKit: 417 → 612 px).
- House map, live moisture tile during an airing: the amount in line 1, the time below it in line 2 of the same tile
  (`⏱ 88 Min. über Ziel` / `⏱ 88 min over target`, `⏱ noch 5 Min.` / `⏱ 5 min left`); the line stays reserved while no
  time is known. The tile takes the room its two lines need; on narrow cards (content width 301–380 px) both top tiles use
  smaller inner spacing, so tile and weather stay side by side at 348 and 371 px; when they do not fit in one row the
  weather tile moves below the live tile, right-aligned, and returns beside it when the card grows again.
- Classic card, "Räume → Raumübersicht": the floor blocks follow the order saved with "Bereiche sortieren"
  (`level_sort_order`, additive, the stored untranslated floor values; older payloads fall back to `levels`). A live
  update of an open overview moves the existing floor blocks by their floor value, so every room card stays once under
  its floor and keeps clicks, focus and scroll position.

### Room messages and instructions
- 13a: cooling messages are season-neutral ("Kühlen durch Lüften sinnvoll") and state where the moisture goes with its
  sign ("dabei kommen etwa 40 ml Feuchtigkeit herein (Raumfeuchte +40 ml)"); the cooling logic is unchanged.
- 15: opening instructions name windows and doors ("Bad: Fenster öffnen", "Bad: Fenster gekippt lassen" when the room is
  tilted) – never entity IDs or technical contact names such as "… Opening state"; doors, several openings (with their
  direction when the names are the same) and contacts without names included. German and English.

### CO₂ at the minimum airing temperature
- A room at or below its minimum airing temperature whose openings are confirmed closed and that is not being aired no
  longer gets an opening recommendation for CO₂ alone: it waits with the temperature reason
  (`_co2_wait_at_temperature_limit`). The CO₂ value, warning and goal stay visible; the goal is not achievable now, so
  room, floor, house and pushes all stay on "Wait" and the main recommendation names the temperature limit. Critical CO₂,
  critical surface humidity, humidity and cooling keep their own recommendations; open, tilted, unknown or unavailable
  contacts never trigger this hold, and another room with its own need to air can still be chosen.

### Drying laundry and the repeat cooldown
- For the configured source "laundry_drying" a separate, longer trend of the real humidity reports
  (`humidity_reported_at`, up to 40 reports in 120 minutes, only while every outside opening is closed and only reports
  after the confirmed close) detects a slow, steady rise of absolute humidity without a heat source – with irregular
  battery sensors and with or without an inner door contact. A single jump, noise and a flattening rebound after an
  airing are not detected; the fast 3–8 minute detection is unchanged.
- While a moisture source is active in a room, that room's repeat cooldown (`repeat_recommendation_cooldown_min`) does not
  hold its recommendation back – room, house and push. After the source ends, only the rest of the regular cooldown from
  the real end of the last airing applies; the configured duration and time stamps are kept.

### Settings texts (German and English)
- The minimum airing temperature is named "Mindesttemperatur beim Lüften – Hausstandard / dieser Raum" / "Minimum room
  temperature while airing – home default / this room" and explains the home default, an empty room field, 0 and a room
  value. All visible setup, options and room dialog texts were checked against their schemas and use: `surface_factor`
  now describes its effect the right way round, truncated German help texts (room temperature and humidity sensors, gas,
  district heating and heating oil prices, district heating efficiency) are complete, the CO₂ release level is told apart
  from the warning and critical thresholds (0 = automatically 50 ppm below the warning threshold; the early end of a
  CO₂ airing with little benefit is explained), planned duration, minimum duration, stabilisation and repeat cooldown
  are kept apart, and `repeat_min_benefit_ml` no longer promises conditions the cooldown does not use. Keys, defaults and
  form structure are unchanged.

### Fans and diagnostics
- Automation lock: FreshAirIQ's own fans that are switched on while the lock is active are switched off as well.
- Withdrawn diagnostics consent or reporting switched off stops the automatic delivery of locally retained error reports
  before the queue is taken and before every send; what was not sent stays queued. Retained error reports are redacted
  like the automatic upload.

### Outdoor temperature (02a)
- Setup, reconfiguration and options take several outdoor temperature sensors (a single stored ID stays valid and a
  single choice is stored as before; each ID once). Every valid reading is converted to °C and the mean is used; one
  remaining valid sensor is used alone; with none the weather value applies as before. All chosen sensors are used for
  updates, availability, repair issues and the final measurement; the reference's time basis comes from the sensors
  actually used. The repair references name every chosen sensor also next to a weather entity; with no valid sensor the
  temperature and its measurement time both come from the weather entity, so a fresh weather value stays fit for learning.
- 05c: a confirmed feedback clears only the sent revision of its type; another type edited during the send and a newer
  edit of the same type stay (dashboard card and house map, also after a reload).

### Rooms imported from Home Assistant (GitHub #35)
- Both import dialogs keep „In Berechnungen einbeziehen“ / "Include in FreshAirIQ calculations" off by default and now
  say so before saving: the room stays visible, its FreshAirIQ room sensors show as unavailable even with valid
  readings (the Home Assistant sensors stay usable), and the switch can be turned on now or later under "Edit room".
  Manual rooms and stored rooms keep their setting. AUTOMATIONEN.md, AUTOMATIONS.md and INTERFACES.md: `monitor_only` is
  an internal room status; `sensor.<room>_action` is `unavailable` then.

### Classic start card (simon42 #339)
- `_intelligentPanel()` passes the selection plus every further calculated room with "Ventilate" / "Ventilate for
  cooling" (sorted as the cards, deduplicated by key) to `_decisionGoalOverview()`; rooms without goal data get a row with
  their action, rooms held back by the house "Lüften möglich · noch warten" (`iq.room_waiting`). The counter is the number
  of rows. House goals, forecast and scope stay with the selection.

### Two contacts on one window
- README, README_EN, README_DE, docs/AUTOMATIONS.md and docs/AUTOMATIONEN.md: the state template reports `unknown` unless
  both contacts are `on` or `off`; the YAML availability checks for valid `on`/`off` values.

### Documentation
- README (Marketplace/HACS page) rebuilt: logo, what FreshAirIQ is for in two sentences, a house map picture of this
  release with demo data (estimated air path marked), one Buy Me a Coffee button, the three cards (house map, Classic,
  Freshy as the only experimental one, to become more compact), a short grouped feature list (airing with the moisture
  let out, how much the room cools down and the estimated reheating cost from heating type and energy price; covers that
  open with the window and sun protection ahead of direct sun in summer mode; the ventilation log as PDF or CSV), a
  one-room quick start that names the house map as one of the three cards, IQ2 evidence with its limits, diagnostics & privacy, when the release, manual, HACS and hassfest checks run. The
  beta status is gone; README.md and README_EN.md stay identical in English, README_DE.md is German again, both link each
  other below the title and show only pictures of their language. New pictures: `docs/images/house_map_marketplace_de.png`,
  `docs/images/house_map_marketplace_en.png`, `docs/images/buy_me_a_coffee.png`; `docs/images/house_map_sunny_*.png` now
  shows the wide card with the weather beside the plan. QUALITY_GATES_1.0.md: test triggers and the edge check corrected.
- README, README_EN and README_DE open with the full original branding artwork of their language
  (`docs/freshairiq-branding-official-en.png`, `docs/freshairiq-branding-official.png`) at 200 px; BRANDING.md names the
  assignment.
- Not reproduced: the 9.36 m³ bathroom case and the 22-minute case with a minimum temperature lowered to 14 °C – their
  inputs are not available; the close logic is unchanged.

### Tests
- `frontend_tests/house.spec.mjs`: "two cards show different floors independently" waits until each card has drawn its
  floor (the rooms on its plan) instead of reading the floor after a fixed 300 ms; a stored "all floors" of an older
  version still falls back to the card's start floor, the first card stays unchanged.
- `.github/workflows/quality.yml`: Jinja2 is installed in both pure Python jobs (core-quality, python-compatibility); the
  template tests render the documented examples with it.
- `tests/test_notification_hotfix_026505.py`: 90-minute cooldown, two recipients, a new reason text on every
  evaluation – A gets exactly one push, B one when it comes back within the retry window, none after it; direct update
  from 0.26.7.1 and ledgers of another or no recommendation.
- `tests/test_diagnostics_client_runtime_025022.py`, `tests/test_diagnostics_transport_025022.py`,
  `tests/test_arbeitsauftrag_20261014_nightly_uploads.py`, `ha_tests/test_cov_telemetry.py`: slot flow, later slot,
  three attempts 60 minutes apart across a restart and the DST change and no fourth one, the next regular send with a new
  package, an interruption after chunk 1 plus restart and a restored hub (all 10 records analysed once), a crash between
  storing the success and removing the batch file, Retry-After and a busy hub without failures, an expired slot in the
  middle of a batch, a hub without slots, consent withdrawn during the export and before a chunk retry; a hub that
  accepted while the local write failed plus a restart (same batch ID, analysed once), the attempt marker, a failed save
  of the drop plus restart (no fourth attempt), the October and March change, a reserved slot across a restart.
- `tests/test_automation_lock_026700.py`, `ha_tests/test_automation_lock_026700.py`, `ha_tests/test_cov_notifications.py`:
  several sources, the later enabled status entity and a changed source in a running Home Assistant, the message pause.
- Release candidate: `tests/test_diagnostics_client_runtime_025022.py` (404/405 route asked again without a restart,
  restart skip, slot-request drop boundary), `ha_tests/test_cov_coordinator_a.py` (real state events, several outdoor
  sensors), `ha_tests/test_cov_coordinator_b.py` (dehumidifier before the first evaluation), `ha_tests/test_config_flow.py`,
  `ha_tests/test_cov_options_flow.py`, `ha_tests/test_cov_http_apis.py` (room history contract), `ha_tests/test_automation_lock_026700.py`
  (update case with a full diagnosis), `frontend_tests/house.spec.mjs`, `action_semantics.spec.mjs`, `feedback_draft.spec.mjs`,
  `house_design.spec.mjs` (contrast per design and window).
- `ha_tests/test_cov_telemetry.py` (support package with an anonymous installation ID), `ha_tests/test_recorder_load_026503.py`
  and `tests/test_recorder_load_026503.py` (day change), `frontend_tests/e08-scroll.spec.mjs`, `frontend_tests/house.spec.mjs`
  (state symbol or capsule checked by meaning), `frontend_tests/house_design.spec.mjs` (one test per window, refit once).

### HACS review (hacs/default#14118)
- Support diagnostics: `FreshAirIQSupportDiagnosticsView.post()` and `FreshAirIQFeedbackView.post()` check
  `request["hass_user"].is_admin` first – no user 401, a non-admin 403, before any export or hub call. The support
  package uses `build_analysis_export()` like the automatic upload (redacted metadata and records, client-context option
  respected); room and floor labels, entity IDs and exact device models no longer leave Home Assistant. The local
  diagnostics export is unchanged. Tests: `tests/test_diagnostics_client_runtime_025022.py` (gzip body checked),
  `ha_tests/test_cov_http_apis.py` (403 for a non-admin on both endpoints, admin send).
- House map weather: `weatherSvg()` writes `data-weather` with attribute escaping. Test: `frontend_tests/house.spec.mjs`.
- Room tile icon: `roomVisual()` accepts a configured icon only as `^mdi:[a-z0-9-]+$`, otherwise the default symbol; the
  `icon` attribute is escaped. Test: `frontend_tests/action_semantics.spec.mjs`.
- `tests/test_issue29_co2_release_026700.py` (interval check, model, aggregate, coordinator replays: 20/25 s and 2/7 min
  spacing, refreshes, same value, fall in between, sensor failure, warning threshold, new airing, humidity goal, manual
  airing without CO₂ need, naive time stamps),
  `ha_tests/test_co2_airing_026504.py`, `frontend_tests/action_semantics.spec.mjs`,
  `tests/test_hotfix_025204_three_state_openings.py` and `ha_tests/test_geoeffnet_template_026502.py` (rendered templates).

## 0.26.7.2

Release after 0.26.7.1: the close on an exhausted benefit with slowly reporting sensors (GitHub #30), the room push naming
the real close reason, and the wind and weather animations of the house map. No change to entity IDs, services, events or
card options; the new room fields `close_check` and `close_benefit_basis` are additive. Forecast, learning model, sensor
contracts and stored settings are unchanged.

### Close on an exhausted benefit with staggered sensor reports (`room_close_strategy.py`, #30)
- Second confirmation path for `benefit_exhausted`: a new value of one room channel next to an older value of the other
  (frame `uncertain` or `held`) counts once when the uncut `benefit_next5_ml()` plus `held_benefit_margin_ml()` stays
  below the room's threshold. The margin combines the possible drift of the older room channel (temperature: reporting step
  plus rate; humidity: reporting step plus rate) and the age and pair offset of the reference; the readings must stay usable
  for the five minutes the benefit refers to.
- Both constant-channel cases: new humidity values with an unchanged temperature, and new temperature values with an
  unchanged humidity. Only a new value of the running airing counts (time stamp after the opening and after the last counted
  report of that channel, value different from the report before); repeated values, coordinator refreshes, substituted time
  stamps and reports after the close are no evidence. Two different real reports remain the safeguard; a report is counted
  once, also when a later report of the other channel makes the pair excellent.
- A working sensor is not blocked by the time stamp of its unchanged channel alone: when the same logical sensor has just
  reported the other channel, the older channel's age no longer rejects the frame (a frame `stale` only by that age is
  accepted); its drift is counted up to the age a held pair may reach. Detected outages keep their rules.
- A clear counter-measurement ends the series: a staggered report whose benefit minus its margin reaches the threshold
  resets the confirmations (8 → 60 → 8 ml, threshold 24 ml: the last report is the first new confirmation). A report whose
  possible error reaches across the threshold is unclear and decides nothing. Regular frames keep their rule.
- The extra path never lifts a close and never resets or skips regular confirmations. The stored check records the path
  (`basis` `regular`/`staggered`); a close with basis `staggered` is withdrawn with its extra-path confirmations when its
  readings turn stale or unavailable; other close causes keep their priority.
- Grade boundary: `uncertain` (pair up to 180 s apart) is accepted like `held`. The regular path keeps
  `excellent`/`acceptable`, the 90 s limit and two confirmations.
- New per-room state `session_close_check` (code of the check; per room channel the report seen last and whether its
  value was new).

### Exhaust fans shared by several rooms (support diagnosis 19./20.11.)
- A failed switch-off ends once every device it was sent to reports off (`settle_failed_off`, `off_targets`): the old
  "could not be switched off automatically" no longer returns when another room starts a shared fan later. The failure
  stays in the fan trace (`failed`, later `confirmed`); a device still on or without a state keeps it failed, also when
  only part of a room's group is shared. The same for a room's own fans switched off next to a shared one (`own_off`).
- `fan_automation.started_by` (`room_keys`, `room_names`): the rooms whose automatic control started the shared fans that
  run now. Both cards show "Gemeinsamer Ablüfter läuft · gestartet von Waschküche" / "Shared exhaust fan running · started
  by …" (several rooms: all named); without a room the general wording stays; manual and external starts keep theirs.
- Recommendation mode: after a run FreshAirIQ ended (goal reached, maximum runtime, moisture coming in) or a switch-off by
  hand, a new start needs a demand that is valid now (`decide_fan`: `held`, `renewed`, `idle`, `await_new_demand`). The
  replay of the laundry room (20.11.) showed the trigger of its 6-minute runs at 07:26, 09:32, 11:38 (and 13:44, 16:25):
  each start came exactly when the 120-minute repeat lock after the previous end ran out, with unchanged readings – the
  lock had only held back the old demand (`repeat_cooldown_demoted`). Restarts stay for a demand that really ended and
  came back, for a reason that lifts the repeat lock (critical air, strong new moisture source, clearly drier air) and for
  urgent cases; the moisture-source mode, its follow-up, the runtime limit and external locks are unchanged. Meanwhile the
  room shows the state `settled` ("Automatische Lüftung abgeschlossen", no task for the user). The fan trace records the recommendation a command followed (`trigger`).

### Support fixes (support diagnosis 21.11.)
- Exhaust fan, recommendation mode (`decide_fan`, new argument `evaluated`): the lock `await_new_demand` after a finished
  run ends only on a valid room evaluation (`data_quality` "ok") that says the old demand is over. "Check sensor",
  missing room data and implausible readings keep it. Replay: stop 09:38, sensor dropout 10:18, valid readings with the
  unchanged demand, end of the repeat lock 11:38 – no new switch-on. A new reason, urgency, follow-up, runtime limit and
  shared fans unchanged.
- Push: room and house messages decide per resident profile whether it may get the message (room filter, presence rule)
  and only then merge the recipients by the service they reach – `notify.phone` and `phone` are one recipient,
  `entity:notify.…` stays its own type. A shared phone of an absent and a present resident reaches the present one once,
  whatever the order of the profiles; a phone only absent residents use gets nothing, also as a global target. Retries
  unchanged.
- Ventilation log: both cards prefill "From"/"To" as calendar dates in Home Assistant's time zone, the one the export
  endpoint uses (at 00:20 in Europe/Berlin "To" is the new day). The classic card keeps only the date the user changed
  through live updates; a date left untouched follows the current day when the dialog opens again. CSV and PDF request
  exactly that period. Export contract unchanged.
- Weather (`weather_future.py`): hourly rows are sorted and filtered by their absolute time – on 25.10.2026 at 02:30 CEST
  the hour 02:00 CET still lies 30 minutes ahead (30-minute value 8 °C in the replay). Forecast precipitation follows the
  entity's `precipitation_unit` (in, cm, mm) before `precipitation_mm` is formed (0.1 in = 2.54 mm); rows without a unit
  stay as before. Interpolation unchanged.
- Floors: "Reorder levels" has one field per stored level id (`_level_form_keys`); two levels with the same visible name
  (`ground_floor` and an own "Erdgeschoss") are separate, the second reads "Erdgeschoss (2)". Stored ids and room
  assignments unchanged; `quality/ui_configuration_contract.json` records the approved change.

### Pre-release fixes (21.11., second order)
- House map, three cards in a storm: a reading update of the same rooms changes only the plan's labels and states in place
  (`_onRooms` → `_queue(values)` → `_render(values)`, `morph` in `freshairiq-house-view.js`); the unchanged plan, the weather
  layer and the moving wind paths are not rebuilt through `main.innerHTML`. A change of floor, layer, width, motion level,
  air routes or the house (layout, openings), anything else in the update, a different structure of the drawing (a new
  tint or symbol) and an open window draw completely as before. Focus, scroll, the shared loop and paused cards unchanged.
- Push, delivery ledger: accepted recipients, failed attempts and dedup use one recipient key (`_target_identity`:
  `notify.phone` and `phone` are `notify.phone`, `entity:notify.…` stays an entity). Ledgers written before in another
  spelling are read by recipient. A retry that names an accepted recipient by its alias no longer sends it twice.
- Push, recipients that appear later: an allowed, configured target whose service or entity is missing is noted as
  unavailable; another recipient's success no longer closes the message. It gets the message once when it appears within
  the retry window (30 min); afterwards, after the recommendation is done or overtaken, or when the recipient is no longer
  allowed (away, filtered, quiet hours) it is not waited for. Attempt limit (`NOTIFY_TARGET_ATTEMPTS`) unchanged; the
  window itself is final since the third order below.
- Night weather (`coordinator_night.py`): night rows and the rows before the first rain compare by absolute time; on
  25.10.2026 the dry 02:00 CEST counts before the rainy 02:00 CET. Local labels, the night window and the formulas unchanged.
- Ventilation log (`filter_ventilation_log`): sorted by the absolute start, entries without an offset read in the report's
  zone as when filtering; 02:50 CEST comes before 02:10 CET in PDF and CSV. Stored entries and local times unchanged.

### Final pre-release fixes (21.11., third order)
- Push, retry window (`notification_policy.py`, `notifications.py`): the 30 minutes count from the first delivery attempt
  of a message (`first_at` in the ledger), no longer from the last round. Every retry checks the window before it sends
  (`delivery_late`); after it nothing is sent, the message is settled. Intermediate cycles, a restart and the spelling
  `notify.phone` / `phone` neither restart the window nor forget a recipient that already accepted. Ledgers written
  before are read: without `first_at` the earliest stored attempt or absence counts. A new recommendation of the room
  (new `action_notified_at`) or a new house recommendation starts a new ledger (`episode`), also with the same text.
  Room and house: a recipient that appears at minute 29 gets the message once, at minute 31 none; one that already
  accepted never again.
- House map, complete live payload: a reading update whose temperature, humidity and `total_water_ml` change together is
  drawn in place when the rooms and what the weather layer is drawn from stay the same (`_onRooms`); a house update that
  only ages the wind reading too (`_onHouse`). The menu window, which carries the recommendation and the house values (on
  a narrow card the only place), is updated in place in the same step (`_patch`, `_menuHtml`); if either part changes its
  structure, the card draws completely. Both channels in one frame, an opening, the layout, the floor, air paths and
  weather effects still draw completely. SVG, weather canvas, wind nodes and the shared loop stay; focus, scroll, dialogs
  and separate card instances unchanged. Storm load, three cards, 30 s, 5 updates per window (ms/s, first → last window,
  three runs): Chromium 77/69/69 → 67/71/66 before, 67/71/69 → 62/65/69 after; Android WebView 67/62/63 → 64/64/59
  before, 66/69/66 → 67/62/58 after. Limit 400 ms/s, card and update counts, look and motion levels unchanged.
- Classic card: the room merge of the full render and of the live update of an open dialog is one function
  (`_mergedRooms`); room order, source priority (the room entity of the same config entry), fallback display and entry
  mapping unchanged. The `ha-card` node and styles added by card-mod / UIX stay through both paths, with a named and a
  transparent theme.
- Removed unused code after a reference check: `_CROSS_PAIR_TEXT`; in the card `goalNames`, `learningTitle`,
  `supportSendLabel`, `timeText`, `moistureMain` and the values only they used; 107 stylesheet rules (and 4 selectors of
  shared rules) of the dashboard settings and resident profile removed in 0.26.4.3 – active, dynamic and theme / card-mod /
  UIX selectors stay, the computed styles of all card views are identical (Chromium and Android WebView); the
  helpers `_state_kind`, `_fmt_dt`, `_co2_airing_done`, `neighbour_at`, `ccw` (Python and JavaScript), `to_english`,
  `room_opening_mode` and `automation_label`. Their checks now use the functions the integration calls.
  `remaining_night_hours` stays: `forecast.py` is pinned by the production formula id.
- Tests and gates: 94 redundant cases removed (three copies of one result in the model parity test, the unused `path`
  parameter of the two weather reversal tests, nine repeated version / endpoint checks). The quality gate runs the Python
  suite once, under coverage; `reliability_foundation_gate.py --skip-suite` keeps its other checks there, without the flag
  it still runs the suite on its own. `quality.yml` (core-quality) no longer runs the same suite a second time before the
  quality gate.

### Room push
- The first line of a room's close push names the cause the room model decided on (`ROOM_CLOSE_TEXT` in
  `language_confidence.py`, English in `text_en.py`): "Weiteres Lüften entfernt kaum noch Feuchtigkeit – das Feuchteziel
  ist noch nicht erreicht" for `benefit_exhausted`, "Feuchteziel erreicht" only for reached goals, the temperature limit,
  outdoor air that no longer dries, summer warming and the model fallback each with their own sentence. Unchanged
  deduplication: one push per action change.

### Diagnostics
- Running rooms publish `close_check` (fixed codes such as `waiting_for_report`, `confirming`, `confirmed`,
  `confirmed_staggered`, `moisture_source`, `released_stale`) and, once confirmed, `close_benefit_basis`; routine samples
  keep both, full records additionally `forecast_5_min_benefit_ml`, `close_benefit_threshold_ml`,
  `close_benefit_confirmations`. Other rooms and idle samples are unchanged; no new sampling.

### Live coach
- Below the threshold but not yet confirmed, the remaining-time reason names the readings the confirmation needs.

### House map – wind along the house
- The streams come a little closer to the windward facade and start to turn later (`traceStream`: the part of the local
  distance beyond the ribbon's own half width shrinks by up to 50 % in front of a windward wall, so the streams keep their
  order and their own distances there; the turn begins up to 50 % nearer); inner and outer corners keep the full
  distance, so the air still passes them in wide curves. Same house, same wind (rectangle and L, frontal and oblique): the
  first turn about 3–30 % and the least distance in front of the windward walls about 15–40 % nearer than before; lanes,
  distances and ways stay individual.
- Least distance from the walls (`minClear`, `ribbonClear`): the widest ribbon's half width with a margin; every strand
  keeps its own half width free (`pad`), so the drawn ribbon – with its swing, breathing and smoothing – stays outside the
  house also at inner and outer corners.
- The 2D flow model (`freshairiq-house-flow.js`) sets the pace along each ribbon and storm gust (`relativeSpeed`): slower
  and bunched in front of the windward wall, faster along the sides, calmer in the wake; prepared once per way
  (`waveFrame` travel coordinate, `GustRunner` time table). Mean wind, measured gust (`gustBoost`), direction and north
  come from the existing weather source choice and its fallback. The ribbon drawing moved from the card into `ribbonsSvg`
  (view module).
- Outer ways (`outerLanes`): the ribbons are traced in one order around the house, the storm gusts run on them. The wind
  divides at the middle of the house's windward-most part; each way keeps its side and a distance that grows with its distance
  from that split (neighbours at least 3.5 % of the half diagonal apart). A way that would cross one already laid moves outwards
  and is traced again – none is cut at the facade, every ribbon that meets the house reaches its run-out. As soon as the way
  along the wind passes the rest of the house on its side, it lets go and runs on with the wind, keeping its distance to the
  house's outline (`envelope`): it glides down a step of the facade and, behind the house, closes in towards the wake in a
  wide, calm arc (at most about 27° to the wind, the wake keeps 45 % of the house's width) – long ribbons as in 0.26.7.3, no
  wrapping around the back of the house, the ribbons of a side keep their order. A narrow notch (a U's courtyard; openings up to the house's half diagonal) is passed over like a wall; an L keeps its
  walls. The turn-in starts nearer (`reach0` 0.24–0.39 R, bend at most 0.2 rad per step).
- Swing: the visible line of every ribbon keeps its wave within half the way to the next ribbon and within the wall's
  distance (`near`, `clear`); there the swing gets smaller and is never cut flat. The broad, nearly clear air mass only keeps
  its half width from the walls. Behind the house the wave calms down to 55 % (`damp`, `wavePath`).
- Joining gusts: two gusts on neighbouring ribbons of one side, more than a stroke apart, join behind the house where the
  drawing has room: in the run-out the outer one is led onto the inner one's way – its distance to it only ever shrinking –
  until the two touch and meet; both
  ways start equally far before the meeting point (`GustRunner` moves them in step with the same stretch of air). Each stroke
  carries its opacity along the wind (a gradient): full while apart, both at half where they lie on each other, then the
  joined gust back to full and the other one out – the sum stays that of one gust, no gap, no second track, no X. Where the
  ribbons lie close (a narrow card) the two are drawn narrower so they stay two until they touch. Storm gusts a little
  brighter.
- Lee curls replace the separate spiral eddies (`LeeCurls` instead of `LeeEddies`): the innermost ribbon of a side may roll
  up behind the house – an open curl of about three quarters of a turn that starts on the ribbon, is drawn from there
  onwards, drifts with the wind and fades (irregular by the flow model's eddy chance), clear of the house all the time it
  drifts. None at "minimal" and when still, at most one at "normal" and on phones, two at "intense".
- Ways, joins, curls and speed profiles stay in the card's cache (`FacadeCache.outer`, `FlowCache`, `GustRunner.plan`); a
  reading of the rooms reuses them, the loop only plays the prepared movements.
- The ribbons keep their 0.26.7.3 widths at every level; the existing budgets (frame rate, points per ribbon, resolution,
  ribbons, gusts) and the phone ceiling for a chosen "Intense" (24 fps, 72 points per ribbon) are unchanged.
- U-shaped houses (wind from 0° and 350°): a stream that had used up its contacts in the notch ran on in the wind through
  the wing at the notch's end, and the even resampling to the ribbon's point budget cut the corner at the end of the notch.
  `traceStream` now ends such a stream in front of the wall (`facadeField` `inside`/`crosses` on the outside walls; also
  after smoothing), and `waveFrame` keeps the bends (Douglas–Peucker keys, the rest of the budget evenly between them), so
  the lines between the drawn points keep the distance as well. Approach, slowing in front, faster sides and lee unchanged.

### House map – weather animation
- Rain, snow, sleet and hail: independent particles on one canvas per card under the plan (`WeatherLayer` in
  `freshairiq-house-atmos.js`) replace the tiled background and the SVG pattern `wx-fall`. Start, speed, size,
  brightness and lifetime vary per particle; a particle that leaves the picture or ends its life starts again outside
  the visible area with new values; snow drifts sideways. Slant from the wind as before (data-tilt unchanged), strength
  from the graded amount (`precipitation`) or the condition (`pouring` = heavy). Sleet (`snowy-rainy`) and hail by the
  reported condition, the summary's `raining`/`snowing` flags only without one; unknown values draw nothing.
- No restart on live updates: the particles survive every redraw; clouds, fog, stars, sun rays and the flash continue
  from the card's own animation clock (negative delays; the clock stands while the card is paused).
- Wind (`windStreams` / `streamVariety`): decorative streams are traced through a soft distance field of the real
  outside contour (`facadeField`, outer wall parts of `G.wallSegments`). A gust turns before the wall, keeps its own
  distance along the facade, winds around convex and inner corners and returns gradually to the wind after them; the
  bend per step is limited and every point is kept clear of the facade. The wave swing is capped by the free distance
  at each sample (`waveFrame` clearance, `wavePath` pad), so an animated ribbon never reaches into a wall. New per-gust
  values `gap`, `hug`, `release`, `form`; lanes and lengths of a house stay as before. Inflow through confirmed open
  openings and published air paths are unchanged.
- The streams are traced only when the floor, the wind direction (whole degrees), the plan's north, the drawing frame
  or the number of streams change; live updates reuse them.
- Storm gusts (`worldSvg`, weather effects "full", strong wind and storm) follow the same facade ways and run along
  them in the card's loop instead of straight bands across the house.
- Fog: a few soft wisps of different sizes, each with its own drift and fade rhythm. Clouds pass with the wind, each
  with its own size, height, speed and direction, and re-enter outside the picture. Stars and sun rays have their own
  durations and phases. Lightning: five flashes at uneven moments in a 47 s cycle (on average not more often than one
  in 9 s as before), at most the earlier brightness. Rain rings appear one by one where drops land instead of two
  alternating groups.
- Decorative streams and storm gusts lie in their own layer under the plan (`svg.wxair`); moving them no longer
  repaints rooms, labels, walls and the house's shadow.

### Load
- Three storm cards and phones: the weather canvas clears only drawn areas, its pixel budget is capped per motion profile
  (`wxPixels`), and the shared scheduler lets due animations join one frame. Lightning of the "full" weather effect uses
  the uneven flash sequence.
- Budgets per motion profile (`PROFILES`, `SMALL_CAPS` in `freshairiq-house-motion.js`): particles (Minimal 90,
  Normal 260, Intense 400; phone or narrow card: Normal 160, Intense 220), weather canvas resolution (1×, Intense
  1.5×, phone 1×), points per ribbon (48 / 72 / 96, phone 72), storm gusts (1 / 2 / 3); "Intense" on a phone also runs
  at 24 fps with the canvas of the incoming air at 1.5× instead of 2×.
- One shared loop (the existing scheduler) drives ribbons, gusts and falling weather; precipitation runs in calm air.
  No extra loops, no layout queries, filters or geometry per frame.
- A new reading of the rooms reuses the flow field with its speed profile (`FlowCache`) and the gusts' prepared time
  tables (`GustRunner.plan`) besides the traced ways; a new layout, floor, north, wind, mood, scale or animation profile
  prepares them again.
- Still picture with "Off", reduced motion and `animation: false`; the wind and weather switches stop their part down to
  the drawn layer; hidden, scrolled out, covered or removed cards stop the loop.

### Marketplace install and download statistics
- `hacs.json`: `"zip_release": true`, `"filename": "freshairiq.zip"` (A-243). HACS 2.0.5 (`async_download_repository` →
  `async_get_hacs_json(ref=version_to_download())`) and the Marketplace of Home Assistant 2026.11.2 (GitHub API path
  `async_get_repository_manifest(params={"ref": version_to_install()})`, catalog path `get_repository_manifest(version=…)`)
  read `hacs.json` at the tag they install: v0.26.7.2 and later install the asset, older tags without `zip_release` keep
  their source archive. Historical tags and releases are unchanged.
- `tools/github_release_gate.py`: instead of the ban, the contract `zip_release: true` + `filename: freshairiq.zip` and a
  release workflow that checks the asset, creates the draft, finds `freshairiq.zip` (and the CLEAN package) on it and only
  then publishes.
- `tools/release_downloads.py` / `downloads.yml`: per release where installs come from (asset, source archive – not
  counted, asset missing), downloads of `freshairiq.zip`, the CLEAN package and other assets; totals; `hacs.json` of each
  tag read from `raw.githubusercontent.com` like the Marketplace; one API run per workflow, Markdown from the JSON.
- Tests: install with the asset, missing or wrongly built asset, older version without asset, download table.

### Documentation and release
- README.md and README_EN.md identical and English; README_DE.md keeps its path with the English text, artwork and
  screenshots; misleading language links removed; BRANDING.md reference corrected.
- `tools/bump_release_version.py`: the template for new release notes is English.

### Tests
- `tests/test_useful_close_02671.py`: the held → excellent regression, single counting, 8 → 60 → 8, an unclear report,
  both constant-channel cases, a working sensor with an old unchanged channel, withdrawal on stale or unavailable
  readings, priority of the temperature limit, no second close event; replays of the wellness room (19.11.) and the
  bathroom (20.11.) from the recorded value changes. `tests/test_notification_hotfix_026505.py`: the close push in German
  and English for each cause, sent once.
- Frontend: the facade test checks the drawn ribbons (all strands, several phases, breathing and gust swing, the lines
  between the drawn points) against the walls of rectangular, angled and U-shaped houses for frontal and oblique wind, and the nearer approach against the previous
  traces; curls per animation level; the pause/still test checks the particle layer and the loop; a room update keeps field,
  outer ways, joins, curls and gust profiles, a wind or layout change renews them. Outer ways: calm run-out past the last
  edge that closes in towards the wake and never moves away from it, no crossing, joins that come nearer steadily and meet
  in step (rectangle, L, U; frontal and oblique); the drawn lines of the ribbons, each at its own phase and with the gust
  swing, cross neither each other nor a gust (rectangle, L, U, the card's house); regression for wind from 270° on the
  card's house in a narrow and a wide drawing at every level; in the browser two joining gusts fade into one without a jump,
  and a curl is followed from the ribbon to its fading.
- `tests/test_fan_automation_026504.py`: replay of the laundry room's runs (20.11.) – the end of the repeat lock alone
  restarted the fans, no restart for the old demand, restarts for a new reason, an urgent case and a demand that ended and
  came back, moisture-source follow-up and runtime limit unchanged. `tests/test_shared_fan_wording_026505.py` and
  `ha_tests/test_shared_fans_026505.py`: the office's failed switch-off and the laundry room's start with the fan control
  itself (both fans shared and part of the group shared, a fan still on or unavailable, a new failure, several starting
  rooms, a start by hand). Frontend: both cards name the starting room (German, English, several rooms, none, manual).
- Support fixes (21.11.): `tests/test_fan_automation_026504.py` and `tests/test_shared_fan_wording_026505.py` replay the
  sensor dropout with `decide_fan` and the real fan control (check sensor, missing room data, invalid readings; new reason,
  urgency, follow-up, runtime limit, shared fan). `tests/test_notifications_024200.py` and
  `tests/test_notification_hotfix_026505.py`: shared phone in both profile orders, room and house, nobody at home, notify
  entity, room filter, retry. `tests/test_weather_future_024100.py`: DST change and precipitation units.
  `tests/test_hotfix_026405_english_output.py`: levels with the same name in both directions. Frontend
  (`ventlog.spec.mjs`, `house_next.spec.mjs`): 00:20 in Europe/Berlin and 3–7 November through a live update into CSV and
  PDF. `tests/test_diagnostics_client_runtime_025022.py` imports telemetry with its stand-ins only for the import and sets
  the fakes per test on the names `telemetry.py` imported; green alone and next to `tests/test_useful_close_02671.py` in
  both orders.
- Pre-release fixes (21.11., second order): `frontend_tests/house_frames.spec.mjs` keeps every active subscription per
  message type (before: only the last card got data) and checks that all three cards show the last reading; the live
  updates of the 30 s storm test start before the first measuring window, both windows carry the same load (5 updates
  every 2 s, logged with the work per second), the relative limit compares these two windows, the absolute limit of
  400 ms/s and the checks of loop, memory, DOM and clean-up are unchanged;
  `frontend_tests/house_next.spec.mjs`: a reading update in place (same nodes, label, tint, focus, scroll, quick updates,
  a paused card, the shared loop), full drawing for floor, layer, house, other payload changes, a new symbol and an open
  window. `tests/test_notification_hotfix_026505.py` and `tests/test_notification_policy_026503.py`: alias on retry, a
  ledger in the old spelling, a service and a notify entity that appear later, the end of the window, a done
  recommendation, presence and quiet hours, room and house (`test_f4_two_targets_one_accepted_means_no_duplicate` now
  waits for the missing second target within the window). `tests/test_stability_audit_02671.py`: the dry summer hour
  before the rain. `tests/test_ventilation_log.py`, `tests/test_ventilation_daily_026503.py`: order across the DST change
  in PDF and CSV. `frontend_tests/ventlog.spec.mjs`: only "From" changed before midnight, "To" follows the new day.
- Golden master re-recorded: new fields, the kind-specific close push, and the bedroom of the tilt scenario now closing on
  staggered reports (`benefit_exhausted`) – the case of #30; forecasts and learning identical to the previous build. IQ2
  comparison (30 houses) identical.

## 0.26.7.1

Hotfix after 0.26.7.0. No change to entity IDs, services, events or the room action contract; new fields are optional
and additive. This release contains the work packages delivered internally as 0.26.7.1 and 0.26.7.2 (never published);
the public version number is 0.26.7.1.

### IQ2 – forecast, learning and decision model (active)
- Model: the exponential forward model and its inverse are consistent now. The earlier linear inversion made the same
  real exchange rate look smaller the longer an airing lasted (0.0296 → 0.0279 / 0.0226 / 0.0139 at 5 / 20 / 60 min);
  learning (`update_learning`), the start model (`observed_exchange_rate`, marker `rate_inversion: "exponential"`) and
  the 5-minute decision value use the exact form. The room air relaxes towards an equilibrium between outdoor air and
  the room's buffer (air share); the same form models the thermal mass. Details, parameters and limits: `docs/IQ2.md`.
- Learning: shipped start value → house → room and way of airing, one bounded vote per valid airing, parallel rooms
  count once for the house, a memory of 12 airings; the earlier learning stays as the reference and seeds IQ2 weakly.
  A room whose scored forecasts are clearly worse than the reference falls back to it (`iq2.level = "rollback"`).
  Fan-only airings keep their exhaust model.
- Forecast quantities are separate and additive: `forecast_net_room_change_ml` (main value on the card),
  `forecast_outdoor_transport_ml`, `forecast_to_target_ml`, `forecast_interval_ml`, `forecast_quality` /
  `forecast_quality_state`, `forecast_scored_airings`, room `iq2`. The target-limited value stays available; a
  target-limited 0 ml alone never closes. An interval is shown only after calibration – never a percentage from the
  sample count ("Prognosesicherheit" is now "Lernreife").
- Decision: the default close strategy is "close once the goals are reached" (owner decision of 15.11.2026); the room
  option "keep drying while the outdoor air takes moisture out" (`keep_drying`) keeps the F11 behaviour. A stored
  former default (`continue_while_drying`, written by test builds with every room save) counts as "nothing chosen".
  The house aggregate keeps a goal close instead of "the combined return is still relevant" – rooms saying "goals
  reached" beside a house saying "do not close yet" is fixed. The fan automation stops at the reached goal with the
  default and at its maximum runtime with `keep_drying`.
- C1: goals reached in the same cycle as the temperature limit are remembered for the airing
  (`session_goals_reached`); after warming the close is held as "goals reached during this airing" inside the
  hysteresis. A goal that was never reached is never claimed.
- C2: past the planned time the live coach names what keeps the window open (CO₂ with its level, cooling, a running
  moisture source); outdoor air that is more humid is never called "still drier".
- Time: every aired room carries its own `time_state` (`close`, `countdown`, `minimum`, `reassessing`) and
  `time_remaining_min`; the house card no longer derives a remaining time from an old plan.
- The summary no longer glues the action sentence and the learning sentence together without a full stop.
- Shadow production formula id: `start-curve-v3-horizon-forecast-r3`.
- Comparison tool `tools/iq2_compare.py` (actual models of several source trees on identical synthetic houses).

### Follow-up order (B1–B3, N1–N2)
- B1: an explicit temperature limit while airing is the close kind whenever it is reached (no critical CO₂) – also when
  the room model used a poor opening (two open paths). The opening overlay ("keep the good window open") and the
  presentation alignment never turn such a close into "keep ventilating".
- B3: a stored close keeps its cause for the session (`close_notified_kind`, additive room memory). Only a close stored
  because the goals were really reached is held inside the humidity hysteresis; a temperature close is re-decided
  after warming and never presented as "goals reached". Older stored data without a cause claims no reached goal.
- B2: feedback – receipt, cooldown and button state belong to the entry that was sent; another entry shown when the
  answer arrives keeps its own state. The cooldown is kept per entry (15-minute rule unchanged).
- N1: the IQ time shows "0 min" only for a real close; a running airing at 0 or unknown time is "being reassessed".
  A forecast limited at the humidity target also shows the physical value; "Forecast end point" is named as such.
  Past the planned time the live coach names the measured reason (drier air, next 5 minutes, temperature change).
- N2: season cards name observed days, the minimum amount and missing start/end coverage separately (additive
  `covers_start`, `covers_end`, `min_days`); 60 days alone never complete or switch a season. Spacing of the long-term
  learning texts fixed.

### Stabilisation (R01–R09)
- R01: a running moisture source no longer hides a close released by the user's explicit temperature limit while
  airing (global or per room). The room model states the close kind (`close_kind`: `temperature_limit`,
  `goals_reached`, `goals_held`, `air_no_longer_helps`, `summer_warming`, `model_fallback`); only the temperature limit
  overrules the source – every other close keeps its behaviour, critical CO₂ keeps its priority.
- R02: a goal close held inside the existing humidity hysteresis keeps its true reason ("goals reached during this
  airing; the close stays until humidity rises above target + 2 %") instead of "the air is hardly drier".
  Fan push texts name the real cause for temperature-limit and goal closes.
- R03: feedback – a delayed confirmation clears only the draft that was sent and is unchanged (entry, type, text,
  revision); text typed meanwhile, another type or another entry is kept. A second click on the same draft while it is
  on its way sends nothing.
- R04: the house map's support window uses the same feedback draft store as the dashboard card.
- R07: times – past the target time with air that still helps the time is "being reassessed" (no "0 min" countdown,
  never the coarse house table); a negative remaining time at a close is shown as time over target. New additive
  fields `remaining_duration_state`, `initial_duration_estimate_min`, `session_total_min`, `close_reason_kind`. The
  live coach and the explanation name a temperature-limit or goal close as such.
- R08: the forecast backtest keeps records of the earlier validation basis (explicit `validation_version` < 3) out of
  today's room reliability, like the validation summary (`previous_basis_record_count`, additive).
- R09: the final house consolidation keeps a released temperature-limit close (aggregate return, long-opening
  tolerance, running moisture source) – also beside a second source room that stays open.

### Order of 15.11.2026 (K01, K02, U01–U05)

- K01: the CO₂ goal follows the same entry/exit band as the CO₂ recommendation (`co2_lead`): during a started CO₂ airing
  the goal stays open down to the release level (`co2_release`, automatic = warning − 50 ppm) and shows that level as
  target. Goal rows gain `warn_ppm`, `release_ppm`, `latched` (additive).
- K02: optional per-room close strategy. (Default changed with IQ2, see above; originally:) default "continue while
  the air still dries" keeps the F11 behaviour.
  "Close once the goals are reached" closes on reliably reached goals (humidity ≤ target RH on fresh readings, no CO₂
  need, no useful cooling, own minimum duration, never during an active or following-up moisture source); the close is
  not lifted only because the outdoor air is still drier. Optional own temperature limit while airing per room (empty =
  global value, 0 = none). No new thresholds or durations.
- U01: detail and info windows follow their own width (container queries), not only the viewport.
- U02: house map – the weather/status column keeps its scroll position per view across live updates.
- U03: feedback form keeps the unsent draft per entry and type (memory only), deletes it only after the Hub accepted
  it, keeps the feedback ID visible; readable 16 px text box that scrolls on touch devices; user text is never translated.
- U05: open plus tilted windows are explained as mixed ventilation (general model, the tilt model does not learn from it).

## 0.26.7.0
The living house map: room information of your choice, a rooms overview, floors per card, the removable moisture by room and a weather world that joins house, sun, wind and weather – plus an honest fan wording on the map and an optional global automation lock.

### Fault audit, support cases and new functions
- GitHub #28: the forecast validation replays the frozen start forecast physically (start context v3, `prediction_basis: physical_start_replay`). The humidity-target limit of the recommendation layer no longer pushes predictions below the target to about zero. Records, learning-effectiveness samples and shadow pairs of the earlier limited basis stay in the history unchanged, are counted separately (`previous_basis_record_count`, `previous_basis_sample_count`) and never mixed into today's errors. Recommendations, closing and the live coach keep the target-limited expectation; the shadow candidate keeps the input it was calibrated on.
- Close-time error: a time-aligned replay set its horizon to the measured duration, so `close_time_mae_min` was always 0.0. The close time predicted at the start is compared now; without one there is no error (none, not 0.0).
- GitHub #29: "CO₂ release level" (`co2_release`, ppm, 0 = automatic = 50 ppm below the warning threshold as before). A CO₂ airing keeps going down to this absolute value everywhere the CO₂ lead is used; texts name it.
- Dehumidification priority (support case): a humidity plateau no longer closes while the reference air is still clearly drier and the physical return is above the limit – a moisture load in the room was eating the drying. A recognised moisture source and its follow-up keep the window open in every profile; no threshold was changed (since the logic hotfixes below there is no maximum duration at all).
- GitHub #18: dishwasher as a moisture source – recognised from a short warm humidity burst (less heat than cooking, less water than a shower), or from an optional device signal (drying / door open, or a programme phase): drying counts at once, a rise after the end is attributed to it, closed washing assumes nothing.
- GitHub #27: a door sensor (Home Assistant device class door, e.g. a balcony door) of a single room is drawn as a door in the floor plan proposal unless the setup states a window.
- Cross ventilation (support case): an entry with three rooms ("Wohnzimmer+Flur+Schlafzimmer") is named as an air path with what to enter instead; stored entries that cannot be used are kept and shown as a repair notice.
- Notifications (support case): every send attempt records the presence counts (home/away/unknown, no names or entities) and the rule applied; a house message held back because everybody is away says so ("recipients_away"). A fan the automatic control did not switch on is explained instead of a bare "switch off the fan".
- Learning model section "Usage behaviour & recommendations": recommendations nobody could act on (everybody away, or carried out by FreshAirIQ's own fan automation) are kept apart from followed and missed ones. Observation only – no recommendation, notification, protection or CO₂/critical humidity warning is changed from it; reset with "Reset learning".

### Logic hotfixes and release review
- No maximum airing duration (F11). As long as the outdoor/reference air is drier and still removes moisture, FreshAirIQ never ends an airing because of time – not at the planned duration, the humidity target, a small predicted return or a humidity plateau, in the room, the floor/house decision or the live coach. It closes when the air no longer helps (more humid or at most `close_delta` drier – each with its own reason text) or when the new, optional "Temperature limit while airing" (`airing_min_room_temp_c`, 0 = none, 5–30 °C) is reached; that reason names the temperature. A stored close is lifted again when fresh readings prove drying. The stored `max_duration_min` keeps its value and now only caps the shown plan ("Upper limit of the planned airing duration"). A net 5-minute balance of zero while the air is clearly drier counts as an internal load in balance with the airing (keep ventilating), no longer as moisture coming in. The "monitored long opening" only damps a close of a room that itself says Close.
- Final release hotfix (F11-A/B/C): in the summer cooling profile warmer outdoor air closes only when it no longer dries the room (the cooling start temperature is no close limit); the lower humidity setting (`humidify_below_rh`) is no close reason on its own; the stored maximum duration is no forecast end point any more ("optimal close … max_duration"), and a running airing shows no forecast close time (the forecast's own end point stays in diagnostics as `forecast_physical_end_*`; production forecast ID revision `-r2`). An earlier stored close from these reasons is released.
- Source-independent moisture balance (F09): water rising in a room aired with clearly drier air proves an internal load, whatever is configured – the kitchen case (12 m³, 10.0 → 10.85 g/m³ against 6.0 g/m³ in 12 min, dishwasher configured but its own pattern not matching) now keeps ventilating. Noise, held values, implausible jumps, closed windows and air that is not drier are filtered. A strong unexplained load beside configured sources is named generally, never as the configured activity.
- Dishwasher states (F10): device states are normalised (case, spaces, hyphens, camelCase, enum paths) and matched exactly; "drying_complete" and "not_drying" are no longer read as drying, unknown states say nothing. Active drying, completed drying/programme end, the door opening (also a door binary sensor) and the after-evaporation (20 min after drying or the door) are separate phases with their own messages.
- Behaviour learning adapts reminders: with at least 12 recommendations somebody could act on, the reminder of a still-open action comes no earlier than the household usually reacts, and where reminders are mostly not acted on the interval doubles (at most 60 min), an action is reminded at most twice and several such rooms are summarised in one message. Never adapted: the first message of an action, protection, critical CO₂, critical surface humidity/mould, rooms without a contact; switched off with personalisation; reminders in the quiet night window do not use up the limit. Every room carries the decision and its reason for diagnostics.
- Diagnostics: rooms report how a moisture load was recognised (device, signature, generic, balance), the dishwasher phase and the behaviour evidence with the reminder adaptation – counts and fixed codes only (Diagnostics Hub 0.3.3.95, Diagnostics HA 0.5.7).
- Forecast shadow: a prepared, versioned successor of the shadow candidate (`humidity-hybrid-2026-11-13-r2-physical-input`, same coefficients, physical start replay as input) is recorded per session next to the candidate – shadow only, not recalibrated, never used by a decision.
- Release hygiene: test runner output and caches (`test-results/`, `playwright-report/`, `.last-run.json`, …) are excluded from the CLEAN and the installation zip and rejected by the gates. CI runs the browser matrix in three parallel shards with npm and browser caches.

### House map
- Room information on the plan (card option `room_info`, per room `room_overrides`, also in the card editor): any combination of name, temperature, relative and absolute humidity, recommendation, CO₂ and mould risk. Without a choice the label is exactly as before; a layer chosen in the menu still shows its reading. Small rooms drop readings first and keep door leaves and open sashes free; hidden values stay in the room details.
- Optional "Rooms" button next to the menu (`rooms_button`): every room of the shown floors in the map's own style with temperature, relative/absolute humidity, recommendation, mould risk and removable moisture; a tap opens the room details, ⌖ shows the room on the plan (its floor, a short highlight). Live updates refresh the open window in place.
- Floors per card (`floors_visible`, `default_floor`): hidden floors never return by themselves (auto focus included), one floor always stays; display only – calculation and saved plan unchanged. Still no "all floors" view.
- The moisture chip's window lists the removable moisture by room – the rooms' own published values (realistic amount for the recommended time, or during an airing the amount so far and the time left) with floor and state; the total is the FreshAirIQ card's, a rounding difference is shown.
- Weather world (`weather_effects`: off · subtle · dynamic = as before · full). "Full": the light of the real sun (sun.sun) in colour and strength, a sky that follows the sun's elevation steplessly, the house's shadow away from the sun (only with a confirmed north, none under a cloud deck), clouds and rain with the measured wind, gusts sweeping the garden in strong wind and storm, rings of rain on the ground and a darker sky in heavy rain and thunderstorms, a soft rare brightening (no claimed strike), fog veil, cool frost light, stars, and the moon's phase only with a moon-phase entity. Effects stay outside the rooms and never cover labels.
- Weather overview behind the weather chip (or "Weather" in the menu), in the map's sky: condition, temperature, feels like, humidity, pressure (hPa), chance of rain, date/time, the sun's day arc, the next hours as a curve with rain bars, the next days as ranges, the wind as a compass rose with Beaufort; every part optional (`weather_info`, also a compass rose on the plan). Optional own weather entity (`weather_entity`); forecasts through Home Assistant's `weather/subscribe_forecast`, one shared subscription per entity and type, only while something shows them. Units converted (wind, pressure); missing values show "–".
- Weather details: with an own weather entity, wind speed, gusts and direction come from that entity (overview, compass rose, clouds, rain, wind streams); FreshAirIQ's wind fills only a missing value and is then named. Compass texts (NW, SW, NNE …, also German) are accepted for the wind direction – in the card and in FreshAirIQ's own wind evaluation, which dropped a text direction before. Date, time and forecast times follow Home Assistant's time zone. Forecast subscriptions are shared per Home Assistant connection (a connection change subscribes anew). Each value of the weather window can be chosen on its own (`weather_details`: condition, temperature, apparent, humidity, pressure, rain_chance, dew_point, uv) – a value switched off never comes back by itself, none chosen shows none, no condition shows no symbol at all; cards that never chose any show all of them as before.
- Smooth weather world: fewer rain rings, cheaper animations (opacity only, no blend mode, no mask over moving parts) – checked in a real browser for sun, rain, storm, snow, thunderstorm, day and night: labels stay uncovered, the effects stay inside the card.
- The weather at the top right shows what the card chooses (`weather_chip`: temperature, condition symbol, humidity, wind, rain, feels like, pressure, sunrise/sunset, date/time; without a choice temperature and humidity as before, an empty choice shows none); a narrow card shows the first ones. A tap opens the full weather window.
- A finer weather window in the map's sky: the present weather as a hero (a drawn weather symbol instead of emoji, temperature, condition, today's high and low, date and time), the values as labelled tiles (feels like, humidity, dew point, pressure, chance of rain, UV with its level), the sun's day as a lit arc with day length and the sun's elevation, the wind as a compass rose with gusts and a Beaufort scale, the next hours as a calm curve with symbols and rain bars, the next days as ranges with today's temperature marked. What the source lacks is left out.
- Rooms overview: the whole room card is the button (no extra round buttons beside it) – name, floor, recommendation in the plan's state colour and frame, temperature, relative and absolute humidity, mould risk and removable moisture; a tap opens the room's details and shows its floor behind ("Show on the plan" is in the room's window).
- A room tapped (on the plan or in the overview): its outline stands out, the rest of the floor is quieter, its windows and doors stay visible; the room's window tells everything the FreshAirIQ card knows about the room in the map's style – why (with every reason), climate with target, water in the air and CO₂, wall humidity and mould risk (and where the value comes from), moisture and forecast, air exchange, a moisture source, the fan, learning, windows and doors with their state and delay, the room model and extra sensors. Live updates refresh it in place.
- The menu (bottom right) grouped like a small app: information (the house's decision and key figures, more about the decision – water in the house air with its last days, airing threshold, night forecast, pollen, people at home, learning, last airing –, moisture by room, weather, rooms), control and modes (guests, the animation level), tools (edit the floor plan, airing log as PDF/CSV – the FreshAirIQ card's own export –, support) and notes.
- Calmer wind: no small white strokes around the house any more; fewer ribbons, slower, each with its own lane, length, wave, pace and brightness – no two alike; the wind's strength stays readable (a breath of air: a few faint ribbons, a storm: more and livelier ones), the direction is unchanged. The air through an open window still flows in, without bright heads.
- Corrections: an explicit `weather_chip` choice wins over older `weather_sensors` (a card with only `weather_sensors` shows them as before); whatever the weather display at the top right shows, a tap opens the weather window (also with `weather_info: [compact]` only) – which parts the window shows stays the card's choice.
- Every view behind the FreshAirIQ card's details is now in the house map, computed by the card itself (same data, rules and texts) and drawn in the map's style: "Lernt dein Zuhause kennen" with "Aktuell lernt FreshAirIQ" and the four learning areas, "Wie gut FreshAirIQ aktuell vorhersagt" with the passive formula comparison, water in the house air by room, airing threshold, night forecast, pollen, the IQ decision and the last airing (menu → Learning, house details → Background). The room details add the theoretical amount, the forecast's cost, the airflow factor, the last measurement and learning measurement with its diagnosis, feedback from reality, shadow learning, routine and strategy IQ, the balance of the last days and the display-only note.
- Performance checked under longer load: three house maps visible at once in a storm with full weather, 30 s with live updates – 75–110 ms main-thread time per second in total, 12–15 animation frames per second, no growth of DOM nodes or memory, nothing left running after removal. A real phone's temperature and energy use cannot be measured in the test environment (headless browser on a server CPU) – that remains an external runtime check.
- Animation levels (`animation_level`: off · minimal · normal · intense · auto, also in the menu) and parts (`animation_parts`: wind, weather, light, ambient). Auto: reduced motion → off, a phone or small card → minimal, otherwise normal. With auto, a card untouched for 2 minutes steps down, after 10 minutes it rests (a still picture) until it is touched again; hidden, scrolled-away and covered (a window open) maps pause. One animation loop for every house map on the page, at the level's frame rate (12/20/30 per second) instead of the screen's 60, and a canvas resolution by level. Measured in the browser test (main-thread time per second, 0.26.7.0 → now): phone emulation 437 → 26 ms (default weather), 458 → 33 ms (storm), 385 → 12 ms (sun); desktop 140 → 53 ms, 186 → 60 ms, 119 → 54 ms; wind path updates 631 → 36 (phone) and 200 (desktop) per second.
- Layout (`layout`: auto · focus · info): a wide card uses its free sides for a weather and status column beside the plan; the plan's geometry is unchanged.
- Performance: animations pause outside the visible area and on hidden pages, the air loop stops while paused, small cards draw fewer effects, reduced motion and `animation: false` keep everything still; no timer or subscription stays after the card is removed. Dialogs fit short landscape screens.
- A room aired only by its exhaust fan never reads "Close" on the map any more: the fan's state decides – "Switch the fan off" (by hand, failed command, no automation, automation lock), "Fan stops automatically", follow-up, moisture source, shared fan, other automation, lock period – with a matching tone, as the integration's messages and the FreshAirIQ card already did.
- Floor plan editor: "Rotate 90°" explains itself after choosing a room (about its centre, anticlockwise, windows and doors turn with it); the guides say the same.

### UI hotfix
- "Intense" is lively again: an explicitly chosen level (minimal, normal, intense) no longer steps down after 2 minutes without a touch – only auto adapts by itself; hidden pages, cards out of view and reduced motion still pause or stop it. Intense draws more wind ribbons in three layers with a stronger swing and brightness, livelier clouds, rays and precipitation – still 30 frames a second, no white strokes.
- The menu no longer offers "View on the plan"; the card setting (start layer) decides the view, a view stored by the old menu no longer hides a changed setting.
- Sun arc: the marker lies on the drawn curve; the day runs from sunrise to sunset (solar noon at the top), the night on a flat arc below the horizon; with Home Assistant's location the day's sunrise and sunset are computed (NOAA, checked against astral), otherwise taken from sun.sun; polar day and night are named.
- Back in every window of the house map (top left, one level, scroll kept, Escape like Back, Close closes all); a window opened right from the plan has no made-up menu step; only one native dialog at a time.
- The weather display at the top right takes real mouse clicks and taps again (a decorative layer's `pointer-events: none` also hit the button).
- New choice "Absolute humidity" (g/m³) for the weather at the top right and the weather window – FreshAirIQ's own outdoor value (now also on the dashboard live channel, additive) or, for a chosen weather entity, its temperature and humidity with the integration's formula; invalid values are left out, existing choices stay.
- One continuous animated surface: no solid bars above and below the plan – sky, weather and wind ribbons run on under the controls; the sky and the moving weather (clouds, rain, snow, fog, stars, flash, gusts, rain rings) lie in their own layer under the plan that the browser only moves or fades instead of repainting the drawing – measured at 1440 px with full weather in a software-rendered browser: rain, storm and thunderstorm 50–83 → 33 ms per frame at the 95th percentile; the controls keep their places on semi-transparent backgrounds and never cover rooms, windows or doors. At minimal (phones) the wind stays around the house too and only the still sky continues under the bars; measured against the previous build under equal load: no higher main-thread time at off, minimal and normal, intense about 10 % more for its livelier picture.

### Inside doors, house map and settings
- Inside doors: every opening contact now says where it leads – "Outside" (window, terrace, balcony or front door) or "Another room" (room door, inside opening), optionally with the connected room. An inside door never starts an airing, never chooses the incoming air, never counts for the contact mode "all", feeds no learning, statistics or forecast and never makes up cross ventilation; with an airing through a window it counts as the real connection between two rooms (open joins them, closed separates them unless a doorless opening joins them anyway). Existing contacts stay outside openings until you change them; a contact classified differently in two rooms is refused in the form and reported (previous behaviour kept). The exhaust fan keeps its own start reason.
- Removing a contact from a room leaves none of its settings behind (reference air, covers, cover follow, kind, passage door, side, connected room) – adding the same sensor again starts fresh; unchanged configurations are not touched.
- House map: outside air is drawn only where a real outside opening is open. A doorless passage or an inside door drawn on an outside wall is shown as a drawing conflict instead of a permanent air path, and the wind threads no longer slip through narrow joints between two drawn rooms; wind along the facades, sun and weather stay.
- Card settings in seven groups (General, Floors & navigation, Room information, Weather display, Weather window, Animation & look, Advanced) with a short explanation each, options shown in their context, outdated floors/rooms of another entry named with one-tap clean-up, no row wider than a phone; every key, value and default as before.
- Floor plan editor: shorter start, a hint for every mode and tool (L/U shapes, T shape via Precision), touch wording without keys, and steps ticked only when shown (a moved room, assigned contacts, a saved plan). North as a question with a compass rose (drag or angle, plain-language direction, examples); facades, wind and sun share one angle contract, checked against the Python side.
- Corrections after the review: one inside-door sensor names one door – a sensor shared by two rooms that also names a third room, or one shared by three rooms, joins no rooms and is reported as a configuration issue; a contact whose side is in conflict creates no inside connection. A window with an inside and an outside contact opens to the outside only by its outside contact. Cross ventilation reads inside doors with the same debounce as every opening, and a tilted three-state inside door reaches the house map as tilted.
- Settings: "Connected room" is explained as an inside-door setting and a room chosen for an outside opening is refused with an explanation instead of being dropped silently; clearer texts for the contact logic (inside doors never start an airing), the legacy cross-ventilation field and a contact set up differently in two rooms (German and English).
- Floor plan editor: a changed north angle needs a new confirmation (number field, keys and compass; the same angle keeps it), windows and doors naming a contact FreshAirIQ no longer has are marked and named in the hint (nothing is deleted), and "Adjust position and shape" follows the saved plan, also after reopening, undo and redo.
- House map windows (UI order): every window – removable moisture before and while airing, openings, air paths, a room without data, support, the menu – has the blue house map style; window titles in a readable colour on their header; tiles, hints and secondary texts checked at 4.5:1 in every window. "Removable moisture" explains in one sentence what is shown before and while airing, why the rooms listed differ, and why 0 ml can show right after opening; the full explanation is folded away. Names as the sensors ("Entfernbare Feuchtigkeit", "Prognosesicherheit"), minutes in the moisture window written alike.
- House map design (card editor "Design & colours", option `design`): FreshAirIQ design (default, unchanged), the Home Assistant theme (light, dark, custom and transparent themes; a theme switch is followed at once) or own colours, border width and corner radius – for the frame and windows of this card only; plan, weather and the room state colours never change; unreadable combinations are replaced automatically.
- Browser compatibility (Safari/WebKit, Firefox, wider system fonts): the floor plan editor keeps working when the browser refuses pointer capture (Firefox) and answers a size change in the next frame (no resize loop error in Safari); the forecast days, the menu entries of the house window and the card editor's selection fields stay inside narrow cards; a small room keeps its readings (down to the 12 px of the smallest name) before they are left out.
- Weather forecasts: when Home Assistant's connection changes, the house map moves its forecast subscriptions to the new connection at once and ends those of the old one (until now only with the next redraw – never in a hidden browser tab); a forecast another card still shows on the old connection stays.
- Room labels look the same in every weather: the plan keeps one rendering layer, so moving rain no longer switches the labels' font smoothing (subpixel → greyscale) in Chromium-based browsers.

### Marketplace, downloads and branding
- hassfest: the translations follow Home Assistant's current schema (an unused options selector block and the older duplicate form sections removed, the room subentry names its type "Room"/"Raum"); the integration declares that it is set up from the UI only (`CONFIG_SCHEMA`). No visible text or setting changes.
- Installation archive: every release carries `freshairiq.zip` for manual installs (downloads counted by GitHub), the files of `custom_components/freshairiq` at its root – the same files an install from the source archive gives, built reproducibly (sorted files, fixed time stamp, same SHA-256 for the same source; `tools/build_install_zip.py`). The release workflow publishes only after the checks pass: draft with both assets → asset verified → published. Configuration, entities, rooms, floor plans, dashboard settings and learned data are untouched by the change of the download path.
- The Marketplace and HACS keep installing from the source archive (hacs.json unchanged, no `zip_release`): updates work as before and every earlier release stays installable from the repository menu; existing releases are not changed.
- Download statistics from GitHub's own release data (`tools/release_downloads.py`, weekly workflow `downloads.yml`): downloads of `freshairiq.zip` and other assets per release and in total. GitHub does not count the source archives (installs through the Marketplace and HACS), so these are not in the numbers and earlier releases have no counted downloads; a download is not an installation. No telemetry.
- HACS and hassfest validation as their own workflows (no ignored checks), workflows least-privilege; manifest ordered for hassfest with the categories `climate.fans_ventilation` and `sensors.air_quality`.
- Branding in German and English: the branding artwork now also in English (same design, only the text differs) for the English README; a language-neutral logo card and GitHub social preview; README language selection; installation via the Marketplace (Home Assistant 2026.11+) or HACS with a My Home Assistant button.

### Integration
- Optional global automation lock (Notifications & energy → Automation lock, e.g. `input_boolean.urlaub`): while it is on FreshAirIQ starts no automatic device action – no covers, no fan switched on; a fan FreshAirIQ switched on itself is switched off once and followed to its result; fans switched by hand or by other automations are left alone. Recommendations, warnings and diagnostics stay. When the lock ends the situation is decided anew – nothing is queued. An unavailable or deleted lock entity does not lock. New status binary sensor "Automation lock" for other automations (FreshAirIQ does not pause them). The fan control reports the new state `locked` (and `stopping` while its own switch-off runs). Local lock periods and per-room device locks are unchanged.

## 0.26.6.1
Hotfix release on top of 0.26.6.0: dialogs stay on top during live updates (#20), cross-ventilation pairs accept room names (#25), an optional Home Assistant Mold Indicator per room for the surface humidity (#21), and a larger, readable floor plan editor (community feedback).

### Fixes
- Dialogs on top (#20): a live update patched the open details, rooms or support window against freshly rendered HTML and removed the `popover` attribute set at runtime – the window fell out of the browser's top layer and was cut to the card (UIX, card-mod, glass themes, transformed parents). The live patch now keeps that attribute and lifts the overlays again afterwards; nothing else in rendering, CSS or scrolling changed.
- Cross-ventilation pairs with room names (#25): "Schlafzimmer+Wohnzimmer,Esszimmer+Küche" was stored as typed and silently ignored, because the recommendation, the cross-ventilation detection and the house strategy only understood internal room keys. One shared resolution (exact key first, then the unique room name – case and umlauts as in the room-key convention) now serves the options flow and every reader; only keys are stored ("schlafzimmer+wohnzimmer,esszimmer+kuche"). Malformed, unknown, ambiguous, same-room and repeated pairs are rejected in the options flow with the reason (DE/EN). Pairs stored with names by an older version are migrated once and idempotently at start; valid key pairs stay exactly as they are, what cannot be resolved is kept in the option and logged once per Home Assistant run. Floor rules, contact debouncing and learning are unchanged.

### Added
- Mold Indicator per room (#21): a room can name Home Assistant's "Mold indicator" helper (only entities of that integration are offered; area import suggests it and no longer offers it as the room humidity). A valid reading (finite, 0–100 %, unit %) replaces the internal surface humidity estimate inside the room evaluation – before mould risk, urgency, the ventilation advice and the close decision. Without a helper, or with an unavailable or invalid reading, the internal estimate is used exactly as before (formula, global surface factor and all limits unchanged; room air, absolute humidity, ventilation physics and learning untouched). The value stays an estimate. Rooms with a helper publish `surface_rh_source` (`ha_mold_indicator` / `internal_estimate`), the helper entity and the reason of a fallback; diagnostics show the source but never the helper's entity id. Each room uses its own source.

### House map editor (community feedback)
- The floor plan editor opens in its own workspace over the whole screen (top layer, independent of the dashboard card's width or a transformed parent); the house map stays underneath and comes back on save or cancel.
- A steady drawing: its size comes from the layout alone, never from the properties, a message or a hint. On a wide editor and on short landscape screens (e.g. 844 × 390) the properties stand beside the drawing at a fixed width; on tall narrow screens (tablet portrait, phone) they take a fixed share below it and scroll on their own. Choosing a room, wall, window, door or corner, a tool or a panel never shrinks or moves the drawing (on a 768 × 1024 tablet it shrank from 511 to 465 px; at 844 × 390 drawing, properties and toolbar overlapped – both fixed).
- A calm toolbar: floor, Quick | Precision (clearly told apart, each with a short explanation), "+ Room", "Window", "Door", "Passage" and "More" (grid, snap to 90°, fit rooms together, propose again, add missing rooms, export, import, help). Undo/redo and zoom/fit float at the bottom corners of the drawing, save and discard stay under the properties.
- Short hints over the drawing say what to do with the chosen object or tool ("Tap an outside wall to place a window.") and otherwise the next sensible step (rooms missing, no window yet, openings without a contact, save). The empty properties show the steps of the workflow with ticks: floor, rooms, position and shape, windows/doors/passages, contacts, check and save – no forced wizard.
- "+ Room" opens a small panel: which room, its shape as pictures (rectangle, L, U, own shape = rectangle in Precision mode to drag the corners), add.
- Properties by object: a room shows area, "Add window", "Rotate 90°", "Edit corners" and its floor, with the corner coordinates and the connections without a shared wall in sections that open on demand; a wall its length, the corner that stays, the lock and its angles; a window or door its kind, width, hinge/opening (doors) and the contact assignment first, position on the wall and mechanism in sections. On a phone "Drawing only" gives the drawing the whole height; the selection stays and "Edit" brings its properties back.
- Messages float over the drawing, can be closed and name a way out (e.g. a corner that cannot be removed, an invalid plan when saving, a file that cannot be imported, a failed save keeps the draft).
- Readability: all editor colours come from the Home Assistant theme through editor tokens; if a theme's text, muted text or accent does not reach WCAG AA contrast against the editor background, a checked light or dark palette is used. Text sizes at least 14 px, controls 44 px, the active tool and the chosen object (thicker outline, marked properties) stand out. The house map and other cards are not restyled.
- The width handles of a selected opening no longer cover the middle of a small door or window, so it can be moved there (it was only widened before when drawn large).
- All functions, the stored plan (no new schema), the geometry, the house map and every FreshAirIQ calculation are unchanged; Escape now also ends an active tool.

## 0.26.6.0
House map release (owner request 02.11.): the floor plan fills the whole card and the air moves through the house the way it can.

### Changed
- House map: the plan fills the card – no frame, tiles or text around it. The menu button lies on the plan at the bottom right; the menu holds the layers (action, temperature, humidity, CO₂, air paths, quality), the details (recommendation, weather, forecast figures), floors, guests, the notes about the drawing (proposal, estimated room sizes, unconfirmed north, "wind streams are schematic", the air-path model) and support/editing. The wind tile is gone: the animated streams show where the wind comes from (the wind figures stay in the details). Warnings that need a tap (another floor needs action, live connection disrupted, auto focus paused) lie on the plan at the top left.
- House map wind: air coming in through an open window moves through the house only where rooms are connected – through the drawn door or passage between two rooms, else through the middle of the wall the plan connects them by; never straight through a wall. Where two rooms have no such place the stream ends. At the other end it streams out of the open window again and fades outside the house; a room with a second open window lets the air out there when no air path is known. The air-path layer follows the same passages.

### Fixes (hotfix 0.26.6.0)
- Exhaust fan lock period: when the switch-off at the start of the lock period failed (call refused, or the fan never reported "off"), the room lost its ownership at once – the fan ran on through the night, nothing tried again and the status read "stopping". The failure now keeps the run FreshAirIQ's and the failed state; the switch-off is tried again after 10 minutes, at most three times in all (no endless retries); the status says "could not be switched off automatically – please switch it off by hand" and the trace records each result. A fan switched off and on again by hand, or taken over by another automation, stays the user's; an unknown fan state is no proven switch-off.
- House map editor: the plan's connections are shown in the editor too – as a logical link (dashed, its kind as a symbol), apart from the drawn doors and openings; a connection whose rooms already have an opening on their shared wall is drawn once, as that opening. A door or open passage without a wall the two rooms share is marked ("no shared wall").
- House map editor: arrow keys, Delete and Backspace change the plan only while the drawing has the keyboard; a button, a field or a select keeps its own keys and never moves or deletes a room.
- House map guests: the guest settings are found like on the FreshAirIQ dashboard card – by the entity's FreshAirIQ key and the card's config entry (a renamed entity still works, a second FreshAirIQ entry is never changed; with several entries and none known the count is only shown) – and stay within 0–20.
- House map air: a door, window or passage counts as a way between two rooms only when its whole span lies on the wall both rooms share – computed from the current plan, so a stale target after a room was moved is never used; a door or open passage connection only where the rooms share at least 0.3 m of wall (a corner, a gap or another floor is none; stairs, shafts and ducts are no way through a wall). The air is never drawn through a wall without such a place. The layout check reports both cases as warnings (`W_OPENING_NOT_SHARED`, `W_CONNECTION_NO_WALL`); saving stays possible.

### House map and touch editor (0.26.6.0, second build)
- Walls: the house map and the editor draw the very same walls (one function): exterior walls thick, a wall two rooms share once and thin – also where it is shared only partly. The rooms no longer have an outline and a shadow of their own (that made shared walls look like exterior walls); one shadow lies under the whole house. A door or open passage is a real gap in the wall on both sides, exactly as wide and where it is; moved or removed, the wall closes again.
- Doors, windows and passages: drawn light with a dark rim, readable on every room colour; interior and exterior doors have the same symbol; the state keeps its own colour band. Doors can have a hinge side (left/right, seen from inside the room) and open into the room or to the other side – set by tapping the door in the editor, drawn with leaf and swing arc; whether a door is open still comes from its contact. Plans without these settings stay as they were.
- Floors: every other floor (and "All floors") is a button at the bottom left of the plan; the floor shown is not offered. A floor where an action is needed (air now, close, critical) pulses gently – not for waiting, a running airing or normal values; with reduced motion it keeps a static mark. The notice "action on another floor" is gone; auto focus and the manual floor choice work as before.
- Menu: a real window over the plan (layers, details and figures, guests, notes about the drawing, support, editing) that stays open during live updates; the floors are no longer in it.
- Support: opens its own window over the house map with the support functions of the FreshAirIQ card (diagnostics with required description, export, feedback, cooldowns, error codes) – the same code, only in the house map's look; it no longer jumps to the integration page.
- Editor on phones and tablets: tap a room, a wall, a door or a window to choose it; a finger moving over something not chosen moves the view, two fingers zoom, only the chosen room moves with the finger. Every wall has a wide invisible touch area. The panel sits at the bottom on phones and beside the plan on large screens.
- Wall lengths: tap a wall – its length is shown on the plan; enter a new length in metres, choose which corner stays, apply. The wall at the other corner moves along in parallel (a rectangle stays a rectangle, slanted walls work too), a wall a neighbouring room shares moves along with it; a wall shared only partly, an overlap, an invalid shape or a door that no longer fits is refused with a message. A wall length can be locked (corner drags, the size handle and later edits keep it). Undo/redo and saving include it. The house map geometry stays a drawing – Home Assistant room sizes are not changed.
- Connections: a door or open passage in the plan's connections can be turned into a drawn door or passage on the shared wall (the connection is then replaced, never kept twice).

### House map UI hotfix (0.26.6.0)
- Floors: "All floors" is gone – each card shows one floor; for several floors at once the card is added several times. Each card can have its own floor (`floor: upper_floor` – floor id, level or name; also in the card settings) and keeps its own choice, so several cards never switch each other; a stored "all floors" choice of an older build falls back to the card's floor. Floor buttons and the menu are smaller and sit in a bar at the bottom edge of the card, below the plan – they never cover rooms, walls, windows or labels; the plan's own bottom margin stays a free zone for the wind; on narrow phones and with many floors the buttons wrap.
- Support window: "Export diagnostics" and "Send diagnostics to support" stand side by side, equally wide and high, centred text (at most three lines); the window scrolls and its close button stays reachable on small screens. The functions are unchanged (required description, export, sending, cooldowns).
- Editor: an interior door or passage can no longer be dragged, widened or set (wall field) off the wall both rooms share – the move is refused with a message instead of silently turning it into an outside door. Doors and passages placed with the interior tools carry `interior: true`; such an opening off a shared wall blocks saving (`E_OPENING_INTERIOR`, in the browser and in Home Assistant). Older plans without the mark behave as before.
- Editor: schematic plans show plan units instead of metres and can get a real scale from one measured wall ("Set scale": every room and opening width is scaled alike, the plan is metric from then on; undo restores it). Metric plans are unchanged.
- Editor on phones and tablets: walls, doors, windows and passages have 44 px touch areas and corner handles 44 px; where areas overlap the nearest object is chosen (a door before the wall it lies on, the wall of the room tapped into). Handles are shown only for a chosen room or corner, so a chosen wall keeps its neighbours tappable.

### House map look (0.26.6.0, sixth build)
- Rooms show their state as their surface: a calm, cool tone when all is well, muted amber while waiting, brighter green/cyan/orange where something is to do (air now, keep airing, close) and coral with a faint hatch when critical; a soft inner rim glows gently on rooms that need an action (not with "animation: false" or reduced motion – the room breathing now also stops with reduced motion, which it did not before).
- The white label boxes are gone: the room name stands on the room surface in a colour chosen for contrast (≥ 4:1) with a soft halo; the state is a small dark capsule (symbol and short word) and large rooms add temperature and humidity below. Small rooms show name and capsule, tiny rooms only the state symbol; texts never leave the room (shortened instead, never below 12 px).
- Door swings are a quiet hint (hairline, finely dashed, half transparent); the door leaf carries the door.
- Windows on an interior wall (e.g. a guest WC window from a proposal that found no free outside wall, or after a room was moved) are found in the editor: "N windows sit on an interior wall – move all to outside walls" and per window "Move to the outside wall" put them centred on the room's nearest outside wall (one undo step, saved as usual). Corner and width handles in the editor are drawn small, their touch area stays 44 px.

### House map labels and weather (0.26.6.0, seventh build)
- Room labels always stay inside the room's real outline – also in L- and U-shaped rooms, which are no longer measured by their bounding box: the label goes where the room is wide enough (measured line by line), and the richest variant that fits is shown (name, state and readings; then without readings, a smaller name, the short state word, only the state symbol, a shortened name). Text widths are measured, not estimated. A room too small for any text shows its state as a dot sized to the room (at least 18 px); name and values are one tap away.
- Local weather top right: outdoor temperature and humidity from FreshAirIQ, or the card's own sensors (`weather_sensors: sensor.a, sensor.b` – also in the card settings), each with its unit; unknown values are left out. It sits in a slim bar above the plan together with notes that need a tap, so nothing covers the plan. The live dashboard data carry `outdoor_temperature` and `outdoor_humidity` for it (additive).

### House map atmosphere and mould limits (0.26.6.0, eighth build)
- Labels: a room keeps its temperature and humidity before the state word – the readings may stand in two rows (°C, %) and the state may shrink to its symbol; the name may get smaller. Labels keep door swings and open sashes free. A long name in a small room is shortened to its last word ("Gäste-WC" → "WC") before an ellipsis; a very small room shows its short name alone, a tiny one a state dot; the full name is always the label's title. Cause of the missing readings in bedroom and bathroom: readings existed only in variants with the full or short state word, which did not fit next to a long state such as "air possible · wait".
- No background grid: the plan lies under a sky that follows the real weather – a calm gradient, a soft depth and a soft shadow under the house instead of the hard offset. Day, twilight and night come from `sun.sun` (elevation) or Home Assistant's "clear night" condition, never assumed. At night the sky turns deep night blue, the rooms lie in a cool, dim light (walls, symbols and labels stay fully readable above it) and stars appear – many on a clear night, a few through broken clouds, none when overcast; at twilight a soft violet veil and the glow on the sun's side.
- Weather around the house, only from Home Assistant data (FreshAirIQ weather summary and `sun.sun`): sunlight with soft rays from the sun's side (only with a known azimuth), twilight glow, stars on a clear night, drifting cloud shadows, fog bands, rain and snow slanted with the wind (about 5° per m/s), a faint flash with thunder. Nothing is drawn without data; the weather is kept off the house (rooms, labels and controls stay clear).
- Room climate at rest (from the room's readings; nothing for stale data): warm rooms glow softly warm, cool rooms cool (20–22 °C neutral); humid rooms carry a soft mist (from 60 % RH, livelier and marked "↑" while humidity rises ≥ 3 %/h), dry rooms a fine dry texture (below ~38 %); the model's mould risk level shows as speckles along the walls (four steps); an active moisture source lets steam rise; a running exhaust fan turns slowly. Rooms at rest breathe very gently, airing/close/critical rooms as before.
- Airing: fresh air reaches into the room at an open outside window as a soft cone (shorter when tilted, none while the opening delay is running), fine particles travel with the wind streams into the room, through doors and passages and out of the other window; after closing the air fades out over a few seconds. A modelled picture, not a flow simulation.
- Look: one calm family of room surfaces (no more yellow rooms – waiting is a quiet blue-slate), slimmer softer walls, quieter door swings, seven wind streams with shorter turns along the walls (no crowding).
- All animations stop with "reduce motion" and the card's animation option and pause while the card is hidden.
- Mould risk limits: "Advanced model parameters" → "Mould & CO₂" now sets all four limits of the estimated surface humidity – slightly elevated (default 60 %), elevated (70 %), high (80 %), very high (90 %). They must rise strictly; existing settings are kept; an older "high" limit at or below 70 % keeps its value and the two new limits are placed just below it. The limits are used for the room's mould risk level everywhere.

### House map comes alive (0.26.6.0, ninth build)
- Labels (regression of the eighth build): the swing of every door and the sash area of every window – also closed ones – were kept free of labels; in small rooms only the poorest label variants were left, so temperature and humidity disappeared (e.g. study, children's room, bathroom) and names were cut ("Arbeitszim…", "Bad…"). Now only door swings and open sashes are kept free, and only as long as a variant with readings still fits – readings come first, then the swing. Compound names break into two rows ("Arbeits-" / "zimmer"), the state symbol may stand in front of the name, the readings below; names are no longer cut while a room has space.
- Wind: the air around the house is now a modelled wind field drawn on a canvas layer over the plan – fine, softly glowing threads travel with it and leave fading trails, a few brighter heads give depth, and the earlier wind streams became broad, nearly clear air masses whose bend changes slowly. The field follows the measured wind direction and speed: the threads begin to bend before an outside wall, slow down in front of the windward wall and split towards its ends, glide along the facade and speed up past the corners; behind the house the air is calmer. Behind the corners where the flow separates, soft eddies roll up from time to time, grow, drift downstream and dissolve – larger and livelier with stronger wind. Gusts are events (rise, peak, decay) sized by the measured gust when Home Assistant reports one, otherwise a small decorative variation. Weak, moderate and strong wind differ in density, speed and eddies. No wind data: no wind is drawn. A modelled picture – not a measurement, not a flow simulation.
- Airing: through an open outside window part of that air flows into the house without a break – narrow at the window, fanning out in the room, narrow again at each door or passage, out through the other window (cross ventilation through several rooms); a tilted window lets in less and narrower air. In a room told to close, the air moves calmer and warmer. After closing, the air fades out over a few seconds. Labels, walls and symbols stay clear of it.
- Rooms: a measured drying (humidity falling ≥ 3 %/h) shows as "↓" next to the reading and a clearing mist; rising humidity as before ("↑", livelier mist).
- Top left: the whole house's removable moisture (theoretical, all floors, every room once, only valid readings) and FreshAirIQ's recommended airing time – while airing the time left; with little forecast confidence rounded to 5 minutes. New values glide there instead of jumping. A tap explains the values (removable vs. reachable within the airing time with the learned air exchange, confidence, per room). The live channel carries `theoretical_potential_total_ml` additively.
- Animation: one loop per card at about 30 frames per second; the air layer pauses with the card and stands still (a calm picture of the streamlines) with "reduce motion" or the animation off. No new dependency (canvas 2D, no WebGL).

### House map: the same values as the card, wind that follows the weather (0.26.6.0, tenth build)
- Removable moisture top left is now exactly the FreshAirIQ card's value. Cause of the difference: the ninth build showed the theoretical value of a complete air exchange (`theoretical_potential_total_ml`, or a sum of the rooms) and rounded the time itself, while the card shows FreshAirIQ's "removable now" – `potential_total_ml`, what the learned air exchange of every calculated room is expected to remove within the recommended airing time (sensor "Removable moisture"), and while airing the amount removed so far. Now the house map calls the card's own function (`removableNow` in freshairiq-card.js): same data, same rule, same rounding; the extra live value is gone again.
- The time top left is that recommended airing time ("≈ 1947 ml in 12 min") – the amount belongs to exactly this time; while airing "so far ≈ 322 ml · 5 min left" as on the card. While the house decision says "wait", the amount is shown as possible and no time. The explanation on tap says so.
- Wind character from the real weather (Home Assistant data only: mean wind and measured gust, weather condition, rain/thunder, sun.sun): sunny – fewer, warm-white, long soft threads, slower gliding, gentle and rare eddies, softer air layers; neutral – calm and even; rain – a little denser and cooler; lively – more layers and eddies; storm – bundled, fast, crisp threads, tighter curves and large rolling eddies, fuller air layers. Gusts without a measured value stay a small decorative variation that suits the mood; a measured gust always sets the size. Labels stay clear in every weather; the weather never changes a room's state or the recommendation.
- Phone: the info bar above the plan breaks into two rows instead of letting moisture and weather overlap.

### Hotfix after the independent review (0.26.6.0, eleventh build)
- Moisture signs (F01): the shared helper took the absolute live balance and cut negative potential to 0 – a balance of −322 ml (moisture added) appeared as "so far ≈ 322 ml", an airing that would add moisture as "0 ml". Now signs are kept: removed shows "≈ N ml", added "+N ml added" / "+N ml would be added" – on the house map, in the IQ view and as before in the classic balance; no success claimed for an increase.
- Window inflow (F02): the air entered only where one of the fixed decorative streaks happened to cross an open window – the same window one metre further along the wall got none. Now every open, confirmed outside opening the wind presses on (published facade pressure ≥ 0.3, the airflow model's inlet threshold) gets its own inflow, wherever it sits; the canvas air inside follows it.
- No invented cross flow (F03): without a known air path, any other open window of the room was used as the outlet – also on the same facade. Now the air leaves the house only along a directed path the airflow model published; otherwise it stays in the room.
- Unknown wind speed (F04): a wind with a direction but a missing speed or an unsupported speed unit was marked available. Now it is `available: false` with the reason `no_speed` (different from a measured calm); the airflow model stays topological and the map shows "speed unknown" and no wind animation.
- Session state (F05): the IQ view and the house map counted a session only until the window closed, while the backend's live balance and remaining time include its final measurement. Both now count it until the final measurement, like the backend and the classic panel.
- Time over target (F06): a remaining time of −3 min appeared as "3 min left" (house map) or "3 min" (IQ view). Now: "3 min over target" / "+3 min".
- Wait and night (F07): the house map used its own narrow wait check. It now takes the IQ view's own decision (`_iqFacts` in freshairiq-card.js: wait, pollen wait, night strategy, delayed release, running session), so it shows a time exactly where the IQ view does.

### House map editor, sun position and README (0.26.6.0, twelfth build)
- Wall lengths, one wall at a time: a new length changes only that wall – the chosen corner stays, the other corner moves along the wall and the next wall takes up the change. The opposite wall keeps its length and a room may stop being a rectangle. A wall shared with a neighbouring room no longer drags the neighbour along; growing into it is refused with an explanation ("would overlap the neighbouring room – fit the rooms together instead"). Before, both corners moved (the opposite wall changed too).
- Locks: besides a wall's length (`locked_walls`) the angle at a corner can be locked (`locked_corners`, new optional layout field, normalised in Home Assistant like `locked_walls`). Later edits carry locked walls and angles along; when an edit cannot keep every lock nothing changes and the message names the wall or corner and a way out. The editor never saves a changed locked value.
- 90° corners: the wall panel shows the angle at both corners (inner corners of L and U rooms as 270°) and offers "Corner … to 90°" for that one corner – the turning wall keeps its length, nothing else is squared. "Snap to 90°" in the toolbar makes a dragged corner near a right angle (±6°) snap to it exactly; the grid still applies.
- Fit rooms together: rooms measured one by one and pushed close (up to about 35 cm apart, also with slightly different lengths such as 3.92 m and 3.98 m) are fitted into one house. Every room only moves as a whole – no scaling, no bending, locked dimensions win; corners line up along shared walls where nothing is locked. A preview shows the result (dashed rooms, shared walls highlighted, notes on different lengths, locked corners and overlaps) and nothing is saved before "Apply"; undo/redo work. Shared walls then count as interior walls (drawn once), doors on them link both rooms (also for the air paths in Home Assistant), windows stay outside.
- Door swings in the editor only: the house map draws the door leaf with its state but no swing arc any more, and a closed door no longer reserves label space for an arc nobody sees. The editor keeps the arc for setting hinge and direction.
- Sun position: the sun on the house map follows `sun.sun` during the day – redrawn when azimuth or elevation moved by 2° (about every eight minutes), not on every Home Assistant state change; before, it moved only when the day phase changed. Its side follows the plan's north; without a confirmed north the map shows even daylight from above, no sun disc and no rays.
- Floor names: the editor shows the same readable floor names as the map's floor buttons (ground floor, upper floor, basement, attic …); internal ids are unchanged.
- Documentation: README (EN/DE) presents the house map with pictures and a feature overview; house map guides describe the new editor tools; outdated "All floors" picture replaced. Pictures are renders of this release's card code with demo data.

### Hotfix after the independent review of the twelfth build (0.26.6.0, thirteenth build)
- Window sensor in another room (F01): where a window is drawn, which sensor it has and which room it airs are now independent. A guest WC window whose contact is set up for the hall can be drawn in the WC: the map, the opening details and the air paths take the sensor's live state (and its configured facade) from the room that has it in its setup – the physical room first. The editor offers every contact of the setup for an opening, the room's own first, the others marked with the room they air. The hall's decision is unchanged (the plan never feeds the decisions).
- Shared contacts are no longer doors by themselves (F02): a contact used by two rooms is drawn as a door between them only when it is known to be a door – stated as a door or as a door to a neighbouring room in the setup, or a door sensor in Home Assistant (device class door/garage_door). A shared window – and a shared contact of unknown kind, like an unknown contact of a single room – is drawn once as a window and is no connection: in the room that states it as a window, else the room that lists fewer contacts (a hall borrows its neighbours' windows), else the smaller room. A proposed shared door now sits in the middle of the stretch both rooms share and is no longer moved along with windows on the same wall.
- Rooms drawn clockwise (F03): the outside of a wall is taken from the polygon's real orientation (JS and Python alike). Fitting rooms together now finds the matching walls of a clockwise room, and a clockwise room's windows face the right way for the wind (before: 180° off). Corner order, opening walls and locks are unchanged.
- Locked angles and corners (F04): a locked angle is followed by its corner, not only by its index – adding or removing a corner next to it, or removing the locked corner itself, is refused with its own message ("changes a locked angle"); a corner added or removed elsewhere keeps the lock on the right corner.

## 0.26.5.5
Hotfix release on top of 0.26.5.4 from a community diagnosis: a door opened inside its opening delay no longer acts before the delay is over, an airing no longer flips between "Close" and "Continue ventilating" with unchanged readings, a stored close no longer blocks proven comfort cooling, a neighbouring-room humidity sensor in another unit than % is no longer read as relative humidity, exhaust fans shared by several rooms follow one common state, staggered windows keep their own minimum time and the live coach only counts rooms really aired. Golden master changed only right after a physical close (live coach). German and English verified.

### Added
- House map (owner request 02.11.): the floor plan comes first. Wind, layers and a menu sit below the plan; the menu holds the former header (recommendation, weather, forecast figures), the floors, the guests (the integration's own guest settings, changed with −/+), support (Home Assistant's page of the integration with the diagnostics download) and editing. Walls are drawn as they are: thick where a room has no neighbour, thin where two rooms share a wall (also split along a partly shared wall). Openings have their own symbols, readable without colour: window panes (open: sashes, tilted: a wedge), a door leaf with its swing, a passage as a real gap with jambs. A connection without a drawn opening shows a marker on the shared wall and is never drawn as a door; a detected moisture source shows a drop in its room; rooms with a running airing, a close advice or a critical state breathe gently (not with "animation: false" or reduced motion).
- House map editor: tap a room, then move it with the arrow keys (Shift = ten grid steps), also in Safari; the page does not scroll and undo/redo works. Dragged rooms snap onto a neighbour's wall line with a guide line and can never be dropped onto another room; corners, door and window handles are larger for fingers; walls and opening symbols as on the house map.
- Window or door per contact: every opening form has "Kind of opening" (not stated / window / door). When all contacts of the rooms in an advice are stated alike, it says "Fenster in Bad schließen", "Tür in Flur öffnen" (English "Close the windows in …", "Open the door in …"); a contact stated as a door becomes an outside door in the house map proposal. Not stated (also every older setup): the advice stays as before – nothing is assumed.
- Exhaust fan lock period: the automatic fan control of a room has an optional lock period (start and end, e.g. 22:00–07:00, also over midnight; off without both times). Inside it FreshAirIQ switches no fan on and switches off a fan it switched on – on time, also without a new reading, before moisture source, follow-up and recommendation; a fan switched on by hand or by another automation stays as it is. A fan several rooms share is not started by another room either. Status: "Ablüfter wegen eingestellter Sperrzeit ausgeschaltet"; no switch-on requests and no repeated attempts; afterwards the normal control resumes. The maximum runtime is unchanged.
- House map (owner request 31.10.): the wind is drawn as soft, translucent wave ribbons (three layered strands per stream that fade in and out at its ends) instead of dashes. The waves are moved by one continuous clock of the card – a new value, a redraw or a change of wind speed never restarts or cuts them; the air-path dashes continue on the same clock. Still with "reduce motion" or the animation off.
- House map editor: "Tap an interior door" and "Tap a passage" place a door or an open passage on a wall between two rooms (refused on an outside wall); the air paths read them as the link of both rooms. The opening tools are available without a floor plan template. The width of a selected opening can be dragged at both ends (stays centred, inside its wall, at least 0.3 m, on the grid) or changed with −/+.
- Passive test of a new moisture formula: the candidate formula `humidity-hybrid-2026-10-31-r1` is calculated next to the active start forecast and compared with the measured result – it changes no recommendation, close decision, fan, entity or learning value and is never switched on automatically. Fair pairing: both use the same frozen start (start room and reference humidity, room volume, cross-ventilation known at the opening, frozen production curve) and are read at the same measured duration; sessions with a moisture source, a reversed reference air, failed measurement gates, a cross-ventilation change during the airing, a missing measurement or values outside the calibrated range are excluded with their reason. "Wie gut FreshAirIQ aktuell vorhersagt" shows a compact section at the end (MAE of both formulas, difference, number of comparable airings, the error without any forecast – "always 0 ml", which the formula study found almost as good –, preliminary status; German and English); "better" is only reported when the test formula also clearly beats "always 0 ml". Sessions under an opening-learning quarantine are marked, not excluded; the pair per airing and a summary are part of the diagnostics. Sessions recorded before this version stay "unavailable".
- Support diagnostics need a problem description: "Diagnosedaten an Support senden" works only with at least 10 characters in "Fehlerbeschreibung (Pflicht)"; the card says why, and the integration refuses a send without one (`support_message_required`). Reports without a description could not be assigned to a case.
- House map as dashboard style: the FreshAirIQ card offers "Hauskarte (Grundriss)" under "Darstellung" next to Classic and FreshAirIQ IQ. The card then shows the house map instead of the dashboard, its editor shows the house map options and the choice to go back.
- Automatic control of a room: optional "Other automation controls the fan" (switch, helper, binary sensor or timer, e.g. Alexa after the dryer). While it is on, FreshAirIQ sends nothing to the room's fans, gives up its ownership and never switches them off; the room shows `external`.
- Fan follow-up countdown: the fan control publishes when the follow-up ends (`follow_up_until`) and when the maximum runtime stops the fans (`runtime_limit_at`) – fixed points in time, no value changing every minute. The room view shows "Nachlauf noch X min" next to the fan status, the house map room window a fan tile with the countdown or the latest stop. The 95 % air-exchange display stays separate.

### Fixes
- Staggered windows, selective close (hotfix S1, 01.11.): when a room released its own close (two fresh readings, "Close") while another window was opened only recently, the floor or house advice "keep ventilating" no longer hides it – the advice is "Raum A schließen · Raum B offen lassen", room A shows Close, room B keeps airing; the younger window still keeps its own minimum time. Rooms with a running moisture source, a fan alone and rooms in their final measurement are not affected; when every open room released its close the floor/house decision stays as it was.
- Live coach and IQ time (hotfix S2): after the floor/house decision changed a close into "keep ventilating" (or the reverse), the live-coach state and remaining time no longer describe the earlier decision; an unknown remaining time no longer reaches a number conversion.
- Exhaust fans switched by hand (hotfix A1/A2): a room's own fan that FreshAirIQ had switched off on its own while a shared fan kept running is no longer switched off again with the shared fan after the user switched it on by hand (it is taken over again only by a new automatic start); a shared fan switched off by hand is no longer switched on again by another room that needs it – every room sharing it waits until its own demand has ended.
- House map re-audit (31.10.): another FreshAirIQ entry in the card settings or a new Home Assistant connection moves the two live subscriptions to the new target (before, the old ones stayed and the new target got none); ordinary updates never subscribe again. Layout answers that arrive out of order no longer bring back an older floor plan, and only one layout request runs at a time (a newer revision is fetched right after it). A finger held on the card keeps live updates back for as long as it is down (before, only for 8 seconds); a lost release ends after a minute without any touch event, when the page is hidden or the window loses focus. Unknown forecasts (`null`) are shown as "–" instead of 0 ml in the house map header and the room window.
- House map, page jumping up (hotfix F02, user report iPhone): every live update created the card frame (`ha-card`) anew. Home Assistant draws a new card frame a moment later; the map measured the page in that moment, the card was only a few pixels high and the browser cut the page scroll back – on iPhone (no scroll anchoring) the view jumped up with every update. The card frame and an open room window now stay the same elements, only their content is updated: the page, the focused button and an open room window (no new focus, no scroll jump) stay where they were, also in the floor plan editor (opening and closing it, selection, inputs with their caret, undo/redo, saving). A live update waits while a finger or the mouse is down on the card and follows right after.
- House map subscriptions (hotfix F01): parallel starts (Home Assistant sets the connection before and after the card is shown) gave four instead of two live subscriptions; a failed channel left the other one open; a card removed during the start kept its subscriptions; a rejected unsubscribe was an unhandled error. Now exactly two per shown card and none after it is removed, with one retry timer that ends with the card.
- Formula test section on phones (hotfix 31.10.): "Experiment: Neue Feuchteformel (passiver Test)" could be missing in "Wie gut FreshAirIQ aktuell vorhersagt" because every build of 0.26.5.5 used the same address (`?v=0.26.5.5`) – a phone could keep running an older cached module without the section. The registered card address now also names the build (`&b=` plus a fingerprint of all dashboard files, the shown version stays 0.26.5.5) and every part of the card loads with that address; a new build is therefore always fetched anew (once the page or app is reloaded). If the section cannot be loaded, it now says so with error code FAIQ-UI-SHADOW-001 instead of being left out. The section appears only in the quality view (before also in the other learning views) and also without any comparison ("Noch kein Vergleich").
- Display of the house decision (re-audit 31.10.): the house map names "Lüften möglich · noch warten" (a room the house holds back, waiting colour) and "Daueröffnung überwachen" (a long opening the house tolerates, colour of a supervised airing) instead of "Unbekannt", in German and English and in the room window. Its headline shows a pollen hold, a sensor problem and an upcoming airing with their own symbol and colour instead of a green check; an "okay" published with a warning and an unknown kind are never shown as a plain check. The Classic room tile and the room detail colour a tolerated long opening like the IQ cards (blue, open window) instead of the close colour; a real or protective close keeps its colour. Decisions and texts are unchanged.
- Interior doors and passages (hotfix F01/F05): editor and air paths use one rule – the whole stored width of the opening must lie on a wall stretch the room shares with one other room on the same floor (wall distance up to 5 cm on both sides; before, the editor accepted 25 cm and the air paths 5 cm, so a passage could appear as an outside opening). A shared corner point or a too short shared stretch is no interior wall any more; the editor fits a new door or passage onto the shared stretch (width at most its length, centred) and marks an opening that no longer fits as "counts as an outside opening".
- Formula test statistics (hotfix F02/F03): records dated in the future no longer enter the "last 30 days" (accepted up to 10 minutes ahead for clocks running slightly fast); a "better than always 0 ml" statement needs a known "always 0 ml" error for every pair of the headline – with partly unknown values the known error stays visible, but "better" is not reported.
- House map wind (hotfix F04): switching the animation off or turning on "reduce motion" in the system stops the running wind animation at once (also while the card is open); switching it on again continues the waves without a cut. Leaving the card stops it, several cards keep one animation each.
- Formula test statistics (re-check N01–N05): mixed time stamps (with and without time zone) no longer switch the comparison off; "last 30 days" counts back from now, not from the newest airing; an unknown "always 0 ml" error stays unknown instead of counting as 0 ml; only pairs of the current formula pair enter the numbers (other formula versions are listed apart and the card says how many were left out); equal reports of one airing are chosen by a fixed rule. The CSV export also shows the version at the airing start, the test formula and both errors of a valid pair; the PDF stays the airing record without formula data.
- Ventilation log (audit F02): every new entry of the long-term log keeps the version that logged it, the version at the start and the formula ids of the forecast (and the errors of a valid formula-test pair); the CSV export has two more columns at the end (FreshAirIQ version, forecast formula). Older entries stay empty – nothing is filled in afterwards. The PDF is unchanged.
- Formula test statistics (audit F03): one report per airing whatever the order – a valid pair is no longer pushed out by an earlier exclusion of the same airing; exclusions count once per airing.
- Notifications, title (notification hotfix F1): the title names the action – "FreshAirIQ · Wohnzimmer · Jetzt lüften", "· Jetzt schließen", "· Kühlen", a reminder "· Erinnerung: …". A fan FreshAirIQ switches itself stays a status without a task, a close of a fan-only airing says "Lüfter ausschalten" (never "close the window"), the house push of such an airing is "Automatische Lüftung" instead of "Jetzt schließen". German and English; room names stay as written.
- Notifications, text (notification hotfix F2): plain text in a fixed order – the recommendation, "Warum:" with at most three reasons, then details (forecast) – instead of one run-on paragraph; the house push the same. A room whose action follows the house no longer quotes the reasons of its own contradicting action. `freshairiq_notification` keeps its fields and categories; `message` has line breaks, `speech` stays one readable line.
- Explanation (notification hotfix F3): "mindestens X g/m³ nötig" names the threshold the decision really used – with an active moisture source "bei aktiver Feuchtequelle genügen 0.4 g/m³" (2.3 g/m³ was explained with 2.5), with the hysteresis of a running recommendation and the dehumidify profile their lowered values, at high humidity the smaller threshold. The moisture source shows "Modellindikator 72/100" instead of "72 % Sicherheit" (a heuristic, not a probability). Thresholds and decisions unchanged (golden master: reason texts only).
- Room push after a failed send (notification hotfix F4): a room push that no notify service accepted (service missing, error) is tried again once a minute for up to 30 minutes while the action is unchanged and still open – once accepted, never twice, also after a restart. A push held back by the options, the night window, the room selection, presence or the cooldown is not retried; the event is not repeated. "Close was said" (no "ventilate" right after it, GitHub #15) is stored only once the close message is out. The house push retry is unchanged.
- Exhaust fan after a moisture source (Simon42 #167/#170/#181): in the mode "after a moisture source" the fan no longer stops at the end of its follow-up time while the room's valid recommendation still says to keep airing after the shower; it stops once that recommendation ends. Only inside the moisture-source recovery window (at most 15 min after the source) and for a fan FreshAirIQ runs itself – the maximum runtime and another automation's lock still apply, shared fans are held the same way.
- House map on phones: the floor plan fits the card (no 520-px minimum width and no sideways scrolling), stays centred, labels keep at least 12 px; a live update keeps where you scrolled in the map and the room window.
- Notifications (GitHub #15): the house push "open" no longer follows a house push "close" within the repeat cooldown (they had separate cooldowns); it is sent once the time is over. Critical mould risk or CO₂ is never held back. Room messages already followed this rule.
- Exhaust fans, control removed (hotfix F1): switching off one room's fan control no longer switches off a shared fan another room still holds (follow-up time, off confirmation) or another automation controls; it goes off once nobody holds it. A fan removed from a room's list is switched off when FreshAirIQ had switched it on.
- Exhaust fans, deferred switch-off (hotfix F2): per device – a fan nobody needs any more goes off at once, a fan still held keeps running and follows later; each switch-off is followed to its result (no double commands, nothing lost while another automation controls a fan).
- Exhaust fan wording (hotfix F3): "Lüftungsziel erreicht – FreshAirIQ prüft kurz und schaltet die Lüftung dann aus" while the switch-off waits for its 30-second confirmation; "beendet die Lüftung" only once the command is sent; "abgeschlossen" only when every fan reports off – a fan without a state after the switch-off is never shown as finished (`fans_unknown`, new label key `stop_check`; event fields unchanged).
- Exhaust fan groups (hotfix F4): when only part of a group FreshAirIQ started came on, the start is asked once more before it is reported as incomplete; a group partly switched on by hand is still never taken over.
- Moisture coming in (audit): a window where the reference air really adds moisture is closed even inside the configured minimum airing time (room and live coach).
- Moisture source follow-up (audit F02): the follow-up counts from the end of the source (`moisture_source_last_ended_at`), not from the start of the airing – a shower that just ended after 12 minutes of airing no longer closes while the air outside is still drier. Unknown end: as before. Not when the reference air is not drier or outdoor air is blocked.
- Mixed actions (audit F03): a running moisture source no longer hides another room's close – "Schlafzimmer schließen · Bad offen lassen" instead of only "Wirksame Lüftung weiterführen"; room actions, house-aligned actions and the push follow.
- Performance gate (audit P01): `evaluate_room` had become about 55 % slower than the accepted baseline over several releases. The close decision of a running airing is evaluated only while it runs, and the fine-dust check only with a reading – identical decisions (golden master unchanged), now about +20 %.
- House map card: `custom:freshairiq-house-card` was registered only by the old loader, which Home Assistant no longer loads – the card never appeared in the card picker and a YAML card stayed empty. The card module now registers it.
- Shared exhaust fans (F01): an automation lock protects the device in every room that uses it – a room never switches a fan on or off that another room's automation (Alexa, dryer …) controls right now; its private fans keep working.
- Reference humidity (F02): every open air source is unit-checked before the choice – a sensor in another unit than % can no longer hide behind a valid one (the incoming air is then unknown, never the outdoor air).
- Opening delay (F03): a door opened for the first time during a running window airing waits for its own delay before its air counts; only openings the airing already counted re-open at once.
- Staggered windows (F04, GitHub #23): a floor or house close waits until a window opened later has had its own minimum time – one room's own close or every room saying "Close" no longer ends it early. Moisture coming in still closes at once.
- Learning fallback (F05): when the learned exchange model does worse than physics ("regressing"), the room decision, the 5-minute check, costs and the forecast all use the physical base rate – before, only the forecast did. Nothing learned is deleted.
- Live coach (F06, GitHub #24): only rooms really aired right now count – a room already closed and waiting for its final measurement no longer sets the airing time of a window opened later, and the coach closes only after the youngest window's minimum time. A house close never sets a room's action to Close before the room's own close is released (moisture coming in excepted). Golden master: only the three cycles right after a physical close change (the live coach no longer times them by the closed room).
- Opening delay: a door or window opened inside its configured delay (e.g. 120 s) does not count yet – neither before an airing nor during an airing by the exhaust fan alone. Passing through no longer ends the fan's demand, switches the airing type or the reference air, changes the advice or publishes a house message; the room's `open` value keeps showing the physical state, a running window airing keeps its immediate re-open rule.
- Close decision: a stored close is lifted only when its reason is gone. A measured humidity plateau is no longer undone by a large forecast in the next cycle (community diagnosis: 85 changes "Close" ↔ "Continue ventilating" in 15 minutes with unchanged readings). Comfort cooling lifts a stored close when it is proven: temperature goal on, clearly cooler reference air without noteworthy moisture, two confirmed readings and a measurement frame that is not stale.
- Reference humidity: a humidity sensor that states another unit than % (for example an absolute-humidity sensor in g/m³) is not read as relative humidity. The neighbouring-room pair and opening-specific pairs then give no value (never the outdoor air instead); the room says why (`reference_unit_issue`, reason text) and the diagnostics carry the finding without entity IDs. Before, 9.79 g/m³ was read as 9.79 % and made the supply air look far too dry (2.1 g/m³).
- Shared exhaust fans: the follow-up time of every room sharing a fan keeps it running (the room that switched it on no longer switches it off early); the maximum runtime protects the device also while another room still needs it, and that room does not restart it until its own demand ends; all rooms show the shared fan as FreshAirIQ's (`shared`), never as switched on by hand – no "switch off the fan" request while FreshAirIQ runs it for another room.

## 0.26.5.4
Hotfix release on top of 0.26.5.3: the automatic exhaust fan no longer switches on and off in feedback and its messages say what FreshAirIQ does itself, cooling advice in the comfort profile follows each room's comfort target, and the lower limit for cooling can be set in the comfort profile, an aired room shows how much of its air has been exchanged, the dialogs cover the screen again with UIX, card-mod and glass themes, and exhaust fan rooms, CO₂ and cooling advice no longer contradict each other. Golden master: recommendations unchanged except that rooms in the comfort profile at or just above their comfort target are no longer asked to air for cooling and a room aired by its exhaust fan alone is no longer part of a floor airing. German and English verified.

### Added
- Optional house map (`custom:freshairiq-house-card`): rooms on a freely shaped floor plan (any polygon, several floors) with their FreshAirIQ action, temperature, humidity, CO₂, mould hint and learning quality; windows and doors on their wall with honest states (tilted/fully open only from proven three-state contacts, "open – kind unknown" for ordinary contacts, "confirmation running" during the opening delay); wind from the weather entity (degrees or compass text, km/h, m/s, mph, knots) and a clearly marked air-path estimate (connections only / wind estimate / wind + opening type – never a measurement or air speed); floor tabs, an all-floors overview and an optional floor auto focus (off / hint / automatic with a manual lock); a deterministic first proposal from the room setup and an editor for administrators (quick and precision mode, undo/redo, snap, numeric corners, openings, connections, north direction, export/import, saving refused on a concurrent change). The plan is stored locally and is not part of diagnostics; the existing card, entities, recommendations and automations are unchanged. Golden master unchanged. Audit fixes: a room's colour follows its published mould level (never green at "high", red at "very high"; the action word stays), "confirmation running" only while the contact's own opening delay runs, shared fans are one device per entity in any order, and exhaust fans are read where the room publishes them. Look: brand colours in a comic style, animated wind streams that bounce off closed walls and enter through confirmed open windows (faster with stronger wind), a header with the house recommendation, wind, the forecast for the configured horizon, the night forecast and the outdoor values, readable labels on phones and a detail window per room. Floor plan template: administrators can upload a picture of the plan per floor (PNG, JPEG or WebP – a PDF has to be saved as a picture first), set the scale from a measured distance and north from the plan's arrow, then tap into a room: the enclosed area is detected locally in the browser, its size is compared with the configured room sizes for an assignment suggestion, and windows are placed by tapping on a wall; open passages are closed with a gap slider or a drawn separator line. The picture stays local in Home Assistant, separate from the plan, and is not part of diagnostics; deleting the integration deletes the plan and the picture.

### Fixes
- Card loader: the FreshAirIQ card can now also be created by dashboard add-ons and card collections that build cards in code (`document.createElement`); Chrome refused such a card before and left an empty placeholder.
- Exhaust fan learning model: an airing by the exhaust fan alone (window closed) now uses the room's learned exhaust-fan model – sessions learned it, but the model choice only looked at the contacts and never read it; rooms sharing one fan keep their own values, a room with fan and open window keeps the general model, and a room without its own fan model keeps its previous fallback. The room forecast and its heating cost now use the same active coefficient as the room model instead of always the general one. Golden master unchanged.
- Community report (door delay, comfort cooling): a door with an opening delay that is merely passed through no longer switches the room to the door's own reference air – the reference air of an opening now counts only once its configured delay has passed (the same per-contact value that starts a session; a running session keeps counting a re-opened contact at once), so a short passage no longer changes the room's advice or sends a house message; a room with a temperature goal keeps cooling towards it when the reference air is at most `close_delta` (0.4 g/m³ by default) wetter than the room – the same significance limit the close rule uses – instead of being asked to close for a few millilitres; noticeable moisture ingress still closes, and `close_delta` 0 restores the strict rule. Golden master unchanged.
- Second follow-up audit (F01–F04): the result of switching off a room's own fan next to a shared one was not saved when nothing else changed – it is saved now; after switching off a room's fan control, a fan that did not go off stayed hidden once the shared fan was switched off later – the switch-off now stays "failed" until every fan FreshAirIQ switched off reports off (a late "off" still resolves it); the moisture-source blueprint no longer switches off a fan after a restart or reload just because it is on – only when the moisture source reports a valid "off" and ended less than the follow-up time plus 10 minutes ago (FreshAirIQ keeps this time over a restart), and then only for the remaining follow-up time; a fan without such a source (e.g. switched on by hand), a sensor without a valid state, or – with a source filter – an ended source FreshAirIQ can no longer name after the restart is left alone; the dashboard keeps its "live connection disrupted" notice when only an old payload of another FreshAirIQ entry is left. Golden master unchanged.
- Follow-up audit of this release (N01–N05, S13, S14): when room A switched off only its own fan because room B still needed a shared one, a fan that did not react got the switch-off again every 30 seconds and its result was never recorded – the switch-off is now sent once and followed to "confirmed" or "failed" ("The exhaust fan could not be switched off automatically – please switch it off by hand"); after switching off a room's fan control the result of the switch-off already sent is recorded even while a shared fan still waits for another room (a shared fan alone waits without timeout); a room aired only by its exhaust fan was told to switch the fan off at 1,450 ppm CO₂ because the drying difference was small – CO₂ above its hold band now keeps the fan running, as for windows; the moisture-source blueprint switches a fan off that was left running when Home Assistant restarted (or automations were reloaded) during the follow-up time – it runs the full follow-up time once more; the device blueprint also syncs after reloading automations and waits for a room sensor that does not exist yet at the start. Dashboard: without the live channel the card shows the status and the rooms from the sensors with the notice "Live connection to FreshAirIQ disrupted – limited view from the sensors, retrying" instead of an empty card. Card option: the FreshAirIQ look is now `freshairiq_design: freshairiq | auto`; `theme: auto` / `theme: native` / `theme: freshairiq` work as before, a named Home Assistant theme in `theme:` (e.g. `theme: FrostedGlass`) makes the card follow that theme instead of being read as the FreshAirIQ design, and the editor keeps the theme name. Golden master unchanged.
- Consolidated audit of this release (S01–S19): a close remembered earlier won over CO₂ that needed the air again (1,100 or 1,450 ppm still said "Close") – CO₂ above its hold band now lifts it and the close is decided anew, protection limits such as the maximum duration still close; a short CO₂ sensor outage ended the 50 ppm hold band – only a valid reading below the band ends it now; a fan group with one fan "off" and one "unavailable" was confirmed as switched off – a switch-off is confirmed only when every fan reports off; when room A runs a shared and a private fan and room B still needs the shared one, A skipped its whole switch-off – now A's private fan goes off and the shared one follows once nobody needs it; switching off a room's fan control no longer switches off a fan another controlled room still needs (it follows when that room is done); a switch-off still pending before a restart is followed even when no room is controlled any more; a partly started fan group is shown as "Not every exhaust fan came on – please check the others" (state `partial`, the user has to act, pushed as a task with reminders) instead of "Automatic airing is running". New event `freshairiq_fan_automation` (additive): fires when the automatic fan control changes its state, command result or need for the user while the room action stays the same. The house event no longer takes "Window 1" → "Window 2" for the same instruction (only the running minutes are ignored). A room removed and added again under the same key starts silently instead of replaying its old action. The two device blueprints bring the device in line once when Home Assistant starts (the announce blueprint stays silent) – re-import them to get this. Golden master: no decision changes; the kitchen keeps its CO₂ hold band during the sensor outage of the sensor-trouble scenario.
- Preventive audit of this release (independent physics, decision and automation audit): a CO₂ airing closed inside its 50 ppm hold band (e.g. at 975 ppm with the warning at 1000 ppm) because the small-return and the humidity-plateau close only looked at the warning threshold – the hold band now applies to every close path; a CO₂ sensor without a value (unknown/unavailable) was taken for "CO₂ is down" and ended a CO₂ airing after a few minutes – now the airing follows the duration planned when it was opened and the room says "The CO₂ sensor reports no value; CO₂ is not assessed" (a switched-off CO₂ goal behaves as before); a humidity value that was merely held by a silent sensor counted as a humidity plateau and closed an airing that was still drying – a plateau now needs at least one new humidity report in its 15-minute window (a sensor that keeps reporting the same value still makes one); with several exhaust fans of which only some came on, the start counted as failed, FreshAirIQ let go of the group and the fan that did come on ran on unattended – the start is now "partial", FreshAirIQ keeps the fans it switched on and switches them off as usual; the fan automation shows how many of several fans are on (`fans_on`, `fans_total`, `group_incomplete`) – a fan switched on by hand is still respected, FreshAirIQ does not start the others; the switch-off sent when a room's fan control is switched off is now followed until the device reports off (confirmed) or the timeout (failed) instead of staying "sent". Unchanged by decision: inside the planned airing time a close is still allowed when the reference air is at most the close difference (0.4 g/m³) drier. Golden master: no decision changes, only the new fields.
- A closed window is no longer told to keep ventilating: after a window is closed, FreshAirIQ waits a few seconds for the final sensor readings of the airing. During that wait the room still counted as being aired, so for one more cycle the room showed "Continue ventilating" (sometimes "Close") for a window that was already closed, the whole-home decision could say "keep the floor ventilating together", and the room was not yet held by the repeat cooldown. Now a room in its final measurement counts as closed for the room advice, the whole-home and floor decision and the room display, the repeat cooldown starts at the moment the window was closed, and a window opened meanwhile does not join the finished airing. The learning and the evaluation of the airing are unchanged. Golden master: in each affected cycle the rooms and the home show what they showed one cycle later before (e.g. the kitchen "Wait" instead of "Continue ventilating" right after closing).
- CO₂ is a goal of its own from the warning threshold (owner decision on an independent review): a room with CO₂ above the warning threshold (e.g. 1220 ppm at 1000 ppm) was told "Wait – airing not effective enough" when its humidity did not call for airing; the CO₂ goal disappeared behind the humidity start threshold. Now such a room is asked to air ("Airing lowers the CO₂; a short, thorough airing is enough"), with guard rails: only with the CO₂ goal switched on; not when the reference air is clearly more humid (more than 0.4 g/m³ – then it stays "wait" with the CO₂ reason); pollen and fine-dust limits still veto it; the critical threshold stays the health override; 50 ppm hysteresis. An airing asked for CO₂ alone is a short airing: once CO₂ is 50 ppm below the warning threshold it may be closed, unless the room has meanwhile become a humidity case, a moisture source runs, cooling towards the temperature goal is still useful or protection is urgent; a fan-aired room is not asked to switch on again just because the fan still dries. The humidity hysteresis of the room is not touched by a CO₂ airing. Golden master: the kitchen of the test home (1180 ppm, warning 1000 ppm) is now asked to air with the CO₂ reason and gets a "ventilate" message; when it is aired, it is asked to close once CO₂ is down (before it stayed open until the end); the whole-home decision is otherwise unchanged. Also: enumerations of goals ("Currently achievable: Dehumidification, CO₂/air quality") are now translated to English item by item.
- Fixes from an independent code review: (1) Mould risk with an exhaust fan: in a room whose fan draws its replacement air from the neighbouring room, the simplified wall model compared the room with that warm supply air instead of the outdoor air, so the surface humidity – and the mould warning – came out far too low exactly in bathrooms with a fan (e.g. 72 % room humidity: about 72 % instead of well above 80 % at 9 °C outside). The wall model now always uses the room's default reference (outdoor air); which air the fan or a single window draws in only decides the airing. (2) A fan whose switch-off the device reports a few seconds late was shown as "switched on by hand" in that moment, which could bring back the "switch off the fan" message; FreshAirIQ's own switch-off is now "Airing goal reached – FreshAirIQ ends the airing" until the device confirms it. (3) A command to a device that reports no state (unavailable) no longer stays "pending" for ever but fails after 60 seconds like any other. (4) With several exhaust fans in one room a switch-on only counts as done when every fan reports on. (5) Switching the automatic fan control off while FreshAirIQ runs the fan records the switch-off and its result. (6) The fan command trace in the support diagnostics now also records how each command ended (confirmed or failed). (7) The air-exchange display stops at 95 % ("practically complete") instead of showing 99 or 100 %. Recommendations unchanged (golden master identical).
- Clearer why sharing diagnostics helps (owner request): the hint on the dashboard (shown to administrators while no decision has been made) and the "Diagnostics sharing" settings page now say what sharing is good for – new rooms learn faster because starting values come from the measured airings of many homes, forecasts become more accurate for everyone, faults are found even when nobody reports them – and state plainly that nothing is sent without consent. The settings page also no longer claims that sharing is on by default during the beta or that it only goes to a local staging hub: sharing is opt-in, encrypted via HTTPS and runs nightly after consent. Nothing else changes: still pseudonymised, still opt-in, the card still never writes the setting itself.
- Start model for new installations (owner request): FreshAirIQ's learning moves a room's exchange rate by at most 15 % per airing, so a room whose real rate is far from the built-in starting value (0.03/min open window, 0.015 tilted, 0.04 cross ventilation, 0.02 exhaust fan) needs many airings until its forecasts fit. The diagnostics hub (0.3.3.92) now derives starting values per way of airing and room size from the measured exchange rates of real airings in other homes and recommends a value only when it rests on at least 8 rooms from 5 installations and – computed without the installation being checked – fits that installation's rooms clearly better than the built-in value. FreshAirIQ can ship such a start model (`start_model_data.py`, taken over only with a release via `tools/apply_start_model.py`, only recommended values); it only sets the starting value of a room or way of airing that has not learned yet, and the room's own learning takes over from its first airing. This release ships no start model yet, so nothing changes. Each finished airing now reports its measured exchange rate in the session record of the support diagnostics (`learning_observation`, no entity IDs), which the hub needs for the start model; the room learning in the diagnostics shows whether a start model was used (`start_model`). Golden master: recommendations unchanged (only the new session field).
- Exhaust fan, bedroom and CO₂ advice no longer contradict each other (support diagnosis): a laundry room without a window contact but with an exhaust fan was told "Air via a connected room"; when its fan started, the bedroom flipped between "Close" and "Continue ventilating" every ten seconds and the laundry room between "Close" and "Continue ventilating" although no value changed; the room names of the final decision did not match its rooms; a living room at 1445 ppm CO₂ (warning 1200 ppm) was shown "Ventilate for cooling" and only "Ventilate" from the critical 1450 ppm; and a fan FreshAirIQ stopped at its maximum runtime produced "switch off the fan". Causes: the floor and house decisions counted a running exhaust fan like an opened window – the fan room was put into the floor airing, told to "close" with the others and the close gate waited for its measurements, so both rooms followed the floor airing instead of their own models; the floor decision replaced the room keys without the matching names; CO₂ above the warning threshold did not lead when the room could also be cooled; FreshAirIQ's own switch-off was not recognised as automatic. Now a room aired by its exhaust fan alone is judged by its own room model and is no part of a floor or house airing (rooms with an opened window are unchanged); names and keys of the decision always match; a room without a window contact but with an exhaust fan says "Switch on the exhaust fan" (the action code stays `ventilate_indirectly`, events say "Please switch on the exhaust fan"), a room without a window names its configured open connection ("aired through the open connection to Hallway") and otherwise claims no connection; with CO₂ at or above the warning threshold and cooling possible the room is asked to "Ventilate" with CO₂ as the leading reason and the cooling as an extra benefit, the critical threshold stays the health override, and the advice ends only 50 ppm below the warning threshold (no flicker around it); a CO₂ goal switched off keeps the cooling advice. A fan FreshAirIQ switched off itself is reported as "Automatic airing finished". The support diagnostics also contain each room's comfort target and its source, the action before and after the house alignment, the close readiness and the fan hint. Golden master: only the fan-only room of the exhaust scenario leaves the floor airing (the bedroom keeps its own recommendation), plus the matching room names and a new CO₂ hysteresis value in room memory.
- Dialogs cover the screen again with UIX, card-mod and glass themes (support case): after switching from card_mod to UIX all FreshAirIQ dialogs (details, room overview, room details, support, guests) appeared inside the dashboard card, and the lowest room of the room overview was cut off and could not be reached. The dialogs are fixed overlays inside the card; since 0.26.5.3 the card element stays the same, so styles from UIX, card-mod or a glass theme now stay on it – and a backdrop-filter, transform or contain on the card or on any parent (layout cards, UIX) makes that element the frame of every fixed overlay. The dialogs now open in the browser's top layer, which always covers the screen whatever the card and its parents look like; they keep their styles, theme colours, scroll positions, Back navigation, live updates, touch scrolling and closing. Theme support, UIX and card-mod styles are unchanged; browsers without this feature (before iOS 17 / Chrome 114) keep the previous behaviour.
- See how far an airing has exchanged the room air (community question): while a room is aired, its tile in the room overview and the opened room show how much of the room air has been replaced so far and how long it takes, under the current conditions, until 95 % is exchanged ("Air exchange 62 % · about 9 min to 95 %"; "practically complete" from 95 %; "estimate" while the room has not learned its airing yet). It uses the room's learned exchange rate for the way it is aired (window, tilt, exhaust fan) together with the wind and cross-ventilation factors of the model; a second opened window or a change of wind shortens the time at once. 100 % is never reached physically, so the count goes to 95 % (about three air changes). Display only: no goal and no priority, recommendations and messages are unchanged; the values reach the dashboard over the live channel and are not written to the room entities (no extra recorder rows).
- Automatic exhaust fan without on/off feedback and with honest messages (support diagnosis, community): with the fan control "following the recommendation" a garage fan went on and off within one second, and FreshAirIQ asked to "switch off the fan" although it switches the fan itself. Switching the fan changed the very evaluation that switched it: a running fan is an airing with its own close checks, the house decision ended the planned airing, the fan went off at once, and the next evaluation without the fan said "air" again – the fan went on again right away (a room without a window contact even escaped the repeat cooldown). Now a switch-off asked for by the recommendation must last 30 seconds, and after a run FreshAirIQ ended itself the fan starts again only after the anti-flap time (15 min) – unless a moisture source is active or CO₂ is critical. Moisture coming in, the maximum runtime, switching the control off and a manual switch-off still act at once; a fan switched on or off by hand is respected (one flicker of the recommendation no longer lifts a manual switch-off). A command counts as done only once Home Assistant reports the new state; a command that is not carried out is shown as failed and the user is asked to switch by hand. While FreshAirIQ switches the fan itself, the dashboard, events and pushes say what the automation does ("Automatic airing is running", "Airing goal reached – FreshAirIQ ends the airing", "Moisture source ended – automatic follow-up time running") instead of "switch off the fan"; such pushes are status messages and follow "Send status messages". A fan with the neighbouring-room reference and the automatic control is judged on the air it will draw in already before it starts, the room's reasons say so, and the fan texts no longer speak of outdoor air in that case. Events keep their action codes and gain `fan_automation`; the support diagnostics list each fan command with its reason and result (no entity IDs). Recommendations are unchanged (golden master).
- Cooling advice in the comfort profile follows the room's comfort target (GitHub #19, community): a living room at 24.3 °C with a manual comfort target of 25.5 °C was told "Ventilate for cooling", and a room at exactly its thermostat target of 24.0 °C showed "Ventilate for cooling" while the whole home said "target reached, keep closed". A new cooling airing only looked at the house-wide start temperature (24 °C) and ignored the room's own target. In the comfort profile a room with a temperature goal (manual, thermostat or fallback target) is now only asked to air for cooling once it is 0.5 °C above its comfort target – the same margin that already keeps a running cooling airing open – and never below the house-wide start temperature, so no room is asked to cool earlier than before. The single window assessments use the same target. Unchanged: the summer cooling profile, rooms without a target, a switched-off temperature goal (no cooling advice), humidity, CO₂ and protection limits, and how running airings are continued and ended.
- New setting for the comfort profile (GitHub #19): the house-wide room temperature from which airing for cooling may start was used by the comfort profile too, but could only be set in the summer cooling profile. Devices & services → FreshAirIQ → Configure → Ventilation & recommendations → Operating profile now also opens a page for **Comfort** with this one field. It is renamed in both profiles to **Cool from room temperature (lower limit)** (German: „Kühlen frühestens ab Raumtemperatur“, formerly „Sommerkühlung ab Raumtemperatur“); its help explains that rooms with a comfort target are only cooled 0.5 °C above that target. Default and stored value stay the same (24 °C).

## 0.26.5.3
Release on top of 0.26.5.2 with community and owner feedback: exhaust fans with neighbouring-room reference air, open connections between rooms, fewer and consistent messages (action vs. status, reminders, no floods), the room's temperature goal keeps a cooling window open, shared fans, removable sensors and settings that apply without a restart. Golden master: recommendations unchanged except one intended case – a bathroom at 88 % surface humidity closed two minutes earlier now waits instead of being asked to air again (GitHub #15); otherwise only new room fields. Recommendations also change for rooms with a temperature goal that are still above their comfort target while airing. German and English verified.

### Room setup (Devices & services)
- Exhaust fan supply air (community request): an exhaust fan blows the room air outside, the replacement air flows in from the neighbouring room (door gap, transfer grille) – not from outside. Each room now offers the optional pair "Exhaust fan supply air: temperature / humidity (neighbouring room)" in the sensor section. FreshAirIQ uses this air as reference while the fan airs the room: the fan runs and no window is open, or the room has no window contact at all (then the fan is its only way to air). An open window keeps using its own outdoor or opening-specific reference. Both sensors must be chosen together; if one is unavailable, FreshAirIQ does not silently fall back to outdoor air. Without the pair everything works as before.

### Community feedback (HarryP)
- Mould node flood: the `freshairiq_mould_risk` event carried the room action as its sentence ("Büro: Bitte Lüfter ausschalten."). It now speaks about the mould risk ("Büro: Schimmelrisiko hoch · Oberflächenfeuchte 82 %."); the action sentence stays available as `action_message`. A falling level is reported once it held 10 minutes, so a surface humidity hovering around a boundary no longer fires every 30 seconds.
- The whole-home event no longer fires every minute while its countdown runs ("noch ca. 19 min", "18 min", …). In a simulated day it fired 60 times an hour before, now at most twice.
- Action and status messages are separated: every event and notification carries `category` (action / status / warning). New setting "Send status messages" (on by default) and "Reminder of an open action" (5–60 min, off by default).
- No contradicting messages: room messages follow the recommendation aligned with the whole home – no "please air" while the house waits, no "please close" while the whole-home airing keeps the room open.
- Temperature goal is respected: a room with a temperature goal (thermostat, manual or fallback target) keeps airing while it is above its comfort target and the outdoor air is clearly cooler and brings in no moisture – also in the comfort profile and beyond the maximum airing time. Before, cooling only counted from 24 °C in the summer profile, so the bedroom aimed at 19 °C was told to close.
- Open connections: rooms connected without a door or contact (hallway without a door, serving hatch) can be set under Home & rooms → Open connections. Connected rooms count as aired together, a room is not asked to close while the connected room still airs, and passive airing of the connected room is estimated.
- Shared exhaust fans: a fan used by several rooms stays on while any room still needs it; "switch off the fan" is only said once no room needs it any more.

### Fixes
- Ventilation log per day and as CSV (user feedback): the log in Details → Ventilation log gets the option **Summarise per day**. The PDF then shows one row per day for the whole home – number of airings, minutes in total and per airing, moisture removed (with how many airings were measured) and the rooms – plus totals and averages for the period (days with airing, minutes per day and per airing, moisture per day). Next to the PDF button, **As CSV** exports the same data for spreadsheets, per airing or per day; the daily CSV lists days without airing too, so charts have no gaps. German uses semicolons and decimal commas, English commas and decimal points. An airing counts on the day it started; moisture only comes from measured airings.
- Less recorder load, nothing lost (community): FreshAirIQ wrote about 24,000 recorder rows a day in a two-room home, many without anything having changed. Entity attributes kept out of the database still write a row whenever they change, and several values changed with every calculation. Measured with a real Home Assistant recorder over the same simulated three hours: 3,000 → about 1,700 rows (−43 %); the status sensor −94 %, a quiet room's action sensor −60 %, the overnight forecast −92 %, the forecast temperature change −97 %. How: the dashboard (card and panel) receives its data over a live channel (`freshairiq/dashboard/subscribe`) instead of the status sensor's attributes; the room result on the action sensor carries the sensors' report times instead of counters that grew every cycle; the moisture-source detector values are held while no source is active; the overnight forecast (50 mL), today's moisture balance (10 mL) and the forecast temperature change (0.2 °C) publish in meaningful steps. Calculations, decisions, the dashboard and the events are unchanged (golden master and dashboard pixel-identical); the room result keeps every reading, only the age counters became report times (see Automations). After a reload of the integration an open dashboard keeps receiving data.
- Card design follows your theme (GitHub #17) and custom styles stay (community): the card kept its own dark design in dashboards with custom themes, and design changes made with UIX or card-mod were overwritten a few seconds later on the next refresh. The card element now stays the same on every refresh and only FreshAirIQ's own content is replaced, so card-mod and UIX styles survive. New option **Colours & theme** in the card editor (YAML `theme: auto`): the card uses background, border, radius, shadow, blur, text and accent colours of the active Home Assistant theme – glass themes included – and adjusts coloured hints to the theme's text colour so they stay readable on light themes. Every colour of the card reads a `--freshairiq-*` CSS variable (card background, border, text, tiles, accent, the colours for ventilate/wait/close …) that themes, card-mod and UIX can set. Without the option the card looks exactly as before (verified pixel by pixel).
- Ventilate/Close flapping in small, humid rooms (GitHub #15): a 9.4 m³ room with surface humidity of 77–87 % was told to close about 3 minutes after the window was opened and to air again 20 minutes later, all day. Three changes: a window opened without a FreshAirIQ duration now gets a default plan of 10 minutes (within the minimum/maximum airing time) – moisture coming in, a humidity plateau and the protection limits still end it earlier; the repeat cooldown after an airing is no longer lifted just because the surface humidity is above the mould warning, only at the critical level, after a rise of at least 3 points since closing, at critical CO₂, by a strong new moisture source or clearly drier weather; and a room that was just told to close is not told to air again within the repeat cooldown unless mould or CO₂ is critical. In a simulated day of flipping recommendations the room sent 72 messages before, now 19.
- Every saved setting works at once, wherever it is changed (owner requirement): a room added or renamed – also from a room sub-entry or an automation – gets its entities and device name immediately, a shading or moisture-source sensor is switched on as soon as the room has covers or moisture sources, diagnostics settings apply immediately, and every change refreshes the dashboard at once. The settings dialog continues from changes saved elsewhere while it is open instead of overwriting them with its older copy.
- Airing that no longer helps ends (community, heinzel): a bathroom fan stuck at 59 % with a 58 % target showed "3 minutes left" for over half an hour and never said "switch off the fan". The humidity target is now recognised as out of reach when the supply air cannot get the room there, the time left follows the real (exponential) approach instead of a frozen estimate, and a sliding check ends the airing once the humidity has not fallen noticeably for 15 minutes – for fans and windows alike. A running shower or its recovery, CO₂ or cooling towards the temperature target still keep it going; a garage fan that keeps drying is not affected.
- Ventilation goals switched "off" stay off (owner report): after editing a room again, the priorities page showed the switched-off goal as active and saving made it active again. The room's general window orientation was reset the same way. Clicking through the room editor without changes now keeps every stored setting; an automatic test checks this for the room editor and for every other settings page.
- Settings work at once, without restarting Home Assistant (owner report): the automatic cover control on opening a window only started after a restart when it was switched on, or a window/cover was added, in the room editor. The same gap affected new window contacts and sensors when the room editor was closed before its last page. Every saved change is now applied to the running integration immediately; switching the control off also takes effect at once.
- Removing a sensor works again (owner report): once a per-window reference pair, window covers, room contacts, moisture sources, residents/presence entities, cross-ventilation pairs or notification targets were set, emptying the field and saving brought the old value back. Every settings form now saves an emptied field as empty. An automatic test walks all settings pages and removes every stored value once, so the same fault cannot return unnoticed.

### Diagnostics
- The anonymous configuration snapshot shows whether a room uses the neighbouring-room reference (no entity IDs).

### Maintenance
- The card's live channel and status texts are a separate module (`freshairiq-card-data.js`).
- The card's Freshy drawing and the new colour/theme layer are separate modules loaded with the card version; the card itself is 12 kB smaller.
- Coordinator, configuration flow, diagnostics and telemetry are split into focused modules; a maintainability gate keeps files at 800 lines and functions at 150 lines at most. Behaviour verified identical (golden master, all configuration forms, 100 % test coverage incl. real Home Assistant tests).
- Proven-dead defensive branches removed; reachable ones are now covered by tests.

## 0.26.5.2
Bugfix release on top of 0.26.5.1 (community feedback): steadier window messages, no close while a sauna runs, a working automatic exhaust fan, WAQI fine dust and readable small text. Golden master: recommendations unchanged; German and English verified.

### Recommendations
- Never "close" while a moisture source is running (owner report, sauna): for example with several windows open, the house/floor decision closed every open room together – including a room that FreshAirIQ itself was keeping open because a sauna, shower or similar was detected and the reference air was still drier. Such a room is now always taken out of a close ("Keep wellness room open (sauna active)"); if it is the only open room, the close becomes "keep ventilating". The room no longer sends its own close notification either, also with a close threshold below 0.4 g/m³.
- No more contradicting and flapping messages with a single open window: a room with one weak open window could show "Window bedroom keep open · Window bedroom close" and switch between "Keep ventilating", "Close now – the extra benefit is getting small" and "Please close the window" every few minutes. A window that is kept open is no longer also told to close; with only one open window there is nothing to re-route, so the normal close recommendation stays. Two different windows still get a targeted "keep A open · close B".

### Automatic control
- Automatic exhaust fan did not start (community report): switching the fan or cover control on for an existing room only took effect after restarting Home Assistant – it now applies at once, and a fan FreshAirIQ started is switched off when the control is switched off again. A room without its own window contact (typical windowless bathroom) gets the recommendation "ventilate via a connected room"; with "follow the recommendation" its exhaust fan now runs on that recommendation too.

### Room setup (Devices & services)
- Three-state templates that report "geöffnet" (support case, bedroom): "geöffnet" is now read as open, like "offen"/"open". Before, a template with "geöffnet / gekippt / geschlossen" kept a running airing on "tilted" when the window was opened fully, did not recognise a first full opening and could put the learning session into quarantine (FAIQ-OPENING-3STATE-006). Real "unknown"/"unavailable" states keep their protection.
- Outdoor fine dust: the "Outdoor fine dust – PM2.5 sensors" picker now also offers PM2.5 sensors without the PM2.5 device class – sensors in µg/m³ and the sensors of the WAQI integration (e.g. `sensor.<city>_pm25`). Note: WAQI reports an air quality index instead of µg/m³; with WAQI set the PM2.5 limit under Air quality to about 100.

### Dashboard
- Readable small text (community feedback): every small text of the card now follows the text size settings – including the learning pages ("Your home", forecasts, habits, model quality, long-term learning), info pages, labels and hints, which had fixed sizes before. New setting "Learning model & analysis"; all text sizes now go up to 200 % (before 150 %). At 100 % everything looks exactly as before. Dashboard card → Edit → Text sizes for this card.

### Diagnostics
- Diagnostics: for every window/door contact the anonymous diagnostics now show its kind (binary sensor or sensor), its origin (e.g. template, zha, mqtt) and whether it reports three states, plus how many contacts of a room share one display name – still without names or entity IDs. This shows at a glance when one window is configured twice or through a self-built three-state template.

## 0.26.5.1
Maintenance release on top of 0.26.5.0: steadier recommendations, a consistent action vocabulary, room setup fixes, learning fixes, nightly diagnostics uploads and Home Assistant 2026.10 compatibility. Golden master: recommendations are unchanged except where described below (one exhaust-fan airing now keeps its real duration); German and English verified.

### Recommendations
- No more flip-flopping between "keep ventilating" and "close": when several rooms are open, a close that was already published needs a clearly better return (125 %) before it is withdrawn, so small sensor noise no longer toggles every 30 seconds.
- Automations: the room action, recommendation, mould risk and learning status sensors are now enum sensors, so the automation editor offers their states ("Close", "Ventilate", …) for state triggers and conditions; before, only "any state / unavailable / unknown" was offered. State values are unchanged.
- The raw room action (`freshairiq_room_action`, `sensor.<room>_action`, Node-RED and blueprints) no longer toggles between "Continue ventilating" and "Close" every 30 seconds when the expected return hovers around the close threshold: a published close is kept for the running airing until the next five minutes beat the threshold by at least 25 % (maximum duration and heat loss still close). Golden master: recommendations unchanged.
- Rooms with a permanently tilted or open window that FreshAirIQ is monitoring now show "Monitor open window" (`monitor_open`) consistently in the room list, the room sensor and the house summary instead of a contradicting "Close".
- Complete action vocabulary: "Ventilate indirectly" and "Open fully" are known to the room action sensor, the bus events, the dashboard and both languages (no more `unknown`).
- New additive bus event `freshairiq_room_recommendation` fires when the house-aligned room recommendation changes; the raw `freshairiq_room_action` stream is unchanged. Documented in the automation guides.
- Notifications can respect presence (feedback FAIQ-FB-7C943C054B43): new options "Only notify recipients who are at home" (default off) and "Send important warnings while away" (default on). A resident's own phone only receives messages while that resident's tracker (person/device_tracker from the residents page, in the same order) is home; general targets receive nothing while every tracker reports away; unknown tracker states count as home; mould and sensor warnings still go out unless switched off. Bus events for automations are unchanged.
- Blueprints: both blueprints let you choose the basis – "House decision (as shown on the card)" or "Room only". The announce blueprint now defaults to the house decision, so it no longer announces "close" while the card still says "keep airing" (feedback FAIQ-FB-EE8489B6176D); the fan blueprint keeps "Room only" as default. New announce options: keep airing, airing possible · wait, open window monitored. Re-import the blueprints to get the new option.
- Internal moisture sources for automations (community request: run the bathroom fan only after showering): new entity `binary_sensor.<room>_moisture_source_active` (on while a shower, bath, cooking … is detected; attributes source, confidence, ml/min, start/end), new bus event `freshairiq_moisture_source` (`started` / `ended`) and new blueprint "Fan after a moisture source" (DE/EN) with follow-up time, maximum runtime and optional source filter. The evening pre-airing recommendation does not trigger it.
- Summer cooling (community feedback): night airing in the "summer cooling" profile is no longer ended by the maximum airing duration while the outdoor air is still clearly cooler and the room is warm – the room reason now says "cooling still works". Instead FreshAirIQ recommends closing explicitly once the outdoor air is no longer cooler than the room, so the collected coolness stays inside. Other profiles and switched-off temperature goals keep the maximum duration.
- Sun protection by window direction and sun position: the shading recommendation now only names covers whose opening gets direct sun right now (window direction from the room setup, sun position from `sun.sun`; without either it works as before). New entity `binary_sensor.<room>_sun_protection_recommended` (summer cooling profile only; attributes `covers_to_close`, `sunlit_covers`, `shaded_side_covers`, `sun_tracking`): a cover enters when the room is warm, it is bright and the sun shines on its window, and leaves once the sun has left that window – a room that cooled down thanks to the covers does not open them. New blueprint "Covers against the sun" (DE/EN) closes these covers and opens them again when the sun is gone (optionally not after sunset).
- Sun protection ahead of the sun (owner request): in the "summer cooling" mode a cover now closes a set lead time (default 15 min, 0–60) before the sun reaches its window; the sun position is calculated from the Home Assistant location for every window. A warm day is enough – today's forecast high from the weather entity (default from 25 °C), a room above its comfort target or a room already above the sun protection temperature – the room no longer has to heat up first. Dense cloud cover (weather entity, default from 80 %) keeps open covers open; closed covers stay closed until the sun has left their window. New attribute `sun_soon_covers`; new options "Close covers ahead of the sun", "Warm day from forecast high", "No sun protection from cloud cover".
- Automatic control of covers and exhaust fans (owner request, off by default): per window/door "Open the cover when this window/door opens" – the cover goes fully up when the opening is opened (also tilted) and returns to its previous position when it is closed, unless someone moved it in between (remembered across restarts). A cover of a passage door never closes while the door is not reported closed; in rooms with automatic cover control a close started by anyone else is stopped and the cover reopened (lock-out protection). Per room, new section "Automatic control": close covers against the sun automatically (summer cooling, reopens only what FreshAirIQ closed) and switch the exhaust fan after a moisture source or following the recommendation, with follow-up time and maximum runtime; FreshAirIQ only switches off what it switched on. The blueprints remain as an alternative.
- Room goals can be switched off (owner request): from priority 2 on, the goal page offers "Off". A switched-off CO₂ or temperature goal is no longer shown and starts or prolongs no airing of its own – temperature off means no "Ventilate for cooling", CO₂ off means no CO₂ airing (the CO₂ reading stays visible). Dehumidification cannot be switched off; protection limits still apply. Choosing a goal again switches it back on.

### Room setup (Devices & services)
- A room added in the options flow gets its entities right away; before, it needed a manual reload.
- Editing an existing room (for example adding a window contact or a sensor) is applied to the running integration immediately; before, a new contact was only listened to after a restart.
- A rejected room form records the reason as a fixed error code in the diagnostics trace (no names or entity IDs).
- VOC index sensors without a unit (for example IKEA VINDSTYRKA via Zigbee2MQTT, scale 1–500, 100 = average) can be selected as VOC/TVOC sensor. They are shown as "VOC index" and rated against an index threshold of 250 instead of the ppb/µg/m³ limit.
- Temperature and humidity sensors that have a unit but no device class (typical for template and MQTT sensors) can now be picked in the room forms; before, they were only accepted by the calculation.

### Learning
- The separate learning models for open, tilted, cross and exhaust-fan ventilation learn again: closing the window no longer marked every airing as "mixed".
- A learned exhaust-fan model is kept in storage instead of being dropped on the next save.
- An airing done only with the exhaust fan in a room that also has window contacts keeps its real duration (it was logged as 0 minutes and never learned).
- The guardian no longer reports an active physics fallback as an invariance violation.
- Runtime metric anomalies recover after ten normal readings, and sub-millisecond jitter is no longer reported as an incident.

### Diagnostics
- Scheduled uploads (daily/weekly) use an individual slot between 00:30 and 06:00 Home Assistant local time, armed by a timer; missed or failed uploads wait for the next night. Retries are spread individually and honour the server's `Retry-After`.
- Pseudonymisation keeps FAIQ-/HUB- codes and version numbers readable while IP addresses, entity IDs and e-mail addresses stay redacted.
- A damaged identity file is reported as recreated in the export.
- The confirmation after sending a diagnostic report to support now says that nothing else is needed; the 60-minute limit is explained as the earliest time for an additional report (it read like a request to send again).

### Dashboard
- Navigating between rooms restores the exact scroll position per card instance.
- iPhone/iPad (Safari and the companion app): going back from a room to the room list no longer jumps to the top. WebKit could drop the restored scroll position of the freshly rebuilt list; the card now re-applies it for a few frames unless you are already scrolling.

### Compatibility
- Home Assistant 2026.10 device-registry deprecations resolved (devices iteration, `async_get_device_by_identifier`), ahead of the removals in 2027.8/2027.9.

### Quality
- Real Home Assistant runtime coverage gate passes (combined ≥ 99 %, `config_flow.py` 100 %, every module ≥ 98 %); pure logic stays at 100 %.
- New tests: `ha_tests/test_options_add_room_reload_20261016.py`, `ha_tests/test_learning_fixes_20261016.py`, `ha_tests/test_room_trace_error_codes_20261016.py`, `ha_tests/test_room_icon_goals_20261016.py`, `ha_tests/test_retired_replacements_20261016.py`, `ha_tests/test_cov_*.py`, `tests/test_arbeitsauftrag_20261014_*.py`.

## 0.26.5.0
Launch readiness for English-speaking users. Recommendations are unchanged (golden master: the only new value is the language marker `output_language: "de"`; German and English verified).

Fix (feedback FAIQ-FB-78614DD50929, 0.26.4.9: "eine Mischung aus Deutsch und Englisch im UI – die dynamischen Texte sind Englisch, die Überschriften Deutsch"): FreshAirIQ writes its recommendations in the Home Assistant server language (Settings → System → General), but the dashboard used the language of the user profile. With an English server and a German profile the headings were German and every recommendation English (and the other way round). The dashboard now always speaks the language of FreshAirIQ's own texts: the status and room entities carry `output_language` (`de`/`en`) and the card follows it, so one installation shows one language everywhere – dashboard, pushes, events, PDF. Every non-German server language gets English. Checked by rendering the real card with real English output in a browser: 0 German texts in 29 views (main card, details, every info panel, every room, every explanation, live updates, classic view); with a German profile on an English server the card is fully English.

English dashboard completed (same check, before the fix 33 German leftovers): last ventilation result (duration, reheating, start forecast, cross ventilation), room view ("Why?", Strategy IQ, Learning 3.0 shadow models, time-pattern samples, airflow factor, window names instead of entity IDs), learning panels (maturity, long-term learning, seasons), details (pollen off, trend, learning days), structure rooms, house banner, forecast explanations, classic view; texts shown after a click (PDF/export progress, feedback and support messages, error codes) and the card editor; the card picker description. Open views stay English during live updates (they reverted to German before). Learning diagnosis was half German in the backend ("Lernreife-Evidenz … Proben … Rest") and turned German again in the card – now English end to end. "kWh Strom/Gas" and the test notification ("Test successful …") are English on English servers. Mould list: rooms without climate sensors show "–" instead of "0 %".

Fix (found while simulating an English home for the screenshots): a room with two contacts where one contact is unavailable or missing (dead battery, removed device) stayed "open" forever after the other window was closed – the start-up guard kept every running airing open while any contact was unknown. The guard now holds for at most 15 minutes per contact (start-up, short radio drop-outs); after that the known contacts decide, so the airing ends and is logged. Because nobody knows whether the dead opening was open, such an airing is not used for learning (code FAIQ-CONTACT-UNKNOWN-001).

Docs: English HACS description with new screenshots of the current dashboard (English home: real card, real FreshAirIQ output from a two-week simulation – nothing edited). The German README has its own up-to-date German screenshots (`docs/screenshots/de/`). Full English automation guide (`docs/AUTOMATIONS.md`), English blueprints (`*_en.yaml`) and English examples.

- New tests: `tests/test_launch_readiness_026500.py`.

## 0.26.4.10
Support and community fix release on top of 0.26.4.9. Recommendations change only where described below (no close advice shortly after opening, exhaust-fan airings); everything else is identical in the golden master (6 scenarios / 117 cycles, German and English verified).

Fix (support case 472cf5b9, own installation: "alle Fenster geöffnet – er sagt mir direkt, dass ich wieder schließen soll, obwohl die 15-Minuten-Prognose noch viel Potenzial zeigt; die Empfehlung kam nach ca. 10 ml"): with eleven rooms open the house forecast promised about 290 ml in 15 minutes, but every room on its own was below its small-room 5-minute threshold, so each room said "Close", the house accepted the unanimous room closes and the live coach shortened the session – all within 3.5 minutes. New rule: until the airing time FreshAirIQ showed when the window was opened (frozen per room at session start) has passed, a close is only advised when moisture would come in (net 5-minute effect negative or the outside/reference air no longer drier), plus the unchanged hard limits (maximum duration, protection limits). Room model, floor/house aggregate and live coach follow the same rule (one shared definition of "moisture would come in"); the minimum airing time still applies; the shown target is never shorter than the time shown at opening. A window opened while others are already aired joins that airing (its planned time is what is left of it, or a fresh airing time if that airing is already over), so all windows end together; a window opened during a fan-only airing gets its planned time from that moment. The house/floor target is the one frozen for the earliest opened window – not the duration recalculated every cycle. Golden master: in three scenarios sessions that were closed after 3–4 minutes with 20–56 ml still expected in the next 5 minutes now run to the planned time; all other cycles identical (German and English verified).

Fix (community post, photo "Garage schließen" while only the exhaust fan runs): a room aired only by its exhaust fan was treated like an open window – after the 20-minute window maximum (or a small return) FreshAirIQ said "Garage schließen", permanently while the fan kept running, and showed "Schutzregel hat Vorrang". A running fan is now only stopped when moisture would come in, and the advice says what to do: "Lüfter in Garage ausschalten" (push: "Die Außenluft ist gerade feuchter als die Raumluft. Lüfter ausschalten."; event label "Bitte Lüfter ausschalten"; while it helps: "Lüfter in Garage laufen lassen"). Mixed cases read "Bad schließen · Lüfter in Garage ausschalten" – a running fan is only named when that room itself should stop, a fan never shortens or ends the planned time of open windows, and "noch ca. X min" is no longer shown for a fan alone. The push says "…gerade feuchter…" only when the outside air really is more humid, otherwise "Die Außenluft ist kaum noch trockener als die Raumluft. Lüfter ausschalten." The dashboard recognises a fan airing also right after the fan switched off.

New (to-do "Feedback alle 15min"): feedback can be sent once every 15 minutes (spam protection). The support view says so, shows "Noch X Min. gesperrt" on the button and the remaining time after sending; Diagnostics Hub 0.3.3.86 enforces the same limit (HTTP 429), and the integration shows the Hub's remaining time too.

Clean-up: unused code removed (old Nacht/Pollen/Lernen tile styles, four unused card helpers/tables, an unused coordinator method, unused imports and floor constants, two unused local variables in the learning maturity code, unused imports in the release tools); a test that loaded `language_confidence.py` outside the package now imports it normally.

- New tests: `tests/test_planned_airing_026410.py`, `tests/test_feedback_cooldown_026410.py`.

## 0.26.4.9
User feedback release. Recommendations are unchanged (golden master: all published values identical; only message bookkeeping in the store differs because messages are now also produced when phone notifications are off; German and English verified).

Fix (feedback FAIQ-FB-CA969D3722D2: "nach dem Lernvorgang die Meldung, der Rollo im Schlafzimmer war zu 96 % geschlossen – tatsächlich war er zu 90 % geöffnet"): a single moment with the shutter closed more than the learning limit (default 20 %) blocked the learning sample of the whole airing – typically the seconds after opening the window while the shutter was still on its way up – and the message reported that moment's value. The guard now measures how long the shutter was too far closed during the airing and skips the sample only when that was the case for at least 2 minutes and at least a quarter of the time. Moving shutters (opening/closing) are not judged. The message now says how long: "Rollladen/Jalousie war 10 von 15 Minuten stärker als die Lern-Grenze von 20 % geschlossen (bis zu 96 %)".

Docs (user request HarryP): **two contacts per window**. FreshAirIQ keeps detecting 2-state and 3-state window contacts automatically; there is no extra pairing setting. The README (HACS description) now explains step by step how to combine two 2-state contacts (bottom = open, top = tilted) into one 3-state sensor with a Home Assistant template helper – via the UI or as ready-to-copy YAML template – and to assign only that helper to the room.

New (user request HarryP, Node-RED/Alexa): event **`freshairiq_notification`** – every FreshAirIQ message (room and house recommendations, mould, sensor, airing finished, learning, night strategy) as Home Assistant event with `title`, `message` and a ready-to-speak `speech` text, also when phone notifications are switched off. Documented with Node-RED examples in docs/AUTOMATIONEN.md / AUTOMATIONS.md.

Room view (community feedback "Schrift immer kleiner", "Was bedeutet Oberflächen-RH?"):
- Larger text in the room view: values 15 px instead of 12 px, labels 10.5 px instead of 7.5 px, reasons and hints 11–11.5 px (the card's font-size settings still scale them).
- Every tile in the room view (temperature/humidity, last measurement, potential/balance, next minutes, **surface RH**, balance over days, airings, reheating cost, learning samples, Routine-IQ, Strategie-IQ, feedback, Learning 3.0), the data-quality badge and the "last learning measurement" box now open an explanation window on tap – with the room's current values, in German and English. Small "i" marks show what can be tapped; close with ✕, tapping beside it or Escape. It stays open during live updates.

Devices & services (community feedback Nordlicht-13): every room was listed twice – as a device under "Devices that don't belong to a sub-entry" and again as an empty room sub-entry at the bottom. Room devices now belong to their room sub-entry, so each room appears once, with its device and entities inside. Existing installations are moved once at start-up; entities are moved before their device, so entity IDs, names, history and customisations stay unchanged. Only the central "FreshAirIQ" device remains outside the rooms.

Freshy card (IQ dashboard):
- Fix: in an opened room the goals were squeezed – the first goal (e.g. humidity) became an empty, dashed 18 px strip and the second filled the whole width, partly covering the values below. The goal row inherited the 17 px icon column of the reason lines. Goals now sit side by side in one row of equal width – two or, with CO₂, three goals. The classic dashboard uses its own goal layout and was not affected.
- The three tiles "Nacht / Pollen / Lernen" at the bottom of the Freshy card were removed to keep the card slim. The information stays reachable under Details.

Diagnostics export as ZIP: "Diagnose exportieren" now downloads a ZIP with the unchanged JSON file inside – nothing removed or rounded, about 1/15 of the size (a 19.8 MB export becomes about 1.2 MB). Home Assistant packs it outside the event loop; the browser no longer parses and re-indents tens of MiB. Older frontends without raw API access still get the JSON file.

Quieter, clearer pushes (user feedback):
- "Lüftung läuft · Lüftung weiter beobachten" is no longer pushed – it asks nothing of the user (still available as event `house_continue`).
- Rooms with an exhaust fan: airing and mould messages add "Alternativ den Lüfter einschalten" (house messages name the rooms).
- New tests: `tests/test_user_feedback_026409.py`, `tests/test_room_devices_026409.py`, `tests/test_room_view_explain_026409.py`, `tests/test_export_zip_026409.py`.

## 0.26.4.8
Dashboard download and Freshy release. Recommendations and learning are unchanged (golden master: 6 scenarios / 117 cycles, the only change is the new display field `weather_now`; German and English verified).

Faster dashboard (smaller download):
- The English phrase tables (about 165 kB, a third of the card) are now a separate module (`freshairiq-card-i18n-en.js`) that is loaded only when a dashboard is shown in English. German dashboards no longer download or parse them; the card itself shrinks from 553 kB to about 406 kB. The first paint of an English dashboard waits for the texts (no German flash, at most 2.5 s); if they cannot be loaded the card still renders (checked: 0.3 s with the module missing), retries after a minute and switches to English as soon as the texts arrive.
- Compressed copies: at Home Assistant start FreshAirIQ writes `.gz` (and `.br` when Brotli is available) copies of its dashboard files next to them. Home Assistant's web server sends them automatically to browsers that accept compression – the card download drops from about 407 kB to about 98 kB (gzip; German dashboards: 553 kB before). The copies are refreshed before the files are served and only when a file changed (SHA-256 manifest); an outdated copy is deleted instead of being served. A read-only installation simply keeps serving the uncompressed files.

Freshy:
- The umbrella picture appeared on many dry days: it showed whenever rain was expected at some point during the coming night (forecast probability ≥ 55 %). It now appears only while it really rains (not for dry thunder either). New status attribute `weather_now` (condition, raining, snowing, thunder, `rain_in_min` – real precipitation within the next 2 hours –, frost ≤ 0 °C, heat ≥ 28 °C), display only.
- Both eyes now always share one drawing (the happy face mixed a filled eye with an open arc).
- New situations: tired with a night cap one hour before the night window ("Freshy wird müde – bald ist Nacht"), asleep with the cap at night, the cap also during evening recommendations, good morning with the sun in the first hour after the night, rain coming (looks up at a cloud), snow (scarf, snowflakes), frost (scarf, shivers, breath clouds), heat (sunglasses, sun), waiting for a better moment (clock), fine dust outside (mask). 19 moods in total.
- Seamless animations: every loop ends exactly as it starts (checked automatically in a browser for all 35 loops), particles fade in and out, and no element waits visibly before it starts. All motion is anchored to one shared clock, so a live update continues the animation instead of jumping back to the first frame (verified: 1567 ms → 1693 ms across a re-render, before: back to 0). A short fade-in plays only when Freshy's situation changes.
- New tests: `tests/test_freshy_026408.py`, `tests/test_frontend_split_026408.py`; contract tests that check German copy together with its English text read card + English module (`tests/frontend_source.py`).

## 0.26.4.7
Performance (support exports: status attributes of 200–620 KB): the dashboard no longer receives the hourly temperature/humidity chart series of every room with every update. They made up about 37 KB per room (14 days × 24 h × 2 series), were sent twice (status entity and the room's action entity) and were re-sent every ~10 s because the newest hourly point keeps changing. The room detail view now loads them once when it is opened (`/api/freshairiq/room-history/<entry_id>`, authenticated) and refreshes them at most every 5 minutes. For 13 rooms the data pushed to every open dashboard per update drops from about 1.1 MB to about 0.18 MB (room payloads ‑90 %). The coordinator data, diagnostics, recorder behaviour and all other attributes are unchanged; older dashboards and backends keep working (inline series are still used when present). Verified in a headless browser: one request per room detail, charts rendered, no repeat requests on live updates.

New: room sensor **Empfehlung / Recommendation** (`house_aligned_action`). The existing "Aktion" sensor keeps its room-local, physical meaning (automations rely on it). The new value also respects the whole-house decision: while the house deliberately waits (better window later, pollen/fine dust, night strategy) a room that could physically be aired shows `ventilate_later` – "Lüften möglich · noch warten" – instead of "Lüften". The dashboard room tiles, the room detail view and the recommendation list use the same wording; the `freshairiq_room_action` event carries the value as `house_aligned_action` (documented in docs/AUTOMATIONEN.md). Golden master: only the new field was added; every decision is unchanged.

New (user feedback "Luftsensor draußen", Sensor.Community): **outdoor fine-dust protection**. Under Devices & services → FreshAirIQ → Configure → Outdoor air source you can now select one or more outdoor PM2.5 sensors (the highest value counts). If outdoor fine dust is above the limit (Air quality → "Consider outdoor fine dust", default 35 µg/m³), FreshAirIQ postpones normal airing exactly like the pollen rule: "Lüften wäre sinnvoll – Feinstaub draußen spricht dagegen · Fenster vorerst geschlossen lassen". Critical CO₂ or critical mould risk keep priority (short necessary air exchange). Without a sensor nothing changes (verified: all 117 golden-master cycles identical apart from four new status fields). New status attributes `outdoor_pm25`, `outdoor_pm25_limit`, `outdoor_pm25_blocked`, `outdoor_air_veto_cause`; the house status "pollen_warning" is now labelled "Außenluft belastet (Pollen/Feinstaub)"; the dashboard tile says "Feinstaub draußen beachten" when fine dust is the cause. An air purifier suggestion now also mentions fine dust.

Fix (GitHub #15 "Ventilate/Close flapping in small rooms", support export of the same installation): in a 9.4 m³ bathroom the advice switched between "Lüften", "Schließen" and "Warten" several times per hour (137 changes in four days).
- Hysteresis: a room that recommends airing keeps that recommendation until humidity falls 2 % below the start value or the drying gradient falls 0.4 g/m³ below the required value. Before, a 0.1 g/m³ wobble of the outdoor sensor flipped "Lüften"/"Warten" within seconds.
- Close threshold scaled to room size: "additional benefit in the next 5 minutes" (default 25 ml) is an absolute amount of water that a small room can never reach, so every session closed at the minimum airing time and the room re-armed soon after. Rooms smaller than 30 m³ now use a proportional threshold (9.4 m³ → about 8 ml; never less than a quarter). The same scaling applies to the live coach, the floor/house close and the planned airing duration.
- The repeat cooldown (default 120 min) now also applies to the room's own action: a room aired recently shows "Warten" (with the reason) instead of "Lüften" a few minutes after "Schließen". The house recommendation already behaved like this, so tile, sensor, push and automation events now agree with it. Critical air quality, a strong new moisture source or clearly drier outdoor air still re-arm the room immediately.
- The "close one minute after opening" part of the report is the floor/house close fix below.
- Golden master: the bathroom of the evening scenario no longer shows "Lüften" while the house recommends another room after the bathroom was just aired (27 cycles); in two scenarios a small bathroom is aired up to the learned target instead of being closed at the minimum time. All other cycles identical.
- The moisture-source headline ("Dusche erkannt") is now also kept by the wording layer, which previously replaced it with a generic "Jetzt ist ein guter Zeitpunkt zum Lüften".

Fixes from the three support exports of 2026-10-09 and the complete Hub diagnostic (Diagnostics Hub 0.3.3.82). Apart from the GitHub #15 changes above, these fixes leave every recommendation in the golden master unchanged; they add bookkeeping/diagnostic fields only (German and English verified).
- Fix (support case "Ca. 5 min nach dem Lüften sagt FreshAirIQ, jetzt ist der beste Zeitpunkt zum Lüften – ich habe gerade erst gelüftet"): after a 45-minute whole-house airing the bathroom humidity rose again by about 4 % within minutes of closing the window. That rebound (moisture released by walls, towels and furniture after airing) matched the configured bath/shower signature, so the bathroom was recommended again and the dashboard headline said "Jetzt ist das beste Lüftungsfenster". Two changes: (1) within 20 minutes after a window of that room was closed, a newly detected moisture source must either be clearly strong (≥ 1.2 g/m³ and ≥ 40 ml) or keep rising for at least 3 more minutes – a rebound flattens out, a real shower keeps climbing and is still recognised (checked against the real shower in the same export, 9 minutes after closing); (2) a moisture-source recommendation is no longer presented as "the best ventilation window": the headline names the source ("Dusche erkannt"/"Feuchtequelle erkannt"), the label reads "KURZ LÜFTEN" and the text says it applies to this room only and the rest of the home does not need to be aired again.
- Fix (same export and another one): while windows were being opened one after another, the floor/house advice flipped between "weiterlüften" and "schließen" every 10 seconds, starting one minute after the first window was opened ("Mir wurde empfohlen zu schließen"). A single room never closes before the minimum airing time (default 3 min), but the combined floor/house evaluation did. It now waits until every participating room has reached the minimum airing time; protection limits (critical mould/CO₂, hard close) and a unanimous close of all rooms still close immediately.
- Fix (support case "Benachrichtigungen für Räume ohne Berechnung und Sensoren"): rooms kept only as building structure or as live-value display (calculation off) reported their intended state as a sensor problem and triggered "Sensoren prüfen" push notifications. Only calculated rooms can raise sensor alerts now.
- Performance (all three exports showed storage-write latency incidents): a suppressed or undeliverable notification (cooldown, quiet hours, room not selected, notify service not yet available) was traced again every 10-second cycle, each time forcing an immediate full write of the learning store and pushing real deliveries out of the 50-row trace. Repeats are now folded into the previous trace row (`repeat_count`, `last_seen_at`, 30-minute window) and no longer force a write; sent and failed deliveries are always recorded individually.
- Robustness (support export with 705 failed weather fetches in 13 hours): a weather entity that never delivers hourly temperature and humidity was asked again every minute, each time with up to 10 s waiting. Retries now back off (1, 2, 5, 10, 30, then 60 minutes) and reset after the first success; the cached forecast is still kept. The health snapshot now also records why the last fetch failed (`weather_last_failure_reason`: timeout, service_error, no_hourly_rows, rows_without_temperature_or_humidity) without any provider details.
- Diagnostics (Hub cluster FAIQ-POST-001, up to 98 % of post-close observations "invalid"): sensors that report only on change are "held"/"uncertain" at the exact 10-minute mark of the post-close observation, although the window was observed cleanly. The end of the window is now judged by the last clean sample from its second half; observations without such a sample stay invalid. Diagnostic only – recommendations and learning are unchanged.
- Diagnostics (Hub cluster FAIQ-FORECAST-001): unusable forecast comparisons now carry a machine code (`invalid_code`) and the forecast-validation summary counts them (`invalid_reason_counts`, e.g. `no_frozen_start_forecast`, `moisture_source_during_session`), so exports show why comparisons could not be scored.
- The floor/house close fix above also covers the older support case "„offen lassen“ und „schließen“ für dieselben Fenster werden miteinander vermischt".
- New tests: `tests/test_support_cases_026407.py` (rebound vs. real shower, headline, sensor alerts for structure rooms, trace folding, floor close minimum duration, weather backoff and failure reasons, post-close end sample, forecast reason codes).

## 0.26.4.6
Runtime hardening, performance and user-feedback release. Recommendations, learning and every published value are unchanged (verified: golden master 6 scenarios / 117 cycles identical, German and English).
- Less flash/SD-card wear: the learning store was rewritten as a complete JSON file in almost every 30-second cycle (128 full writes in 117 golden-master cycles). Routine learning/runtime changes are now coalesced through Home Assistant's delayed Store write (30 s, flushed on shutdown) with a hard 120 s upper bound; completed sessions, notification bookkeeping, resets and unload still save immediately.
- No more frozen entities when a weather provider hangs: the hourly `weather.get_forecasts` action now has a 10 s timeout. On timeout the state-attribute fallback and the cached forecast keep working.
- Faster coordinator cycles (about 15–20 % less CPU per cycle in the golden-master scenarios): the routine/seasonal moisture projection ensures its defaults once per room instead of once per room and 15-minute step, and `store.room()` no longer rebuilds default and opening-learning objects on every access. Results are bit-identical (randomised equivalence test against the previous algorithm).
- `store.room()` keeps a valid `opening_learning` object instead of replacing it on every access, so references held by callers can no longer silently detach.
- Diagnostics: the hourly cleanup no longer re-reads and re-parses the active day file (its mtime changes with every append); it is compacted once the day has ended.
- Learning data of rooms that were deleted from the configuration is no longer kept forever: the room is marked at the next start and its data is deleted after 30 days (kept if the room is re-added in time). Everything else on the user's side was already bounded: local diagnostics 30 days and max. 100 MB, histories 30/730 days or fixed counts.
- Tests: eight diagnostics-transport tests predated the 0.26.3 consent gate and failed; they now model an opted-in installation explicitly. New test file `tests/test_runtime_hardening_026406.py`.

Fixes and wishes from the Diagnostics Hub export of 2026-10-08:
- New (user feedback "Automationen/Trigger"): FreshAirIQ fires Home Assistant events for your own automations – `freshairiq_room_action`, `freshairiq_house_recommendation` and `freshairiq_mould_risk`. They are sent only on changes (never replayed after a restart), use the same action codes as the room "Aktion" sensor and carry a ready-to-speak sentence (`message`, e.g. "Schlafzimmer: Bitte Fenster schließen.") in the Home Assistant language, plus reasons, measurements and whether windows/fan are already working. Usable from HA automations, Node-RED (`events: all`) and Alexa announcements. New guide `docs/AUTOMATIONEN.md` (entities, events, Alexa/fan/Node-RED examples, two contacts per window, rooms without windows) and two blueprints in `blueprints/automation/freshairiq/`. FreshAirIQ itself still never switches devices.
- Change (user feedback): no mould push notification while something already works against the humidity in that room – window open, exhaust fan running, shower or its recovery phase detected, post-close buffer observation. The warning follows if the surface humidity stays high afterwards.
- Fix (GitHub #14 "Widersprüchliche Anzeige"): the Freshy view said "Ein günstigerer Zeitpunkt ist noch nicht erreicht" while listing rooms as "Lüften · 9 min" with "≈ 97 ml". The card recognised a waiting decision only from headline words ("abwarten", "nicht lüften"), but the headline intentionally varies, so this wording fell through to "recommend". The card now uses the canonical house decision (`kind`/`status` = wait). While the house waits (or keeps windows closed at night), rooms whose physics alone would allow airing show "Lüften möglich · noch warten", the duration is hidden and the amount reads "≈ 97 ml möglich". Reproduced in 14 of 117 golden-master cycles before the fix.
- Fix (GitHub #14, second part): Freshy said "4 weitere Räume ohne akuten Handlungsbedarf" while the classic view reported mould as noticeable in 6 rooms. The line now reads "… ohne akuten Lüftungsbedarf" and adds "Schimmelrisiko: N Räume auffällig" with the same criterion as the classic tile.
- Fix: deleted rooms stayed as devices ("Te", "Test" … still listed under Devices & services with all their entities). The cleanup that removes devices of deleted rooms iterated the device registry's internal mapping, which yields device IDs instead of devices; every device was skipped as "unexpected", so nothing was ever removed. It now resolves real device entries (config-entry lookup plus full registry scan). Stale room devices from earlier deletions disappear at the next start.
- Fix: a room deleted directly in Devices & services (⋮ → Delete on the room) came back after the next restart, because the room was still in the integration's own room list and was mirrored back. FreshAirIQ now remembers which room entries it created; one that the user deleted is removed from the configuration and the integration reloads right away.
- Fix (support case "Lüftungsziele priorisieren – nach dem Hinzufügen von CO₂-Sensoren lässt sich die Reihenfolge nicht bestätigen"): changing a single priority dropdown created a duplicate and the form refused to save. Choosing a goal for a position now moves it there and the others shift automatically. Room sorting works the same way.
- New (feedback): "Count residents as home at night when their phone goes off" (Residents & presence → Presence, off by default). If a tracker only switches to away during the configured night window, the person still counts as home until the night ends; residents who left before the night started stay away.
- New (feedback): several pollen sensors can be selected (e.g. one per pollen type); the highest current value counts. Existing single-sensor setups keep working unchanged.
- Checked, already fixed in the current version: "Rooms button does nothing / `this._lang is not a function`" (fixed in 0.26.2.14), font size adjustable per card area (card editor → Text sizes), laundry drying as moisture source (room → moisture sources). "Support window closes by itself" (0.26.2.8) could not be reproduced with 0.26.4.6 (support panel stays open through 25 live updates while typing); in 0.26.2.8 the `_lang` crash made the card close every open window.

## 0.26.4.5
English Home Assistant installations (and every other non-German language, which Home Assistant shows in English) now get FreshAirIQ fully in English.
- Recommendations, reasons, night strategy, learning status, room explanations and status texts: FreshAirIQ still decides in German internally, but the published coordinator data is translated to English when Home Assistant is not set to German. The learning state and every decision stay identical (verified on all 117 golden-master cycles: same learning state, no German text left; German output unchanged). User names (rooms, floors, residents) are never translated.
- Push notifications follow the Home Assistant language (title and message).
- Ventilation log PDF: English labels, ISO dates and decimal points for English installations; API error messages of the PDF and feedback endpoints are English too.
- Devices & services: diagnostics consent, reporting mode and the area menu now use Home Assistant translations instead of German labels; floor names ("Ground floor", "Unassigned"), operating profile and heating system in dialog texts, "Room"/"No rooms set up yet" fallbacks and resident slots ("Adult 1") are English. Resident slots were German for languages other than English (e.g. French) — now English like the rest of the dialog.
- Repairs: the missing-entity notice names the configuration context in English ("Kitchen: Humidity").
- House status sensor: its states now have translations ("Close windows", "Ventilation running", … / German labels for German installations) instead of raw codes.
- Dashboard (English): over 400 more card texts translated (decision tiles, room overview and room detail, support panel, learning quality, PDF dialog, editor), numbers and dates use English format ("21.8 °C"), "3 people" instead of "3 Personen", room icons also recognise English room names (bedroom, bath, hall, office, guest, nursery, …), and the card recognises the English backend texts where it used German words to pick a state.
- New permanent checks: `tools/coordinator_golden.py --english` (English run must keep the identical learning state and publish no German text) and a test that fails when a new German user-facing text has no English translation.

## 0.26.4.4
- Fix (community report, also reported in the dashboard): "Raum hinzufügen", "<Raum> bearbeiten" and "Importierten Raum vervollständigen" showed `Translation [formatjs Error: MISSING_VALUE] … contact_name` at the top. These pages had inherited the text of the per-window page, including placeholders they never receive. They now have their own short description. A new permanent test checks that every placeholder used in a dialog text is supplied by every form of that dialog (de/en) and fails on the old texts.
- "Unknown error occurred" after "Schlafzimmer bearbeiten → OK" (community report): this is the `include_back` NameError of GitHub #12 in the next page (the per-window settings). It is fixed since 0.26.2.13; the reporter's version is older. Since 0.26.4.3 such crashes are additionally recorded as `FAIQ-CONFIG-FLOW-001`.
- Add-room wizard (Devices & services → Raum hinzufügen): every page after the first now has "← Zurück zur vorherigen Seite" (priorities → room data with the entered values kept; window page → previous window or priorities). The separate "Himmelsrichtung" and "Öffnungsverzögerung" pages were removed – the per-window page already asks for both.
- "Raum-Prioritäten" and "Raum auswählen" (central settings) now also offer "← Zurück zur vorherigen Seite" instead of only OK or closing the whole dialog.
- Resident profiles: the field labels now show the resident's name ("Anna – Räume", "Anna – Benachrichtigungsziele") instead of "Erwachsener 1 – …". Unnamed slots keep "Erwachsener N"/"Kind N". Names entered in the same step appear the next time the page is opened.

## 0.26.4.3
- One settings surface: FreshAirIQ is now configured only under Settings → Devices & services → FreshAirIQ → Configure. The dashboard settings centre (room, resident, level, threshold and notification editors) and its write API (`/api/freshairiq/settings/…`) were removed, so there is no second code path that can change the configuration. The details window no longer shows the settings gear from 0.26.4.2; the threshold detail and the support panel are read-only and name where to change things. Feedback still goes through its own endpoint (`feedback_api.py`).
- Diagnostics consent hint: the card no longer writes the consent itself. Admins see "Diagnosen teilen?" with "Öffnen" (goes to the integration page in Devices & services) and "Später" (hides the hint for seven days in this browser).
- New: unexpected exceptions in the config, options and room dialogs (shown by Home Assistant only as "Unknown error occurred") are logged with the error code `FAIQ-CONFIG-FLOW-001`, stored in the local diagnostics with exception type and code location only (no message, no input, no entity IDs) and — only with diagnostics consent and reporting not switched off — sent to the Diagnostics Hub. Home Assistant's own flow-control exceptions (abort etc.) are not reported. This would have surfaced GitHub #12 from the first occurrence.
- Fix (measurement): "wait"/"pollen wait" recommendations mean "keep the windows closed", but an episode only counted as followed when a ventilation session started — the opposite. Hub data showed 1,739 "missed" of 1,807 recommendations. Keeping the windows closed now counts as followed, opening them as not followed; response-time learning only uses active ventilation advice.
- New (measurement): each recommendation episode records whether a push message was actually delivered. The beta funnel now reports `recommendation_notified`, `recommendation_followed_notified` and whether notifications are configured at all, so "ignored" can be told apart from "never reached the resident".
- Support case analysed (support-f6e1892b, 0.26.2.8, "Raum Symbol wirft Fehler"): the configuration changed at 17:49 (the room edit was saved), and the error came from the next dialog step for the room's window contact — the `include_back` NameError from GitHub #12, fixed since 0.26.2.13.
- Removed dead code: `option_relationship_message_de` (only used by the removed settings API). 57 tests that only checked the dashboard settings were retired or reduced to their Devices & services part; two new test files cover the single settings surface and the flow-error/follow-rate changes.

## 0.26.4.2
Fixes derived from the Diagnostics Hub export of 2026-10-08 (87 installations, 419 analysed batches).
- Privacy/diagnostics: free-text redaction replaced private labels as plain substrings. A floor named "1" was replaced inside every number, which corrupted support codes, fingerprints and timestamps on the Hub (e.g. `FAIQ-SENSOR-DATA-00level-…`) and created two bogus issue clusters. Labels are now replaced only as whole words, and purely numeric labels only when they are the entire value.
- Guardian: `FAIQ-GUARDIAN-SENSOR-002` ("unavailable sources require recovery guard", 45 findings in 24 installations) fired for every outage that lasted longer than the 90-second grace window, although leaving grace is intended there (the outage is then reported as a sensor error). It now fires only when the guard should still be running. The coordinator exposes `sensor_recovery.unavailable_for_seconds` for this; golden master re-recorded after verifying that this key is the only output change.
- Dashboard (community): rooms named "Wohnzimmer" showed the kitchen pot icon. Kitchens keep it, living rooms get a sofa; a room icon chosen in the room settings still wins.
- Dashboard (community: "where did the settings go, the gear is gone?"): admins get the settings gear back in the details header. It opens the dashboard settings centre, which had no visible entry point any more.
- UI contract hashes re-baselined for these approved changes.

## 0.26.4.1
- Dashboard: the 0.26.4.0 Freshy dashboard was withdrawn on user feedback. The IQ view and the classic view are back exactly as in 0.26.3.2 (classic verified byte-identical in 10 situations). What stays from 0.26.4.0 is the new animated Freshy: the IQ hero now shows it at 112 px (96 px on phones) with eleven moods, each with its own face and animation (content, wants you to air, airing along with progress ring, goal reached, asleep, rain umbrella, cooling, mould worry, missing sensor, pollen sneeze, thinking). All motion stops under "reduce motion".
- Room overview: the goal tiles under each room ("-6 ml · 9 min entfernbar", "-2,0 °C · 15 min kühler" and the CO₂ tile) were removed. The room detail and the IQ room explanation keep their goal information.
- Support: the "Diagnosedaten an Support senden" / "exportieren" buttons have a clean layout (icon left, two text lines, equal width) instead of the bold and normal parts wrapping into each other.
- Presence: head counts read "4 Personen" instead of "4,0 Personen" (also "1 Person"); a weighted share such as 2,5 keeps its decimal.
- Fix (community report): personal notifications started with "Erwachsener 1/2/3" although names were configured. The dashboard stored the placeholder as the resident's name when a profile was saved before names were entered, and notifications preferred that stored value. Notifications now use the configured household name for the slot (still following a resident whose names were reordered), never a placeholder, and the dashboard no longer stores placeholders.
- Devices & services → Residents now lists which numbered profile belongs to whom ("Erwachsener 1 = Anna · …"), because Home Assistant cannot show names in field labels. The help texts now explain the difference between household recipients (Notifications & energy → Messages: every message, neutral, all rooms) and personal devices (resident profile: only that person's rooms, addressed by name; a device in both places gets each message once).
- Privacy (GitHub #10): the activity heartbeat is also skipped when automatic diagnostics are set to "off" (consent was already required since 0.26.3.1). This reverses the 0.25.4.1 decision to keep the heartbeat on opt-out.
- GitHub #12 (`NameError: include_back` when adding a room): not present in this code line since 0.26.2.13, but a new permanent test now checks every integration module for names that are read without being defined; it fails if the reported line is reintroduced.

## 0.26.4.0
- New Freshy view: the dashboard still offers two views, **Freshy** and **Classic** (card editor → Dashboard view). Existing dashboards keep working: the stored value `iq` now means the Freshy view, `classic` is unchanged.
- Classic is untouched: its markup is byte-identical to 0.26.3.2 in all tested situations (verified in 10 scenarios).
- Freshy view (approved design): a large animated Freshy (150 px) at the top with a short status, a plain-language title built from the affected rooms, one sentence on what to do and a "Warum?" link to the existing decision explanation. Below: a timeline of the next hours (night window, airing window, rain, and only the humidity curves the backend actually forecasts), the slim goal lines, the room list with clear chips (offen / schließen / läuft / prüfen), short facts (mould, moisture, pollen — respecting the card options) and a bottom navigation (Jetzt / Räume / Verlauf / Mehr). "Mehr" opens guests, night, learning, settings and support.
- Freshy has eleven moods, each with its own face and animation: content, wants you to air, airing along (progress ring), goal reached (nod + check), asleep (z z), rain (leaf umbrella), cooling (fanning), mould (worried, sweat drop), sensor missing (question mark), pollen (sneezing), learning (thinking). The mood follows the same situation logic as before. All motion stops under "reduce motion".
- Light and dark Home Assistant themes are both supported.
- Privacy: no fonts or other files are loaded from third-party servers; the view uses Home Assistant's own font.
- Removed the old IQ panel and its compact toggle (replaced by the Freshy view). Four tests that pinned the old Freshy drawing were retired and replaced by `tests/test_feature_0264_freshy_view.py` and a new Playwright test (both views render, Freshy ≥ 140 px, Räume/Verlauf/Mehr open the existing panels). UI contract hashes were re-baselined for this approved change.

## 0.26.3.2
- Fix (regression from 0.26.3.1): extracting the ventilation-threshold block lost the house status fallback. `status = str(intelligent_recommendation.get("status") or status)` reads the previous value, but the refactoring tool classified the line as a write-before-read, so `status` was unbound whenever the recommendation carried no status and the update cycle failed with `UnboundLocalError` (FreshAirIQ stops updating; Home Assistant itself is unaffected). The golden master did not see it because every scenario produced a status. Restored as the pure function `house_status_fallback`.
- New permanent guard: `tests/test_coordinator_definite_assignment.py` checks on all paths that every coordinator phase and decision rule only reads values that are bound. It fails on the 0.26.3.1 coordinator.
- House decision rules moved to the new pure module `house_decision.py` (no Home Assistant imports): `ventilation_threshold_decision`, `house_status_fallback`, `floor_ventilation_decision`, `build_night_strategy`. The coordinator orchestrator is now 904 lines.
- Behaviour tests at the thresholds (`tests/test_house_decision_rules.py`, 114 cases): adaptive 6-12 % threshold, warm-season cool window (months, 09:00/19:00, 2 K, volume-weighted indoor temperature), pollen veto and its critical-air override, floor mode (2 rooms covering half / 3 rooms), shared return threshold 25 ml x sqrt(rooms), thermal protection (0.6 K, 8 ml per 0.1 K, 0.05 K negligible), close gate, night strategy at -0.6 / +0.4 g/m3, rain window (airing time + 5 min, 0.6 g/m3 drier), fallback status priority (critical air before cooling, hotfix 0.18.24). 100 % line coverage of the module.
- Mutation testing of `house_decision.py` (every number and comparison changed one at a time): every changed threshold and every flipped comparison is now detected. The remaining survivors are defaults for missing fields, division guards, a sentinel value and display-only numbers in explanation texts.
- Finding: hotfix 0.18.24 ("critical air before cooling") changed only this fallback status, which is used only when the recommendation has no status of its own. It now has a real behaviour test.
- Removed 1 line of truly dead code (`status_text` from the fallback block, which is unconditionally replaced later). Six source-text tests now also read `house_decision.py`.

## 0.26.3.1
- Privacy fix: the anonymous activity heartbeat (installation id + version) still enrolled every installation at the diagnostics hub on start-up, even without consent. It now requires `diagnostics_consent = granted` like every other upload. Found by the new golden-master harness, which fails if any network request happens without consent.
- Stability: the 3,004-line coordinator update function was split into named phases without changing behaviour: `_async_evaluate_room` (per-room measurement, session, learning, recommendation), `_apply_passive_ventilation`, `_ventilation_threshold_decision`, `_build_night_strategy`, `_house_recommendation_and_plan`, `_floor_ventilation_decision` and `_async_finalize_cycle` (guardian, notifications, persistence, diagnostics). The remaining orchestrator is 899 lines.
- Safety net: new coordinator golden master (`tools/coordinator_golden.py`, `tests/test_coordinator_golden_master.py`). It runs the real update cycle over six scripted households (117 cycles) with a frozen clock, in-memory storage and no network, and requires byte-identical output and learning state. Every extraction step was verified against it plus a static check for undefined names and locals that turned into globals. Statement coverage of the update function by the scenarios: about 81 %.
- Known limit of the safety net: it detects changed results on the paths the scenarios exercise, but not shifted thresholds that the scenario data never reaches (mutation testing: most threshold tweaks in untouched branches go unnoticed). It is a refactoring guard, not a replacement for behavioural tests of the decision rules.
- Tests: two source-structure tests were adapted to the extracted per-room method; their assertions are unchanged in substance.

## 0.26.3.0
- Privacy: automatic diagnostics uploads now require explicit consent (`diagnostics_consent`: unset / granted / declined). New and existing installations upload nothing automatically until an admin decides. A slim one-line prompt on the dashboard card asks admins once ("Diagnosen teilen? Nein / Teilen"); the decision can be changed in the dashboard settings and in Devices & services → Configure. A support package sent manually still counts as consent for that single upload.
- Privacy: the dashboard settings no longer claim a "local LAN staging hub"; they name the real destination (`diagnostics.freshairiq.com`, HTTPS) and state plainly that time-related data such as ventilation times and the number of people present stay in the diagnostics.
- Quality: new GitHub workflow running Hassfest and the HACS validation action on every push and weekly.
- Tests: 32 new behavioural consent cases (no scheduled upload without consent for every cadence; granted keeps the cadence; pre-0.26.3 options are paused, not assumed). Outdated source-text tests were updated, including one that pinned the incorrect staging text and one that only passed because of a code comment. UI contract hashes were re-baselined for this approved change.

## 0.26.2.14
- Fix (root cause of "Rooms does nothing"): the Rooms overview crashed while rendering. `_goalTracker` called `this._lang()`, a method that never existed, so opening the overview threw `TypeError` as soon as any room had an active ventilation goal. The tap handler itself was fine, which is why the navigation rewrites in 0.26.2.7–0.26.2.13 could not help.
- Fix: saving a room from the dashboard settings referenced an undefined variable (`r.goal_priorities`) and always failed with a ReferenceError. The stored room's goal order is now used.
- Fix: the `.goal-tracker` / `.goal-pill` styles only existed in the card *editor* stylesheet. On the card the goal pills were unstyled and stacked, which made every room tile very tall. They now live in the card stylesheet.
- New: render error boundary. A render exception no longer leaves a silent, unresponsive card: the card returns to the dashboard and shows a readable notice with error code `FAIQ-UI-RENDER-001` and a retry button. A single broken room tile (`FAIQ-UI-ROOM-001`) no longer takes down the whole overview. Live refreshes of open views are guarded the same way.
- Design: quick actions are now 58 px high tiles with icons (previously 30 px high, 10 px text). Room tiles show a status chip and status accent, the overview has a summary strip (needs attention / OK / water in air), room tiles use a 2-column grid on wide screens, small texts were raised from 6.5–9 px to 9–11.5 px, tap feedback, `touch-action: manipulation` and visible keyboard focus were added, and room tiles are keyboard-operable. Small dashboard controls got finger-sized tap areas: the RÄUME/ROOMS scope pill (13 px high before) now looks like a button and has an enlarged hit area, the profile pill, "more rooms" row, Night/Pollen/Learning tiles and "Mehr zur Entscheidung" are 36–48 px.
- Goal display rewritten as slim plain-language lines: the cryptic "💧 0/2" / "🌡 0/1 ✕ nicht erreichbar" chips became one line per goal ("💧 Entfeuchten — 0 von 2 Räumen · ca. 11 min", "🌡 Abkühlen — gerade nicht möglich"); the temperature goal is named for what it is (cooling down to the target) and blocked goals are amber hints, not red errors. Rooms are a hairline-separated list saying what happens ("Entfeuchten · ca. 11 min") instead of "Prio: 💧 💧⏳"; the expanded room lists each goal with current/target values and the written priority order.
- Fix: room rows in "Räume & Ziele anzeigen" looked clipped (top border removed by `border-top:0!important`, rounded corners left open) and had a white border (undefined `--room-detail` colour). Rows are now a clean hairline-separated list without clipped borders.
- Tests: goal-display contracts from 0.26.2.13 that pinned the icon-only form ("0/2", "Prio:") were updated to the new plain-language contract; behavioural checks (canonical goal_state, protection rule, ETA aggregation, duration fallback) are unchanged.
- Fix: the configured night window was ignored by the dashboard mascot (Freshy) because `_freshyClockMinutes` used a double-escaped regex (`\\d`) that never matched "23:30"; it always fell back to 22:00–06:00.
- Tests: two stale Playwright tests were corrected (default variant is "classic"; scroll-restore test no longer measures Playwright's own auto-scroll).
- Tests: new regression contracts (`tests/test_hotfix_026214_rooms_render_and_ui.py`) and Playwright coverage for opening the Rooms overview with active goals. The approved UI contract hashes for the dashboard-settings region were re-baselined because the save-room fix lives in that region.

## 0.26.2.13
- Public UI recovery: restores the known v0.26.2.6 Rooms navigation path and makes the visible RÄUME/ROOMS scope pill open the same room overview.
- House goal chips retain reached/total and show the longest remaining duration, falling back to the current recommendation duration until trend ETA is available.
- Removes the unwanted top edge from compact room rows without changing their detail content.
- Retains the v0.26.2.11 config-flow crash fix and later backend features.

## 0.26.2.12
- Rooms tile uses the proven generic data-info navigation path and is now a native button.

## 0.26.2.11
- Runtime hotfix: removes the undefined `include_back` reference that crashed `room_goals -> contact_references`.
- Removes the duplicate explanatory line below the Back control.
- Replaces render-time Rooms click bindings with persistent ShadowRoot event delegation for both the Rooms action button and compact Rooms tile.

## 0.26.2.10
- Hotfix: Raum- und Lüftungsziel-Reihenfolgen werden vollständig auf einer Seite bearbeitet statt über wiederholte Einzelverschiebungen.
- Behebt den Fehlerpfad beim Bestätigen der Lüftungsziel-Prioritäten; reine Reihenfolgeänderungen lösen keinen Config-Entry-Reload mehr aus.
- Fügt in den betroffenen Sortier-/Zielseiten einen sichtbaren Rückweg zur vorherigen Seite hinzu.

## 0.26.2.9
- Hotfix: Räume-Overlay, Support-Beschriftung und Bewohnernamen in persönlichen Benachrichtigungen korrigiert.

## 0.26.2.8
- Hotfix: Räume-Schaltfläche verwendet wieder den bewährten direkten Klickpfad wie Gäste/Support.

## 0.26.2.7
- Hotfix: Räume-Kachel nutzt wieder den zentralen Info-Overlay-Klickpfad.

## 0.26.2.6

- Restores immediate tile-style room and ventilation-goal ordering in dashboard settings and keeps native priority sorting on the sorting step after a move.
- Room editing adds explicit previous-page navigation; room goal projections show humidity, temperature and CO₂ impact compactly with time information.
- Idle blocked goals remain house-scoped instead of producing misleading room-specific “do not ventilate” recommendations; active ventilation can still issue targeted close recommendations.
- Recommendation wording varies deterministically between comparable episodes and reflects learning maturity without changing the canonical action.
- Adds explicit protection arbitration for critical CO₂ and critical surface-moisture/mould risk, including running ventilation sessions.
- Coordinates simultaneous critical rooms instead of hiding actionable rooms behind the single worst room; compatible protection actions can be combined while conflicting room actions remain visible.
- Critical CO₂ versus an authoritative session-end/close signal now follows a consistent close → immediate reassessment contract.
- Dashboard text sizing is configured per Lovelace card, independently for recommendation, goals, rooms, metrics, details and supporting text. Sizes use fixed 10% steps from 80–150%; 100% preserves the established desktop/mobile baseline.
- Completes Goals typography coverage so all visible goal text follows the selected per-card size without cross-category scaling.

## 0.26.2.5

- Mechanical-exhaust recommendations now obey the canonical room decision: explicit Wait / Do not ventilate / Close decisions cannot be contradicted by an exhaust start suggestion.
- Already-running exhaust fans or configured fan stages are no longer recommended to be switched on again.
- Supplemental mechanical ventilation no longer overrides a canonical wait decision merely because CO₂ independently exceeds the supplemental warning threshold.
- Multi-stage detection/session behaviour from 0.26.2.4 remains unchanged; FreshAirIQ still never guesses which mutually-exclusive stage to energise.
- Added regression scenarios covering single exhausts, multiple stages, already-active stages and recommendation-consistency gates.

## 0.26.2.4

- Mechanical ventilation multi-entity contract completed end-to-end; safe fan-stage handling, listener compatibility, room-icon/configuration parity regressions.
- Platform/UI hardening: consistent dark overlay surfaces across browser and Companion themes.
- Support diagnostics: embedded support message UI replaces the browser-origin prompt and clearly names the FreshAirIQ support destination.
- Room intelligence charts: readable Y-axis values for humidity and temperature.
- Room configuration: user-selectable MDI room icons and tighter entity device-class filtering.
- Mechanical ventilation: multiple exhaust fans/fan-stage entities per room, legacy single-entity compatible.

## 0.26.2.2

- Hotfix: house-ventilation goal display is compacted into an icon-first house summary with reached/total counts and the longest remaining ETA per goal.
- Per-room ventilation goals move behind one expandable “Räume & Ziele anzeigen” section; room rows use icon-only goal names, `Prio`/`Priority`, explicit reached / ETA / unreachable states, and contextual protection explanations.
- Existing canonical multi-goal evaluation, recommendation logic, passive-opening presentation and room-detail navigation remain unchanged.

## 0.26.2.1

- Hotfix: room detail humidity history now records and charts actual relative room-air humidity (%) instead of ventilation-session moisture balance data.
- Climate chart labels now reflect the actual high-resolution retention window (maximum 30 days), avoiding misleading 365-day labels.
- Existing temperature history, ventilation statistics, recommendation logic and learning logic remain unchanged.

## 0.26.2

- Hotfix: moderne `notify.*`-Entities werden in Geräte & Dienste und Dashboard aus demselben HA-Backendbestand ermittelt. Bereits gespeicherte Ziele bleiben bei temporärer Nichtverfügbarkeit erhalten.

## 0.26.1
- Hotfix: replaces browser-dependent native multi-select controls in centralized Dashboard settings with explicit checkbox selection, preserving visible multi-selection consistently across browser and iOS.
- Keeps the existing notification test action and both legacy notify services and modern notify entities via `notify.send_message`.
- No recommendation, learning, ventilation, room-runtime or notification-delivery logic changed.
- Full notes: `docs/releases/RELEASE_NOTES_0.26.1.md`.

## 0.26.0
- Public feature release consolidating all relevant changes since v0.25.3.3.
- House-first normal recommendation aggregation with room-specific critical protection overrides.
- Multi-goal CO₂ / humidity / temperature decision support, mechanical-exhaust sessions and isolated learning.
- Roller-shutter/blind learning guard with configurable position semantics and >20% restriction handling.
- Expanded room configuration: CO₂, exhaust, climate/thermostat, target temperatures, multi-sensor support and per-opening references/delay/orientation/cover settings.
- Centralized integration settings, clearer recommendation priorities/resident configuration, persistent clearing of optional sensors and complete DE/EN room-flow copy.
- Compact ventilation-log PDF, dashboard/support/mobile polish and strengthened diagnostics/release gates.
- Full consolidated notes: `docs/releases/RELEASE_NOTES_0.26.0.md`.

## 0.25.4.17
- Hotfix: vereinheitlicht deutsche Bezeichnungen für Ablüfter/mechanische Lüftung und Thermostat/Klimagerät in allen Konfigurationspfaden. Keine Logikänderung.

## 0.25.4.16
- Hotfix auf Basis v0.25.4.12: Pfeilbasierte Reihenfolge, entfernbarer Helligkeitssensor, mobile Details-/Support-Politur, vollständige deutsche Raumtexte, Rollo-Positionslogik und verständliche Bewohnerprofile.

## 0.25.4.12
- Hotfix: Empfehlungseinstellungen zentral gebündelt, Raum-Prioritäten als eindeutige Rangfolge, Diagnose-Navigationshinweis vereinheitlicht und optionale Sensor-Lifecycle-Regression erweitert.

## 0.25.4.11
- Stabilize the performance release gate without changing production recommendation/simulation logic or regression thresholds.

## 0.25.4.10
- Hotfix: centralized all FreshAirIQ integration settings under Devices & services → FreshAirIQ → Configure; room subentries are add-only quick setup/identity entries; dashboard configuration is presentation-only.

## 0.25.4.9

- Hotfix: Rollladen-/Jalousien-Positionslogik und 20-%-Lernschutz mit erklärbarem Lern-Ausschluss.

## 0.25.4.8
- Hotfix: passive/importierte Räume dürfen ohne erfundene Geometrie gespeichert werden; aktuelle Editoren schreiben keine veralteten raumweiten Referenzluftwerte mehr; doppelte Lüftungsprioritäten werden eindeutig abgewiesen statt still umsortiert.

## 0.25.4.7
- Hotfix: Einstellungen zentralisiert, Support-Kachel ergänzt, doppelte Referenzluft-Einstellungen entfernt, HA-Selector-Clear/Room-Save korrigiert, Feuchtequellen erweitert und Dashboard-Kartenoptionen für Kacheln/Empfehlungsarten ergänzt.

## 0.25.4.6
- Hotfix: edits to existing rooms no longer reload the complete FreshAirIQ config entry. Sensor, goal, thermostat, CO2 and exhaust changes rebuild source listeners and refresh the coordinator live, keeping existing entities available. Adding/removing rooms remains structural and still reloads once.

## 0.25.4.5
- Hotfix: PDF-Lüftungsprotokoll gemäß Nutzerwunsch aus GitHub Issue #9 kompakt als raumweise gruppierte Tabelle dargestellt; Datenerfassung und Export-API unverändert.

## 0.25.4.4
- Hotfix: Thermostat/Klimagerät in allen Raum-Einstellpfaden eindeutig als freiwillige Eingabe beschrieben; Automatik-, Manuell- und Fallback-Zieltemperatur erklärt. Konfiguration ohne Thermostat bleibt zulässig.

## 0.25.4.3

- Live moisture-balance hotfix: active configured exhaust ventilation is shown as “MECHANISCHE LÜFTUNG AKTIV” / “MECHANICAL VENTILATION ACTIVE” with a fan icon; window, passive and closed states are unchanged.

## 0.25.4.2

- Room-settings consistency hotfix: integrated searchable entity pickers in Dashboard settings, complete German/English room copy including laundry drying, CO₂ and mechanical exhaust explanations, thermostat promoted to primary room settings, and explicit ranked ventilation-goal priorities across Home Assistant room flows.

## 0.25.4.1

- Hotfix: anonymer Installations-Heartbeat bleibt auch bei deaktivierter nächtlicher Diagnoseübertragung aktiv; es werden dabei keine Diagnosedaten übertragen.

## 0.25.4
- Multi-goal house/floor arbitration, canonical dashboard scope, readable hierarchy typography, and Freshy sustained-ventilation polish.

## 0.25.3.7

- Dashboard hierarchy + Freshy visual-state hardening; compact multi-goal scope presentation.

## 0.25.3.6

- Multi-goal dashboard: canonical goal driver, goal status/ETA and protection override are visible in the main decision.
- Dashboard entity selectors are searchable, including per-opening reference sensors and covers.
- Per-opening reference sensors are restricted to temperature/humidity device classes in Home Assistant flows.
- New and edited rooms get a dedicated dynamic ventilation-goal priority step after sensor selection.
- Dashboard settings localization hardened for German/English.

## 0.25.3.5
- Promoted CO₂ and exhaust-fan configuration into the primary room setup.
- Added first-class mechanical-exhaust ventilation sessions and isolated learning.
- Added per-room humidity/CO₂/temperature goal priorities, comfort-target snapshot/fallback and dashboard goal tracking.
- Completed the laundry-drying moisture-source backend contract.
- Preserved existing safety, moisture, forecast and legacy opening behaviour with regression coverage.

## 0.25.3.4

Support/notification/settings compatibility hotfix.

## 0.25.3.3

- HOTFIX: transient sensor-error notifications now respect the existing startup/recovery grace period.
- HOTFIX: removed the obsolete visible technical support-code card while preserving internal diagnostics.
- HOTFIX: strengthened room-name contrast on the room overview.
- HOTFIX: redesigned the local ventilation PDF for clearer summary and per-session before/after values; fixed unsupported arrow rendering.

## 0.25.3.2

- Fixed the ventilation-log PDF endpoint passing the config-entry ID string instead of the loaded Home Assistant ConfigEntry object to runtime lookup; this caused the persistent HTTP 500 export failure.
- Fixed native Devices & Services room-add/edit translations so temperature/humidity aggregation fields are labeled in the selected language and explain Mean, Median, Minimum and Maximum directly where the selectors are rendered.
- Added regression contracts for both runtime lookup and the exact options-flow translation path.

## 0.25.3.1

- Hotfix release for the v0.25.3 runtime/UX corrections.
- Removed the visible support-error help card and forum screenshot instruction.
- Added notification testing to the native Home Assistant Devices & Services options flow.
- Completed DE/EN aggregation labels and explanations for room creation/editing.
- Hardened local ventilation PDF export against mixed legacy timezone timestamps.

## 0.25.3

- Screenshot-safe support errors: runtime incidents and user-facing failures now expose stable `FAIQ-*` codes so users can post a screenshot in the forum when a diagnostic file cannot be sent.
- Details view includes a compact privacy-safe error-help panel; settings, diagnostic upload/export, ventilation PDF export, panel-loader and frontend-loader failures show traceable codes without entity IDs, room names or resident names.
- Backend API failure paths for settings, diagnostics/support and ventilation-PDF generation return stable error codes; unexpected PDF-generation failures are also recorded in runtime health.
- Local ventilation log with period-based PDF export for readable, local ventilation evidence.
- Multi-sensor learning hotfix: every currently available logical room climate sensor must contribute two fresh reports during the ventilation before the strict measurement/learning gate opens; 2x temperature, 2x humidity, or 1x each are accepted.
- A failed/unavailable redundant climate sensor is excluded from that gate, so remaining healthy sensors continue to operate and the room does not fail solely because one secondary sensor drops out.
- Legacy single-sensor rooms retain the established two-report contract.
- Dark-surface theme isolation: FreshAirIQ now owns primary/secondary text CSS variables on its dark card and details dialog, preventing light Home Assistant themes from injecting dark text onto dark surfaces.
- Preserves semantic status/accent colors and all v0.25.2.38 multi-sensor compatibility fixes.

## 0.25.2.38

- HOTFIX: preserves legacy single-sensor selections in the dashboard multi-select editor.
- HOTFIX: repair checks correctly normalize single and multiple room climate sensor references.
- HOTFIX: sensor recovery treats redundant room climate sensors as a logical group; one healthy sensor keeps the source available.
- Adds regressions for all three multi-sensor compatibility contracts.

## 0.25.2.37

- Per-room aggregation for multiple temperature and humidity sensors: arithmetic mean, maximum or minimum.
- Temperature and humidity aggregation can be selected independently for every room.
- Existing single-sensor rooms remain unchanged; existing multi-sensor rooms retain arithmetic mean by default.
- Native room editing retains multi-select sensor support.

## 0.25.2.36

- Feature: rooms can use multiple temperature and humidity sensors.
- Compatibility: existing single-sensor room configurations remain valid and retain the exact previous value path.
- Aggregation: multiple currently valid sensors use the arithmetic mean; unavailable secondary sensors do not disable a room while at least one configured source remains valid.
- Freshness remains conservative for multi-sensor inputs by using the oldest contributing report timestamp.

## 0.25.2.35

- Hotfix: unified HA presence normalization and privacy-safe tracker diagnostics.
- Unknown/custom device-tracker states no longer silently become away.

## 0.25.2.34
- Benachrichtigungen unterstützen zusätzlich moderne Home-Assistant-Notify-Entitäten über `notify.send_message` mit explizitem `target.entity_id`.
- Die Dashboard-Einstellungen zeigen registrierte Notify-Entitäten neben Legacy-Notify-Diensten an.
- Neuer manueller „Test senden“-Pfad prüft die konfigurierten Ziele unabhängig von Cooldown und Nachtunterdrückung.
- Bestehende Mobile-App-/Legacy-Notify-Ziele und die Notification-Diagnose bleiben unverändert kompatibel.

## 0.25.2.33
- Diagnostics precision hotfix: phase-specific coordinator runtime metrics identify whether latency originates in core calculation, Guardian, notifications, persistence, or diagnostics.
- Sensor-quality diagnostics now include privacy-safe reason counts, age buckets, and recovery-state aggregates.
- Guardian decision-consistency incidents now include privacy-safe mismatch counters. No recommendation logic was changed because the latest available diagnostics no longer show an active FAIQ-GUARDIAN-DECISION-001 incident.

## 0.25.2.32
- Hotfix: privacy-safe notification delivery diagnostics are persisted and included in manual diagnostic exports (status, counts, suppression/failure class; no target IDs or message content).

## 0.25.2.31

- Hotfix: notification processing is now always executed even when the coordinator already has other state changes to persist. Previously Python short-circuit evaluation could skip the complete notification pipeline on such cycles.
- Keeps the 0.25.2.30 dark-surface contrast fix unchanged.

## 0.25.2.30
- Hotfix: dark FreshAirIQ-owned dashboard and dialog surfaces now define a stable light foreground so buttons and Intelligence/detail text cannot inherit dark text from light Home Assistant themes.
- Regression coverage extended across main actions, dialog controls and Intelligence learning controls.

## 0.25.2.29

- Hotfix: deutsche Drei-Zustands-Helfer (`Offen` / `Gekippt` / `Geschlossen`) vollständig normalisiert.
- Hotfix: Guardian wertet legitime finale Präsentations-Overrides nicht mehr als Empfehlungsfehler; echte unerklärte Widersprüche bleiben geschützt.
- Hotfix: IQ-Branding respektiert `show_branding: false`; dunkle Raum-/Entscheidungstexte erhalten einen theme-unabhängigen Kontrast.
- Hotfix: Support-Diagnoseversand erhält einen separaten 90-Sekunden-Timeout und datenschutzkonforme technische Fehlerklassifizierung.
- Übersetzung: `Dachgeschosswohnung` wird englisch als `Top-floor apartment` angezeigt; interne Konfigurations-ID bleibt unverändert.


## 0.25.2.28

- Hotfix: FreshAirIQ-IQ-Texte und Aktionsbuttons bleiben auf der dunklen Kartenfläche unabhängig vom Home-Assistant-Theme lesbar; untere Aktionen sind konsistent links ausgerichtet.
- Hotfix: Aktivitäts-Heartbeat nutzt den authentifizierten `/v1/activity`-Pfad statt wiederholtem Enrollment.


## 0.25.2.27

- Hotfix: privacy-safe activity heartbeat for diagnostics-enabled installations; Hub can distinguish active installations from diagnostic senders.


## 0.25.2.26
- Unified client platform/access telemetry for multi-platform diagnostics.
## 0.25.2.25

- Hotfix: verhindert, dass das Darstellungs-Dropdown im visuellen Karteneditor durch laufende Home-Assistant-State-Updates sofort wieder geschlossen wird.
- Hotfix: Raumname in der klassischen Entscheidungsansicht nutzt nun die Home-Assistant-Theme-Textfarbe und bleibt im Dark- und Light-Theme lesbar.

## 0.25.2.24
- Hotfix: Dashboard-Darstellung bleibt bei der expliziten Auswahl „FreshAirIQ IQ“ und wird bei einem kurzzeitig veralteten Lovelace-Config-Echo erneut an Home Assistant übermittelt, statt auf „Klassisch“ zurückzuspringen.
- Regression: Persistenz-/Echo-Contract des visuellen Karteneditors abgesichert.

## 0.25.2.23
- Hotfix: nativer Home-Assistant-Dialog „Raum hinzufügen“ nutzt wieder den gültigen per-Kontakt-Referenzpfad; Kontaktverzögerungen und kontaktlose Räume führen nicht mehr in einen undefinierten Legacy-Handler.
- Geräte-&-Dienste-Raumerstellung erhält vollständige DE/EN-Feld-, Abschnitts- und Erklärungstexte einschließlich optionaler Geräte.

## 0.25.2.22
- Hotfix: widersprüchliche Einzelkontakt-Anweisung „offen lassen“ und „schließen“ verhindert.
- Gebäudetyp „Dachgeschosswohnung“ / „Attic apartment“ ergänzt; bestehende „Wohnung“ bleibt erhalten.

## 0.25.2.21

- Hotfix: Raum-Erstellungsdialog löst keinen Config-Entry-Reload mehr mitten im Kontakt-Workflow aus.
- Fenster-/Türkontakte bleiben optional; Räume ohne Kontakt werden direkt gültig abgeschlossen.
- Regression: Reload-Timing und kontaktloser Raum abgesichert.

## 0.25.2.20

- Hotfix: Recommendation opportunities are counted when a new recommendation episode is issued, not only when it later ends.
- Repeated coordinator refreshes of the same episode do not double-count.
- Finalization now classifies an already-counted opportunity only as followed or missed.
- Ventilation, three-state, mixed-source, learning and forecast logic are unchanged.

## 0.25.2.18
- Hotfix: mixed two-state/three-state opening sessions remain on the established general forecast model; specialist tilt/open learning stays provenance-strict.
- Night diagnostics now expose privacy-safe mixed-source session evidence for three-state learning analysis.
- Fix recommendation telemetry: persistent recommendation opportunity/follow counters are copied into diagnostic room records instead of being read from the public runtime room payload.
- Night transport now carries `recommendation_opportunity_count` alongside completed/followed session counts so the Hub can observe recommendation reach.

## 0.25.2.17

- Restored the established generic ventilation recommendation flow; three-state contacts no longer create tilt-vs-shock recommendations.
- Preserved separate tilted/open/cross learning and specialist forecast selection from the detected physical opening state.
- Preserved binary-contact long-open probable tilt/continuous-ventilation handling.
- Added privacy-safe three-state specialist-learning evidence to rolling diagnostics for nightly observation and future optimisation.

## 0.25.2.16

- Hotfix: adaptive three-state tilt-vs-shock ventilation recommendations.
- Respects a user-selected tilted mode for the running session instead of escalating to fully open.
- Exposes transparent 5/10-minute tilt-vs-open benefit comparisons using the separate learned opening models.
- Normalizes legacy `Open fully` presentation handling.

## 0.25.2.15 — Contact Identity & Passage Door UI Hotfix

- Replaces the failed dynamic `opening_1_*` / `opening_2_*` native form fields with static, fully translatable fields.
- Shows one real window/door contact at a time and identifies it by the Home Assistant friendly name, with a readable entity-id fallback.
- Keeps the actual entity id visible in the page description for unambiguous identification.
- Adds the requested passage-door example (terrace/balcony/smoking) and the strict genuine three-state sensor-in-door-hardware requirement.
- Preserves per-contact persistence, Dashboard parity, existing room data and backwards compatibility.

## 0.25.2.14 — Native Contact Translation Hotfix

- Fixes internal generated contact keys being shown as labels in Home Assistant.
- Uses stable translated per-opening form slots instead of entity IDs as native form field names.
- Adds German and English labels for reference temperature, reference humidity, blind/shutter and passage-door settings.
- Adds an explicit passage-door explanation: enable only for a genuine three-state contact sensor in the door hardware; not for normal two-state contacts or helper-composed three-state sensors.
- Keeps the persisted per-contact configuration and Dashboard/Devices & Services parity unchanged.

## 0.25.2.13 — Settings Surface Parity Contract Hotfix

- Verified Devices & Services and Dashboard settings against one canonical ConfigEntry contract.
- Added regression coverage ensuring every native global option is also exposed by the dashboard.
- Added room-field and per-contact parity checks, including passage-door ownership.
- Locked both directions to the same parent room data and Home Assistant room subentries.
- Added a fresh-load contract so reopening Dashboard settings reflects changes made through Devices & Services.

## 0.25.2.12 – Settings Language & Contact Ownership Hotfix

- Audited the complete DE/EN configuration surface for key parity and non-empty field labels.
- Removed repetitive inline “Standard/Default” text from field labels while preserving actual defaults and useful descriptions.
- Fixed English settings residues that still contained the German word “leer”.
- Shortened room reference field labels; detailed guidance remains in the field descriptions.
- Moved the “passage door / pulled shut from outside” option to each individual window/door contact in the native Home Assistant contact settings.
- Preserved the existing contact-keyed storage format for backwards compatibility.
- Dynamic per-contact labels now follow Home Assistant language: German for `de`, English fallback otherwise.
- Kept the Dashboard passage-door option directly inside the corresponding contact card.

## 0.25.2.11 - Version Bump

- Re-released the supplied v0.25.2.4 codebase as v0.25.2.11 without functional changes.

## 0.25.2.4 - Three-State Opening & Battery Confidence Reliability Hotfix

- Adds explicit closed/open/tilted contact intelligence while preserving classic binary-contact behaviour.
- Debounces proven three-state transitions for three seconds and keeps stable state/timestamp paired across transient raw states.
- Routes session lifecycle, cross ventilation, orientation and contact-specific reference-air decisions through the same stable three-state truth.
- Separates full-open, tilted and cross-ventilation specialist learning with strict contact provenance and mixed-source protection.
- Treats `unknown`/`unavailable` on proven battery-powered three-state contacts as missing evidence, not physical movement: the last confirmed physical state remains authoritative.
- Uses 30 seconds as a confidence boundary; stale gaps quarantine specialist learning with `FAIQ-OPENING-3STATE-006` without inventing a close.
- A session that starts while the contact is already stale inherits uncertainty and learning quarantine immediately from its first coordinator cycle.
- Preserves legacy binary-contact behaviour and adds regression coverage for debounce, timestamps, stale confidence, session start and specialist-learning provenance.

## 0.25.2.3 - Experimental FreshAirIQ IQ Dashboard Notice Hotfix

- Adds a clear HACS/README notice that the FreshAirIQ IQ / Freshy dashboard is still experimental.
- Clarifies that graphics, animations, layout and visual presentation may change between versions while the design is refined.
- Keeps the Classic dashboard available as the more established view.
- Documentation-only hotfix; no ventilation, recommendation, learning, sensor-recovery or dashboard runtime logic changed.

## 0.25.2.2 - Guardian Incident Lifecycle Hotfix

- Resolves historical Guardian incidents only after two consecutive healthy Guardian evaluations while preserving occurrence history.
- Reopens the same incident immediately if its invariant fails again.
- Prevents resolved Guardian history from keeping runtime health and error-upload fingerprints active.
- Does not change ventilation physics, sensor-recovery decisions, recommendation decisions, learning, or user configuration.

## 0.25.2.1 - Support Diagnostics Deferred Error Telemetry Hotfix

- Persists privacy-safe support-diagnostic upload failures locally when the Hub cannot be reached.
- Replays retained upload failures automatically after the next successful Hub contact.
- Keeps the existing support cooldown semantics: failed sends never consume the cooldown.

## 0.25.2 - Learning Engine V2
- Adds calibrated model maturity, uncertainty and objective forecast accuracy tracking.
- Adds automatic physics fallback when paired field evidence proves learned-model regression.
- Adds Guardian learning-drift invariants and privacy-safe Learning V2 diagnostics telemetry.
- Preserves Learning 3.0 shadow promotion/rollback, seasonality, rebound observation and existing forecast contracts.

## 0.25.1.44

- Guardian now emits privacy-safe, postcondition-verified recovery telemetry for allow-listed self-healing actions.

## 0.25.1.43
- Guardian runtime invariants for sensor, recommendation, forecast, session and recovery consistency.
- Privacy-safe Guardian incidents are included in diagnostics and correlated by the Diagnostics Hub.
- Adds the first allow-listed reversible auto-heal for completed sensor-recovery state.

# FreshAirIQ v0.25.1.42 — Error Telemetry & Feedback Observability Hotfix

## 0.25.1.42
- Replaced opaque `[object Object]` feedback failures with structured, user-readable error handling and a stable support error code.
- Added privacy-safe automatic reporting for feedback transport failures without recursive Hub-reporting loops.
- Added the client-error transport contract used by Diagnostics Hub v0.3.3.30.
- Preserved all v0.25.1.41 ventilation, learning and presentation behavior.

# FreshAirIQ v0.25.1.41 — Passive-Open Presentation Consistency Hotfix

## 0.25.1.41
- Fixed contradictory UI output where the canonical long-term-opening recommendation said an opening could remain open while a selected room row still displayed “Close”.
- Canonical `passive_open_monitor` now controls the user-facing action consistently in Classic and compact FreshAirIQ views; raw room-level close state remains available internally for physics and diagnostics.
- No ventilation physics, forecast or learning calculations changed.

# FreshAirIQ v0.25.1.40 — Contactless Indoor Model Parity Hardening

## 0.25.1.40
- Added physics-parity regression matrix across ventilation-path configurations.
- Preserved the v0.25.1.39 contactless indoor/passive-learning architecture.

# FreshAirIQ v0.25.1.39 — Contactless Indoor Room & Passive Learning Hotfix

## 0.25.1.39

- Calculated indoor rooms now require temperature and humidity, but no opening contact.
- Existing assigned contacts may still belong to another room and remain the explicit ventilation path.
- Rooms without an assigned opening stay in humidity, mould, CO₂, potential and house-water calculations without inventing a window session.
- Directly actionable house ventilation excludes rooms with no assigned opening; their need remains visible as indirect ventilation.
- Conservative passive-ventilation observations now learn a separate indirect exchange coefficient, isolated from direct-window learning.
- German and English configuration guidance updated; existing configurations remain compatible.

# FreshAirIQ v0.25.1.38 — Room Creation Trace Hotfix

## 0.25.1.38
- Added privacy-safe end-to-end room-creation diagnostics for native HA, options-flow, dashboard, commit timeout and post-reload state.
- No room persistence or FreshAirIQ calculation behaviour changed.

# FreshAirIQ v0.25.1.37 — Delayed Room Commit Hotfix

## 0.25.1.37
- Fixed native Home Assistant room creation when the subentry commit becomes visible later than the first event-loop turn.
- FreshAirIQ now waits for the actual committed room subentry for a short bounded period before synchronizing canonical parent room data and reloading.
- Failed subentry flows remain atomic and do not create ghost parent rooms.
- No ventilation, forecast, learning, dashboard or recommendation logic changed.

# FreshAirIQ v0.25.1.36 — Atomic Room Creation Hotfix

## 0.25.1.36
- Fixed the remaining native Home Assistant room-creation failure by making room persistence atomic.
- FreshAirIQ now waits until Home Assistant has committed the new room subentry before publishing the room into canonical parent configuration and scheduling the structural reload.
- A failed subentry flow can no longer leave a prematurely persisted/ghost parent room.
- No ventilation, forecast, learning, dashboard or recommendation logic changed.

# FreshAirIQ v0.25.1.35 — Room Creation Race Hotfix

## 0.25.1.35
- Fixed a native Home Assistant room-subentry creation race where the parent entry could reload and mirror the room before the active subentry flow committed the same room unique ID.
- Structural reload is deferred until the flow manager can finalize the new room subentry.
- No ventilation, forecast, learning, dashboard or recommendation logic changed.

# FreshAirIQ v0.25.1.34 — Persistent Classic Disclosure State Hotfix

## 0.25.1.34
- Persists the Classic dashboard decision and room disclosure state outside the rendered DOM.
- Reapplies each user-selected open/closed state after a full Home Assistant card render, so live state updates no longer collapse opened sections.
- Keeps the larger typography introduced in v0.25.1.33 unchanged.
- No ventilation, forecast, learning, or recommendation logic changed.

# FreshAirIQ v0.25.1.33 — Disclosure State & Readability Hotfix

## 0.25.1.33
- Preserves opened decision and room disclosure sections across Home Assistant live state refreshes.
- Raises Classic dashboard typography materially across summaries, metrics, reasons and room explanations while retaining responsive overflow protection.
- No ventilation, forecast, learning, or recommendation logic changed.

# FreshAirIQ v0.25.1.32 — Classic Dashboard Progressive Disclosure Hotfix

## 0.25.1.32
- Applies the readability and progressive-disclosure design to the actually used Classic dashboard renderer.
- Keeps the main recommendation concise while moving the full rationale and IQ analysis behind an expandable section.
- Recommended rooms can be expanded individually to show their canonical room-specific recommendation reasons and key measurements.
- Raises small Classic-dashboard typography while preserving responsive overflow protection.
- No ventilation, forecast, learning, or decision logic changed.

# FreshAirIQ v0.25.1.31 — Compact Readability & Room Explanation Hotfix

## 0.25.1.31
- Larger, more readable compact-dashboard typography with overflow-safe layouts.
- Progressive disclosure for the primary recommendation and recommended rooms.
- Room-specific rationale is shown from the existing canonical recommendation reasons.
- Existing full detail views remain reachable; no decision logic changed.

# FreshAirIQ v0.25.1.30 — Presentation Consistency Hotfix

## 0.25.1.30
- Keeps visible room recommendations consistent with the final FreshAirIQ decision.
- Preserves canonical physical actions and intentional mixed-opening strategies.
- Includes the Home Assistant area/sensor discovery improvements from v0.25.1.29.

# FreshAirIQ v0.25.1.29 — HA Area Sensor Discovery

## 0.25.1.29
- Home Assistant area imports now reuse the HA floor/area structure and prefill unambiguous room-local temperature, humidity, CO₂, illuminance and climate entities.
- Window/door/opening contacts assigned to the imported HA area are suggested automatically.
- Explicit HA area temperature/humidity entities have priority.
- Device area inheritance, including Home Assistant child devices, is resolved through the effective-area helper.
- Existing FreshAirIQ rooms and manual sensor assignments are never overwritten.

# FreshAirIQ v0.25.1.28 — i18n + Classic Default Hotfix

## 0.25.1.28
- Completed DE/EN localization for native support/confirmation dialogs and loader/panel fallback UI.
- New cards now default to the mature Classic dashboard; FreshAirIQ IQ remains an explicit opt-in and existing saved selections are preserved.
- Added regression coverage for both contracts.

# FreshAirIQ v0.25.1.27 — Pytest Import Hotfix

## 0.25.1.27

- Fixed the field-test diagnostics test import so standard repository-root pytest collection can resolve the shared diagnostics helpers without a custom `PYTHONPATH`.
- No runtime, ventilation, Health Intelligence, support diagnostics, UI, or contract behavior changed.

# FreshAirIQ v0.25.1.26 — Health Snapshot Hotfix

## 0.25.1.26

### Health Snapshot Hotfix

- Manual support diagnostics now use an explicit point-in-time Health Intelligence snapshot.
- The support envelope records a top-level `captured_at` and a Runtime Health `captured_at` from the same send instant.
- Automatic telemetry, ventilation logic, learning and recommendations are unchanged.

## 0.25.1.25

### Health Intelligence Contract

- Adds a versioned health contract for the upcoming Diagnostics Hub integration.
- Learns bounded local runtime baselines and detects large performance anomalies without retaining raw samples.
- Captures a point-in-time health snapshot with each explicit support diagnostic submission.
- Keeps automatic runtime health privacy-safe and locally aggregated.
- Bumps diagnostics schema to 14 and support diagnostics schema to 2.

### Support Diagnostics Client

- Detailed diagnostics can now be submitted directly to the FreshAirIQ support Hub after explicit user confirmation.
- Added an optional user problem-description field before submission.
- Added a persisted 60-minute cooldown after successful support uploads; failed uploads do not consume the cooldown.
- Added visible cooldown state in the dashboard and server-side enforcement in the Home Assistant integration.
- Added `support@freshairiq.com` as the explicit fallback support contact.
- The Hub receiver endpoint is intentionally implemented in the next Hub release; until then the client fails safely without starting the cooldown.

## 0.25.1.23

### Local Runtime Health & Early-Warning Diagnostics
- Adds privacy-safe local runtime incident aggregation without uploading raw Home Assistant logs.
- Measures FreshAirIQ state-attribute payload sizes locally and detects recorder-exposed payloads before they can exceed Home Assistant's 16 KiB recorder limit.
- Keeps recorder-protected dashboard payloads measurable without falsely classifying them as active incidents.
- Aggregates repeated incidents locally by fingerprint and occurrence count instead of sending duplicate events.
- Adds a generic privacy-safe unknown-runtime-exception contract that stores only component, operation and exception type, never messages or trace text.
- Includes runtime-health evidence in retained diagnostics and the existing pseudonymised diagnostics transport.
- Runtime incidents participate in the existing errors-only upload trigger for fast beta detection.

## 0.25.1.22

- Prevent Home Assistant Recorder warnings for the live FreshAirIQ dashboard transport by marking status dashboard attributes as unrecorded.
- Keep the complete `sensor.freshairiq_status` live attribute payload available to the FreshAirIQ dashboard; no dashboard data is removed or truncated.
- Mark per-room `freshairiq_room_payload` transport data as unrecorded as well, preventing the same database-size issue as room learning/history grows.
- Add regression coverage for the recorder exclusion contract and preserved live dashboard transport.
- No changes to ventilation physics, recommendations, learning calculations, diagnostics export content or user configuration.

## 0.25.1.21

- Fix Freshy state selection so primary night-ventilation recommendations use the dedicated night animation instead of the generic ventilation-recommendation animation.
- Preserve live/continuous animation priority once ventilation is actually running.
- Add regression coverage for the semantic night-state precedence.
- No changes to ventilation physics, recommendation calculations, learning, diagnostics or sensor handling.

## 0.25.1.20

- Add explicit user-controlled sharing of the detailed diagnostics JSON to FreshAirIQ support.
- Use the native file share sheet where supported; fallback downloads the JSON and opens a pre-addressed support e-mail.
- Keep support diagnostics separate from anonymous Diagnostics Hub telemetry; no support file is uploaded automatically.

## 0.25.1.19

- Removed the visible rectangular Freshy mascot tile from the assistant hero.
- Replaced hard mascot-area clipping with soft airflow fading while preserving the card boundaries.
- Allows subtle airflow/glow to extend toward the copy while keeping the text readable above it.
- No ventilation, recommendation, learning, sensor, or diagnostic logic changed.
- Rebuilds Freshy around the approved visual state design with a larger three-quarter 3D presence and compact, nearly horizontal leaf wings.
- Makes active ventilation visibly dynamic while continuous ventilation uses only one faint, slow airflow stream and no flying particles.
- Keeps neutral/wait states free of airflow, makes pre-night Freshy visibly tired but awake with a sleep cap, and adds the approved purple moon ambience to night mode.
- Keeps all new motion loops seamless and clips effects at the hero boundary instead of shrinking Freshy.
- No changes to ventilation physics, learning logic, thresholds, diagnostics transport or sensor handling.

## 0.25.1.18

## 0.25.1.17
- Reworks Freshy toward the reference design with a three-quarter side view instead of a flat frontal presentation.
- Keeps Freshy's green leaf as a permanent wing behind the body and adds state-specific seamless wing motion.
- Preserves bounded airflow animations so Freshy, the wing and airflow effects remain inside the dashboard animation area.
- Keeps the hardened Pure Logic coverage, release packaging, version consistency and artifact-hygiene safeguards.
- No changes to ventilation physics, learning logic, thresholds, diagnostics transport or sensor handling.

## 0.25.1.16
- Adds Freshy's dimensional dark-sphere rendering with cyan rim light, bloom and permanent green leaf wing.
- Separates active-ventilation sailing from gentle continuous-ventilation animation while keeping animation loops bounded and seamless.
- Hardens release packaging, version consistency, safe version bumping and cache/build-artifact hygiene.
- Defines and enforces the 100% Pure Logic line-coverage scope with denominator-integrity protection.
- No changes to ventilation physics, learning thresholds or recommendation semantics.

## 0.25.1.15
- Restores the exact Home Assistant/dashboard scroll position after closing any FreshAirIQ overlay opened from the card, including direct detail and room windows.
- Reworks Freshy's live-ventilation motion: the external wind stripes are removed and replaced by a contained, subtle sailing motion/glow that stays inside the card.
- HACS now renders the English README by default, with a German description linked at the top.
- Adds the Freshy dashboard screenshot to the HACS/README presentation using the clean screenshot without the overflowing wind effect.
- No changes to ventilation physics, learning logic, thresholds, diagnostics transport, or sensor handling.

## 0.25.1.13
- Freshy verwendet jetzt denselben konfigurierten Nachtzeitraum wie FreshAirIQ (`night_start_hour` / `night_end_hour`) statt fester Uhrzeiten.
- Die Schlafmütze beginnt exakt 60 Minuten vor dem konfigurierten Nachtstart; ab Nachtstart schläft Freshy bis zum konfigurierten Nachtende.
- Aktive Lüftung behält Vorrang: Während einer Lüftung segelt Freshy auch innerhalb des Nachtzeitraums weiter durch den Wind.
- Browser-Verhaltenstest für benutzerdefinierten Nachtstart, Nachtende, Mitternachtswechsel, Standardwerte und Live-Lüftungspriorität ergänzt.
- Keine Änderung an Lüftungsphysik, Lernlogik, Sensor-Recovery oder Dashboard-Navigation.

- Sensor-Recovery als echte, isoliert testbare State-Machine abgesichert: 89 s Grace, Eskalation nach 90 s, erster gültiger Zyklus weiter gesperrt, Freigabe nach zwei gültigen Zyklen.
- Dashboard-Bezeichnungen in README/HACS-Beschreibung an die tatsächliche Auswahl **Classic** / **FreshAirIQ IQ** angeglichen.
- Freshy-Beschreibung und Community-Dashboard-Hinweis beibehalten.
- Keine Änderung an Lüftungsphysik, Lernlogik, Schwellenwerten oder Freshy-Animationen.

- Sensor-Recovery auf die für Feuchteberechnungen erforderlichen Klimaquellen begrenzt; Fensterkontakte bleiben im separaten Startup-/Session-Schutz.
- Pure-Logic-Coverage wieder auf 100 % abgesichert.
- Echter Browser-Regressionstest für exakte Dashboard-Scrollposition nach Schließen eines FreshAirIQ-Fensters ergänzt.
- Frontend-CI-Abhängigkeit fest gepinnt und npm-Lock-Vertrag ergänzt.
- Keine weiteren Änderungen an Lüftungs-, Lern- oder Freshy-Logik.

## 0.25.1.1
- New compact AI-first dashboard: FreshAirIQ summarizes the current decision instead of exposing raw analysis by default.
- Animated FreshAirIQ mascot reacts to normal, recommendation, live ventilation and warning states.
- Rooms needing attention are surfaced first; healthy rooms collapse into one status line.
- Night, pollen and learning remain one-tap detail areas; all existing detailed analysis stays available.
- Respects reduced-motion accessibility preferences.

- Added import of Home Assistant Areas and Floor assignments into FreshAirIQ room setup.
- Multiple HA areas can be selected and completed sequentially with FreshAirIQ-specific room data.
- Existing FreshAirIQ room names are excluded from import to prevent accidental duplicates.
- Added automatic English dashboard localization for non-German Home Assistant profiles.
- German dashboard behavior remains unchanged.
- No calculation, learning, diagnostics or scroll/navigation logic changed.

## 0.25.0.75

## 0.25.0.64
- Hotfix: freigegebene Dashboard-Einstellungen und Geräte-&-Dienste-Konfiguration durch verpflichtende UI-/Configuration-Contracts gegen unbeabsichtigte Regressionen geschützt.
- Keine Änderung der FreshAirIQ-Fachlogik.
# 0.25.0.60 – Learning Effectiveness Validation v1

- Führt eine gepaarte Same-Session-Baseline ein, damit der reale Nutzen gelernter Forecast-Parameter unabhängig von wechselnden Start-/Wetterbedingungen messbar wird.
- Aggregiert Lernwirkung konservativ nach unabhängigen Lüftungen und verhindert Scheinsicherheit durch gleichzeitig gelüftete Räume.
- Zeigt Lernwirkung, gelerntes/Grundmodell-MAE, Evidenzstatus und 95-%-Intervall im Dashboard und Diagnoseexport.
- Segmentiert die Auswertung nach Raum, Horizont, Jahreszeit, Quelltemperatur, AH-Differenz und Lernstufe.
- Vergleicht zusätzlich jede aktuelle Forecast-Generation mit dem neuesten abweichenden, zuvor real beobachteten Modell-Snapshot desselben Raums unter identischer aktueller Startlage und realer Messdauer.
- Ändert keinerlei produktive Lernparameter oder Lüftungsentscheidungen; die Funktion ist ausschließlich beobachtend.
- Ergänzt umfassende Regressionstests und hält die Pure-Logic-Coverage bei 100 %.

# 0.25.0.54 – Production Incident Replay Foundation

- Erweitert datenschutzminimierte Sensor-Incidents um einen versionierten, identitätsfreien Replay-Snapshot.
- Speichert nur aggregierte Entscheidungsinputs: Anzahl gültiger Räume, Sensor-Qualitätsklassen/-anzahlen und Außenluft-Qualitätsstatus.
- Ergänzt einen deterministischen Replay-Runner, der die bestehende produktive `build_recommendation()`-Engine ausführt statt Entscheidungslogik zu duplizieren.
- Regressionstests belegen, dass vollständige Sensor-Ausfälle `sensor_error` reproduzieren, gemischte gültige/ungültige Zustände aber keinen falschen Haus-Sensorfehler erzeugen.
- Keine Raum-Namen, Raum-Schlüssel, Entity-IDs oder Freitexte werden dem Replay-Snapshot hinzugefügt.

# 0.25.0.49 – Sensorless Room Creation Hotfix

- Räume können jetzt zunächst nur mit Name und Raumvolumen angelegt werden, auch wenn noch keine Sensoren installiert sind.
- Vollständig sensorlose Räume werden sicher mit deaktivierter Berechnung gespeichert, bis die erforderlichen Sensoren/Kontakte ergänzt wurden.
- Begonnene Sensorkonfigurationen behalten die bestehenden Vollständigkeitsprüfungen.
- Keine Änderungen an Entscheidungs-, Lern-, Diagnose-, Übersetzungs- oder Workflow-Logik.

# 0.25.0.48 – German Config Flow Completeness Hotfix

- Behebt rohe interne Feldnamen in Home Assistant Datenabschnitten (z. B. `adult_occupants`, `adult_presence_entities`).
- Übersetzt insbesondere Raum-, Sensor-, Bewohner-, Anwesenheits- und Expertenfelder in Geräte & Dienste vollständig ins Deutsche.
- Nutzt die aktuelle Home-Assistant-Struktur für Abschnittsübersetzungen (`section`) und behält eine kompatible Spiegelung für ältere Frontends.
- Jede deutsche Einstellung besitzt jetzt eine Erklärung sowie expliziten Standardwert und ein Beispiel.
- Keine Änderung an Lüftungs-, Prognose-, Lern- oder Decision-Intelligence-Logik.

# FreshAirIQ Changelog

## 0.25.0.48 – Release Asset & Changelog Hygiene Hotfix

- GitHub tag releases now download the exact CLEAN ZIP produced by the mandatory quality workflow, revalidate it with the GitHub/HACS ZIP gate and attach that verified archive to the GitHub release.
- Corrected the historically mislabelled `0.25.0.44 – Native Config, Scroll & Quality Hotfix` changelog entry so the later 0.25.0.45 locale correction is no longer contradictory.
- Removed redundant secondary `# Changelog` wrapper headings while preserving all historical release entries.
- No changes to ventilation physics, recommendation logic, forecasts, learning, diagnostics payload semantics or Decision Intelligence.

## 0.25.0.46 – Android Touch & Settings Contract Hardening Hotfix

- Android/WebView detail scrolling is now covered by a trusted touch-swipe E2E regression, not only mouse-wheel scrolling.
- Every native Config Flow option key is resolved through the canonical settings contract and fails fast on drift/typos.
- Added exact semantic regression coverage for all 92 native option keys.
- Release artifact folder/ZIP naming now matches v0.25.0.46.
- No changes to ventilation physics, recommendation logic, forecasts, learning or Decision Intelligence.

## 0.25.0.45 – Release, Scroll & Locale Hardening Hotfix

- Full Continuous Quality workflow is now a mandatory release dependency.
- Real detail-overlay scroll E2E regression added.
- English and German native Config Flow translations separated correctly.
- Room-add default and statistics-range labels corrected.
- Settings contract regression coverage strengthened.
- Stability runtime separated from hard correctness/memory checks; dedicated performance gate remains authoritative for speed.

## 0.25.0.44 — Native Config, Scroll & Quality Hotfix
- Monitor-only bzw. von Berechnungen ausgeschlossene Räume bleiben diagnostisch sichtbar, werden aber nicht mehr als Sensorqualitätsfehler gezählt.
- Detail-Unterfenster scrollen in Web/Home-Assistant-WebView wieder nativ vertikal; der blockierende `touch-action: none`-Ancestor wurde entfernt.
- Geräte-&-Dienste-Config-Flow vollständig deutsch dokumentiert, einschließlich Erklärungen, Standardwerten und Beispielen; der Flow bleibt auch bei englischer Frontend-Sprache deutsch.
- Dashboard-Zahnrad und nativer Options-Flow verwenden einen gemeinsamen kanonischen Einstellungsschlüssel-Vertrag und dieselbe ConfigEntry.
- Keine Änderung an Lüftungsphysik, Prognose-, Lern- oder Decision-Intelligence-Logik.

## 0.25.0.39 — Public Diagnostics Endpoint Hotfix
- Diagnostics Hub endpoint switched from private LAN staging to `https://diagnostics.freshairiq.com`.
- No ventilation/recommendation logic changes.


## 0.25.0.35 – Passive-Open UI Hotfix

- Behebt die widersprüchliche Hauptempfehlung bei erkannter Dauer-/Kippöffnung: `passive_open_monitor` wird im Decision Brain nicht mehr zu „Fenster geschlossen lassen“ umformuliert.
- Zeigt Dauer-/Kipplüftung als eigenen überwachten Zustand mit offenem-Fenster-Icon und klarer Handlungsempfehlung.
- Ersetzt im Daueröffnungsmodus die irreführende Anzeige „+X min über Ziel“ durch einen Monitoring-Status.
- Die bestehende Erkennungs-, Feuchte-, Temperatur-, Prognose- und Lernlogik bleibt unverändert.

## 0.25.0.34 – Maximum Hardening Hotfix

- Abschluss-Refresh bleibt optional: fehlende neue Rückmeldung verwirft keine ansonsten gültige Session.
- 10-s-Abschluss-Failsafe beendet Sessions auch bei tatsächlich `unavailable` gewordenen Klimasensoren deterministisch; letzter gültiger numerischer Zustand derselben Session wird nur als Verfügbarkeitsfallback verwendet und erzeugt keine neue Timestamp-Evidenz.
- Ist kein verwertbarer Session-Endzustand vorhanden, wird ohne erfundenen Feuchtewert und ohne physikalisches Lernen/Forecast-Kalibrierung abgeschlossen.
- Diagnostics-Privacy für kommagetrennte Bewohnernamen korrigiert; Versionsfelder werden nicht mehr irrtümlich als IPv4 geschwärzt.
- `resident_profile_count` zählt Bewohner korrekt.
- Android-WebView-Test prüft mit echtem Mobile-Viewport-Meta die tatsächliche CSS-Breite bei 360/412/600/800 px.
- Abschlussbenachrichtigung für nicht ausreichend gemessene Sessions enthält keinen synthetischen 0-ml-Erfolg.
- Keine Änderung an Timestamp-Gate, 0,75/1,0-Lerngewichtung, Feuchtephysik, Forecast-Formeln oder Diagnostics-HA-/Hub-Protokollschemas.

## 0.25.0.33 – Maximum Hardening Hotfix

- Corrected live IQ wording: before the strict temperature+humidity timestamp gate passes, the dashboard now states that the ventilation is being observed instead of falsely claiming active model learning.
- Measurement-based repeat/recommendation baselines are now written only for sessions that pass the strict in-session timestamp gate. Invalid sessions clear these baselines, preventing stale pre-ventilation climate values from influencing later anti-flap/recommendation decisions.
- Added semantic regression coverage for trusted/untrusted repeat baselines and live learning wording.
- Added a dedicated Android 15 / Home Assistant WebView-like Playwright target with mobile mode, touch input, high device-pixel ratio and 360/412/600/800 px viewport checks.
- Replaced stale staging-version labels with version-neutral wording while preserving Diagnostics HA / Diagnostics Hub transport contracts, endpoints, schemas and compatibility paths.
- No changes to ventilation physics, forecast formulas, thresholds, Diagnostics Hub protocol schemas or stored-data migrations.

## 0.25.0.32 – Safe Code Cleanup Hotfix

- Entfernt ausschließlich nachweislich ungenutzte private Schemahelfer und redundante lokale Variablen.
- Vereinfacht den bereits strikten Timestamp-Lerngate-Code ohne Verhaltensänderung.
- Schützt Diagnostics-HA-/Hub-Verträge mit einem eigenen Regressionstest; Transport-, Export-, Feedback-, Cursor- und Migrationspfade bleiben unverändert.
- Keine Änderung an Prognosephysik, Messqualitätsregeln, Abschlusswartephase, Lerngewichtung oder Diagnose-Schemas.

## 0.25.0.31 – Finalisation Evidence Consistency Hotfix

- Abschlussanzeige ist jetzt im realen Pending-Zustand erreichbar, ohne laufende Räume zu verdecken.
- Physischer Schließzeitpunkt wird bereits während der 3-s-Bestätigung eingefroren; Meldungen danach zählen nicht mehr fälschlich als In-Session-Evidenz.
- Klimameldungen innerhalb der 3-s-Bestätigung werden als gültige Abschlussrückmeldung erkannt.
- Nicht belastbare Feuchtemessungen werden als unbekannt statt als 0 ml gespeichert/angezeigt und fließen nicht in Feuchtestatistik, Prognosekalibrierung oder Post-Close-Lernen ein.
- „LERNT JETZT“ folgt nun dem strikten Timestamp-Gate statt dem Legacy-Measurement-Frame-Gate.
- 0,75-Qualitätsproben erhöhen die Lernreife nur mit 0,75 Evidenz; Teil-Evidenz wird persistent gesammelt.
- Laufende Sessions behalten Opening-Timestamps auch bei einem manuellen Lernreset.
- Diagnoseexport erweitert um Timestamp-/Evidenzfelder.

## 0.25.0.30

- Strikter Timestamp-Lerngate-Hotfix: Temperatur **und** Luftfeuchtigkeit müssen während der konkreten Lüftung jeweils mindestens einen neueren Sensorbericht liefern, bevor physikalisches Lernen oder Prognosekalibrierung freigegeben wird.
- Vor der Lüftung gehaltene Werte können die Lernfreigabe nicht mehr über alte Measurement-Frame-Klassen umgehen.
- Post-Close-Refresh bleibt reine Abschlussverbesserung und kann fehlende In-Session-Aktivität nicht rückwirkend ersetzen.
- Start-/End-Zeitstempel der Raumklimasensoren werden als Diagnoseevidenz gespeichert.
- `good`-Messqualität bleibt auf 0,75 Lerngewicht begrenzt und wird nicht mehr durch ältere Frame-Qualität auf 1,0 hochgestuft.
- Keine Änderung an Feuchtephysik, Forecast-Formeln, Grenzwerten, Prioritäten oder der 0.25.0.29-Abschlusswarte-UX.

## 0.25.0.29

- Messqualitäts-Hotfix für niedrig sendende Batterie-/Push-Klimasensoren: mindestens zwei reale Raumklima-Meldungen während einer Lüftung ersetzen die bisher zu starre Altersbewertung als Session-Vertrauenssignal.
- Best-Effort-Refresh beim Lüftungsstart und nach bestätigtem letzten Schließen mit ausschließlich bereits konfigurierten Sensorentitäten; keine neuen Nutzerfelder.
- Bestehende 3-s-Schließbestätigung plus maximal 10 s Abschlussmessungs-Gnadenfrist; frühes Ende sobald Temperatur und Feuchte frisch zurückgemeldet wurden.
- Dashboard zeigt währenddessen „Warte kurz auf die Klimasensoren“; die physische Lüftungsdauer endet weiterhin am echten Kontaktschließzeitpunkt.
- Öffnungsspezifische Referenzsensoren reagieren live; Reopen während der Gnadenfrist setzt dieselbe Session fort.
- Lüftungsphysik, Forecast-Koeffizienten, Grenzwerte und Prioritäten unverändert.

## 0.25.0.25

- Local Hub Staging Connection für `http://192.168.178.150`; weiterhin standardmäßig deaktiviert und nur nach explizitem Diagnose-Opt-in aktiv.
- Hub-v0.3-Vertrag vollständig angebunden: idempotentes `/v1/enroll`, persistente lokale Client-Credential, Bearer-authentifizierte `/v1/diagnostics/chunks` und einmalige Re-Enrollment-Recovery nach HTTP 401.
- Unsicheres HTTP wird ausschließlich für private/Loopback-IP-Adressen akzeptiert; ein späterer öffentlicher Hub benötigt HTTPS.
- Daily/Weekly-Erstsynchronisation startet nach Opt-in sofort; bestehende Cursor-, Chunk-, Privacy- und Performance-Härtung bleibt erhalten.
- Manueller Diagnosedatei-Export und Lüftungs-/Forecast-/Learning-Fachlogik unverändert.

## 0.25.0.24
- Transport-Performance-Hotfix: CPU-intensive Datenschutz-/Chunk-Aufbereitung und JSON/GZIP-Kompression des optionalen Diagnostics-Clients werden aus dem Home-Assistant-Event-Loop ausgelagert.
- Chunk-Partitionierung von wiederholtem Kandidaten-Rebuild auf lineare Byte-Gewichtung umgestellt; reale 459-Record-Diagnose lokal von ca. 16,96 s auf ca. 5,0 s reduziert.
- Redundante Deepcopies und Record-Rehashing im Transportpfad reduziert.
- Manueller Diagnoseexport, Lüftungsphysik, Forecast, Lernen, Empfehlungen und Dashboard-Fachlogik unverändert; produktiver Hub-Endpunkt weiterhin leer.

## 0.25.0.23
- Diagnostics Client Hardening: automatische Hub-Übertragung nutzt Transport-Schema v2 mit Chunking, inkrementellem Cursor, Resume und Record-/Chunk-Deduplizierungs-IDs.
- Der automatische Client verwirft keine Historie mehr über das frühere 240-Record-Limit; übertragen werden alle Datensätze, die auch im normalen 30-Tage-Diagnoseexport enthalten sind, nach lokaler Datenschutzfilterung.
- Manueller Diagnosedatei-Export unverändert; produktiver Hub-Endpunkt weiterhin absichtlich leer.
- Keine Änderung an Lüftungsphysik, Forecast, Lernlogik, Prioritäten oder Empfehlungen.

## 0.25.0.22
- Diagnostics Client Foundation: lokales Opt-in, Privacy-Minimierung, Pseudonymisierung, deterministische Uploadplanung, Retry/Backoff und Hub-Status.
- Kein produktiver Hub-Endpunkt in dieser Version; somit keine externe Übertragung.
- Keine Änderung an Lüftungs-, Prognose- oder Lernlogik.

## 0.25.0.21

- Continuous Quality System eingeführt: Korrektheit, Robustheit, Stabilität, Kompatibilität, Performance und Release-Hygiene werden automatisiert geprüft.
- Maschinenlesbare Quality-Policy und normalisierte Performance-Baseline ergänzt.
- 3.000-Zyklen-Stabilitäts-Stresstest mit Memory-/Runtime-Grenzen ergänzt.
- Python-3.13/3.14- und Home-Assistant-2026.8/2026.9-Kompatibilitätsmatrix sowie wöchentlicher HA-Edge-Watch ergänzt.
- Playwright-Browser-Smoke für Chromium, WebKit und Firefox mit iPhone-, iPad-, Android- und Desktop-Viewports ergänzt.
- Clean-Release-Builder erzeugt ZIPs nur aus einer bereinigten Staging-Struktur und blockiert Cache-/Dev-Artefakte.
- Lokale Regression: **646/646 Tests**, Pure-Logic-Coverage **100,00 % = 4.947/4.947 Statements**.
- Keine beabsichtigte Änderung an Lüftungsphysik, Forecast, Learning, Empfehlungen oder Dashboard-Fachlogik.

## 0.25.0.13

- Frontend performance hotfix: persistentes Karten-CSS statt erneutem CSS-Parsing bei jedem Render.
- Live-Dialoge deduplizieren unveränderte HA-State-Snapshots und identisches HTML vor dem DOM-Patch.
- Aktuelle FreshAirIQ-Controls nutzen den vorhandenen relevanten Entity-Index; Legacy-Fallbacks bleiben erhalten.
- SVG-Historien und Lernkomponenten-HTML werden referenzbasiert wiederverwendet.
- Keine Änderung an Lüftungslogik, Prognosen, Lernen oder Backend-Berechnungen.

## 0.25.0.12
- Frontend-Registrierung wieder auf genau einen aktiven Ladeweg begrenzt: Storage-Lovelace nutzt ausschließlich die verwaltete `freshairiq-card.js`-Resource.
- `add_extra_js_url` dient nur noch als Fallback für YAML-/Legacy-Modus oder fehlgeschlagene Storage-Registrierung.
- Bereinigung alter `freshairiq-loader.js`- und doppelter FreshAirIQ-Lovelace-Ressourcen bleibt erhalten.
- Keine Änderungen an Lüftungs-, Prognose-, Lern-, Sensor- oder Dashboard-Fachlogik.

## 0.25.0.11
- Pure-Logic-Coverage wieder auf **100,00 % (4.773/4.773 Statements)** gebracht.
- Drei bislang ungetestete Diagnose-/Invalidierungszweige in `forecast_validation.py` mit gezielten Regressionstests abgedeckt; keine Produktionslogik geändert.
- Das GitHub-CI-Gate erzwingt nun tatsächlich `--cov-fail-under=100` und stimmt damit wieder mit `.coveragerc-pure` und `QUALITY_GATES_1.0.md` überein.
- Keine Änderung an Lüftungsphysik, Forecast-Berechnung, Sensorbewertung, Lernlogik, Empfehlungen oder Dashboard-Verhalten.

## 0.25.0.10
- Hotfix: Haus- und Etagenlüftung dürfen eine Schließempfehlung erst erzeugen, wenn für alle betroffenen aktiven Räume `close_decision_ready` freigegeben ist.
- Die bestehende 2-Messwerte-/15-Minuten-Logik gilt damit jetzt auch für die nachgelagerte Aggregation, die zuvor nach der finalen Konsolidierung noch eigenständig `close` setzen konnte.
- Vor Freigabe bleibt die Empfehlung auf Weiterlüften; eine eventuell geerbte Restzeit von `0 min` wird dabei entfernt.
- Keine Änderung an Lüftungsphysik, Schwellen, Forecast-Formeln, Lernlogik oder Batteriesensor-Gewichtung.

## 0.25.0.9
- Hotfix: `held`-Messrahmen von langsam meldenden Batterie-Klimasensoren dürfen wieder mit 35 % Gewicht ins adaptive Prognose-Lernfeedback einfließen.
- Die objektive Prognosegenauigkeit bleibt streng auf `excellent`/`acceptable` begrenzt; `uncertain` und `stale` bleiben vom Prognoselernen ausgeschlossen.
- Dashboard-Texte unterscheiden jetzt zwischen strenger Genauigkeitswertung und vorsichtigem Lernfeedback.


## 0.25.0.3
- Deutsche Etagenbezeichnungen in laufenden Etagenempfehlungen.
- Haus-Lüftungsschwelle direkt über die Detail-Kachel einstellbar.
- Optionale individuelle Raum-Lüftungsgrenzen: automatisch, Prozent der Raum-Wassermenge oder fester mL-Wert.
- Sicherheits-/Gesundheitsprioritäten bleiben von benutzerdefinierten Schwellen unberührt.

## 0.25.0.1

- Hotfix ausschließlich für Diagnose-/Feldtest-Nachweisführung; keine beabsichtigte Änderung an Lüftungsphysik, Forecast, Learning, Prioritäten oder Empfehlungen.
- Diagnose-Schema 10 mit stabiler anonymer Installations-ID, pseudonymen Client-IDs, Export-ID/-Sequenz sowie Home-Assistant-, Plattform-, OS-, App-/Browser-/WebView- und Frontend-Versionen.
- Privacy-sicherer Konfigurations-/Raum-Snapshot, Konfigurations- und Versionshistorien sowie Langzeitmetriken (Zeitraum, erfasste Kalendertage, längste Tagesserie, Sampling-Lücken).
- SHA-256-Fingerprint der Records zur Erkennung von Beschädigung/Duplikaten; keine kryptografische Echtheits-Signatur.
- Exportierendes Dashboard registriert seine Client-Metadaten vor dem Download; iOS-Hardwaremodell bleibt auf die vom WebView tatsächlich offengelegte Gerätefamilie begrenzt.
- Abschlussprüfung: **576/576** lokale Pure-Logic-/Regressionstests grün; Pure-Logic-Coverage weiterhin **100,00 % = 4.744/4.744 Statements**; Python-/Frontend-Syntax grün.
- Reale HA-Runtime-Suite bleibt in der lokalen Umgebung mangels installiertem `homeassistant`-Paket unverifiziert und ist weiterhin CI-/v1-Gate.

## 0.25.0.0

- Release-Hardening / Feature Freeze auf dem Weg zu 1.0; keine beabsichtigte Änderung an Lüftungsphysik, Forecast-Koeffizienten, Lernraten, Entscheidungsgrenzen oder Dashboard-Verhalten.
- Pure-Logic-Regressionssuite auf **569 Tests** und **100,00 % Line-Coverage (4.744/4.744 Statements)** gebracht.
- Pure-Logic-CI-Gate von 95 % auf **100 %** angehoben.
- Kanonischen realen Home-Assistant-Coverage-Pfad gehärtet: kombinierter Bericht aus Pure Logic + HA-Runtime, v1-Floor **≥99 % gesamt**, **≥98 % je Python-Modul**, **100 % `config_flow.py`**, fehlende Module sind ein harter Fehler.
- Drei nachweislich unerreichbare Schutzbranches entfernt statt Coverage-Ausnahmen einzuführen; kein beabsichtigter Runtime-Verhaltenswechsel.
- Reale HA-Runtime-Coverage, Strict Typing gegen echten HA-Typbestand, Browser-E2E und Fremdhaushalt-Beta bleiben vor 1.0 offene Gates.

## 0.24.14.1

- Hotfix: Startprognosen werden auf die tatsächliche Messdauer derselben Lüftung abgeglichen, ohne Endmesswerte als Prognoseeingang zu verwenden.
- Hotfix: langsam meldende Sensoren verhindern die Startprognose nicht mehr; strenge Qualitätsgrenzen für Modelllernen bleiben bestehen.
- Hotfix: veraltete doppelte Einstellungsrouten leiten auf die kanonischen Einstellungsbereiche weiter.
- Abschlussprüfung: 523/523 Pure-Logic-/Regressionstests bestanden; Pure-Logic-Coverage 95,06 %.

## 0.24.14.0
- FreshAirIQ can be installed without creating a room or selecting an outdoor source up front; manual outdoor temperature/humidity remains pair-validated.
- Added explicit global enable/disable controls for optional VOC/TVOC, PM2.5 and illuminance inputs in both Devices & Services and the dashboard settings.
- Clarified throughout the German UI that these optional sensors do not alter canonical ventilation physics, ml forecasts or learning, but may enrich supplemental recommendations and future diagnostics.
- Consolidated resident/presence/personalisation settings and removed duplicated normal-navigation entries while keeping compatibility flow handlers; native grouped forms have section icons where supported.
- Added the same global VOC/TVOC, PM2.5 and illuminance enable/disable controls to the general dashboard-card editor, plus independent per-card visibility controls.
- Diagnostics schema 9 now exports optional-sensor values, availability, enabled/configured state and 30-day trend data plus configuration capability counts.
- No intended change to ventilation physics, forecast coefficients, learning rates or canonical recommendation thresholds.
- Final local regression: 514/514; isolated pure-logic coverage 95.06%.

## 0.24.13.0
- Verification-only release; no ventilation physics, learning or dashboard behaviour changed.
- Expanded real-HA flow coverage across all main options sections/leaves, room administration, native room subentry creation and duplicate-room recovery.
- HA-runtime CI now writes machine-readable coverage JSON, publishes total + `config_flow.py` coverage in the job summary and uploads the raw report as an artifact.
- Added a local regression contract for the HA coverage measurement pipeline.
- Local regression: 509/509; pure-logic coverage remains 95.06%.

## 0.24.12.0
- Verification-focused release; no ventilation physics, learning or dashboard behaviour changed.
- Hardened all contact-delay editing paths against corrupt persisted values via `_safe_int()` and consistent 0–600 s bounds.
- Expanded real-HA flow tests for legacy import, reference-pair recovery, outdoor-options recovery, statistics persistence and reset-defaults.
- Added a local regression contract preventing unsafe raw `int()` conversion of delay persistence.
- Local regression: 507/507; pure-logic coverage remains above the 95% gate.

## 0.24.11.0

- Made `ConfigEntry.runtime_data` the single coordinator runtime source and removed the legacy `hass.data[DOMAIN]` mirror/fallbacks.
- Added a shared typed `FreshAirIQConfigEntry` contract and propagated it through integration lifecycle, coordinator, Repairs, entity base/platforms and Settings API.
- Completed function-signature annotations for the migrated HA-facing core and added a packaged `py.typed` marker.
- Added local typing-contract regression checks and expanded real-HA import smoke coverage to all entity platforms and the typing module.
- Kept `strict-typing` honestly open until Config Flow/remaining edge modules are typed and an actual mypy strict gate passes.
- Local regression: 506/506; isolated pure-logic coverage: 95.06%.

## 0.24.10.0

- HA entity-quality pass: RoomSensor availability now includes coordinator health.
- Added native sensor device classes for humidity, absolute humidity, duration, absolute temperature and temperature deltas.
- Added one-shot INFO logging for required source loss and recovery.
- Moved static entity icons to Home Assistant `icons.json` icon translations.
- Low-value learning diagnostic entities are disabled by default for new registry entries only; existing user choices are preserved.
- Extended HA runtime tests for setup rollback, repair-failure isolation, availability transitions and entity metadata.

## 0.24.9.0

- Added native Home Assistant Repair issues for required configured entities that were actually removed; transient unavailable/unknown states do not create Repairs.
- Repair issues clear automatically after recovery and on successful unload, while Repairs subsystem failures cannot break the FreshAirIQ coordinator.
- Completed the configuration-entity category audit: number/select/reset-button controls use `EntityCategory.CONFIG`.
- Added translation keys for all FreshAirIQ number controls and supplied German/English entity names.
- Added an explicit Home Assistant entity compatibility matrix to the README.
- Added HA-runtime CI tests for Repair detection/recovery and entity metadata; local pure-logic regression remains 503/503 at 95.07% coverage.

## 0.24.8.0

- Fixed transactional config-entry unloading: listeners/runtime are preserved when a Home Assistant platform refuses to unload.
- Switched runtime consumers to prefer `ConfigEntry.runtime_data` while retaining a compatibility alias for older internal callers.
- Converted intervention/select/button action failures to native translatable `ServiceValidationError` / `HomeAssistantError`.
- Hardened v7→v8 migration against malformed room containers/rows, corrupt contact delays and invalid legacy threshold values.
- Added real-HA lifecycle, platform-action and migration robustness tests to the HA-runtime CI suite.
- Pure-logic gate remains >=95%; 503 local tests pass at 95.07% measured coverage.

## 0.24.7.0

- Added a native Home Assistant reconfigure flow for the fundamental outdoor-air source; learned data and room configuration are preserved.
- Added real Home Assistant config-flow tests (initial validation, full happy path, duplicate prevention and reconfigure) using the custom-component HA test framework in CI.
- Split current-runtime HA tests from a minimum-supported-2026.8 import compatibility job.
- Hardened config-flow rendering against corrupt/non-finite persisted sort orders, contact delays and statistics-day values.
- Hardened the optional Intervention Engine against NaN/Infinity sensor values.
- Added an honest `quality_scale.yaml` roadmap and expanded removal, action, troubleshooting and known-limitations documentation.
- Pure-logic release gate remains >=95%; 501 local regression tests pass at 95.05% measured coverage.

## 0.24.6.0

- Quality milestone: 498 tests and a correctly isolated **95.09% pure-logic coverage** gate.
- CI coverage split into Pure Logic (`>=95%` hard gate) and a separate Home Assistant runtime baseline/smoke path.
- Fixed the previous coverage-wiring defect that mixed unexecuted HA runtime modules into the claimed pure-logic threshold.
- Hardened Anticipation, Decision Engine, Language Confidence and Live Coach against non-finite values and expanded branch regression around decision simulation and runtime fallback handling.

## 0.24.4.0

- Numerische Robustheit in Recommendation, Personal Context, Ventilation Result und Diagnostics.
- Nicht-finite Werte werden defensiv normalisiert und können zentrale Entscheidungspfade nicht mehr abbrechen.
- Zusätzliche Regression für Feuchtequellen, Pollen, CO₂, Querlüftung, Nachtvorbereitung und Abschlussfeedback.
- Pure-Logic-Coverage auf rund 92,9 % erhöht; CI-Floor auf 92 %.

- Pure-Logic-Coverage-Gate auf 90 % angehoben; 422 Tests, gemessen 90,01 %.
- Settings API tief getestet (92 %) und gegen beschädigte Legacy-Raumsortierung gehärtet.
- Notification-Orchestrierung tief getestet (97 %) und gegen NaN/inf, malformed Sessions/Payloads sowie ungültige Nachtprognosen gehärtet.
- Planner/Decision Brain auf 95 %/92 % Coverage erweitert; Warte-, Nacht-, Querlüftungs- und Vergleichspfade abgesichert.
- Post-Close-Stabilisierung auf 99 % Coverage; Legacy naive Zeitstempel und beschädigte Persistenzwerte brechen die Nachlaufanalyse nicht mehr.
- Keine absichtliche Änderung an kanonischer Lüftungsphysik oder Lernkoeffizienten.

## 0.24.2.0
- Qualitäts-/Hardening-Release: Pure-Logic-Coverage auf 83,85 % erhöht (vergleichbare 0.24.1.0-Baseline 74,5 %); 397 lokale Tests.
- Routine-, Saison-, Bewohnerstrategie- und Hausstrategie-Lernen gegen beschädigte Persistenz sowie NaN/inf gehärtet.
- Benachrichtigungsrouting/Cooldowns gegen ungültige Profile und Legacy-Zeitstempel gehärtet.
- Storage-Reset-Verträge und Historien-/Wasser-/Temperaturpfade deutlich breiter getestet und defensiver gemacht.
- Separater Home-Assistant-Runtime-Smoke in CI für Config Flow, Coordinator, Sensoren, Diagnostics, Settings API und Storage.
- CI-Coverage-Floor eingeführt, damit Testtiefe nicht unbemerkt zurückfällt.

## 0.24.1.0

- Start der 1.0-Robustheits-/Coverage-Härtung.
- Settings-API-NameError beim Dashboard-Raumupdate behoben.
- Storage gegen korrupte Datums-/Messwerte und NaN/inf abgesichert.
- Langzeitaggregate 730 Tage; Dashboard-Statistikzeitraum bis 365 Tage.
- Neue gezielte Tests für Storage, Weather-Future und Settings-API; 363 Tests grün, Coverage 48 %.

## 0.24.0.0

- Added optional room-climate sensors (VOC/TVOC, PM2.5, illuminance).
- Added optional covers, HVAC, exhaust/supply/HRV, dehumidifier, humidifier and air-purifier targets.
- Added a non-invasive intervention engine that ranks extra measures without modifying canonical ventilation physics or learning.
- Added explicit `freshairiq.execute_intervention` action; no background actuation.
- Added native + dashboard configuration and tunable intervention thresholds.
- Added CI quality gates and dedicated intervention regression tests.

## 0.23.0.11

- Hotfix: mixed-source running ventilation can keep a useful opening open while closing a harmful local-reference opening instead of presenting a blanket room close.
- Hotfix: unavailable/incomplete configured contact references fail closed and never masquerade as outside air.
- Hotfix: removed duplicate wind/orientation weighting from opening ranking.
- Added focused regression tests for all three cases.

## 0.23.0.10

- Hotfix: Öffnungsbezogene Referenzluft wird pro Fenster/Tür separat bewertet.
- Empfehlungen nennen bevorzugte bzw. ungünstige Öffnungen direkt.
- Lokale Referenzluft bleibt während einer laufenden Lüftung auch in der 15-Minuten-Bewertung lokal; kein Wechsel auf Außenwetter.
- Bestehende Raum-, Haus-, Lern- und Prognosekerne bleiben unverändert.

## 0.23.0.9

- Hotfix: robuste Referenzsensor-Auswahl auch für Sensoren ohne `device_class`, sofern ihre Einheit Temperatur bzw. Feuchte eindeutig kennzeichnet.
- Kontaktbezogene Temperatur-/Feuchte-Referenzen sind jetzt auch über Home Assistant **Geräte & Dienste** konfigurierbar.
- Ungespeicherte Raumformular-Werte werden bei Live-Refreshes nicht mehr überschrieben.
- Referenzsensoren pro Öffnung bleiben atomare Paare und veraltete Zuordnungen entfernter Kontakte werden bereinigt.
- Keine Änderungen an IQ, Lernen, Prognosen, Empfehlungen oder Lüftungsphysik.

## 0.23.0.8

- Replaced the generated FreshAirIQ dashboard content with a native Home Assistant `tile` launcher.
- The launcher navigates to `/freshairiq-safe`, avoiding Lovelace custom-card instantiation for the default dashboard path.
- Dashboard strategy compatibility is retained, but it now generates native content only.
- Legacy `custom:freshairiq-card` remains available for existing manual dashboards.
- No recommendation, forecast, learning, room, sensor or settings logic changed.

## 0.23.0.6

- Hotfix: generated FreshAirIQ dashboards now use a native `vertical-stack` as the top-level Lovelace card and nest `custom:freshairiq-card` inside it.
- Keeps the existing safe panel fallback and all FreshAirIQ intelligence/UI functionality unchanged.

## 0.23.0.5

- Hotfix: zusätzlicher sicherer Home-Assistant-Custom-Panel-Pfad `/freshairiq-safe`, der den aktuell fehleranfälligen Lovelace-Custom-Card-Resolver umgeht.

## 0.23.0.4
- Hotfix: FreshAirIQ-Frontend verwendet pro Start nur noch einen Registrierungsweg; Lovelace-Storage ist kanonisch, `add_extra_js_url` ausschließlich Fallback.

## 0.23.0.3

- Hotfix: hardens FreshAirIQ against Home Assistant's un-awaited custom-resource cold-load race.
- Registers the tiny versioned bootstrap via the global frontend loader before/alongside the storage-mode Lovelace resource.
- Keeps the same exact ES-module URL on both paths so browser module evaluation remains deduplicated.
- No recommendation, learning, room, forecast, settings, or dashboard-layout logic changed.

## 0.23.0.2
- Unified resident/profile/device settings into one dashboard configuration path without duplicating people and presence fields.
- Added/retained per-window and per-door reference temperature/humidity pairs and clarified fallback/reference-air behavior.
- Reassesses deliberate multi-room ventilation as floor ventilation and prevents stale single-room close wording.
- Hardened post-ventilation re-arming, removed user-facing raw decision scores, and expanded IQ-Aktiv learning status.
- Added conservative low-cadence battery-sensor learning while keeping objective forecast validation strict.
- Canonical room sorting now propagates through coordinator payload, settings API and dashboard views.
- Mitigates Home Assistant custom-resource cold-load Configuration Error races by registering public card/editor/strategy elements immediately and using exactly one frontend resource path.

# 0.23.0.1

- Korrekturen für Referenzluft je Öffnung, Etagenlüftung, Lernmessungen, Wiederholungsempfehlungen, IQ-Aktiv-Anzeige und globale Raumreihenfolge.

# 0.23.0.0

- Learning 3.0: Shadow-Modelle, evidenzbasierte Promotion und automatischer Rollback für die Feuchte-Prognosekalibrierung.

## 0.22.1.0

### Fault Injection & Behavioural Hardening
- Reject non-finite sensor and weather values at runtime boundaries.
- Guard forecast interpolation against malformed/non-finite cached provider rows.
- Reject implausible future sensor timestamps from learning/validation.
- Harden persisted active ventilation sessions against corrupt runtime values.
- Add behavioural fault-injection regression coverage for restart and sensor failure scenarios.

## 0.22.0.0

- Robustness Foundation: Coordinator-Fehler werden kontrolliert als `UpdateFailed` behandelt, ohne letzte gültige Daten zu verwerfen.
- Runtime-Robustness-Monitor ergänzt Update-/Fehlerzähler, Event-Coalescing, Listener- und Wetter-Fetch-Status ohne personenbezogene Messwerte.
- Persistierte adaptive Kernwerte werden gegen `NaN`, `inf`, falsche Datentypen und physikalisch unmögliche Werte gehärtet.
- Einzelne beschädigte Raumkonfigurationen werden isoliert, statt die gesamte Hausberechnung zu Fall zu bringen.
- Numerische Optionen erhalten eine defensive zweite Validierung für beschädigte oder hand-editierte Storage-Werte.
- Runtime-Daten nutzen bevorzugt `ConfigEntry.runtime_data`; `hass.data` bleibt als Kompatibilitätsalias erhalten.
- Teilweise fehlgeschlagenes Platform-Setup räumt Listener und Runtime-Daten sauber auf.
- Lüftungsphysik, Forecast-Gewichtung, Reifestufen, Empfehlungen und Sicherheitsgrenzen bleiben unverändert.

## 0.21.0.3

- Hotfix: zuverlässige FreshAirIQ-Kartenregistrierung auf frischen Home-Assistant-Installationen und neuen Endgeräten.
- Doppelte Absicherung über globale Frontend-Einbindung plus Lovelace-Storage-Ressource.
- Sichere Lazy-Load-Behandlung und versionsbasierte Aktualisierung vorhandener Ressourcen.
- Keine Änderungen an Berechnungs- oder Lernlogik.

## 0.21.0.2
- Hotfix: echte Sensorwerte bleiben auch bei „Nur anzeigen“ sichtbar, ohne in Berechnungen oder Lernen einzufließen.
- Raumdetails unterscheiden klar zwischen berechneten Räumen und reinen Monitoring-/Strukturräumen.
- Grundlagen-Icon auf kompatibles `mdi:home-outline` umgestellt.
- Bewohnerprofile als besonderes persönliches FreshAirIQ-Profil prominent hervorgehoben.

## 0.21.0.1

- Stability & Performance Hotfix: robuste Struktur-Räume, Wetter-Fallback/Retry, Event-Coalescing, reduzierte Persistenz-I/O, effizientere Diagnostik und zusätzliche iOS/WebView-CSS-Kompatibilität.
- Keine fachliche Prognose-, Lern-, Entscheidungs- oder Sicherheitslogik verändert.

## 0.20.4.4

- Bewohnerprofile erweitert: Räume können einzelnen Erwachsenen und Kindern zugeordnet werden.
- Pro Bewohner kann optional ein eigenes Temperaturempfinden hinterlegt werden.
- Personal Context Engine nutzt Raumzuordnungen ausschließlich für nachvollziehbare, persönliche Formulierungen; technische Entscheidung, Räume, Dauer, Prognose und Sicherheitsgrenzen bleiben unverändert.
- Kinder werden weiterhin nie direkt zu einer Handlung aufgefordert; ihre Raumzuordnung dient nur als Haushaltskontext.
- Datenschutz-Härtung der Diagnostik: personalisierte Namen und Freitexte werden aus exportierten Entscheidungsdaten entfernt.
- Dashboard erhält einen strukturierten Bewohnerprofil-Editor mit Raum-Mehrfachauswahl und Komfortprofil.

## 0.20.4.3

- Bewohnernamen können optional Erwachsenen und Kindern zugeordnet werden; die Reihenfolge folgt den konfigurierten Person-/Tracker-Entitäten.
- Die Personal Context Engine adressiert eine erwachsene Person nur dann namentlich, wenn sie als einzige erwachsene Person eindeutig zuhause erkannt wird. Bei ungetrackten Mitbewohnern wird bewusst nicht geraten.
- Kindernamen bleiben Kontextdaten und werden nicht für direkte Handlungsaufforderungen verwendet.
- Persönliche Ansprache wird sparsam vor allem bei konkreten Lüftungsstarts genutzt; Physik, Dauer, Räume, Sicherheitsgrenzen und Prognosen bleiben unverändert.
- Bewohnernamen bleiben lokal in der ConfigEntry-Konfiguration und werden nicht in die FreshAirIQ-Diagnostik exportiert.

## 0.20.4.2

- Language Confidence Layer v1: Empfehlungen passen ihre sprachliche Sicherheit an den tatsächlichen Lernfortschritt an.
- Modellreife und Situationssicherheit werden getrennt bewertet; ein gut gelerntes Modell bleibt bei ungewöhnlichen oder unsicheren Messsituationen bewusst vorsichtig.
- Die Schicht ist rein präsentativ und verändert weder Aktion, Räume, Dauer, Prognosewerte noch Sicherheitsgrenzen.
- Empfehlungen zeigen einen kompakten Lernstand mit Reife und Situationssicherheit in der Begründung.

## 0.20.4.1
- Die Detail-Kachel „Lernkomponenten“ zeigt jetzt vollständig alle aktuell adaptiven Lernmodelle mit eigenem Fortschritt.
- Neu sichtbar: Live-Prognosemodell (laufende Feuchte-/Temperaturkorrektur) und Persönlicher Kontext (Umsetzungs- und Lüftungsgewohnheiten).
- Jede Lernkomponente zeigt weiterhin Proben, Zielwert, Reifegrad, Status und eine verständliche Detailbeschreibung.
- Keine Prognose-, Entscheidungs- oder Lernlogik wurde verändert; ergänzt wurde ausschließlich die vollständige Transparenz der bereits vorhandenen Lernmodelle.

## 0.20.4.0
- UI: Die Kachel „BEI LÜFTUNG · <Horizont> MIN“ wird vor Lüftungsbeginn nicht mehr angezeigt.
- UI: Die IQ-Aktiv-Leiste zeigt den Prognosehorizont nur noch während einer aktiven Lüftung.
- Die interne Prognoseberechnung und die Live-Prognose während einer aktiven Lüftung bleiben unverändert.

## 0.20.3.7
- Performance-Hotfix: nicht-strukturelle Konfigurationsänderungen werden live angewendet, ohne den kompletten Config Entry neu zu laden.
- Prognosezeitraum/Betriebsmodus veröffentlichen ihre neue Auswahl sofort; die vollständige Neuberechnung läuft im Hintergrund.
- Außen-/Anwesenheitsquellen bauen bei Bedarf nur die Runtime-Listener neu auf.
- Vollständige Reloads bleiben auf strukturelle Raumänderungen begrenzt.

## 0.20.3.5

- Added Forecast Quality & Model Reliability v1 with separate magnitude accuracy, direction accuracy, calibration gap, evidence maturity and a guarded composite reliability score.
- Added room-level reliability summaries without changing live forecast physics or learning coefficients.
- Added a component-level learning-status model covering room physics, forecast feedback, routines, user strategy, night model, house strategy, validation and post-close stabilization.
- Added a new Learning Components card to the Details window, styled to match the existing FreshAirIQ dashboard and showing maturity, sample depth, status and component-specific context.
- Diagnostics/status transport now includes the component learning model and Backtest Engine v2 reliability output; diagnostics schema raised to 8.

## 0.20.3.4
- Added post-close stabilization tracking to measure hygroscopic moisture rebound for 10 minutes after ventilation.
- Stabilization observations are diagnostic-only and cannot yet alter forecast or learning coefficients.
- Added contamination/reopen/frame-quality guards and diagnostics schema 7.

## 0.20.3.3

- Measurement Frames v1: FreshAirIQ now records the report age and temporal skew of room temperature, relative humidity and reference-air inputs.
- Frames are classified as excellent (<=30 s), acceptable (<=90 s), uncertain (<=180 s) or stale, with sensor age included in the decision.
- Uncertain/stale frames remain usable for live display/forecasting when numeric data is valid, but are excluded from adaptive learning and forecast validation.
- Frozen start forecasts, live forecast timeline points and completed-session diagnostics now carry their measurement-frame quality.
- Diagnostics schema raised to 6 with frame age/skew fields for room-level and learning analysis.
- No forecast physics or learned coefficients were retuned in this release.

## 0.20.3.2
- Added Backtest Engine v1 on top of immutable Validation Engine forecast snapshots.
- Added model-quality breakdowns by forecast horizon, confidence, room and FreshAirIQ version.
- Added timeline replay curves showing how start and live forecasts converge toward measured outcomes.
- Added confidence calibration, P90 moisture error, largest-outlier diagnostics and guarded version-to-version comparisons.
- Backtesting remains read-only and cannot modify learning coefficients or live recommendations.
- Diagnostics schema raised to v5 and now includes backtest results.

## 0.20.3.0
- Added Validation Engine v1 with persistent 30-day objective forecast scoring.
- Validation only compares frozen start forecasts against observations with the same time basis.
- Added moisture MAE/RMSE/bias, direction accuracy, temperature MAE, close-time MAE and cost MAE, including room-level summaries.
- Validation remains isolated from adaptive learning and does not alter forecast coefficients.
- Diagnostics schema raised to v4 and now exports validation status.

## 0.20.2.6

- Hotfix: belastbarer Startprognose-vs.-Endmessung-Vergleich mit identischer Zeitbasis; inkonsistente Haus-5-Minuten-Anzeige korrigiert.

## 0.20.2.4

- Hotfix: geschlossene Räume können während einer laufenden Hauslüftung konservativ als „PASSIV MITGELÜFTET“ erkannt werden, wenn ihr eigener Feuchtesensor eine plausible Bewegung zur Lüftungsreferenz zeigt.
- Passive Feuchteänderungen werden mit ≈ und eigener Sicherheit als Schätzung gekennzeichnet und bewusst nicht zur Haus-Live-Bilanz addiert, um Doppelzählung zu vermeiden.
- Aktive, passive und geschlossene Räume sind in der Live-Feuchtebilanz optisch klar getrennt.

## 0.20.2.3

- Hotfix: Prognose-Sicherheit wird jetzt durch echte Raum-Lernreife und Outcome-Feedback begrenzt.
- Hotfix: prognostizierter Schließzeitpunkt respektiert die konfigurierte Maximaldauer minutengenau statt erst am nächsten 5-Minuten-Schritt.
- Erklärung der Prognose trennt physikalische Feuchte-/Temperaturprognose von Heizkostenmodell.
- Release-Paket wird ohne Python-/Pytest-Caches erstellt.

## 0.20.2.2
- Hotfix: Prognose zeigt den erwarteten effizienten Schließzeitpunkt innerhalb längerer Prognosefenster; keine Änderung an der autoritativen 5-Minuten-Echtzeit-Schließlogik.

## 0.20.2.1
- Hotfix: user-selected forecasts above 5 minutes now use a rolling 5-minute room-state simulation.
- Future outdoor temperature/absolute humidity from the configured weather entity is applied step-by-step when available.
- The established internal 5-minute control path remains unchanged.

## 0.20.2.0

- Adaptive Feuchtequellen, Cooldown, Nachtmodell-Plausibilität, Hauslüftungsmodus, Systemcheck und UI-Optimierungen.

# 0.20.1.5

- Hotfix: Details-Kopfzeile und scrollender Inhalt sind technisch getrennt. Nur der neue `.dialog-scroll`-Bereich scrollt; Inhalte können nicht mehr hinter/über die Kopfzeile laufen.
- Laufende Kurzzeitprognose nutzt nach genügend echten Sensormessungen zusätzlich den jüngsten gemessenen Feuchteabbau. Bei langen, real stagnierenden Lüftungen wird die theoretische Luftaustauschprognose dadurch stark zurückgenommen.
- Die 5-Minuten-Live-Coach-Prognose verwendet dieselbe vorsichtige Messwertkorrektur, sodass stagnierende Lüftungen nicht unnötig verlängert werden.
- IQ-Zeit zeigt nach Überschreiten der Zieldauer die tatsächlichen Minuten „über Ziel“ statt dauerhaft `+0 min`.
- Ergebnis-IQ erklärt jetzt, ob eine Prognoseabweichung regulär, vorsichtig oder nur minimal ins Lernmodell übernommen wurde. Große Ausreißer verändern das Modell nur minimal und müssen sich durch weitere Lüftungen bestätigen.
- Keine Änderung an Sensorzuordnung, Raumkonfiguration oder Sicherheitsgrenzen.

# 0.20.1.4

- Hotfix: Das große Details-Fenster scrollt jetzt in einem eigenen gekapselten Container; die feste Kopfzeile bleibt oben und Inhalte können nicht mehr über die Kopfzeile hinauslaufen.
- Lüftungsprognose transparenter: Die für Entscheidungen weiterhin sicher am Feuchteziel begrenzte Wirkung bleibt erhalten, zusätzlich wird bei Zielbegrenzung die tatsächlich horizonabhängige physische Luftaustauschwirkung ausgewiesen.
- Plattformkompatibilität des Frontends verbessert, insbesondere für ältere iPad-/WebView-Engines: Objekt-Spreads aus dem Laufzeitpfad entfernt, DOM-Collections kompatibel behandelt und Live-Patching von browserabhängigen DOM-Klassen entkoppelt.
- Keine Änderung an Sicherheits-, Lern- oder Lüftungsentscheidungslogik.

# 0.20.1.2

- Hotfix: Live-Werte in allen geöffneten Dashboard-Fenstern ohne vollständigen DOM-Neuaufbau.
- Scrollcontainer und Navigation bleiben während Live-Updates stabil; fokussierte Formulareingaben werden geschützt.

# 0.20.1.1

- Hotfix: Das große Details-Fenster verwendet jetzt dieselbe stabile Snapshot-Scrollstrategie wie die übrigen langen Detailfenster.
- Home-Assistant-State-Updates ersetzen den Details-DOM während des geöffneten Fensters nicht mehr; dadurch bleibt die Scrollposition auch in iOS-/Android-WebViews stabil.
- Interaktive Unterfenster (Betriebsprofil, Prognosezeitraum, Gäste) bleiben weiterhin live aktualisierbar.
- Keine Änderungen an Layout, Berechnungslogik, Datenmodell oder Funktionsumfang.

# 0.20.1.0

- Performance-Release ohne Funktions- oder Layoutänderungen.
- Dashboard rendert nicht mehr bei fremden Home-Assistant-State-Updates, sondern nur bei für FreshAirIQ relevanten Zustandsänderungen.
- Mehrere unmittelbar aufeinanderfolgende relevante Updates werden pro Browser-Frame zusammengefasst.
- Status-, Raum- und Steuerelement-Entitäten werden zwischengespeichert, statt bei jedem Render alle Home-Assistant-States erneut vollständig zu durchsuchen.
- Raum-Payload-Merge arbeitet nach der ersten Erkennung nur noch auf den FreshAirIQ-Raumentitäten.
- Prognosezeitraum und Betriebsprofil reagieren optimistisch sofort in der Oberfläche und synchronisieren anschließend mit Home Assistant.
- Bestehende Scroll-Snapshot-, Overlay-, Navigations- und Berechnungslogik bleibt unverändert.

# 0.20.0.2

- Hotfix: Detailfenster-Kopfzeile bleibt am tatsächlichen oberen Fensterrand fixiert.
- Entfernt die redundante Prognosezeitraum-Schnelleinstellung aus dem Details-Fenster.
- Letzte-Lüftung-Detailansicht zeigt keine irreführende weitere „Details“-Aktion mehr; die 5-Minuten-Ergebniskarte bleibt weiterhin öffnbar.
- Einzelraum-Detailansicht auf kleinen Displays verdichtet (zweispaltige Kennzahlen statt langer einspaltiger Liste).

# 0.20.0.1

- Hotfix: Querlüftung wird während jeder laufenden Raumsitzung zeitlich erfasst statt erst beim Schließen aus dem aktuellen Kontaktzustand abgeleitet. Teilweise Querlüftung fließt zeitgewichtet in Luftaustausch, Energie und Kosten ein.
- Hotfix: Hausweites Strategielernen wertet eine Mehrraum-Lüftung erst nach dem Schließen des letzten beteiligten Fensters als einen vollständigen Hausdurchlauf aus.
- Hotfix: Die Haus-Lüftungsdauer beginnt am ersten erkannten physischen Öffnungszeitpunkt und endet am tatsächlichen letzten Schließzeitpunkt; die 3-Sekunden-Schließbestätigung verlängert das Ergebnis nicht künstlich.
- Hotfix: Widersprüchliche Feuchte-, Differenz-, Dauer-, Schimmel- und CO₂-Grenzwerte werden in Geräte & Dienste und im Dashboard-Einstellungszentrum abgewiesen; ältere widersprüchliche Konfigurationen werden beim Laden sicher geordnet.
- Hotfix: Neu ausgewählte Fenster-/Türkontakte zeigen Ausrichtung und Öffnungsverzögerung im Dashboard sofort ohne Speichern/Neuöffnen.
- Englische Übersetzung vollständig bereinigt, Platzhalter zwischen Basis/Deutsch/Englisch vereinheitlicht und README auf den aktuellen Release-Stand gebracht.

# 0.20.0.0

- Neues FreshAirIQ-Einstellungszentrum direkt im Dashboard über ein Zahnrad im Details-Kopf.
- Dashboard-Einstellungen verwenden dieselben Config-Entry-Daten und Optionen wie „Geräte & Dienste“; kein zweiter Konfigurationsspeicher.
- Vollständige, thematisch gruppierte Konfiguration für Außenluft, Gebäude/Anwesenheit, Bereiche, Räume/Sensoren, Betriebsprofil, Prognose, Pollen/Wind, Querlüftung, Lüftungsmodell, Energie/Kosten, Benachrichtigungen, Statistik und Wartung.
- Deutsche Erklärungen, Standardwerte und Beispiele für komplexe Eingaben ergänzt.
- Fehlenden Status-Export für `ventilation_threshold_mode`, `presence_explanation`, `pets_in_household` und `house_strategy_samples` korrigiert.
- Deutsche Übersetzungsschlüssel vervollständigt.

# 0.19.4.0

- Dashboard-Karteneditor auf Informationspräferenzen umgestellt: Nutzer wählen Themen, FreshAirIQ entscheidet weiterhin situationsabhängig, wann sie eingeblendet werden.
- Präferenzen für Feuchte/Wasser, Temperatur, Lüftungszeit, Kurzzeitprognose, Nacht, Schimmel, Energie/Kosten, Pollen und Querlüftung.
- Darstellungsoptionen für Branding, Betriebsmodus-Badge und IQ-Aktiv/Analyseleiste; die Karte kann dadurch deutlich kompakter werden.
- Sicherheitsrelevante Hauptentscheidung und Begründungen bleiben unabhängig von Anzeigepräferenzen sichtbar.
- Alte Kartenoptionen werden automatisch auf die neuen Präferenzen übernommen; bestehende Dashboard-Konfigurationen bleiben kompatibel.
- Die 5-Minuten-Ergebnisansicht respektiert die Anzeigepräferenzen, während die bewusst geöffnete Detailauswertung vollständig bleibt.

# 0.19.3.1

- Hotfix: kompakte „Letzte Lüftung“-Kachel im Details-Fenster; vollständige Auswertung erst nach Antippen.
- Hotfix: 3-Sekunden-Schließbestätigung für aktive Lüftungssitzungen, inklusive Wiederöffnen ohne Sitzungsabbruch.

# 0.19.3.0

- Verständliche IQ-Erklärung: „Hausmittel“ durch „bisheriger Lüftungsdurchschnitt“ ersetzt.
- Neue zusammenhängende Haus-Lüftungssitzung: Ergebnisse werden vom ersten aktiven Lüftungsfenster bis zum Schließen des letzten Fensters gruppiert.
- Nach Abschluss wird das vollständige Lüftungsergebnis fünf Minuten lang prominent auf dem Dashboard angezeigt und danach automatisch wieder durch die normale IQ-Darstellung ersetzt.
- „Letzte Lüftung“ erhält einen dauerhaften, detaillierten Platz im Details-Fenster inklusive Raumaufteilung, Feuchtebilanz, Dauer, Temperatur, Heizkosten/Energie und Prognosevergleich.
- Letztes Lüftungsergebnis wird jetzt explizit über den Statussensor an das Dashboard transportiert.

# 0.19.2.1

- Hotfix: Zurück- und Schließen-Navigation bleibt in allen Dashboard-Detailfenstern beim Scrollen fest sichtbar.
- Einheitliche Position der Navigationsbuttons; Top-Level-Zurück führt zum Dashboard, verschachteltes Zurück zum vorherigen Fenster.
- Keine Änderung an Klima-, Prognose-, Lern- oder Empfehlungslogik.

# 0.19.2.0

- Interaktives IQ-Dashboard mit klickbaren Informationskacheln und erklärenden Detailansichten.
- Live-Feuchtebilanz und Schimmelrisiko jetzt raumweise drill-down-fähig.
- Einheitliche, iOS-stabile Overlay-/Scroll-Logik mit Navigationsverlauf und größeren Safe-Area-Bedienelementen.
- Raumdetails zur erklärenden Raum-Intelligenz-Ansicht erweitert.

# 0.19.1.1

- Hotfix: Schließempfehlung nicht mehr allein durch Ziel-RH/Schließdifferenz; relevanter kurzfristiger Feuchteertrag hält die Lüftung offen.
- Hotfix: kombinierter 5-Minuten-Restnutzen offener Räume verhindert verfrühte Haus-Schließempfehlungen; Maximaldauer und klar schlechte thermische Effizienz bleiben harte Schließgründe.
- Hotfix: „Jetzt schließen“ setzt die IQ-Restzeit konsistent auf 0 min.

# 0.19.1.0

- Einstellungen neu strukturiert: Zuhause & Räume, Lüftung & Empfehlungen, Benachrichtigungen & Energie, Daten & Lernen sowie Wartung.
- Alle deutschen Einstellungsseiten vollständig beschriftet und ausführlicher erklärt; dokumentierte Standardwerte stehen direkt an den Feldern bzw. in den Beschreibungen.
- Querlüftung in eine eigene, verständlich erklärte Seite ausgelagert, inklusive konkreter Eingabebeispiele und Anzeige der verfügbaren Raumschlüssel.
- Explizite „← Zurück“-Navigation in allen Einstellungsmenüs ergänzt. Home-Assistant-Formulare selbst unterstützen derzeit keinen integrationsseitig definierbaren nativen Zurück-Pfeil in der Kopfzeile.
- Bestätigte Einstellungsseiten werden sofort in Config-Entry/Options gespeichert und FreshAirIQ wird bei Änderungen neu geladen; „Fertig“ schließt nur noch den Dialog.
- Raum-Subentry-Änderungen werden nach jeder bestätigten Unterseite sofort gespeichert.
- Feuchtequellen (Dusche, Badewanne, Sauna) vollständig in deutschen Raum-Einstellungen dokumentiert.
- Erweiterte Modellparameter in verständliche Abschnitte gegliedert; keine Berechnungslogik oder Empfehlungsschwelle wurde inhaltlich verändert.

# 0.19.0.0

- Adaptive Feuchtequellen-Erkennung für Dusche, Badewanne und Sauna; Recommendation Engine trennt interne Feuchteproduktion von Lüftungswirkung.

## 0.18.2.4
- Hotfix: critical CO₂ is now an actionable ventilation priority; warn vs. critical semantics are consistent across room/coordinator/live-coach logic.
- Hotfix: minute-precise night-end calculation and consistent disabled night window when start equals end.
- Added regression coverage for CO₂/pollen priority and night-time edge cases.

## 0.18.2.3
- Hotfix: diagnostic learning keys, room-history fallback, stale status selection and safe dashboard control binding.


## 0.18.2.2
- Hotfix: preserve signed ventilation outcomes across statistics and learning.
- Hotfix: treat unavailable CO₂ as unavailable instead of 0 ppm across all decision layers.
- Hotfix: room statistics follow the configured 1–30 day period.
- Reduce duplicated dashboard state-history payload and cap diagnostic export memory use.

## 0.18.2.0
- Diagnose-Recorder v2: 30 Tage, Testakte, Datenqualität, Lüftungsereignisse, Empfehlungsbefolgung und erweiterter Modellkontext.

## 0.18.1.0
- Diagnose-/Test-Recorder mit anonymisiertem 14-Tage-Rolling-Log und Dashboard-Export ergänzt.
- Keine Änderung an Entscheidungs-, Prognose- oder Lernlogik.

## 0.18.0.4
- Hotfix: frei einstellbarer Prognosezeitraum wird nun in Recommendation Engine, Raum-Benachrichtigungen und Dashboard-Fallbacks konsistent verwendet; interne 5-Minuten-Schließchecks sind explizit als solche gekennzeichnet.
- Nachtlüftung simuliert nur noch konkret ausgewählte Räume mit konfigurierten Lüftungskontakten und nennt diese Räume in Empfehlung und Decision Brain.
- Regenphasen werden zeitlich ausgewertet; Vorlüften wird nur empfohlen, wenn vor dem prognostizierten Regen ein ausreichend trockenes und langes Zeitfenster verbleibt.
- Nachtprognose unterscheidet aktuellen Zustand, geschlossene Fenster und Wirkung der empfohlenen Strategie; Dashboard und Nachtbenachrichtigung zeigen keine vermischten Szenarien mehr.
- Nachtbeginn/-ende werden nun minutengenau verarbeitet (z. B. 22:30 bis 06:45).
- Geräte-, Status- und Frontend-Version sowie Cache-Buster auf 0.18.0.4 vereinheitlicht.
- 56 automatisierte Tests bestanden.

## 0.18.0.3
- Hotfix: Nachtprognose und Nachtstrategie auf identische Wetter-/Zeitbasis vereinheitlicht.
- Kontrollierte Nachtlüftung bewertet Feuchtenutzen, prognostizierte Raumabkühlung und Wiederaufheizbedarf gemeinsam.
- Neue Zwischenstrategie: vor dem Schlafengehen stoßlüften statt Fenster bei thermisch ungünstiger Nacht dauerhaft offen zu lassen.
- `pre_ventilate` vollständig in Unified Decision Brain und Dashboard integriert.
- 53 automatisierte Tests bestanden.

## 0.18.0.2
- Neue intelligente Nachtstrategie ab drei Stunden vor Nachtbeginn und während der Nacht.
- Wetterprognose, absolute Außenfeuchte, Temperatur, Niederschlag und aktuelle Fensterzustände werden gemeinsam bewertet.
- Nachtstrategie erscheint situationsabhängig als Hauptentscheidung oder Kontext; unmittelbare Sicherheits-/Lüftungsentscheidungen behalten Vorrang.
- Nachtbenachrichtigung nutzt dieselbe kanonische Strategie.
- Status-Entity exportiert Nachtstrategie und Wetterverfügbarkeit an das Dashboard.

## 0.18.0.1
- Hotfix: Frontend-Modul-URL auf `freshairiq-card.js?v=0.18.0.1` aktualisiert, damit Home Assistant/iOS die neue Karte sicher neu lädt.

## 0.18.0.0
- Intelligent Home Climate Dashboard: zentrale KI-Entscheidung mit kontextbezogenen Live-Werten und explizitem Prognosezeitraum.
- Prognosezeitraum in Integrationseinstellungen und Detailansicht synchron steuerbar.
- Kompakte Hauptnavigation; separate Haupt-Metriksektion entfernt.
- IQ-Aktivitätsanzeige aus realen Systemzuständen und Bewertungsdaten.

## 0.17.0.8
- Pipeline-Konsistenz-Hotfix: finale Konsolidierung vor Decision Brain/UI-Texten.
- Verhindert widersprüchliche Top-Level- und Dashboard-Schließempfehlungen.

## 0.17.0.7
- Hotfix: Dynamische Restdauer einer laufenden Lüftung darf unter die Mindestlüftungsdauer sinken.
- Neue Lüftungen behalten weiterhin die konfigurierte Mindestdauer; `close` bleibt 0,0 min.

## 0.17.0.6
- Hotfix: finale Schließentscheidung bleibt eine unmittelbare Aktion (`duration_min = 0`) und wird nicht mehr durch `min_duration_min` verlängert.
- Regressionstests für Close/Continue-Dauer ergänzt.

## 0.17.0.5

- Hotfix: Schließfreigabe ist jetzt auch für Live Coach und finale Konsolidierung verbindlich.
- Sensorberichtszählung nutzt `last_reported` mit `last_updated`-Fallback.
- Regressionstests für 0/2, 1/2, 2/2, <15 min und >=15 min aktualisiert/ergänzt.

## 0.16.0.0 — Intelligence Consolidation / Release Candidate

- Added a final recommendation consolidation layer after all intelligence engines.
- Running ventilation and close states are authoritative over future planning/prediction layers.
- Invalid/stale room references and non-finite numeric recommendation values are normalised before UI/state output.
- Recommendation duration is bounded by configured min/max at the final output boundary.
- Hardened persisted learning migration against malformed nested dictionaries.
- Manual learning reset now also clears house-wide strategy learning and stale active recommendation episodes.
- No new major intelligence feature; this release focuses on consistency, migration safety and release readiness.


## 0.9.9.0
- Phase 5: adaptive user-strategy learning for recommendation adherence and physical success.
- Decision Engine v4 uses mature strategy data only as a bounded tie-breaker below health-critical pressure.
- Compact Strategy-IQ diagnostics added without enlarging the main dashboard.

## 0.9.8.0
- Routine Intelligence: zeitabhängiges Feuchte- und Empfehlungsbefolgungslernen.
- Decision Engine v3 berücksichtigt gelernte Tagesmuster in Warteoptionen.
- Nachtprognose kann reife Routinen konservativ einblenden.

## 0.9.7.0
- Future weather boundaries for Decision Engine v2.
- Closed-loop prediction-vs-reality learning per room.
- Intelligence Engine v3 exposes future-weather and outcome-feedback context.

## 0.9.6.0
- Decision & Simulation Engine: bewertet mehrere Handlungsoptionen und wählt eine priorisierte Hauptempfehlung.
- Bewohnerlernen personalisiert die Lüftungsdauer konservativ.
- Simulationsmatrix enthält Nutzen, Temperatur, Kosten, Confidence und transparente Annahmen.
- Bestehende v0.9.5.0 Berechnungslogik bleibt unverändert als Basis erhalten.

## 0.9.5.0
- Added the central FreshAirIQ Intelligence Layer (`iq_state`) with explainable status, activities and combined confidence.
- Added persistent behavioural learning for recommendation following and actual ventilation duration.
- Preserved all existing room, forecast, learning and recommendation calculations as the stable physics layer.

## 0.9.4.10
- Raumkarten-Layout an die Referenzansicht angepasst, inklusive dreispaltiger Statuszeile auf Mobilgeräten und ausgeschriebener Fensterausrichtung.

## 0.9.4.9
- Raumkacheln optisch an die gewünschte Referenz angepasst: Feuchtemenge oben rechts, darunter drei gleichwertige Bereiche für Raumklima, Schimmelrisiko und Lernstatus.
- Schimmelrisiko zeigt die berechnete Oberflächen-RH als Hauptwert und die Risikostufe darunter.
- Fensterausrichtungen werden ausgeschrieben (z. B. „Ost“ statt „O“, „Nordost“ statt „NO“).
- Raumübersicht nutzt für die neue Kachelbreite eine einspaltige Darstellung; Berechnungs-, Lern-, Forecast- und Recommendation-Logik unverändert.

## 0.9.4.8
- Raumübersicht neu fokussiert: Raumklima, gesamte Feuchtemenge in ml, Schimmelrisiko, Lernstatus und konfigurierte Raumeigenschaften.
- Aus Raumkacheln entfernt: Aktionsstatus (z. B. Warten/Lüften), Entfernungspotenzial, Live-Bilanz, 5-Minuten-Prognose, Empfehlungsbegründungen und letzte Messung.
- Letzte Messung inklusive Plausibilitätsstatus sowie letzte Lernmessung/Diagnose werden in der detaillierten Raumansicht angezeigt.
- Keine Änderungen an Berechnungs-, Lern-, Forecast- oder Recommendation-Engine.

## 0.9.4.7
- Hotfix: realistische entfern-/eintragbare Feuchte wieder aus absoluter Feuchtedifferenz × Raumvolumen × gelerntem Luftaustausch berechnet.
- Explizites Außenluft-Feuchteveto mit möglichem Feuchteeintrag.
- Live-Lüftungsbilanz unverändert.

# 0.9.4.6
- Hotfix: Vereinheitlichte Feuchteprognose für 5–120 Minuten; Recommendation Engine und Prognosekachel verwenden dieselbe Forecast Engine.
- Hotfix: Benutzeranzeige „Weitere X Min“ zeigt den Lüftungseffekt selbst; interne Feuchtequellen bleiben als separater Netto-Diagnosewert erhalten.
- Hotfix: „Entfernbar“ entspricht jetzt exakt der Summe der angezeigten Raum-Potenziale; die Empfehlungsschwelle nutzt weiterhin nur tatsächlich lüftungsrelevante Kandidaten.
- Live-Feuchtebilanz während laufender Lüftungen unverändert.

# 0.9.4.5

- Hotfix: ausstehenden Deferred-Render beim Eintritt in die Raumansicht sicher abbrechen.
- Hotfix: Haus-Empfehlung erst nach erfolgreicher/absichtlich unterdrückter Notification als verarbeitet markieren.
- Release-Bereinigung: `__pycache__` und `.pyc` entfernt.

# 0.9.4.4

- Hotfix: Raumübersicht und Raumdetail werden während HA-State-Updates nicht mehr neu gerendert; verhindert sporadisches Zurückspringen des iOS/WebView-Scrollcontainers auf 0.
- Keine Änderungen an Berechnungen, Empfehlungen oder UX-Struktur.


## 0.9.4.3 — Scroll hotfix
- Raumdetailansicht: verbleibendes sporadisches Hochspringen auf iOS/Home-Assistant-WebView behoben.
- Touch-/Momentum-Scroll bleibt im Raumdetail-Container; Scroll-Chaining/Rubber-Band an Ober- und Unterkante wird abgefangen.
- Keine Änderungen an Berechnungs-, Lern-, Prognose-, Empfehlungs- oder Raumlogik.
- Paketordner folgt wieder dem Schema `FreshAirIQ-v0.9.4.3`.

# 0.9.4.2

Hotfix based strictly on 0.9.4.1:

- preserve the room-detail subdialog scroll position across unavoidable card re-renders
- disable browser scroll anchoring in the room-detail scroll container to prevent sporadic iOS/WebView jumps to the top
- no calculation, recommendation, room-data, settings, or layout changes

# 0.9.4.1

Hotfix based strictly on 0.9.4:
- prevent the status sensor from failing on a missing house-level `temperature_history_14d` key
- preserve active ventilation sessions during Home Assistant startup until climate measurements are valid
- make dashboard headline metrics prefer the resolved status payload, avoiding stale/suffixed entity-ID mismatches
- avoid mutating Home Assistant state attributes in-place in the frontend
- make statistics reset also clear `water_daily` and `last_ventilation`
- start notification cooldown only after at least one notify service was actually called
- align device/frontend/integration version metadata to 0.9.4.1
- add the four missing forecast sensor translation keys

# 0.9.4

- Raumdetailansicht: Zurück-Pfeil oben links hinzugefügt.
- Der Zurück-Pfeil führt direkt zurück zur vollständigen Raumübersicht, ohne das Overlay zu schließen.
- Basis ist der stabile v0.9.3 Room-Detail-Scroll-Hotfix 5; keine Änderungen an Berechnungs-, Lern-, Prognose- oder Empfehlungslogik.

# 0.9.3

- Dashboard status-entity selection fixed for duplicate/stale entities.
- Expose `water_history_14d` on status sensor.
- No calculation-engine changes.

# 0.9.2

- Dashboard-Status-Erkennung repariert und Frontend-Cache-Busting korrigiert.
- Keine Änderungen an Berechnungs- oder Intelligenzlogik.

# 0.9.1
- Stability hotfix for room/level sorting, area assignment UI, room popup source selection and German Presence Intelligence UX.
- No rollback of v0.9.0 calculation/forecast/recommendation logic.

# 0.9.0

- Vollständige Requirements-Release gemäß Anforderungskatalog v3 (20 Punkte).
- Recommendation Engine v3, Stabilisierung/Wiederempfehlungslogik, zonenplausible Querlüftung, Presence-Sensorfusion/Haustiermodus, Hauswasser-Tagesstatistik und native Reorder-Listen.


## 0.8.6
- Optionale Zuordnung von Home-Assistant-`person`/`device_tracker`-Entitäten zu Erwachsenen und Kindern; Anwesenheitswechsel lösen sofort eine Neuberechnung aus.
- Bewohner ohne Handy bleiben unterstützt; optional folgen sie dem Haushalts-Anwesenheitssignal (praktisch für Kinder ohne eigenes Smartphone).
- Persistenter Gästemodus mit getrennten Zählern für übernachtende Erwachsene und Kinder; direkte +/- Bedienung im integrierten Dashboard.
- Kurzzeitprognose verwendet die aktuell erwartete Belegung statt immer die volle konfigurierte Bewohnerzahl.
- Nachtprognose auf ein belegungsabhängiges Hybridmodell erweitert: gelernte Nachtbasis, aktuelle Bewohner/Gäste, Live-Feuchtequellen, Außenfeuchte, offene Fenster, Wind/Orientierung, Querlüftung und gelernter Luftwechsel.
- Während der Nacht wird nur noch bis zum tatsächlichen Nachtende prognostiziert statt stets das komplette Nachtfenster anzusetzen.
- Nachtlernen wird auf die konfigurierte Haushaltsbelegung normalisiert, damit Nächte mit abwesenden Bewohnern das Langzeitmodell nicht verzerren.
- Neuer Nacht-IQ/Confidence-Wert sowie Wetter- und Trendbeitrag in Dashboard/Statusattributen.

## 0.8.5
- Intelligent, frei einstellbare 1–120-Minuten-Kurzzeitprognose für Feuchte, Temperatur und Wiederaufheizkosten.
- Hybridmodell aus physikalischem Luftaustausch und gelerntem Live-Residual (interne Feuchtequellen, Pufferung, thermische Raumreaktion).
- Absolute-Feuchte-Trendbeobachtung mit Glättung und Plausibilitätsgrenzen.
- Neuer `number`-Regler für den Prognosezeitraum und direkte Bedienung im Dashboard.
- Kumulative Lüftungs-Heizlast für längere Zeiträume; Legacy-5-Minuten-Felder bleiben kompatibel.

## 0.8.4 — Recommendation Engine v2
- Hauptkarte zeigt nur noch eine priorisierte intelligente Handlungsempfehlung statt einer Liste konkurrierender Raumaktionen.
- Neue Engine bewertet Raumrisiko, absolute Feuchtedifferenz, Entfeuchtungspotenzial, Wind/Orientierung, Temperaturverlust, Kosten und gelernte Raumwirkung gemeinsam.
- Gezielte Raumlüftung kann bei echtem Raumproblem weiterhin unterhalb der Hausschwelle ausgelöst werden.
- Ungeeignete Außenluft führt zu einer begründeten Warteempfehlung statt zu widersprüchlichen Raumkarten.
- Konfigurierte Querlüftungspaare werden bei sinnvoller Eignung bevorzugt.
- Persistente Feuchtedauer und 5-Minuten-RH-Trend ergänzen die Momentaufnahme.
- Haus-Benachrichtigungen verwenden dieselbe zentrale Empfehlung.
- Dehumidify-Profil zeigt nun den tatsächlich wirksamen reduzierten Δ-Feuchte-Grenzwert an.

## 0.8.3 — Raumbezogene Empfehlungen & lesbare Begründungen
- Raumprobleme werden unabhängig von der Haus-Lüftungsschwelle bewertet.
- Hohe Raum-RH, Schimmelrisiko und CO₂ werden als konkrete Auslöser in der Empfehlung genannt.
- Bei ungeeigneter Außen-/Referenzluft wird ausdrücklich erklärt, warum aktuell nicht gelüftet werden soll.
- Dashboard um einen eigenen, mehrzeiligen Empfehlungsbereich mit gut lesbaren raumbezogenen Gründen erweitert.
- Raumkarten und Lüftungsbenachrichtigungen verwenden dieselben erklärenden Gründe.

## 0.8.2 — Korrektur 5.0
- Sechs UX-/Logikkorrekturen: Sortierung, Schimmel-Popup, natives Overlay-Scrolling, getrennte Details/Räume, letzte Lüftung und konsistente Hausschwelle.

## 0.8.0 — Native room UX, restart continuity & profile intelligence

- Exposed every room as a native Home Assistant config subentry with room-local reconfiguration.
- Kept global settings on the parent FreshAirIQ entry; global room administration is limited to add/remove/order.
- Added user-defined floors/zones and expanded dwelling types (detached, semi-detached, mid/end terrace, apartment, maisonette, multi-family).
- Reworked room and live-moisture drill-downs as separate modal overlays.
- Removed repeated delayed scroll restoration and defer live DOM replacement while an iOS/HA touch scroll is active.
- Main dashboard mould risk now uses verbal levels instead of a percentage.
- Operating profile is clickable/explained and can be changed through a FreshAirIQ select entity.
- Dehumidify, Comfort and Summer Cooling now apply distinct decision priorities without changing psychrometric fundamentals.
- Preserved the original ventilation-session humidity baseline across Home Assistant restarts; persisted mL is retained as a startup fallback.
- `Close windows` now outranks generic `Ventilation running` at house level.
- Statistics reset clears house and room history/temperature series.
- Unified Home Assistant local-time handling for statistics windows and aligned house pollen veto semantics with room logic.
- Added real pytest execution to CI and expanded profile/restart unit coverage.

## 0.7.0 — Ten-point intelligence & UX update

- Weather-aware night forecast when windows are open; occupant prior retained.
- Unified priority-based recommendations with explicit reasons, wind/orientation and optional pollen veto.
- Visual dashboard card editor with visibility toggles.
- Full-surface touch scrolling in Details.
- Timestamped valid/invalid measurements and learning results with subtle status styling.
- Detailed room drill-down with room-specific 14-day statistics and charts.
- Live-balance restart continuity via persisted result + safe post-start rebase.
- Defaults shown in settings and one-click reset of all options to defaults.
- Per-contact window orientation moved into the room add/edit workflow.
- Schema/version metadata updated to 0.7.0 / config-entry version 7.

## 0.6.3 — Nine-point dashboard correction pass

- Show mould risk directly on the main card.
- Warn "Nicht lüften" and quantify expected moisture ingress when outside/reference air is wetter.
- Keep the idle card compact; temperature, ventilation time and 5-minute session forecast are only shown while airing.
- Colour-code mould risk in every room.
- Show the latest learning measurement in every room card.
- Add an overall learning-model status to Details.
- Translate the remaining "Keep windows closed" status to German in the bundled UI.
- Preserve Details scroll position when opening room information and disable scroll anchoring jumps.
- Harden signed moisture rendering so moisture ingress cannot make the dashboard card fail.
- Bound legacy model and pollen/wind option defaults before rendering Home Assistant forms.


## 0.6.2 — Restart, config-flow and details-scroll reliability
- Fixed live moisture balances carrying completed-session values into a new or restarted ventilation session.
- Live whole-house balance now sums active sessions only; every new session starts from a zero result baseline.
- Valid recent sessions survive a Home Assistant restart, while stale/invalid legacy baselines are safely re-based on plausible measurements.
- Prevented closed sessions from being finalized with startup placeholder sensor values, eliminating extreme moisture/temperature artifacts and protecting learning/statistics.
- Fixed `Pollen & wind`, `Model parameters` and heating detail forms on Home Assistant versions that reject `unit_of_measurement: null` in number selectors.
- Fixed config-entry migration for per-contact delays/orientations and bumped schema/version metadata.
- Reworked details-popup scroll persistence: scroll position is tracked continuously and restored after multiple browser layout frames on every live refresh.
- Updated frontend cache version, integration/device version metadata and repository documentation.

## 0.6.1 — Adaptive threshold correction
- Changed the untouched 0.6.0 10%-of-water default to the adaptive dwelling-size threshold.
- Added per-contact window orientation and simplified room sorting.
- Added first-pass protection against invalid restart baselines and expanded clickable dashboard explanations.
- Preserved learning data across updates and kept manual learning reset available.

## 0.6.0 — Adaptive house model & live intelligence
- Reworked the integrated dashboard: removed the old `CLIMATE INTELLIGENCE · V14.2.1` eyebrow and added an in-card details modal.
- Unified UI moisture semantics: green/minus means moisture removed; red/plus means moisture added.
- Added live next-five-minute moisture, temperature and reheating-cost context plus night forecast to the main tile.
- Added 10%-of-current-house-water as the default ventilation threshold, with fixed-mL compatibility mode.
- Added floor assignment, room sorting and calculation-exclusion / monitor-only rooms.
- Simplified room volume setup and added individual delays per contact sensor.
- Added property type and improved adult/child + night-time controls.
- Added pollen-aware ventilation veto and optional wind/window-orientation airflow correction.
- Expanded heating-cost configuration for heat pump, gas, oil, district heating and direct electric systems.
- Exposed learned room rates, samples and diagnoses; learning remains persistent and can be reset manually.
- Replaced the fixed 45-minute learning ceiling with a configurable maximum (default 120 minutes).
- Extended selectable statistics retention/view period to 30 days.
- Reworked operating-profile configuration so each profile exposes relevant parameters and explanations.
- Aligned full-session exchange forecasting with the exponential replacement model used by the supplied V14.2.1 YAML.

## 0.5.0 — Integrated dashboard
- Added bundled `custom:freshairiq-card`.
- Registers in Home Assistant's graphical Community card picker.
- Added FreshAirIQ Community dashboard strategy for Home Assistant 2026.5+.
- Frontend JavaScript and logo are served and loaded automatically by FreshAirIQ.
- No manual YAML, Browser Mod or `custom:button-card` is required for the integrated dashboard.
- Card discovers configured rooms dynamically.
- Compact view: current recommendation, removable/live moisture, temperature change, ventilation time and 5-minute forecast.
- Expanded view: rooms, learning, mould risk, night forecast, 14-day moisture statistics, temperature history and energy context.


## 0.4.3 — Immediate room/device reload
- Fixed rooms being saved and visible in `sensor.freshairiq_status` but not appearing as Home Assistant room devices/entities.
- Structural changes in `ConfigEntry.data` now explicitly schedule a FreshAirIQ reload.
- Add/edit/remove room and outdoor-source changes rebuild the sensor and binary-sensor platforms immediately.
- Options-only changes continue to use Home Assistant's `OptionsFlowWithReload`.
- Existing rooms already saved by v0.4.2 will appear after the first reload/restart with v0.4.3.


## 0.4.2 — Config menu translations
- Fixed six blank menu entries in the FreshAirIQ options flow.
- Added German and English labels for Operating profile, Home & occupants, Heating & energy costs, Notifications, Statistics & history and Reset learning data.
- Updated the configuration-menu description to reflect all v0.4 modules.
- Added static navigation validation for all top-level v0.4 menu steps.


## 0.4.1 — Home Assistant registry identifier compatibility
- Fixed FreshAirIQ failing during setup with `ValueError: too many values to unpack`.
- Device-registry identifier parsing no longer assumes exactly two tuple values.
- FreshAirIQ now reads only the domain and stable identifier value and ignores additional registry metadata.
- Deleted-room/orphan cleanup remains enabled.
- No learning, history, night-model or notification data is reset by this update.


## 0.4.0 — Climate intelligence
- Notification Center with room / whole-home / both scopes and selectable notify services.
- Continuation forecast in close notifications: moisture, temperature and estimated cost.
- Dehumidify, Comfort and Summer Cooling operating profiles.
- House/occupant profile with persistent adaptive night-moisture model.
- Heating-system and energy-price profile with physical exchanged-air heat-loss calculation.
- Persistent 14-day session and temperature statistics.
- Manual learning reset and statistics reset buttons; learning survives restarts.
- Dashboard updated with overnight forecast and 14-day analytics.


## 0.3.7 — Orphan device cleanup
- Fixed deleted rooms that survived as fully orphaned Home Assistant devices.
- Registry reconciliation now scans all registered devices by FreshAirIQ's stable room identifier instead of only devices still attached to the Config Entry.
- Removes disabled as well as enabled entity-registry entries before deleting the stale device.
- Existing orphaned room devices from 0.3.5/0.3.6 are cleaned automatically on the next FreshAirIQ setup/reload.


## 0.3.6 — Deleted-room registry cleanup
- Fixed deleted rooms remaining visible as unavailable devices.
- FreshAirIQ now reconciles configured rooms with Home Assistant's Device Registry on setup.
- Stale FreshAirIQ room entities are removed from the Entity Registry.
- The corresponding orphaned room device is removed afterwards.
- Existing ghost rooms from earlier releases are cleaned automatically on the next reload/restart.


## 0.3.5 — Room save fix
- Fixed room creation from **Configure → Manage rooms → Add room**.
- Saving a new room now immediately persists the Config Entry and reloads FreshAirIQ.
- Editing a room now persists immediately.
- Removing a room now persists immediately after confirmation.
- Outdoor-source and model-setting forms now also follow true Save semantics.
- The separate Finish action remains available but is no longer required after saving a form.


## 0.3.4 — Native HA branding & localization
- Added Home Assistant 2026.3+ local branding under `custom_components/freshairiq/brand/`.
- FreshAirIQ now supplies icon/logo plus dark and high-DPI variants directly to Home Assistant.
- Added translated device names.
- Added translated sensor and binary-sensor names.
- Added translated states for room action, mould risk and learning status.
- Replaced `FreshAirIQ monitored room` with neutral model `FreshAirIQ RM / FAIQ-RM1`.
- Updated software version to 0.3.4.


## 0.3.3 — Dashboard logo
- Replaced the generic MDI icon in the FreshAirIQ dashboard with the official FreshAirIQ logo asset.
- The main card and popup now load `/local/freshairiq/freshairiq-icon.png`.
- Kept the dashboard fully dynamic and room-independent.


## 0.3.2 — Live dashboard
- Added adaptive FreshAirIQ dashboard card with Browser Mod room popup.
- Dashboard reads rooms dynamically from the FreshAirIQ status entity.
- Added recommended ventilation duration and live remaining/overrun time.
- Added live temperature change since ventilation start.
- Added session elapsed time and room volume to room status data.
- Added a reduced dashboard icon asset under `www/freshairiq/`.


## 0.3.1 — Branding
- Added the approved official FreshAirIQ branding artwork.
- Added reduced 512/256/128 px icon assets using the house + airflow + leaf mark.
- Set developer/code owner to `rupascha`.
- Prepared repository branding assets for later Home Assistant brands submission.


## 0.3.0
- Renamed project and integration to **FreshAirIQ**.
- Developer metadata set to **rupascha**.
- Clean integration domain changed to `freshairiq`.
- Added one-click import from the previous `ventilation_assistant` config entry.
- Added migration of existing persistent learning data.
- Updated device branding, repository metadata, translations, examples and documentation.

## 0.2.0
- Changed integration type from helper to hub.
- Added central-device and per-room device registry grouping.
- Added full Configure menu.
- Added outdoor source editing after setup.
- Added room add/edit/remove flows.
- Added model-settings menu to the same Configure flow.
- Added explicit direct-vs-dimensions volume input mode.
- Added automatic migration to config-entry schema version 3.

## 0.1.2
- Added multiple ventilation contacts per room.
- Added ANY/ALL contact logic for multi-window and indirect ventilation paths.
- Added room volume calculation from length × width × height.

## 0.1.1
- Added local `weather.*` entity as an outdoor reference source.
- Dedicated local outdoor temperature/humidity sensors can override weather attributes.

## 0.1.0
- Initial Python port of the V14.2.1 calculation model.
- Config flow, coordinator, sensors, binary sensors and persistent learning store.
## 0.17.0.4
- Hotfix: Bei weniger als zwei neuen Feuchtesensor-Messungen bleibt die Schließsperre zunächst aktiv. Nach 15 Minuten darf FreshAirIQ ersatzweise modellbasiert entscheiden.
- Die Fallback-Entscheidung nutzt die bestehende physikalische/Lernlogik; bei direkter Außenreferenz wird zusätzlich die 15-Minuten-Wetterprognose als Feuchteeintrags-Veto berücksichtigt.
- Keine Änderung an normaler Schließlogik bei zwei frischen Messungen, Prognoseberechnung, Lernmodell, UI oder übrigen Funktionen.

## 0.17.0.3
- Hotfix: Schließentscheidungen warten auf zwei echte neue Feuchte-Sensormessungen nach Fensteröffnung.
- Startwert und restaurierte Zustände nach Neustart zählen nicht als neue Messung.
- Keine Nebenänderungen an Prognose, Lernen oder UI.

## 0.17.0.2
- Hotfix: long-horizon ventilation forecasts are target-limited for user-facing decision forecasts.
- Hotfix: multi-hour planning no longer treats 100% of projected internal moisture generation as removable ventilation potential.
- Live 5-minute close/continue logic intentionally unchanged.


## 0.24.5.0
- Backtest, Shadow Learning, Diagnostics und History-Persistenz gegen beschädigte/non-finite Alt-Daten gehärtet.
- Fremde Shadow-Kandidaten können die Modellauswahl nicht mehr beeinflussen.
- Diagnoseexport bleibt bei beschädigten JSONL-/Session-/Raumstrukturen funktionsfähig und nachvollziehbar.
- 476 Regressionstests; Pure-Logic-Coverage 92,986 %, CI-Floor 92,9 %.


## 0.25.0.72
- Hotfix: Scrollpositionen werden pro Detail-/Raumansicht gespeichert und bei Back-Navigation wiederhergestellt.
- Android: Touch-Scroll-Fallback für `.dialog-scroll` und `.subdialog`; iOS-native Scrollpfade bleiben unverändert.


## 0.25.0.73
- Root-Cause-Hotfix: Back-Navigation überschreibt die gespeicherte Scrollposition der Parent-Ansicht nicht mehr mit der Scrollposition des Child-Fensters.
- Betrifft Details-/Räume-Unterfenster; Android-Touch-Scroll-Verhalten aus 0.25.0.72 bleibt unverändert.
