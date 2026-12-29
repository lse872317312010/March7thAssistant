"""Departure contract tests; no real device or game input."""
from contextlib import nullcontext
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.touch import activity


EVENT = "花藏繁生"
PLAN = ("calyx", "name", 3)


def frame(*, journal=False, overlay=False, valid=True):
    return SimpleNamespace(labels=("text",) if valid else (), journal=journal,
                           reward_overlay=overlay)


@pytest.fixture
def device(monkeypatch):
    import tasks.touch
    auto = Mock()
    auto.take_screenshot.return_value = (SimpleNamespace(size=(1280, 720)), None, None)
    screen = Mock(current_screen="main")
    screen.get_current_screen.return_value = True
    power = SimpleNamespace(ORNAMENT="ornament", run_event_instance=Mock(return_value=3))
    cfg = SimpleNamespace()
    modules = {
        "module.automation": SimpleNamespace(auto=auto),
        "module.automation.automation": SimpleNamespace(screenshot_retry_timeout=lambda _: nullcontext()),
        "module.config": SimpleNamespace(cfg=cfg),
        "module.config.platform": SimpleNamespace(get_ui_profile=lambda _: SimpleNamespace(name="touch_720")),
        "module.screen": SimpleNamespace(screen=screen),
        "utils.pause": SimpleNamespace(pause_ctl=Mock()),
    }
    for name, value in modules.items():
        monkeypatch.setitem(sys.modules, name, value)
    monkeypatch.setattr(tasks.touch, "power", power, raising=False)
    monkeypatch.setattr("time.sleep", Mock())
    capture = Mock(side_effect=[frame(journal=True), frame(journal=True), frame(),
                                frame(journal=True), frame(journal=True)])
    monkeypatch.setattr(activity.ActivityFrame, "from_ocr", capture)
    monkeypatch.setattr(activity, "plan_double_drop", Mock(return_value=PLAN))
    quota = lambda n: SimpleNamespace(event=EVENT, remaining=n, total=12)
    monkeypatch.setattr(activity, "read_double_drop_quota", Mock(side_effect=[quota(8), quota(5), quota(5)]))
    return SimpleNamespace(auto=auto, screen=screen, power=power, capture=capture,
                           prepare=Mock(return_value=True), reopen=Mock(return_value=True))


def invoke(device):
    return activity.run_selected_double_drop(EVENT, max_attempts=3,
                                             prepare_instance=device.prepare,
                                             reopen_event=device.reopen)


def test_missing_departure_adapter_does_not_capture(device):
    assert activity.run_selected_double_drop(EVENT, max_attempts=3, reopen_event=device.reopen) is None
    device.auto.take_screenshot.assert_not_called()
    device.power.run_event_instance.assert_not_called()


@pytest.mark.parametrize("ack", [False, None, 1, "ok"])
def test_departure_requires_literal_true(device, ack):
    device.prepare.return_value = ack
    assert invoke(device).status == "departure_unconfirmed"
    device.prepare.assert_called_once_with(EVENT)
    assert device.auto.take_screenshot.call_count == 2
    device.power.run_event_instance.assert_not_called()
    device.reopen.assert_not_called()


@pytest.mark.parametrize("departure", [frame(journal=True), frame(overlay=True), frame(valid=False)])
def test_unsafe_departure_frame_does_not_spend(device, departure):
    device.capture.side_effect = [frame(journal=True), frame(journal=True), departure]
    assert invoke(device).status == "departure_unconfirmed"
    device.screen.get_current_screen.assert_not_called()
    device.power.run_event_instance.assert_not_called()


@pytest.mark.parametrize("known,name", [(False, "main"), (True, "menu"), (True, "cavern")])
def test_departure_requires_recognized_safe_screen(device, known, name):
    device.screen.get_current_screen.return_value = known
    device.screen.current_screen = name
    assert invoke(device).status == "departure_unconfirmed"
    device.screen.get_current_screen.assert_called_once_with(autotry=False, take_screenshot=False)
    device.power.run_event_instance.assert_not_called()


@pytest.mark.parametrize("name", ["main", "guide3"])
def test_confirmed_departure_reuses_runner_and_quota_receipt(device, name):
    device.screen.current_screen = name
    result = invoke(device)
    assert (result.status, result.before, result.after, result.settled) == ("batch_confirmed", 8, 5, 3)
    device.prepare.assert_called_once_with(EVENT)
    device.power.run_event_instance.assert_called_once_with(*PLAN)
    device.reopen.assert_called_once_with(EVENT)


def test_no_plan_never_leaves_journal(device):
    activity.plan_double_drop.return_value = None
    assert invoke(device) is None
    device.prepare.assert_not_called()
    device.power.run_event_instance.assert_not_called()
