from unittest.mock import Mock

import pytest

from tasks.touch.activity import ActivityFrame, ActivityLabel
from tasks.touch.activity_navigation import NavigationFrame, reopen_event


EVENT = "花藏繁生"
SIDE = (EVENT, .2, .3)
DETAIL = (EVENT, .7, .3)
ENTRY = ("旅情事记", .7, .5)
MARKERS = (("旅情事记", .1, .05), ("活动札记", .2, .1))


def view(screen, *labels):
    return NavigationFrame(screen, ActivityFrame(tuple(
        ActivityLabel(text, (x, y)) for text, x, y in labels
    )))


MENU = view("menu", ENTRY)
MAIN = view("main")
CALYX = view("calyx")
JOURNAL = view(None, *MARKERS, SIDE)
SELECTED = view(None, *MARKERS, SIDE, DETAIL)
UNKNOWN = view(None, ENTRY)
REWARD = view(None, ("获得物品", .5, .2), ("点击空白处关闭", .5, .8))


def run(frames, *, attempts=2, event=EVENT, delivered=True):
    edge = Mock(return_value=delivered)
    tap = Mock(return_value=delivered)
    result = reopen_event(event, observe=Mock(side_effect=frames), switch_edge=edge,
                          tap=tap, wait=lambda: None, attempts=attempts)
    return result, edge, tap


def test_existing_graph_and_visible_entry_then_selection():
    result, edge, tap = run([CALYX, CALYX, MAIN, MAIN, MENU, MENU,
                             JOURNAL, JOURNAL, SELECTED, SELECTED])
    assert result
    assert [c.args for c in edge.call_args_list] == [("calyx", "main"), ("main", "menu")]
    assert [c.args for c in tap.call_args_list] == [(ENTRY[1:],), (SIDE[1:],)]


def test_already_selected_requires_second_frame_without_input():
    result, edge, tap = run([SELECTED, SELECTED])
    assert result
    edge.assert_not_called()
    tap.assert_not_called()


@pytest.mark.parametrize("initial", [UNKNOWN, REWARD, view("monthly_card"), view("item_reward")])
def test_unknown_or_unsafe_origins_never_navigate(initial):
    result, edge, tap = run([initial])
    assert not result
    edge.assert_not_called()
    tap.assert_not_called()


def test_source_changes_before_graph_action():
    result, edge, tap = run([MAIN, UNKNOWN])
    assert not result
    edge.assert_not_called()
    tap.assert_not_called()


def test_graph_timeout_never_repeats():
    result, edge, tap = run([MAIN, MAIN, MAIN, MAIN])
    assert not result
    edge.assert_called_once_with("main", "menu")
    tap.assert_not_called()


@pytest.mark.parametrize("second", [
    view("menu", ENTRY, ("旅情事记", .8, .6)),
    view("menu", ("旅情事记", .9, .5)),
    UNKNOWN, REWARD,
])
def test_unstable_entry_rejected(second):
    result, edge, tap = run([MENU, second])
    assert not result
    tap.assert_not_called()


@pytest.mark.parametrize("delivered", [False, None, 1, "ok"])
@pytest.mark.parametrize("initial", [MENU, JOURNAL, MAIN])
def test_uncertain_delivery_stops_without_poll_or_followup(delivered, initial):
    # A later target frame must not turn a rejected input into navigation success.
    observe = Mock(side_effect=[initial, initial, SELECTED, SELECTED])
    edge = Mock(return_value=delivered)
    tap = Mock(return_value=delivered)
    assert reopen_event(EVENT, observe=observe, switch_edge=edge, tap=tap,
                        wait=lambda: None, attempts=2) is False
    assert observe.call_count == 2
    if initial is MAIN:
        edge.assert_called_once_with("main", "menu")
        tap.assert_not_called()
    else:
        edge.assert_not_called()
        tap.assert_called_once_with(ENTRY[1:] if initial is MENU else SIDE[1:])


def test_no_journal_receipt_no_repeat():
    result, edge, tap = run([MENU, MENU, MENU, MENU])
    assert not result
    tap.assert_called_once_with(ENTRY[1:])


def test_event_conflict_never_confirms():
    conflict = view(None, *MARKERS, SIDE, DETAIL, ("异器盈界", .8, .2))
    result, edge, tap = run([conflict, conflict, conflict, conflict])
    assert not result
    tap.assert_called_once_with(SIDE[1:])


def test_selected_page_changes_before_final_confirmation():
    result, edge, tap = run([SELECTED, JOURNAL])
    assert not result
    tap.assert_not_called()


def test_overlay_interrupts_selection_poll():
    result, edge, tap = run([JOURNAL, JOURNAL, REWARD])
    assert not result
    tap.assert_called_once_with(SIDE[1:])


def test_unknown_event_rejected():
    with pytest.raises(ValueError):
        run([], event="陌生活动")


@pytest.mark.parametrize("marker", ["获得物品", "获得奖励", "点击空白处关闭", "点击空白处继续"])
def test_partial_overlay_blocks_navigation(marker):
    blocked_menu = view("menu", ENTRY, (marker, .5, .8))
    result, edge, tap = run([blocked_menu])
    assert not result
    edge.assert_not_called()
    tap.assert_not_called()
    blocked_journal = view(None, *MARKERS, SIDE, (marker, .5, .8))
    result, edge, tap = run([JOURNAL, blocked_journal])
    assert not result
    edge.assert_not_called()
    tap.assert_not_called()


def test_partial_overlay_interrupts_graph_transition():
    blocked = view("menu", ENTRY, ("获得物品", .5, .2))
    result, edge, tap = run([MAIN, MAIN, blocked])
    assert not result
    edge.assert_called_once_with("main", "menu")
    tap.assert_not_called()
