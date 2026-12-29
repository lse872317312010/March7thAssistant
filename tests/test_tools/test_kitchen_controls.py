from unittest.mock import Mock

import pytest

from tools.kitchen_controls import (
    CookingAction as Action, desktop_key, production_action, refill_action, send_desktop_action,
)


@pytest.mark.parametrize("key,action", [
    ("1", Action.COLLECT_MIXER), ("tab", Action.TAKE_PLATE), ("2", Action.ADD_SCOOP),
    ("3", Action.ADD_STRAWBERRY), ("4", Action.ADD_BLUEBERRY), ("e", Action.ADD_TOFU),
    ("q", Action.FISH_STATION), ("space", Action.FINISH_PLATE),
])
def test_production_preserves_desktop_dispatch(key, action):
    send = Mock(return_value=False)
    assert production_action(key) is action
    assert send_desktop_action(send, action, duration=.08) is False
    send.assert_called_once_with("press_key", key, wait_time=.08, pause=True)


@pytest.mark.parametrize("key,action", [("3", Action.REFILL_STRAWBERRY),
                                        ("4", Action.REFILL_BLUEBERRY), ("e", Action.REFILL_TOFU)])
def test_refill_is_distinct_from_production(key, action):
    assert refill_action(key) is action
    assert production_action(key) is not action
    send = Mock(return_value=True)
    assert send_desktop_action(send, action, phase="down", pause=False)
    send.assert_called_once_with("press_key_down", key, pause=False)
    assert desktop_key(action) == key


@pytest.mark.parametrize("action", [Action.ENTER_RESTOCK, Action.LEAVE_RESTOCK])
def test_restock_transition_preserves_r(action):
    send = Mock()
    send_desktop_action(send, action)
    send.assert_called_once_with("press_key", "r", wait_time=.05, pause=True)


def test_mixer_hold_and_collect_are_distinct():
    send = Mock()
    send_desktop_action(send, Action.MIX, phase="down", pause=False)
    send.assert_called_once_with("press_key_down", "1", pause=False)
    assert desktop_key(Action.MIX) == desktop_key(Action.COLLECT_MIXER)
    send.reset_mock()
    with pytest.raises(ValueError):
        send_desktop_action(send, Action.MIX)
    send.assert_not_called()


def test_unmapped_key_and_invalid_hold_do_not_dispatch():
    send = Mock()
    with pytest.raises(KeyError):
        production_action("r")
    with pytest.raises(KeyError):
        refill_action("tab")
    with pytest.raises(ValueError):
        send_desktop_action(send, Action.ADD_TOFU, phase="down")
    send.assert_not_called()
