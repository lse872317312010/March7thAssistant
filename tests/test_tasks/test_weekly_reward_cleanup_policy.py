"""Verify the cleanup policy against the shared weekly reward flow."""
import pytest

from tasks.weekly import weekly_reward as reward
from tests.test_tasks.test_weekly_reward import scene


@pytest.mark.parametrize("start,flow,expected", [
    ("limit", "normal", []),
    ("destroy", "normal", []),
    ("points", "receipt", [reward.ONE_KEY_RECEIVE]),
    ("points", "after_receipt", [reward.ONE_KEY_RECEIVE, reward.REWARD_CLOSE]),
])
def test_no_cleanup_stops_at_capacity_or_destruction_page(scene, start, flow, expected):
    scene.page, scene.flow = start, flow
    assert reward.claim_weekly_reward(allow_cleanup=False, on_receipt=scene.notify) is False
    assert [args[0][0] for args in scene.auto.click_element.call_args_list] == expected
    assert not (scene.cleaned or scene.confirmed or scene.retried)
    assert scene.notify.call_count == int(flow == "after_receipt")


def test_no_cleanup_allows_normal_reward_receipt(scene):
    assert reward.claim_weekly_reward(allow_cleanup=False, on_receipt=scene.notify) is True
    assert [target for _, target in scene.clicks] == [reward.ONE_KEY_RECEIVE, reward.REWARD_CLOSE]
    scene.notify.assert_called_once()


def test_desktop_default_keeps_existing_cleanup_path(scene):
    scene.flow, scene.confirm = "reclaim", True
    assert reward.claim_weekly_reward(on_receipt=scene.notify) is True
    assert [target for _, target in scene.clicks] == [
        reward.ONE_KEY_RECEIVE, "清理", "确认", reward.ONE_KEY_RECEIVE, reward.REWARD_CLOSE,
    ]
    assert scene.cleaned and scene.confirmed and scene.retried
    scene.notify.assert_called_once()
