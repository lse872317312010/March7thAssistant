"""Experimental S2 touch input targets. No keyboard simulation or guessed coordinates."""
from math import isfinite


# These are *candidate* labels, not claims of verified mobile UI coverage.
_BACK_PAGES = frozenset(("RANK", "MODES", "WEEKLY", "RAIL_SHOP", "HALO_DETAIL", "DETAIL", "PARTNER_DETAIL"))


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
            labels = ("取消",)
        elif page in _BACK_PAGES:
            labels = ("返回",)
        else:
            return None
    elif action == "buy_experience" and page in ("BOARD", "BENCH_FULL") and not frame.shop_open:
        # The shared controller verifies budget, price, node and receipt.
        labels = ("购买经验",)
    elif action == "weekly_claim" and page == "WEEKLY":
        # Candidate control only; a mobile reward receipt is not yet verified.
        labels = ("一键领取",)
    elif action == "weekly_close" and page == "REWARD_RECEIPT":
        labels = ("点击空白处关闭",)
    else:
        return None
    label = frame.find(*labels)
    if label is None or not 0.70 <= label.confidence <= 1.0:
        return None
    x, y = label.point
    if not (isfinite(x) and isfinite(y) and 0 <= x < 1920 and 0 <= y < 1080):
        return None
    return x, y
