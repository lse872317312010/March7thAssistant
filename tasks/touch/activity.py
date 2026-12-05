"""Android activity discovery and experimental visible sign-in flow.

The flow is deliberately not registered in the Android task entry until
mobile journal navigation, layout and reward receipts have been verified.
"""
from dataclasses import dataclass
import re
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


@dataclass(frozen=True)
class ActivityLabel:
    text: str
    point: tuple[float, float]


@dataclass(frozen=True)
class ActivityFrame:
    labels: tuple[ActivityLabel, ...]

    @classmethod
    def from_ocr(cls, image_size, rows):
        if image_size != (1280, 720):
            return cls(())
        width, height = image_size
        labels = []
        for box, (text, confidence) in rows or ():
            if not isinstance(text, str) or not 0.70 <= confidence <= 1.0 or box is None or not len(box):
                continue
            x = sum(p[0] for p in box) / len(box) / width
            y = sum(p[1] for p in box) / len(box) / height
            if 0 <= x < 1 and 0 <= y < 1:
                labels.append(ActivityLabel(_normalized(text), (x, y)))
        return cls(tuple(labels))

    @property
    def journal(self):
        return JOURNAL_MARKERS.issubset(label.text for label in self.labels)

    def unique(self, names, *, region="all"):
        # Candidate side/detail split; validate against real touch journal frames.
        candidates = [
            label for label in self.labels if label.text in names
            and (region == "all" or (label.point[0] < 0.40 if region == "side" else label.point[0] >= 0.40))
        ]
        return candidates[0].point if len(candidates) == 1 else None

    @property
    def reward_overlay(self):
        # A single or duplicate OCR marker is enough to block input, but
        # not enough to prove that a reward was received.
        return any(label.text in ("获得物品", "获得奖励", "点击空白处关闭", "点击空白处继续")
                   for label in self.labels)

    @property
    def reward_receipt(self):
        return (self.unique(("获得物品", "获得奖励")) is not None
                and self.unique(("点击空白处关闭", "点击空白处继续")) is not None)


def _stable_target(first, second):
    return first is not None and second is not None and max(abs(a - b) for a, b in zip(first, second)) <= 0.015


def selected_event(frame, event):
    """The exact detail title must be unique and no other known event visible there."""
    return (event in EVENT_NAMES and frame.journal and not frame.reward_overlay
            and frame.unique((event,), region="detail") is not None
            and not any(label.point[0] >= 0.40 and label.text in EVENT_NAMES
                        and label.text != event for label in frame.labels))


def claim_visible_check_in(event, *, observe, tap, wait, attempts=12):
    """Select and claim a visible sign-in once, with fresh-frame checks.

    Returns a diagnostic status; "claimed" requires two consecutive stable
    reward overlay observations, not a device-verified event-specific receipt.
    No repeated claim after a missing receipt. No generic "confirm" buttons.
    The user must already be in the activity journal.
    """
    if event not in CHECK_IN_EVENTS:
        raise ValueError("Only sign-in activities are supported")
    if type(attempts) is not int or not 1 <= attempts <= 60:
        raise ValueError("Invalid observation limit")

    def selected(frame):
        return selected_event(frame, event)

    def select_target(frame):
        return frame.unique((event,), region="side") if frame.journal and not frame.reward_overlay else None

    def claim_target(frame):
        if not selected(frame) or frame.reward_overlay:
            return None
        return frame.unique(("领取", "领取奖励"), region="detail")

    frame = observe()
    if not frame.journal or frame.reward_overlay:
        return "journal_unconfirmed"
    if not selected(frame):
        first = select_target(frame)
        wait()
        frame = observe()
        second = select_target(frame)
        if not _stable_target(first, second):
            return "event_unconfirmed"
        if tap(second) is not True:
            return "selection_unconfirmed"
        for _ in range(attempts):
            wait()
            frame = observe()
            if frame.reward_overlay:
                return "selection_unconfirmed"
            if selected(frame):
                break
        else:
            return "selection_unconfirmed"
    first = claim_target(frame)
    wait()
    frame = observe()
    second = claim_target(frame)
    if not _stable_target(first, second):
        return "claim_unconfirmed"
    # A rejected/stale input (including upstream auto-wake) is not a claim.
    # Do not attribute a later unrelated reward popup to an unconfirmed tap.
    if tap(second) is not True:
        return "claim_dispatch_unconfirmed"
    previous = None
    for _ in range(attempts):
        wait()
        frame = observe()
        if not frame.reward_receipt:
            previous = None
            continue
        current = (frame.unique(("获得物品", "获得奖励")),
                   frame.unique(("点击空白处关闭", "点击空白处继续")))
        if previous is not None and all(_stable_target(a, b) for a, b in zip(previous, current)):
            return "claimed"
        previous = current
    return "receipt_unconfirmed"


def run_visible_check_in(event):
    """Device adapter for an already-open journal; not a released task entry."""
    import time

    from module.automation import auto
    from module.automation.automation import screenshot_retry_timeout
    from module.config import cfg
    from module.config.platform import get_ui_profile
    from utils.pause import pause_ctl

    if get_ui_profile(cfg).name != "touch_720":
        raise ValueError("Activity action requires touch_720")

    def observe():
        pause_ctl.checkpoint()
        with screenshot_retry_timeout(3):
            image, _, _ = auto.take_screenshot()
            if image is None or image.size != (1280, 720):
                return ActivityFrame(())
            auto.perform_ocr(raise_on_error=True)
        return ActivityFrame.from_ocr(image.size, auto.ocr_result)

    def tap(point):
        pause_ctl.checkpoint()
        return auto.click_element((*point, 0, 0), "crop", take_screenshot=False, need_ocr=False)

    return claim_visible_check_in(event, observe=observe, tap=tap, wait=lambda: time.sleep(0.35))


