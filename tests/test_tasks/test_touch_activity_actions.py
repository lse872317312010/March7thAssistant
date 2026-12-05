from unittest.mock import Mock

import pytest

from tasks.touch.activity import ActivityFrame, ActivityLabel, claim_visible_check_in


def frame(*entries):
    return ActivityFrame(tuple(ActivityLabel(text, (x, y)) for text, x, y in entries))


JOURNAL = (("旅情事记", .1, .05), ("活动札记", .2, .1))
EVENT = ("巡星之礼", .2, .3)
DETAIL = ("巡星之礼", .6, .3)
CLAIM = ("领取", .8, .6)
LIST = frame(*JOURNAL, EVENT)
READY = frame(*JOURNAL, EVENT, DETAIL, CLAIM)
RECEIPT = frame(("获得物品", .5, .2), ("点击空白处关闭", .5, .8))


def run(frames, *, attempts=2, tap=None):
    if tap is None:
        tap = Mock(return_value=True)
    result = claim_visible_check_in("巡星之礼", observe=Mock(side_effect=frames),
                                   tap=tap, wait=lambda: None, attempts=attempts)
    return result, tap


def test_select_confirm_and_claim_once():
    result, tap = run([LIST, LIST, READY, READY, RECEIPT, RECEIPT])
    assert result == "claimed"
    assert [call.args[0] for call in tap.call_args_list] == [EVENT[1:], CLAIM[1:]]


def test_already_selected_without_duplicate_selection():
    result, tap = run([READY, READY, RECEIPT, RECEIPT])
    assert result == "claimed"
    tap.assert_called_once_with(CLAIM[1:])


def test_wrong_or_ambiguous_screen_is_not_clicked():
    result, tap = run([frame(EVENT)])
    assert result == "journal_unconfirmed"
    tap.assert_not_called()
    ambiguous = frame(*JOURNAL, EVENT, DETAIL, CLAIM, ("领取奖励", .9, .7))
    result, tap = run([ambiguous, ambiguous])
    assert result == "claim_unconfirmed"
    tap.assert_not_called()


def test_page_changes_before_claim():
    result, tap = run([READY, LIST])
    assert result == "claim_unconfirmed"
    tap.assert_not_called()


def test_missing_receipt_never_retries_claim():
    result, tap = run([READY, READY, READY, READY])
    assert result == "receipt_unconfirmed"
    tap.assert_called_once()


@pytest.mark.parametrize("ack", [False, None, 1, "ok"])
def test_unconfirmed_dispatch_cannot_claim_unrelated_receipt(ack):
    result, tap = run([READY, READY, RECEIPT], tap=Mock(return_value=ack))
    assert result == "claim_dispatch_unconfirmed"
    tap.assert_called_once()


@pytest.mark.parametrize("overlay", [RECEIPT, frame(("获得物品", .5, .2))])
def test_selection_overlay_aborts_even_if_event_reappears(overlay):
    result, tap = run([LIST, LIST, overlay, READY, READY, RECEIPT])
    assert result == "selection_unconfirmed"
    tap.assert_called_once_with(EVENT[1:])


def test_only_whitelisted_sign_in_tasks():
    with pytest.raises(ValueError):
        claim_visible_check_in("欢闹厨房", observe=Mock(), tap=Mock(), wait=Mock())


def test_ocr_points_are_normalized_and_invalid_frames_rejected():
    box = [(100, 100), (156, 100), (156, 116), (100, 116)]
    rows = [(box, ("巡 星 之 礼", .95))]
    parsed = ActivityFrame.from_ocr((1280, 720), rows)
    assert parsed.labels == (ActivityLabel("巡星之礼", (128 / 1280, 108 / 720)),)
    assert ActivityFrame.from_ocr((1920, 1080), rows).labels == ()


def test_conflicting_detail_before_claim_never_dispatches():
    conflict = frame(*JOURNAL, EVENT, DETAIL, CLAIM, ("异器盈界", .7, .2))
    result, tap = run([READY, conflict])
    assert result == "claim_unconfirmed"
    tap.assert_not_called()


@pytest.mark.parametrize("overlay", [
    ("获得物品", .5, .2),
    ("点击空白处关闭", .5, .8),
    ("获得奖励", .5, .2),
    ("点击空白处继续", .5, .8),
])
def test_partial_reward_overlay_blocks_claim(overlay):
    blocked = frame(*JOURNAL, EVENT, DETAIL, CLAIM, overlay)
    assert blocked.reward_overlay and not blocked.reward_receipt
    result, tap = run([blocked])
    assert result == "journal_unconfirmed"
    tap.assert_not_called()
    result, tap = run([READY, blocked])
    assert result == "claim_unconfirmed"
    tap.assert_not_called()


def test_duplicate_overlay_markers_never_authorize_claim_or_receipt():
    blocked = frame(*JOURNAL, EVENT, DETAIL, CLAIM,
                    ("获得物品", .5, .2), ("获得物品", .6, .2),
                    ("点击空白处关闭", .5, .8))
    assert blocked.reward_overlay and not blocked.reward_receipt
    result, tap = run([blocked])
    assert result == "journal_unconfirmed"
    tap.assert_not_called()


def test_partial_reward_overlay_is_not_a_success_receipt():
    partial = frame(("获得物品", .5, .2))
    result, tap = run([READY, READY, partial, partial])
    assert result == "receipt_unconfirmed"
    tap.assert_called_once()


PARTIAL = frame(("获得物品", .5, .2))
MOVED = frame(("获得物品", .6, .2), ("点击空白处关闭", .5, .8))
DUPLICATE = frame(("获得物品", .5, .2), ("获得物品", .6, .2), ("点击空白处关闭", .5, .8))


@pytest.mark.parametrize("observations,status", [
    ([RECEIPT, RECEIPT], "claimed"),
    ([RECEIPT, PARTIAL], "receipt_unconfirmed"),
    ([PARTIAL, RECEIPT], "receipt_unconfirmed"),
    ([RECEIPT, MOVED], "receipt_unconfirmed"),
    ([RECEIPT, DUPLICATE, RECEIPT], "receipt_unconfirmed"),
    ([RECEIPT, PARTIAL, RECEIPT, RECEIPT], "claimed"),
    ([RECEIPT], "receipt_unconfirmed"),
])
def test_stable_receipt(observations, status):
    result, tap = run([READY, READY, *observations], attempts=len(observations))
    assert result == status
    tap.assert_called_once_with(CLAIM[1:])
