"""Offline contract tests for Android activity discovery."""
import ast
from pathlib import Path

import pytest

from tasks.touch.activity import (
    ActivityScan, CHECK_IN_EVENTS, DOUBLE_REWARD_EVENTS, scan_activity_labels,
)


def rows(*labels):
    return [(None, (label, 0.95)) for label in labels]


def test_requires_both_journal_markers():
    assert scan_activity_labels(rows("旅情事记", "巡星之礼")) == ActivityScan(False)
    assert scan_activity_labels(rows("活动札记", "巡星之礼")) == ActivityScan(False)


def test_known_titles_are_exact_normalized_and_deduplicated():
    observed = scan_activity_labels(rows(
        "旅情事记", "活动札记", "巡 星 之 礼", "巡星之礼",
        "异器盈界３００％", "位面分裂300%", "欢闹厨房", "陌生活动",
    ))
    assert observed == ActivityScan(True, ("巡星之礼", "异器盈界300%", "位面分裂300%", "欢闹厨房"))


def test_low_confidence_markers_and_titles_are_not_accepted():
    assert not scan_activity_labels(rows("活动札记") + [(None, ("旅情事记", 0.69))]).confirmed
    observed = scan_activity_labels(rows("旅情事记", "活动札记") + [(None, ("巡星之礼", 0.69))])
    assert observed == ActivityScan(True)


def test_partial_titles_do_not_trigger_another_event():
    assert scan_activity_labels(rows("旅情事记", "活动札记", "异器盈界300", "巡星之礼奖励")) == ActivityScan(True)


def test_invalid_threshold():
    with pytest.raises(ValueError):
        scan_activity_labels([], min_confidence=1.1)


def test_event_names_match_desktop_manager():
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root / "tasks/activity/__init__.py").read_text(encoding="utf-8"))
    catalog = next(
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Attribute) and target.attr == "activity_functions"
            for target in node.targets
        )
    )
    assert isinstance(catalog, ast.Dict)
    assert set(ast.literal_eval(key) for key in catalog.keys) == set(CHECK_IN_EVENTS + DOUBLE_REWARD_EVENTS)
