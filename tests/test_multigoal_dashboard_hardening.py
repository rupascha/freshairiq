from pathlib import Path
from tests.frontend_source import card_text
from tests._source import module_source

ROOT = Path(__file__).resolve().parents[1]
CARD = card_text()
FLOW = module_source("config_flow")


def test_dashboard_contact_reference_pickers_are_searchable_and_filtered():
    # removed: dashboard-side check (dashboard settings removed in 0.26.4.3 (single settings surface: Devices & services)).
    # removed: dashboard-side check (dashboard settings removed in 0.26.4.3 (single settings surface: Devices & services)).
    # removed: dashboard-side check (dashboard settings removed in 0.26.4.3 (single settings surface: Devices & services)).
    assert '"temperature")' in CARD
    assert '"humidity")' in CARD
    assert 'Search entities …' in CARD


def test_devices_services_contact_reference_selectors_use_device_classes():
    block = FLOW[FLOW.index('def _single_contact_reference_schema'):FLOW.index('def _apply_single_contact_reference')]
    assert 'device_class="temperature"' in block
    assert 'device_class="humidity"' in block


def test_new_and_edited_rooms_pass_through_dynamic_goal_priority_step():
    assert FLOW.count('return await self.async_step_room_goals()') >= 2
    block = FLOW[FLOW.index('async def async_step_room_goals'):FLOW.index('async def async_step_edit_room_select')]
    assert '_available_room_goals(room)' in block
    assert 'if len(available) <= 1' in block
    assert '_goal_priority_errors' in block
    assert '_ranked_goal_priorities' in block


def test_main_decision_renders_canonical_goal_overview_without_recomputing_action():
    assert '_decisionGoalOverview(rooms, passiveOpenMonitor=false, listed=null)' in CARD
    block = CARD[CARD.index('_decisionGoalOverview(rooms, passiveOpenMonitor=false, listed=null)'):CARD.index('_goalTracker(r, compact=false)')]
    assert 'r.goal_state' in block
    assert 'gs.hard_close' in block
    assert 'Prio' in block and 'Priority' in block
    assert 'Treiber' not in block
    assert 'Räume & Ziele anzeigen' in block and 'Show rooms & goals' in block
    assert 'mdi:water-outline' in block
    assert 'mdi:thermometer' in block
    assert 'mdi:molecule-co2' in block
    # 0.26.2.14: the remaining time is written as text ("ca. 11 min") in the slim goal line.
    assert 'parts.push(etaText(maxEta))' in block
    assert 'gerade nicht möglich' in block and 'not possible right now' in block
    assert 'Schutzregel hat Vorrang vor noch offenen Zielen.' not in block
    assert 'build_recommendation' not in block


def test_house_goal_dashboard_is_progressively_disclosed_and_icon_first():
    main = CARD[CARD.index('return `<section class="decision-card ai-card"'):CARD.index('_goalTracker(r, compact=false)')]
    assert main.count('_decisionGoalOverview(selectedRoomObjs, passiveOpenMonitor, goalRooms)') == 1
    assert 'selectedRoomObjs.map(r =>' not in main
    block = CARD[CARD.index('_decisionGoalOverview(rooms, passiveOpenMonitor=false, listed=null)'):CARD.index('_goalTracker(r, compact=false)')]
    assert 'decision-house-goals' in block
    assert 'Math.max(...a.eta)' in block
    # 0.26.2.14: goals are shown as labelled lines (verb + progress in words), not bare icons.
    assert '${a.reached} von ${a.total} Räumen' in block
    assert '<b>${esc(goalLabels[id])}</b>' in block
    assert 'class="goal-line-state"' in block
    assert '<b>${esc(labels[g.id]||g.id)}</b>' not in block
