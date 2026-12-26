"""Experimental S2 touch input targets. No keyboard simulation or guessed coordinates."""
from math import isfinite


# These are *candidate* labels, not claims of verified mobile UI coverage.
_BACK_PAGES = frozenset(("RANK", "MODES", "WEEKLY"))


def same_display_frames(previous, current):
    """核对控件的两次设备采样必须不同，而且都在最近一次迁屏或唤醒之后。"""
    current_info = getattr(current.image, "info", {})
    sequence = current_info.get("adb_frame_seq")
    old_sequence = getattr(previous.image, "info", {}).get("adb_frame_seq")
    if sequence is None and old_sequence is None:
        return True
    floor = current_info.get("adb_input_floor")
    return (type(old_sequence) is int and type(sequence) is int and type(floor) is int
            and 0 <= floor <= old_sequence < sequence)


def action_target(frame, action):
    """Return an observed point in Frame's shared 1920x1080 design coordinates.

    Unknown pages, ambiguous labels and non-mobile frames fail closed.
    In-world interaction requires a separate verified mobile entry adapter.
    """
    if frame is None or frame.image.size != (1280, 720):
        return None
    page = frame.page.name
    if action == "back":
        if page == "END_MATCH_CONFIRM":
            label = frame.find("取消")
        elif page in _BACK_PAGES:
            label = frame.find("返回")
        else:
            return None
    elif action == "buy_experience" and page in ("BOARD", "BENCH_FULL") and not frame.shop_open:
        # The shared controller verifies budget, price, node and receipt.
        label = frame.find("购买经验", area=frame.board_layout.xp)
    elif action == "weekly_claim" and page == "WEEKLY":
        # Candidate control only; a mobile reward receipt is not yet verified.
        label = frame.find("一键领取")
    elif action == "weekly_close" and page == "REWARD_RECEIPT":
        label = frame.find("点击空白处关闭")
    else:
        return None
    return observed_point(frame, label)


def observed_point(frame, label):
    """Validate a visible label in a native touch frame before dispatch."""
    if frame is None or frame.image.size != (1280, 720):
        return None
    if label is None or not 0.70 <= label.confidence <= 1.0:
        return None
    x, y = label.point
    if not (isfinite(x) and isfinite(y) and 0 <= x < 1920 and 0 <= y < 1080):
        return None
    return x, y