@dataclass(frozen=True)
class DoubleDropQuota:
    event: str
    remaining: int
    total: int


def read_double_drop_quota(frame, event):
    """Read a quota only on an unambiguous selected event detail panel.

    Require the counter label and ratio in the same OCR line. Split or
    ambiguous counters stay unknown until mobile capture evidence is available.
    """
    if event not in DOUBLE_REWARD_EVENTS or not selected_event(frame, event):
        return None
    matches = []
    for label in frame.labels:
        if label.point[0] < 0.40:
            continue
        if match := re.fullmatch(r"奖励剩余次数[:：]?(\d{1,3})/(\d{1,3})", label.text):
            matches.append(tuple(map(int, match.groups())))
        elif "奖励剩余次数" in label.text:
            # A second unreadable counter is ambiguity, not missing evidence.
            return None
    if len(matches) != 1:
        return None
    remaining, total = matches[0]
    if not 0 <= remaining <= total or total <= 0:
        return None
    return DoubleDropQuota(event, remaining, total)


def plan_double_drop(first, second, event, config, *, max_attempts):
    """Return (instance_type, instance_name, attempts) or None.

    Use the existing desktop activity enable flags and configured instance.
    Require two identical quota readings and an explicit per-run cap.
    This does not authorize spending additional resources.
    """
    if type(max_attempts) is not int or max_attempts <= 0:
        raise ValueError("A positive explicit attempt cap is required")
    quota = read_double_drop_quota(first, event)
    if quota is None or quota != read_double_drop_quota(second, event) or not quota.remaining:
        return None
    from module.instance_limits import GOLDEN_CALYX, CRIMSON_CALYX, CAVERN, ORNAMENT

    if event == "花藏繁生":
        if not getattr(config, "activity_gardenofplenty_enable", False):
            return None
        kind = getattr(config, "activity_gardenofplenty_instance_type", None)
        if kind not in (GOLDEN_CALYX, CRIMSON_CALYX):
            return None
    elif event in ("异器盈界", "异器盈界300%"):
        if not getattr(config, "activity_realmofthestrange_enable", False):
            return None
        kind = CAVERN
    else:
        if not getattr(config, "activity_planarfissure_enable", False):
            return None
        kind = ORNAMENT
    name = config.instance_names.get(kind)
    if not isinstance(name, str) or not name.strip() or name == "无":
        return None
    return kind, name, min(quota.remaining, max_attempts)


def run_selected_double_drop(event, *, max_attempts, reopen_event=None, prepare_instance=None):
    """Experimental adapter for an already-selected mobile event.

    Return None if no authorized plan or verified navigation adapters are
    supplied; otherwise return the bounded batch and independent quota receipt.
    prepare_instance must leave the selected journal without spending power;
    reopen_event must return to the exact selected event. Neither has a default.
    Never register this adapter until mobile evidence gates are satisfied.
    """
    if not callable(reopen_event) or not callable(prepare_instance):
        return None
    import time

    from module.automation import auto
    from module.automation.automation import screenshot_retry_timeout
    from module.config import cfg
    from module.config.platform import get_ui_profile
    from tasks.touch import power
    from module.screen import screen
    from tasks.touch.activity_receipt import DoubleDropResult, execute_quota_batch
    from utils.pause import pause_ctl

    if get_ui_profile(cfg).name != "touch_720":
        raise ValueError("Activity action requires touch_720")

    def observe():
        pause_ctl.checkpoint()
        with screenshot_retry_timeout(3):
            image, _, _ = auto.take_screenshot()
            if image is None or image.size != (1280, 720):
                return ActivityFrame(())
            auto.perform_ocr(raise_on_error=True)
        return ActivityFrame.from_ocr(image.size, auto.ocr_result)

    first = observe()
    time.sleep(0.35)
    second = observe()
    plan = plan_double_drop(first, second, event, cfg, max_attempts=max_attempts)
    if plan is None:
        return None
    if plan[0] == power.ORNAMENT:
        return None  # Payment selection is not yet verified on mobile.
    quota = read_double_drop_quota(first, event)
    # The touch graph does not contain the journal. Never hand an unknown
    # journal screen to the normal power runner's recovery/navigation logic.
    unconfirmed = DoubleDropResult("departure_unconfirmed", plan[2], None, quota.remaining)
    if prepare_instance(event) is not True:
        return unconfirmed
    departure = observe()
    if (not departure.labels or departure.journal or departure.reward_overlay
            or not screen.get_current_screen(autotry=False, take_screenshot=False)
            or screen.current_screen not in ("main", "guide3")):
        return unconfirmed
    return execute_quota_batch(
        quota, plan,
        run_instance=power.run_event_instance, reopen_event=reopen_event,
        read_quota=lambda name: read_double_drop_quota(observe(), name),
        wait=lambda: time.sleep(0.35),
    )
