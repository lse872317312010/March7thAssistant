"""Cross-layer activity contract with synthetic OCR and a fake device boundary.

Exercise real controller, quota parser, planner, departure and receipt logic.
No synthetic frame is evidence of a working mobile UI or verified exit route.
"""
from contextlib import nullcontext
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.instance_limits import GOLDEN_CALYX, ORNAMENT
from tasks.touch import activity
from tasks.touch.activity_controller import run_activity


EVENT = "花藏繁生"
NAME = "test-instance"


def row(text, x, y):
    return ([(x - 2, y - 2), (x + 2, y - 2), (x + 2, y + 2), (x - 2, y + 2)],
            (text, .99))


def journal(remaining):
    return [row("旅情事记", 100, 40), row("活动札记", 200, 80),
            row(EVENT, 200, 240), row(EVENT, 800, 100),
            row(f"奖励剩余次数:{remaining}/12", 900, 200)]


MAIN = [row("test main", 100, 100)]


@pytest.fixture
def session(monkeypatch):
    import tasks.touch

    cfg = SimpleNamespace(activity_enable=True, activity_gardenofplenty_enable=True,
                          activity_gardenofplenty_instance_type=GOLDEN_CALYX,
                          instance_names={GOLDEN_CALYX: NAME})
    auto = Mock()
    auto.take_screenshot.return_value = (SimpleNamespace(size=(1280, 720)), None, None)
    screen = Mock(current_screen="main")
    screen.get_current_screen.return_value = True
    power = SimpleNamespace(ORNAMENT=ORNAMENT, run_event_instance=Mock(return_value=3))
    for name, value in {
        "module.automation": SimpleNamespace(auto=auto),
        "module.automation.automation": SimpleNamespace(screenshot_retry_timeout=lambda _: nullcontext()),
        "module.config": SimpleNamespace(cfg=cfg),
        "module.config.platform": SimpleNamespace(get_ui_profile=lambda _: SimpleNamespace(name="touch_720")),
        "module.screen": SimpleNamespace(screen=screen),
        "utils.pause": SimpleNamespace(pause_ctl=Mock()),
    }.items():
        monkeypatch.setitem(sys.modules, name, value)
    monkeypatch.setattr(tasks.touch, "power", power, raising=False)
    monkeypatch.setattr("time.sleep", Mock())
    return SimpleNamespace(cfg=cfg, auto=auto, screen=screen, power=power,
                           prepare=Mock(return_value=True), reopen=Mock(return_value=True), claim=Mock())


def invoke(session, frames):
    rows = iter(frames)

    def recognize(**kwargs):
        session.auto.ocr_result = next(rows)

    session.auto.perform_ocr.side_effect = recognize
    result = run_activity(EVENT, session.cfg, reopen_event=session.reopen,
                          claim_check_in=session.claim, run_double_drop=activity.run_selected_double_drop,
                          max_attempts=3, prepare_instance=session.prepare)
    session.claim.assert_not_called()
    return result


@pytest.mark.parametrize("after,status", [(5, "batch_confirmed"), (6, "quota_mismatch")])
def test_real_parser_planner_runner_and_controller(session, after, status):
    result = invoke(session, [journal(8), journal(8), MAIN, journal(after), journal(after)])
    assert result.status == status
    assert (result.bonus.planned, result.bonus.settled, result.bonus.before, result.bonus.after) == (3, 3, 8, after)
    session.prepare.assert_called_once_with(EVENT)
    session.power.run_event_instance.assert_called_once_with(GOLDEN_CALYX, NAME, 3)
    assert session.reopen.call_count == 2
    assert session.auto.take_screenshot.call_count == 5


def test_changed_quota_never_departs_or_spends(session):
    assert invoke(session, [journal(8), journal(7)]).status == "no_plan_or_unconfirmed"
    session.prepare.assert_not_called()
    session.power.run_event_instance.assert_not_called()
    session.reopen.assert_called_once_with(EVENT)


@pytest.mark.parametrize("departure", [journal(8), [row("获得物品", 600, 200)], []])
def test_unsafe_departure_never_spends(session, departure):
    assert invoke(session, [journal(8), journal(8), departure]).status == "departure_unconfirmed"
    session.power.run_event_instance.assert_not_called()
    session.reopen.assert_called_once_with(EVENT)


def test_return_failure_does_not_replay(session):
    session.reopen.side_effect = [True, False]
    assert invoke(session, [journal(8), journal(8), MAIN]).status == "return_unconfirmed"
    session.power.run_event_instance.assert_called_once_with(GOLDEN_CALYX, NAME, 3)
    assert session.reopen.call_count == 2
    assert session.auto.take_screenshot.call_count == 3


def test_receipt_instability_does_not_replay(session):
    assert invoke(session, [journal(8), journal(8), MAIN, journal(5), journal(4)]).status == "quota_unconfirmed"
    session.power.run_event_instance.assert_called_once_with(GOLDEN_CALYX, NAME, 3)
    assert session.reopen.call_count == 2
