"""Synthetic evidence tests; not mobile screenshot validation."""
from types import SimpleNamespace

import pytest

from module.instance_limits import GOLDEN_CALYX, CRIMSON_CALYX, CAVERN, ORNAMENT
from tasks.touch.activity import ActivityFrame, ActivityLabel, DoubleDropQuota, read_double_drop_quota, plan_double_drop


def frame(event="花藏繁生", counter="奖励剩余次数:8/12", *, extra=()):
    labels = [ActivityLabel("旅情事记", (.1, .1)), ActivityLabel("活动札记", (.2, .1)),
              ActivityLabel(event, (.2, .3)), ActivityLabel(event, (.6, .2))]
    if counter is not None:
        labels.append(ActivityLabel(counter, (.7, .6)))
    return ActivityFrame(tuple(labels) + tuple(extra))


def config(**kwargs):
    values = dict(activity_gardenofplenty_enable=True, activity_gardenofplenty_instance_type=GOLDEN_CALYX,
                  activity_realmofthestrange_enable=True, activity_planarfissure_enable=True,
                  instance_names={GOLDEN_CALYX: "回忆之蕾", CRIMSON_CALYX: "赤萼",
                                  CAVERN: "隧洞", ORNAMENT: "饰品"})
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_read_selected_labeled_quota():
    assert read_double_drop_quota(frame(), "花藏繁生") == DoubleDropQuota("花藏繁生", 8, 12)


@pytest.mark.parametrize("counter", [None, "8/12", "奖励剩余次数:13/12", "奖励剩余次数:0/0",
                                     "奖励剩余次数:8/12额外文字"])
def test_missing_or_unreliable_counter(counter):
    assert read_double_drop_quota(frame(counter=counter), "花藏繁生") is None


def test_ambiguity_and_wrong_event_are_rejected():
    other = ActivityLabel("位面分裂", (.8, .3))
    duplicate = ActivityLabel("奖励剩余次数:8/12", (.8, .5))
    for extra in ((other,), (other, other), (duplicate,)):
        assert read_double_drop_quota(frame(extra=extra), "花藏繁生") is None
    assert read_double_drop_quota(frame(), "位面分裂") is None


@pytest.mark.parametrize("event,kind", [("花藏繁生", GOLDEN_CALYX), ("异器盈界", CAVERN),
                                         ("异器盈界300%", CAVERN), ("位面分裂", ORNAMENT),
                                         ("位面分裂300%", ORNAMENT)])
def test_plan_is_bounded_and_event_specific(event, kind):
    observed = frame(event)
    cfg = config()
    assert plan_double_drop(observed, observed, event, cfg, max_attempts=3) == (kind, cfg.instance_names[kind], 3)
    assert plan_double_drop(observed, observed, event, cfg, max_attempts=10)[2] == 8


def test_unstable_zero_disabled_and_invalid_category():
    observed = frame()
    assert plan_double_drop(observed, frame(counter="奖励剩余次数:7/12"), "花藏繁生", config(), max_attempts=4) is None
    zero = frame(counter="奖励剩余次数:0/12")
    assert plan_double_drop(zero, zero, "花藏繁生", config(), max_attempts=4) is None
    assert plan_double_drop(observed, observed, "花藏繁生", config(activity_gardenofplenty_enable=False), max_attempts=4) is None
    assert plan_double_drop(observed, observed, "花藏繁生", config(activity_gardenofplenty_instance_type=CAVERN), max_attempts=4) is None
    with pytest.raises(ValueError):
        plan_double_drop(observed, observed, "花藏繁生", config(), max_attempts=True)


@pytest.mark.parametrize("counter", ["奖励剩余次数", "奖励剩余次数:7/", "奖励剩余次数:7/12?",
                                     "奖励剩余次数:未知"])
def test_valid_counter_with_second_unreadable_counter_is_ambiguous(counter):
    observed = frame(extra=(ActivityLabel(counter, (.8, .5)),))
    assert read_double_drop_quota(observed, "花藏繁生") is None
    assert plan_double_drop(observed, observed, "花藏繁生", config(), max_attempts=3) is None


def test_unreadable_counter_outside_detail_does_not_conflict():
    observed = frame(extra=(ActivityLabel("奖励剩余次数", (.2, .5)),))
    assert read_double_drop_quota(observed, "花藏繁生") == DoubleDropQuota("花藏繁生", 8, 12)
