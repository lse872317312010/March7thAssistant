from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest

from tools.kitchen_controls import CookingAction as Action
from tools.kitchen_touch_controls import (
    DispatchResult as Result, SingleFingerDispatcher, TouchTarget, send_cooking_action,
)


BUTTON = TouchTarget("business", (.2, .5))
DRAG = TouchTarget("business", (.2, .5), (.8, .7))


@pytest.fixture
def controls():
    now = [0.]
    callbacks = dict(tap=Mock(return_value=True), down=Mock(return_value=True),
                     up=Mock(return_value=True), drag=Mock(return_value=True),
                     cancelled=Mock(return_value=False), clock=lambda: now[0],
                     wait=lambda dt: now.__setitem__(0, now[0] + dt))
    return SingleFingerDispatcher(**callbacks), callbacks, now


def test_tap_resolves_twice_after_acquiring_owner(controls):
    dispatcher, cb, _ = controls
    locate = Mock(side_effect=[BUTTON, TouchTarget("business", (.21, .5))])
    assert dispatcher.dispatch(locate) is Result.SENT
    assert locate.call_count == 2
    cb["tap"].assert_called_once_with((.21, .5))
    cb["up"].assert_not_called()


def test_drag_uses_both_confirmed_endpoints(controls):
    dispatcher, cb, _ = controls
    assert dispatcher.dispatch(lambda: DRAG, drag_duration=.27) is Result.SENT
    cb["drag"].assert_called_once_with(DRAG.start, DRAG.end, .27)
    cb["tap"].assert_not_called()


@pytest.mark.parametrize("second", [None, TouchTarget("restock", BUTTON.start),
    TouchTarget("business", (.3, .5)), TouchTarget("business", (float("nan"), .5)),
    TouchTarget("business", (1., .5)), DRAG])
def test_unconfirmed_target_never_dispatches(controls, second):
    dispatcher, cb, _ = controls
    assert dispatcher.dispatch(Mock(side_effect=[BUTTON, second])) is Result.UNCONFIRMED
    for name in ("tap", "down", "drag", "up"):
        cb[name].assert_not_called()


def test_hold_releases_after_bounded_time(controls):
    dispatcher, cb, now = controls
    assert dispatcher.dispatch(lambda: BUTTON, hold=7.2) is Result.SENT
    assert now[0] == pytest.approx(7.2)
    cb["down"].assert_called_once_with(BUTTON.start)
    cb["up"].assert_called_once_with()


def test_cancel_before_input(controls):
    dispatcher, cb, _ = controls
    cb["cancelled"].side_effect = [False, False, True]
    assert dispatcher.dispatch(lambda: BUTTON, hold=1.) is Result.CANCELLED
    cb["down"].assert_not_called()
    cb["up"].assert_not_called()


def test_cancel_during_hold_releases_without_replay(controls):
    dispatcher, cb, now = controls
    cb["cancelled"].side_effect = lambda: now[0] >= .1
    assert dispatcher.dispatch(lambda: BUTTON, hold=7.2) is Result.UNCERTAIN
    assert now[0] == pytest.approx(.1)
    cb["down"].assert_called_once()
    cb["up"].assert_called_once()


@pytest.mark.parametrize("kind", ["tap", "drag", "down"])
def test_uncertain_dispatch_attempts_raw_release(controls, kind):
    dispatcher, cb, _ = controls
    cb[kind].return_value = False
    target = DRAG if kind == "drag" else BUTTON
    assert dispatcher.dispatch(lambda: target, hold=1. if kind == "down" else 0.) is Result.UNCERTAIN
    cb[kind].assert_called_once()
    cb["up"].assert_called_once()


def test_dispatch_exception_preserved_and_release_attempted(controls):
    dispatcher, cb, _ = controls
    cb["down"].side_effect = OSError("transport failure")
    cb["up"].side_effect = OSError("release failure")
    with pytest.raises(OSError, match="transport failure"):
        dispatcher.dispatch(lambda: BUTTON, hold=1.)
    cb["up"].assert_called_once()
    locate = Mock(return_value=BUTTON)
    assert dispatcher.dispatch(locate) is Result.BLOCKED
    locate.assert_not_called()


def test_failed_release_latches_without_retry(controls):
    dispatcher, cb, _ = controls
    cb["up"].return_value = False
    assert dispatcher.dispatch(lambda: BUTTON, hold=.1) is Result.UNCERTAIN
    assert dispatcher.dispatch(lambda: BUTTON) is Result.BLOCKED
    assert dispatcher.recover_release() is Result.BLOCKED
    cb["up"].return_value = True
    assert dispatcher.recover_release() is Result.BLOCKED
    assert dispatcher.dispatch(lambda: BUTTON) is Result.BLOCKED
    cb["up"].assert_called_once()
    cb["tap"].assert_not_called()


def test_release_status_check_never_injects_input(controls):
    dispatcher, cb, _ = controls
    assert dispatcher.recover_release() is Result.SENT
    for name in ("tap", "down", "up", "drag"):
        cb[name].assert_not_called()


def test_concurrent_hold_owns_pointer_until_release():
    entered, finish = Event(), Event()
    tap, up, drag = Mock(return_value=True), Mock(return_value=True), Mock(return_value=True)
    now = [0.]

    def wait(dt):
        entered.set()
        assert finish.wait(2.)
        now[0] += dt

    dispatcher = SingleFingerDispatcher(tap=tap, down=Mock(return_value=True), up=up, drag=drag,
                                        cancelled=lambda: False, wait=wait, clock=lambda: now[0])
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(dispatcher.dispatch, lambda: BUTTON, hold=.1)
        try:
            assert entered.wait(2.)
            locate = Mock(return_value=DRAG)
            assert dispatcher.dispatch(locate) is Result.BUSY
            assert dispatcher.dispatch(lambda: BUTTON) is Result.BUSY
            assert dispatcher.recover_release() is Result.BUSY
            locate.assert_not_called()
            tap.assert_not_called()
            drag.assert_not_called()
            up.assert_not_called()
        finally:
            finish.set()
        assert future.result(timeout=2.) is Result.SENT
    up.assert_called_once()
    assert dispatcher.dispatch(lambda: DRAG) is Result.SENT
    drag.assert_called_once()


@pytest.mark.parametrize("hold", [-1., 7.21, float("nan"), float("inf")])
def test_invalid_hold_never_observes(controls, hold):
    dispatcher, _, _ = controls
    locate = Mock(return_value=BUTTON)
    with pytest.raises(ValueError):
        dispatcher.dispatch(locate, hold=hold)
    locate.assert_not_called()


def test_semantic_button_resolution_rejects_drag_and_wrong_hold(controls):
    dispatcher, cb, _ = controls
    observe = Mock(return_value=BUTTON)
    assert send_cooking_action(dispatcher, observe, Action.MIX, hold=.1) is Result.SENT
    assert [call.args for call in observe.call_args_list] == [(Action.MIX,), (Action.MIX,)]
    with pytest.raises(ValueError):
        send_cooking_action(dispatcher, observe, Action.MIX)
    with pytest.raises(ValueError):
        send_cooking_action(dispatcher, observe, Action.TAKE_PLATE, hold=.1)
    assert send_cooking_action(dispatcher, lambda _: DRAG, Action.TAKE_PLATE) is Result.UNCONFIRMED
    cb["tap"].assert_not_called()
    cb["drag"].assert_not_called()
