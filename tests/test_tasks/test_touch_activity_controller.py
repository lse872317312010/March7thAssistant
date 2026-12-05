from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.touch.activity_controller import run_activity
from tasks.touch.activity_receipt import DoubleDropResult, execute_quota_batch
from tasks.touch.activity import DoubleDropQuota


def config(**changes):
    values = dict(activity_enable=True, activity_dailycheckin_enable=True,
                  activity_gardenofplenty_enable=True, activity_realmofthestrange_enable=True,
                  activity_planarfissure_enable=True)
    values.update(changes)
    return SimpleNamespace(**values)


def setup(**changes):
    adapters = dict(reopen_event=Mock(return_value=True),
                    claim_check_in=Mock(return_value="claimed"),
                    run_double_drop=Mock(return_value=None), max_attempts=3,
                    prepare_instance=Mock(return_value=True))
    adapters.update(changes)
    return adapters


@pytest.mark.parametrize("event,flag", [
    ("巡星之礼", "activity_dailycheckin_enable"),
    ("花藏繁生", "activity_gardenofplenty_enable"),
    ("异器盈界300%", "activity_realmofthestrange_enable"),
])
def test_disabled_event_never_navigates(event, flag):
    adapters = setup()
    assert run_activity(event, config(**{flag: False}), **adapters).status == "disabled"
    for key in ("reopen_event", "claim_check_in", "run_double_drop"):
        adapters[key].assert_not_called()


def test_global_disable():
    adapters = setup()
    assert run_activity("花藏繁生", config(activity_enable=False), **adapters).status == "disabled"
    adapters["reopen_event"].assert_not_called()


@pytest.mark.parametrize("event,status", [
    ("位面分裂", "unsupported_payment"), ("位面分裂300%", "unsupported_payment"),
    ("欢闹厨房", "unsupported_event"),
])
def test_unsupported_events_never_navigate(event, status):
    adapters = setup()
    assert run_activity(event, config(), **adapters).status == status
    adapters["reopen_event"].assert_not_called()
    adapters["run_double_drop"].assert_not_called()


@pytest.mark.parametrize("value", [False, None, 1])
def test_navigation_requires_explicit_confirmation(value):
    adapters = setup(reopen_event=Mock(return_value=value))
    assert run_activity("花藏繁生", config(), **adapters).status == "navigation_unconfirmed"
    adapters["run_double_drop"].assert_not_called()


@pytest.mark.parametrize("status", ["claimed", "receipt_unconfirmed", "claim_unconfirmed"])
def test_sign_in_runs_once(status):
    adapters = setup(claim_check_in=Mock(return_value=status))
    result = run_activity("巡星之礼", config(), **adapters)
    assert result.status == status
    adapters["reopen_event"].assert_called_once_with("巡星之礼")
    adapters["claim_check_in"].assert_called_once_with("巡星之礼")
    adapters["run_double_drop"].assert_not_called()


def test_bonus_delegates_cap_and_same_navigation():
    adapters = setup()
    result = run_activity("花藏繁生", config(), **adapters)
    assert result.status == "no_plan_or_unconfirmed"
    adapters["run_double_drop"].assert_called_once_with(
        "花藏繁生", max_attempts=3, reopen_event=adapters["reopen_event"],
        prepare_instance=adapters["prepare_instance"])
    adapters["claim_check_in"].assert_not_called()


@pytest.mark.parametrize("after,status", [(5, "batch_confirmed"), (6, "quota_mismatch")])
def test_bonus_controller_and_real_receipt_coordinator(after, status):
    settle = Mock(return_value=3)
    adapters = setup()

    def run_bonus(event, *, max_attempts, reopen_event, prepare_instance):
        assert prepare_instance(event) is True
        return execute_quota_batch(
            DoubleDropQuota(event, 8, 12), ("kind", "name", max_attempts),
            run_instance=settle, reopen_event=reopen_event,
            read_quota=lambda name: DoubleDropQuota(name, after, 12), wait=Mock())

    adapters["run_double_drop"] = run_bonus
    result = run_activity("花藏繁生", config(), **adapters)
    assert result.status == status
    assert result.bonus == DoubleDropResult(status, 3, 3, 8, after)
    assert adapters["reopen_event"].call_count == 2
    adapters["prepare_instance"].assert_called_once_with("花藏繁生")
    settle.assert_called_once_with("kind", "name", 3)


@pytest.mark.parametrize("cap", [0, -1, True, 1.5])
def test_invalid_cap_precedes_navigation(cap):
    adapters = setup(max_attempts=cap)
    with pytest.raises(ValueError):
        run_activity("花藏繁生", config(), **adapters)
    adapters["reopen_event"].assert_not_called()


def test_invalid_event_or_missing_adapter():
    adapters = setup()
    with pytest.raises(ValueError):
        run_activity("陌生活动", config(), **adapters)
    with pytest.raises(ValueError):
        run_activity("花藏繁生", config(), **setup(run_double_drop=None))
    adapters["reopen_event"].assert_not_called()


def test_exception_propagates_without_replay():
    adapters = setup(run_double_drop=Mock(side_effect=RuntimeError("lost connection")))
    with pytest.raises(RuntimeError, match="lost connection"):
        run_activity("花藏繁生", config(), **adapters)
    adapters["run_double_drop"].assert_called_once()


@pytest.mark.parametrize("prepare", [None, False, "not callable"])
def test_bonus_requires_departure_before_navigation(prepare):
    adapters = setup(prepare_instance=prepare)
    with pytest.raises(ValueError, match="departure"):
        run_activity("花藏繁生", config(), **adapters)
    adapters["reopen_event"].assert_not_called()
    adapters["run_double_drop"].assert_not_called()


def test_sign_in_does_not_require_departure_adapter():
    adapters = setup()
    del adapters["prepare_instance"]
    assert run_activity("巡星之礼", config(), **adapters).status == "claimed"
