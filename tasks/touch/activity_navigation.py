"""Experimental journal navigation using existing touch screen graph edges.

No PC assets, fixed journal coordinates, scrolling, or blind recovery. The
journal entry label and detail layout are candidates pending device evidence.
"""
from dataclasses import dataclass

from tasks.touch.activity import ActivityFrame, EVENT_NAMES, _stable_target, selected_event


# Only navigation edges already present in touch_720/screens.json.
_MENU_EDGES = {
    "calyx": "main", "cavern": "main", "guide3": "guide2",
    "guide2": "main", "main": "menu",
}
_ENTRY = ("旅情事记",)


@dataclass(frozen=True)
class NavigationFrame:
    screen: str | None
    activity: ActivityFrame


def reopen_event(event, *, observe, switch_edge, tap, wait, attempts=12):
    """Navigate once per edge/control, confirming each transition.

    Return True only when two consecutive frames show the exact selected event.
    Unknown pages and overlays are not recovered; no reward is claimed here.
    A rejected dispatch (including auto-wake) stops this invocation even if
    a later frame might happen to show the intended page.
    """
    if event not in EVENT_NAMES:
        raise ValueError("Unknown event")
    if type(attempts) is not int or not 1 <= attempts <= 60:
        raise ValueError("Invalid observation limit")

    def poll(predicate):
        for _ in range(attempts):
            wait()
            seen = observe()
            if seen.activity.reward_overlay:
                return None
            if predicate(seen):
                return seen
        return None

    current = observe()
    visited = set()
    while not current.activity.journal:
        if current.activity.reward_overlay:
            return False
        origin = current.screen
        if origin == "menu":
            first = current.activity.unique(_ENTRY)
            wait()
            current = observe()
            if current.activity.reward_overlay:
                return False
            if current.activity.journal:
                break
            if current.screen != "menu":
                return False
            second = current.activity.unique(_ENTRY)
            if not _stable_target(first, second):
                return False
            if tap(second) is not True:
                return False
            current = poll(lambda f: f.activity.journal)
            if current is None:
                return False
            break
        target = _MENU_EDGES.get(origin)
        if target is None or origin in visited:
            return False
        visited.add(origin)
        wait()
        current = observe()
        if current.activity.reward_overlay:
            return False
        if current.activity.journal:
            break
        if current.screen != origin:
            return False
        if switch_edge(origin, target) is not True:
            return False
        current = poll(lambda f: f.screen == target or f.activity.journal)
        if current is None:
            return False

    if current.activity.reward_overlay:
        return False
    if not selected_event(current.activity, event):
        first = current.activity.unique((event,), region="side")
        wait()
        current = observe()
        if not current.activity.journal or current.activity.reward_overlay:
            return False
        if not selected_event(current.activity, event):
            second = current.activity.unique((event,), region="side")
            if not _stable_target(first, second):
                return False
            if tap(second) is not True:
                return False
            current = poll(lambda f: selected_event(f.activity, event))
            if current is None:
                return False
    wait()
    return selected_event(observe().activity, event)


def reopen_visible_event(event):
    """Device adapter, intentionally not registered or automatically invoked."""
    import time

    from module.automation import auto
    from module.automation.automation import screenshot_retry_timeout
    from module.config import cfg
    from module.config.platform import get_ui_profile
    from module.screen import screen
    from utils.pause import pause_ctl

    if get_ui_profile(cfg).name != "touch_720":
        raise ValueError("Activity navigation requires touch_720")

    def observe():
        pause_ctl.checkpoint()
        with screenshot_retry_timeout(3):
            image, _, _ = auto.take_screenshot()
            if image is None or image.size != (1280, 720):
                return NavigationFrame(None, ActivityFrame(()))
            auto.perform_ocr(raise_on_error=True)
            frame = ActivityFrame.from_ocr(image.size, auto.ocr_result)
            if frame.journal or frame.reward_overlay:
                return NavigationFrame(None, frame)
            known = screen.get_current_screen(autotry=False, take_screenshot=False)
            return NavigationFrame(screen.current_screen if known else None, frame)

    def switch_edge(origin, target):
        pause_ctl.checkpoint()
        if _MENU_EDGES.get(origin) != target or screen.current_screen != origin:
            return False
        # Use the upstream graph operation, then our bounded receipt poll.
        if not screen.can_change_from(origin, target):
            return False
        return screen.perform_operations(screen.get_operations(origin, target),
                                         require_confirmation=True)

    def tap(point):
        pause_ctl.checkpoint()
        return auto.click_element((*point, 0, 0), "crop", take_screenshot=False, need_ocr=False)

    return reopen_event(event, observe=observe, switch_edge=switch_edge, tap=tap,
                        wait=lambda: time.sleep(0.35))
