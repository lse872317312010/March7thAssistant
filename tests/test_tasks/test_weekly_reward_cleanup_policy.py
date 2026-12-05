"""Synthetic coordinator tests; no mobile templates or device input."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.weekly.weekly_reward import RewardPage, RewardState, WeeklyRewardError, collect_weekly_reward


def run(start, transitions, state, actions, **options):
    frames = iter(transitions)
    notify = options.pop("on_receipt", Mock())

    def click_to(frame, locate, after, message, *, before_click=None, **kwargs):
        actions.append(locate(frame))
        if before_click:
            before_click()
        next_frame = SimpleNamespace(page=next(frames), image=object())
        assert after(next_frame), message
        return next_frame

    return collect_weekly_reward(
        SimpleNamespace(page=start, image=object()), state=state,
        available=start == RewardPage.POINTS, kind=lambda f: f.page,
        button=lambda f, action: action, credited=lambda f: False,
        remaining=lambda f: False, click_to=click_to, claim_key=(8, 12),
        on_receipt=notify, **options,
    )


@pytest.mark.parametrize("start,transitions,expected", [
    (RewardPage.LIMIT, [], []),
    (RewardPage.CLEANUP_CONFIRM, [], []),
    (RewardPage.POINTS, [RewardPage.LIMIT], ["claim"]),
    (RewardPage.POINTS, [RewardPage.RECEIPT, RewardPage.LIMIT], ["claim", "close"]),
])
def test_no_cleanup_stops_at_capacity_or_destruction_page(start, transitions, expected):
    state, actions, notify = RewardState(), [], Mock()
    with pytest.raises(WeeklyRewardError, match="禁止自动清理"):
        run(start, transitions, state, actions, allow_cleanup=False, on_receipt=notify)
    assert actions == expected
    assert not (state.cleanup_sent or state.confirm_sent or state.retry_sent)
    assert state.claim_sent is ("claim" in expected)
    if RewardPage.RECEIPT not in transitions:
        assert state.receipt is None
        notify.assert_not_called()


def test_no_cleanup_allows_normal_reward_receipt():
    state, actions = RewardState(), []
    frame, claimed, pending = run(RewardPage.POINTS, [RewardPage.RECEIPT, RewardPage.POINTS],
                                  state, actions, allow_cleanup=False)
    assert actions == ["claim", "close"]
    assert frame.page == RewardPage.POINTS and claimed and not pending


def test_desktop_default_keeps_existing_cleanup_path():
    state, actions = RewardState(), []
    frame, claimed, pending = run(
        RewardPage.POINTS, [RewardPage.LIMIT, RewardPage.CLEANUP_CONFIRM, RewardPage.POINTS,
                            RewardPage.RECEIPT, RewardPage.POINTS], state, actions,
    )
    assert actions == ["claim", "cleanup", "confirm", "claim", "close"]
    assert state.cleanup_sent and state.confirm_sent and state.retry_sent
    assert frame.page == RewardPage.POINTS and claimed and not pending
