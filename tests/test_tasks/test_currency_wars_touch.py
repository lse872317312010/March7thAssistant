"""Pure touch target selection tests: no device or game input."""
from types import SimpleNamespace

import pytest

from tasks.weekly.currency_wars_touch import action_target


class Frame:
    def __init__(self, page, labels=(), *, size=(1280, 720), shop_open=False, confidence=1.0):
        self.page = SimpleNamespace(name=page)
        self.image = SimpleNamespace(size=size)
        self.labels = labels
        self.shop_open = shop_open
        self.confidence = confidence

    def find(self, *targets):
        matches = [SimpleNamespace(point=point, confidence=self.confidence) for name, point in self.labels if name in targets]
        return matches[0] if len(matches) == 1 else None


@pytest.mark.parametrize("page,action,label", [
    ("MODES", "back", "返回"),
    ("END_MATCH_CONFIRM", "back", "取消"),
    ("BOARD", "buy_experience", "购买经验"),
])
def test_observed_targets(page, action, label):
    assert action_target(Frame(page, [(label, (960, 540))]), action) == (960, 540)


@pytest.mark.parametrize("page,action,label", [
    ("UNKNOWN", "back", "返回"),
    ("BATTLE", "back", "返回"),
    ("BOARD", "interact", "购买经验"),
    ("END_MATCH_CONFIRM", "back", "确认"),
    ("BOARD", "back", "返回"),
])
def test_unsupported_or_risky_contexts(page, action, label):
    assert action_target(Frame(page, [(label, (960, 540))]), action) is None


def test_ambiguous_missing_wrong_resolution_and_outside_targets():
    assert action_target(Frame("MODES"), "back") is None
    assert action_target(Frame("MODES", [("返回", (12, 12)), ("返回", (15, 15))]), "back") is None
    assert action_target(Frame("MODES", [("返回", (12, 12))], size=(1920, 1080)), "back") is None
    assert action_target(Frame("MODES", [("返回", (1920, 1080))]), "back") is None
    assert action_target(Frame("BOARD", [("购买经验", (12, 12))], shop_open=True), "buy_experience") is None


@pytest.mark.parametrize("confidence", (0.52, 0.69, float("nan"), 1.01))
def test_unreliable_label_never_produces_a_touch_target(confidence):
    frame = Frame("MODES", [("返回", (960, 540))], confidence=confidence)
    assert action_target(frame, "back") is None

@pytest.mark.parametrize("page,action,label", [
    ("WEEKLY", "weekly_claim", "一键领取"),
    ("REWARD_RECEIPT", "weekly_close", "点击空白处关闭"),
])
def test_candidate_reward_controls_are_observed_not_fixed(page, action, label):
    for point in ((250, 340), (1500, 850)):
        assert action_target(Frame(page, [(label, point)]), action) == point
    assert action_target(Frame(page, [(label, (250, 340)), (label, (1500, 850))]), action) is None
    assert action_target(Frame(page, [(label, (250, 340))], confidence=0.69), action) is None
    assert action_target(Frame(page, [(label, (250, 340))], size=(1920, 1080)), action) is None


@pytest.mark.parametrize("page,action,label", [
    ("REWARD_LIMIT", "weekly_claim", "一键领取"),
    ("WEEKLY", "weekly_close", "点击空白处关闭"),
    ("REWARD_LIMIT", "cleanup", "清理"),
    ("REWARD_CLEANUP_CONFIRM", "confirm", "确认"),
    ("WEEKLY", "weekly_claim", "键领取"),
    ("REWARD_RECEIPT", "weekly_close", "关闭"),
])
def test_candidate_reward_controls_refuse_ambiguous_or_destructive_actions(page, action, label):
    assert action_target(Frame(page, [(label, (960, 540))]), action) is None
