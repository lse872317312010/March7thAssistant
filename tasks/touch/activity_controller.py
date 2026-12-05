"""Experimental single-event controller; not registered in Android task entries.

The caller must supply adapters explicitly. In particular, the candidate mobile
navigation is not a verified default for spending operations.
"""
from dataclasses import dataclass

from tasks.touch.activity import CHECK_IN_EVENTS, DOUBLE_REWARD_EVENTS, EVENT_NAMES
from tasks.touch.activity_receipt import DoubleDropResult


@dataclass(frozen=True)
class ActivityResult:
    event: str
    status: str
    bonus: DoubleDropResult | None = None


def run_activity(event, config, *, reopen_event, claim_check_in, run_double_drop,
                 max_attempts, prepare_instance=None):
    """Run one enabled, explicitly selected event, never automatically retry.

    Reuse existing navigation, sign-in and bounded bonus-drop receipt adapters.
    The controller deliberately does not close reward popups, enumerate events,
    or schedule another spending batch. Exceptions propagate to the caller;
    no exception is considered a successful reward. Bonus drops require an
    explicit departure adapter, forwarded without invoking it here; the
    bounded runner owns the departure and independent screen confirmation.
    """
    if event not in EVENT_NAMES:
        raise ValueError("Unknown event")
    if type(max_attempts) is not int or max_attempts <= 0:
        raise ValueError("A positive explicit attempt cap is required")
    if not getattr(config, "activity_enable", False):
        return ActivityResult(event, "disabled")

    if event in CHECK_IN_EVENTS:
        flag = "activity_dailycheckin_enable"
    elif event == "花藏繁生":
        flag = "activity_gardenofplenty_enable"
    elif event in ("异器盈界", "异器盈界300%"):
        flag = "activity_realmofthestrange_enable"
    elif event in DOUBLE_REWARD_EVENTS:
        # Ornament payment selection is not verified on mobile.
        return ActivityResult(event, "unsupported_payment")
    else:
        return ActivityResult(event, "unsupported_event")

    if not getattr(config, flag, False):
        return ActivityResult(event, "disabled")
    action = claim_check_in if event in CHECK_IN_EVENTS else run_double_drop
    if not callable(reopen_event) or not callable(action):
        raise ValueError("Explicit activity adapters are required")

    if event not in CHECK_IN_EVENTS and not callable(prepare_instance):
        raise ValueError("Explicit activity departure adapter is required")

    if reopen_event(event) is not True:
        return ActivityResult(event, "navigation_unconfirmed")
    if event in CHECK_IN_EVENTS:
        return ActivityResult(event, claim_check_in(event))

    result = run_double_drop(event, max_attempts=max_attempts, reopen_event=reopen_event,
                             prepare_instance=prepare_instance)
    if result is None:
        return ActivityResult(event, "no_plan_or_unconfirmed")
    if not isinstance(result, DoubleDropResult):
        raise TypeError("Expected DoubleDropResult")
    return ActivityResult(event, result.status, result)


def run_visible_activity(event, *, max_attempts, prepare_instance=None):
    """Compose the candidate device adapters for one explicit mobile event.

    Not a released task entry. Bonus drops still require a caller-supplied,
    independently verified departure route; no fallback to desktop navigation.
    """
    from module.config import cfg
    from module.config.platform import get_ui_profile
    from tasks.touch.activity import run_selected_double_drop, run_visible_check_in
    from tasks.touch.activity_navigation import reopen_visible_event

    if get_ui_profile(cfg).name != "touch_720":
        raise ValueError("Activity action requires touch_720")
    return run_activity(event, cfg, reopen_event=reopen_visible_event,
                        claim_check_in=run_visible_check_in,
                        run_double_drop=run_selected_double_drop,
                        max_attempts=max_attempts, prepare_instance=prepare_instance)
