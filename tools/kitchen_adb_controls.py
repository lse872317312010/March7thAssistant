"""Bind the experimental cooking dispatcher to the existing ADB input API.

Only for an exclusive, already prepared touch_720 session. Locators must
observe fresh full 1280x720 game frames. No desktop layout, task registration,
or automatic input retry is introduced here.
"""
from tools.kitchen_touch_controls import SingleFingerDispatcher


def build_adb_dispatcher(input_handler, *, cancelled=lambda: False,
                         clock=None, wait=None):
    """Create one dispatcher per exclusive session, shared by all workers."""
    from module.automation.adb_input import AdbInput
    from module.game.adb_transport import RESOLUTION
    from utils.pause import pause_ctl

    if not isinstance(input_handler, AdbInput):
        raise TypeError("Cooking touch requires the ADB input backend")

    def pixel(point):
        # AdbInput expects pixels, not the normalized locator coordinates.
        return tuple(int(value * size) for value, size in zip(point, RESOLUTION))

    def stopped():
        return cancelled() or pause_ctl.is_paused() or pause_ctl.stop_requested

    def tap(point):
        return input_handler.mouse_click(*pixel(point))

    def down(point):
        return input_handler.mouse_down(*pixel(point))

    def drag(start, end, duration):
        return input_handler.mouse_drag(*pixel(start), *pixel(end), duration=duration)

    # Raw release must not enter a blocking pause checkpoint.
    # An unacknowledged release remains blocked; the current controller can
    # clear its pointer flag even if the device never acknowledged release.
    # In that case abandon this session and reconnect; do not replay input.
    options = {}
    if clock is not None:
        options["clock"] = clock
    if wait is not None:
        options["wait"] = wait
    return SingleFingerDispatcher(tap=tap, down=down, up=input_handler.mouse_up,
                                  drag=drag, cancelled=stopped, **options)
