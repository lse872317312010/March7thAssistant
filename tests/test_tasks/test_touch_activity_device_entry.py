"""Candidate device adapter composition; no real game input."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.touch import activity, activity_navigation
from tasks.touch.activity_controller import run_visible_activity
from tasks.touch.activity_receipt import DoubleDropResult


@pytest.fixture
def device(monkeypatch):
    cfg = SimpleNamespace(activity_enable=True, activity_dailycheckin_enable=True,
                          activity_gardenofplenty_enable=True)
    profile = SimpleNamespace(name="touch_720")
    monkeypatch.setitem(sys.modules, "module.config", SimpleNamespace(cfg=cfg))
    monkeypatch.setitem(sys.modules, "module.config.platform",
                        SimpleNamespace(get_ui_profile=lambda _: profile))
    reopen = Mock(return_value=True)
    claim = Mock(return_value="claimed")
    bonus = Mock(return_value=DoubleDropResult("batch_confirmed", 3, 3, 8, 5))
    monkeypatch.setattr(activity_navigation, "reopen_visible_event", reopen)
    monkeypatch.setattr(activity, "run_visible_check_in", claim)
    monkeypatch.setattr(activity, "run_selected_double_drop", bonus)
    return SimpleNamespace(cfg=cfg, profile=profile, reopen=reopen, claim=claim, bonus=bonus)


def test_sign_in_composes_existing_device_adapters(device):
    assert run_visible_activity("巡星之礼", max_attempts=1).status == "claimed"
    device.reopen.assert_called_once_with("巡星之礼")
    device.claim.assert_called_once_with("巡星之礼")
    device.bonus.assert_not_called()


def test_bonus_forwards_same_navigation_and_explicit_departure(device):
    departure = Mock(return_value=True)
    result = run_visible_activity("花藏繁生", max_attempts=3, prepare_instance=departure)
    assert result.status == "batch_confirmed"
    device.reopen.assert_called_once_with("花藏繁生")
    device.bonus.assert_called_once_with("花藏繁生", max_attempts=3,
                                        reopen_event=device.reopen, prepare_instance=departure)
    device.claim.assert_not_called()
    departure.assert_not_called()  # The bounded runner owns departure.


@pytest.mark.parametrize("case", ["desktop", "no_departure", "invalid_cap", "disabled", "ornament"])
def test_rejected_entry_never_navigates(device, case):
    event, cap = "花藏繁生", 3
    if case == "desktop":
        device.profile.name = "pc_1080"
    elif case == "invalid_cap":
        cap = 0
    elif case == "disabled":
        device.cfg.activity_enable = False
    elif case == "ornament":
        event = "位面分裂"
    if case in ("disabled", "ornament"):
        expected = "disabled" if case == "disabled" else "unsupported_payment"
        assert run_visible_activity(event, max_attempts=cap).status == expected
    else:
        with pytest.raises(ValueError):
            run_visible_activity(event, max_attempts=cap)
    device.reopen.assert_not_called()
    device.claim.assert_not_called()
    device.bonus.assert_not_called()
