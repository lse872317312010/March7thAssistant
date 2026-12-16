"""Shared cooking intent vocabulary; desktop shortcuts are not touch targets."""
from enum import Enum


class CookingAction(str, Enum):
    ENTER_RESTOCK = "enter-restock"
    LEAVE_RESTOCK = "leave-restock"
    REFILL_STRAWBERRY = "refill-strawberry"
    REFILL_BLUEBERRY = "refill-blueberry"
    REFILL_TOFU = "refill-tofu"
    MIX = "mix"
    COLLECT_MIXER = "collect-mixer"
    TAKE_PLATE = "take-plate"
    ADD_SCOOP = "add-scoop"
    ADD_STRAWBERRY = "add-strawberry"
    ADD_BLUEBERRY = "add-blueberry"
    ADD_TOFU = "add-tofu"
    FISH_STATION = "fish-station"
    FINISH_PLATE = "finish-plate"


_DESKTOP_KEYS = {
    CookingAction.ENTER_RESTOCK: "r",
    CookingAction.LEAVE_RESTOCK: "r",
    CookingAction.REFILL_STRAWBERRY: "3",
    CookingAction.REFILL_BLUEBERRY: "4",
    CookingAction.REFILL_TOFU: "e",
    CookingAction.MIX: "1",
    CookingAction.COLLECT_MIXER: "1",
    CookingAction.TAKE_PLATE: "tab",
    CookingAction.ADD_SCOOP: "2",
    CookingAction.ADD_STRAWBERRY: "3",
    CookingAction.ADD_BLUEBERRY: "4",
    CookingAction.ADD_TOFU: "e",
    CookingAction.FISH_STATION: "q",
    CookingAction.FINISH_PLATE: "space",
}

_PRODUCTION = {key: action for action, key in _DESKTOP_KEYS.items() if action in {
    CookingAction.COLLECT_MIXER, CookingAction.TAKE_PLATE, CookingAction.ADD_SCOOP,
    CookingAction.ADD_STRAWBERRY, CookingAction.ADD_BLUEBERRY, CookingAction.ADD_TOFU,
    CookingAction.FISH_STATION, CookingAction.FINISH_PLATE,
}}
_REFILL = {"3": CookingAction.REFILL_STRAWBERRY, "4": CookingAction.REFILL_BLUEBERRY,
           "e": CookingAction.REFILL_TOFU}


def production_action(key):
    """Translate the existing production scheduler's keyboard tokens at its boundary."""
    return _PRODUCTION[key]


def refill_action(key):
    return _REFILL[key]


def desktop_key(action):
    return _DESKTOP_KEYS[CookingAction(action)]


def send_desktop_action(send, action, *, duration=.05, phase="tap", pause=True):
    """Preserve the upstream input method, duration and pause contract.

    Only the mixer and refill controls currently use split down/up operations.
    Cleanup must use the existing raw release callback so stop cannot swallow it.
    """
    action = CookingAction(action)
    key = desktop_key(action)
    if phase == "tap":
        if action == CookingAction.MIX:
            raise ValueError("Mixer requires a bounded hold")
        return send("press_key", key, wait_time=duration, pause=pause)
    if phase == "down" and action in (CookingAction.MIX, *_REFILL.values()):
        return send("press_key_down", key, pause=pause)
    raise ValueError("Unsupported cooking action phase")
