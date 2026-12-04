"""Experimental single-finger cooking dispatch; no mobile layout assumptions."""
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from threading import Lock
from time import monotonic, sleep

from tools.kitchen_controls import CookingAction


class DispatchResult(str, Enum):
    BUSY = "busy"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    UNCONFIRMED = "unconfirmed"
    SENT = "sent"  # transport acknowledgement, NOT a game receipt
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class TouchTarget:
    scene: str
    start: tuple[float, float]
    end: tuple[float, float] | None = None


def _valid_point(point):
    return (isinstance(point, tuple) and len(point) == 2
            and all(type(v) in (int, float) and isfinite(v) and 0 <= v < 1 for v in point))


def _stable(first, second):
    if not all(isinstance(t, TouchTarget) and isinstance(t.scene, str) and t.scene
               and _valid_point(t.start) and (t.end is None or _valid_point(t.end))
               for t in (first, second)):
        return False
    if first.scene != second.scene or (first.end is None) != (second.end is None):
        return False
    pairs = [(first.start, second.start)]
    if first.end is not None:
        pairs.append((first.end, second.end))
    return all(max(abs(a - b) for a, b in zip(p, q)) <= .015 for p, q in pairs)


class SingleFingerDispatcher:
    """One instance per exclusive kitchen session, shared by all worker threads.

    Callbacks use normalized touch coordinates. Each locator must obtain a fresh
    mobile observation, identify the current scene and a unique verified control.
    No pending queue: competing operations must re-observe after BUSY. Raw up
    must bypass pause guards. The caller must confirm the game receipt after SENT.
    This module deliberately does not provide any live locator or task entry.
    """

    def __init__(self, *, tap, down, up, drag, cancelled, clock=monotonic, wait=sleep):
        self._tap, self._down, self._up, self._drag = tap, down, up, drag
        self._cancelled, self._clock, self._wait = cancelled, clock, wait
        self._owner = Lock()
        self._blocked = False

    def _release(self):
        # Latch even if release raises: no further dispatch until explicit recovery.
        self._blocked = True
        try:
            if self._up() is True:
                self._blocked = False
        except Exception:
            return False
        return not self._blocked

    def recover_release(self):
        """Report release state without re-sending an unconfirmed UP.

        After a failed release, abandon the session and create a new dispatcher
        only after the device controller has been closed and prepared again.
        A local dispatcher cannot establish that a physical pointer is released.
        """
        if not self._owner.acquire(blocking=False):
            return DispatchResult.BUSY
        try:
            return DispatchResult.BLOCKED if self._blocked else DispatchResult.SENT
        finally:
            self._owner.release()

    def dispatch(self, locate, *, hold=0., drag_duration=.5):
        if not isfinite(hold) or not 0 <= hold <= 7.2:
            raise ValueError("Invalid cooking hold duration")
        if not isfinite(drag_duration) or not 0 < drag_duration <= 5:
            raise ValueError("Invalid cooking drag duration")
        if not self._owner.acquire(blocking=False):
            return DispatchResult.BUSY
        try:
            if self._blocked:
                return DispatchResult.BLOCKED
            if self._cancelled():
                return DispatchResult.CANCELLED
            first = locate()
            if self._cancelled():
                return DispatchResult.CANCELLED
            second = locate()
            if not _stable(first, second) or (hold and second.end is not None):
                return DispatchResult.UNCONFIRMED
            if self._cancelled():
                return DispatchResult.CANCELLED
            if hold:
                delivered = False
                try:
                    if self._down(second.start) is True:
                        until = self._clock() + hold
                        while not self._cancelled():
                            remaining = until - self._clock()
                            if remaining <= 0:
                                delivered = True
                                break
                            self._wait(min(.05, remaining))
                finally:
                    released = self._release()
                return DispatchResult.SENT if delivered and released else DispatchResult.UNCERTAIN
            delivered = False
            try:
                if second.end is None:
                    delivered = self._tap(second.start) is True
                else:
                    delivered = self._drag(second.start, second.end, drag_duration) is True
            finally:
                if not delivered:
                    self._release()
            return DispatchResult.SENT if delivered else DispatchResult.UNCERTAIN
        finally:
            self._owner.release()


_HOLD_ACTIONS = frozenset((CookingAction.MIX, CookingAction.REFILL_STRAWBERRY,
                           CookingAction.REFILL_BLUEBERRY, CookingAction.REFILL_TOFU))


def send_cooking_action(dispatcher, observe, action, *, hold=0.):
    """Resolve semantic button actions; drag endpoints use dispatcher directly."""
    action = CookingAction(action)
    if (hold > 0 and action not in _HOLD_ACTIONS) or (action == CookingAction.MIX and hold <= 0):
        raise ValueError("Invalid hold for cooking action")

    def locate():
        target = observe(action)
        return target if isinstance(target, TouchTarget) and target.end is None else None

    return dispatcher.dispatch(locate, hold=hold)
