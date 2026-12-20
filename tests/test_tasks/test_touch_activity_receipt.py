from dataclasses import dataclass
from unittest.mock import Mock

import pytest

from tasks.touch.activity_receipt import execute_quota_batch


@dataclass(frozen=True)
class Quota:
    event: str = "花藏繁生"
    remaining: int = 8
    total: int = 12


@pytest.mark.parametrize("settled,after,status", [
    (3, 5, "batch_confirmed"), (2, 6, "partial_confirmed"),
    (0, 8, "no_progress"), (3, 8, "quota_mismatch"),
    (3, 4, "quota_mismatch"), (0, 7, "quota_mismatch"),
    (3, 9, "quota_unconfirmed"),
])
def test_stable_quota_delta(settled, after, status):
    run = Mock(return_value=settled)
    reopen = Mock(return_value=True)
    read = Mock(return_value=Quota(remaining=after))
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                                 reopen_event=reopen, read_quota=read, wait=Mock())
    assert result.status == status
    assert result.settled == settled
    run.assert_called_once_with("kind", "name", 3)
    reopen.assert_called_once_with("花藏繁生")
    assert read.call_count == 2


@pytest.mark.parametrize("frames", [
    (None, None), (Quota(remaining=5), Quota(remaining=6)),
    (Quota(event="异器盈界", remaining=5), Quota(event="异器盈界", remaining=5)),
    (Quota(remaining=5, total=10), Quota(remaining=5, total=10)),
])
def test_unconfirmed_receipt_never_replays(frames):
    run = Mock(return_value=3)
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                                 reopen_event=Mock(return_value=True),
                                 read_quota=Mock(side_effect=frames), wait=Mock())
    assert result.status == "quota_unconfirmed"
    run.assert_called_once()


@pytest.mark.parametrize("settled", [None, True, -1, 4])
def test_invalid_settlement_does_not_navigate(settled):
    reopen = Mock()
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=Mock(return_value=settled),
                                 reopen_event=reopen, read_quota=Mock(), wait=Mock())
    assert result.status == "settlement_unconfirmed"
    reopen.assert_not_called()


def test_return_failure_stops_without_reading():
    read = Mock()
    run = Mock(return_value=3)
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                                 reopen_event=Mock(return_value=False), read_quota=read, wait=Mock())
    assert result.status == "return_unconfirmed"
    read.assert_not_called()
    run.assert_called_once()


def test_exhausted_quota():
    result = execute_quota_batch(Quota(remaining=3), ("kind", "name", 3),
                                 run_instance=Mock(return_value=3), reopen_event=Mock(return_value=True),
                                 read_quota=Mock(return_value=Quota(remaining=0)), wait=Mock())
    assert result.status == "exhausted"


@pytest.mark.parametrize("planned", [0, -1, 9, True])
def test_invalid_plan_never_spends(planned):
    run = Mock()
    with pytest.raises(ValueError):
        execute_quota_batch(Quota(), ("kind", "name", planned), run_instance=run,
                            reopen_event=Mock(), read_quota=Mock(), wait=Mock())
    run.assert_not_called()


def test_missing_return_adapter_never_spends():
    run = Mock()
    with pytest.raises(ValueError):
        execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                            reopen_event=None, read_quota=Mock(), wait=Mock())
    run.assert_not_called()


@pytest.mark.parametrize("ack", [1, "ok", object(), None])
def test_return_requires_literal_true(ack):
    read = Mock(return_value=Quota(remaining=5))
    run = Mock(return_value=3)
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                                 reopen_event=Mock(return_value=ack), read_quota=read, wait=Mock())
    assert result.status == "return_unconfirmed"
    read.assert_not_called()
    run.assert_called_once()


@pytest.mark.parametrize("quota", [Quota(remaining=8.0), Quota(total=12.0), Quota(remaining=True)])
def test_non_integer_initial_quota_never_spends(quota):
    run = Mock()
    with pytest.raises(ValueError):
        execute_quota_batch(quota, ("kind", "name", 1), run_instance=run,
                            reopen_event=Mock(), read_quota=Mock(), wait=Mock())
    run.assert_not_called()


@pytest.mark.parametrize("frames", [
    (Quota(remaining=5.0), Quota(remaining=5)),
    (Quota(remaining=5), Quota(remaining=5.0)),
    (Quota(remaining=5, total=12.0), Quota(remaining=5)),
    (Quota(remaining=5), Quota(remaining=5, total=12.0)),
])
def test_numeric_equality_is_not_integer_quota_evidence(frames):
    run = Mock(return_value=3)
    result = execute_quota_batch(Quota(), ("kind", "name", 3), run_instance=run,
                                 reopen_event=Mock(return_value=True),
                                 read_quota=Mock(side_effect=frames), wait=Mock())
    assert result.status == "quota_unconfirmed"
    run.assert_called_once()


@pytest.mark.parametrize("adapter", ["run_instance", "reopen_event", "read_quota", "wait"])
@pytest.mark.parametrize("invalid", [None, "not a callback"])
def test_invalid_adapter_never_spends(adapter, invalid):
    callbacks = dict(run_instance=Mock(return_value=3), reopen_event=Mock(return_value=True),
                     read_quota=Mock(return_value=Quota(remaining=5)), wait=Mock())
    mocks = tuple(callbacks.values())
    callbacks[adapter] = invalid
    with pytest.raises(ValueError, match="adapter"):
        execute_quota_batch(Quota(), ("kind", "name", 3), **callbacks)
    for callback in mocks:
        callback.assert_not_called()
