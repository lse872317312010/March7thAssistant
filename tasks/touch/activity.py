"""Read-only activity journal discovery for the Android touch profile.

No click, navigation or reward claim is permitted by this module. Mobile
layout and reward receipts must be verified on-device before adding actions.
The supported titles mirror the desktop ActivityManager plus the kitchen event.
"""
from dataclasses import dataclass
from unicodedata import normalize


JOURNAL_MARKERS = frozenset(("旅情事记", "活动札记"))
CHECK_IN_EVENTS = ("巡星之礼", "巡光之礼", "庆典祝礼")
DOUBLE_REWARD_EVENTS = ("花藏繁生", "异器盈界", "异器盈界300%", "位面分裂", "位面分裂300%")
SPECIAL_EVENTS = ("欢闹厨房",)
EVENT_NAMES = CHECK_IN_EVENTS + DOUBLE_REWARD_EVENTS + SPECIAL_EVENTS


@dataclass(frozen=True)
class ActivityScan:
    confirmed: bool
    visible: tuple[str, ...] = ()


def _normalized(text):
    return "".join(normalize("NFKC", text).split())


def scan_activity_labels(rows, *, min_confidence=0.70):
    """Accept RapidOCR rows, reject unconfirmed pages and non-exact titles.

    Duplicate sidebar/detail labels are collapsed. Visibility is not evidence
    of an unclaimed reward. Unknown/partial titles never imply completion.
    """
    if not 0 <= min_confidence <= 1:
        raise ValueError("Invalid OCR confidence threshold")
    labels = set()
    for _, (text, confidence) in rows or ():
        if isinstance(text, str) and confidence >= min_confidence:
            labels.add(_normalized(text))
    if not JOURNAL_MARKERS.issubset(labels):
        return ActivityScan(False)
    return ActivityScan(True, tuple(name for name in EVENT_NAMES if name in labels))


def scan_current_activity_page():
    """Read the current 1280x720 touch frame without sending any game input.

    The caller must have already opened the journal in the device session.
    A confirmed page with no known titles is not proof that no events exist.
    Capture/OCR errors propagate to the existing task error handling.
    """
    from module.automation import auto
    from module.config import cfg
    from module.config.platform import get_ui_profile

    profile = get_ui_profile(cfg)
    if profile.name != "touch_720":
        raise ValueError("Activity probe requires touch_720")
    image, _, _ = auto.take_screenshot()
    if image is None or image.size != profile.resolution:
        return ActivityScan(False)
    auto.perform_ocr(raise_on_error=True)
    return scan_activity_labels(auto.ocr_result)
