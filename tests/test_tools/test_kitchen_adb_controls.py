from unittest.mock import Mock

import pytest

from module.automation.adb_input import AdbInput
from tools.kitchen_adb_controls import build_adb_dispatcher
from tools.kitchen_touch_controls import DispatchResult as Result, TouchTarget
from utils.pause import pause_ctl


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setattr(pause_ctl, "is_paused", lambda: False)
    monkeypatch.setattr(pause_ctl, "_stop_requested", False)
    controller = Mock()
    controller.send_input.return_value = True
    now = [0.]
    dispatcher = build_adb_dispatcher(AdbInput(controller), clock=lambda: now[0],
                                     wait=lambda dt: now.__setitem__(0, now[0] + dt))
    return dispatcher, controller.send_input, now


def test_tap_converts_normalized_coordinates_to_device_pixels(session):
    dispatcher, send, _ = session
    assert dispatcher.dispatch(lambda: TouchTarget("business", (.5, .25))) is Result.SENT
    send.assert_called_once_with("tap", x=640., y=180.)


def test_drag_uses_existing_swipe_protocol_and_in_bounds_pixels(session):
    dispatcher, send, _ = session
    assert dispatcher.dispatch(lambda: TouchTarget("business", (0., 0.), (.9999, .9999)),
                               drag_duration=.5) is Result.SENT
    send.assert_called_once_with("swipe", points=[[0., 0.], [1279., 719.]],
                                 duration_ms=500, hold_end_ms=0, timeout=4.5)


def test_pause_during_hold_releases_raw_input(session, monkeypatch):
    dispatcher, send, now = session
    monkeypatch.setattr(pause_ctl, "is_paused", lambda: now[0] >= .1)
    assert dispatcher.dispatch(lambda: TouchTarget("business", (.5, .5)), hold=1.) is Result.UNCERTAIN
    assert [c.args for c in send.call_args_list] == [("touch",), ("touch",)]
    assert [c.kwargs for c in send.call_args_list] == [
        {"action": "down", "x": 640., "y": 360.}, {"action": "up"}]
    assert dispatcher.dispatch(lambda: TouchTarget("business", (.5, .5))) is Result.CANCELLED
    assert send.call_count == 2


def test_release_failure_blocks_further_actions(session):
    dispatcher, send, _ = session
    send.side_effect = [True, False]
    assert dispatcher.dispatch(lambda: TouchTarget("business", (.5, .5)), hold=.1) is Result.UNCERTAIN
    assert dispatcher.dispatch(lambda: TouchTarget("business", (.5, .5))) is Result.BLOCKED
    assert dispatcher.recover_release() is Result.BLOCKED
    assert dispatcher.recover_release() is Result.BLOCKED
    assert send.call_count == 2


def test_wrong_backend_is_rejected():
    with pytest.raises(TypeError):
        build_adb_dispatcher(object())
