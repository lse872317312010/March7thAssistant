"""Deterministic result-page stall replay, no game input or device."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks.weekly import currency_wars as shared


class Clock:
    def __init__(self):
        self.wall = 0.0
        self.paused_seconds = 0.0

    def monotonic(self):
        return self.wall

    def sleep(self, seconds):
        # Action steps supply the entire elapsed duration in this fixture.
        pass

    def advance(self, active, paused=0):
        self.wall += active + paused
        self.paused_seconds += paused


def frame(page=None, heading="结算", buttons=("下一页",)):
    page = shared.Page.MATCH_RESULT if page is None else page
    return SimpleNamespace(
        page=page, stage="1-1", result_heading=heading,
        result_buttons=lambda _: buttons, action_context=(page, "1-1", heading),
    )


class Replay:
    _recover_play_step = shared.CurrencyWars._recover_play_step
    _same_recovery_layer = staticmethod(shared.CurrencyWars._same_recovery_layer)

    def __init__(self, clock, steps, touch):
        self.clock = clock
        self.steps = iter(steps)
        self.ui_profile = "touch_720" if touch else "desktop"
        self.last_result_stage = "1-1"
        self.preparation_progress = 0
        self.result = True
        self.lineup = None
        self.weekly_reward_pending = False
        self.mode_confirmed = True
        self.checks = 0
        self.calls = 0
        self.battle_deadline = None
        self._escaped_pages = set()

    def _check_budget(self):
        self.checks += 1
        if self.checks > 12:
            raise AssertionError("Replay did not terminate")

    def _reset_supply(self):
        pass

    def _play_step(self, current):
        self.calls += 1
        active, paused, next_frame, error = next(self.steps)
        self.clock.advance(active, paused)
        self.observed = next_frame
        if error:
            raise error("Synthetic result-page failure")
        return next_frame

    def _recover_transit(self, before, error):
        if self.observed.action_context != before.action_context:
            return self.observed
        return None

    def _observe(self):
        return self.observed

    def run(self, first):
        with patch.object(shared, "time", self.clock), patch.object(shared, "pause_ctl", self.clock):
            return shared.CurrencyWars._play(self, first, resume_current=True)


class ResultStallTest(unittest.TestCase):
    def test_touch_paused_wall_time_is_not_stall(self):
        clock = Clock()
        current, home = frame(), frame(shared.Page.HOME)
        run = Replay(clock, [(10, 120, current, None), (10, 0, home, None)], True)
        self.assertIs(run.run(current), home)
        self.assertEqual(run.calls, 2)
        self.assertFalse(run.weekly_reward_pending)
        self.assertTrue(run.result)

    def test_touch_real_stall_stops_at_90_active_seconds(self):
        clock, current = Clock(), frame()
        run = Replay(clock, [(30, 0, current, None)] * 3, True)
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
            run.run(current)
        self.assertEqual(clock.wall, 90)
        self.assertEqual(run.calls, 3)
        self.assertTrue(run.weekly_reward_pending)
        self.assertTrue(run.result)

    def test_touch_new_verified_section_gets_fresh_window(self):
        clock = Clock()
        first, second, home = frame(), frame(heading="奖励"), frame(shared.Page.HOME)
        run = Replay(clock, [(89, 0, second, None), (89, 0, home, None)], True)
        self.assertIs(run.run(first), home)
        self.assertEqual(run.calls, 2)

    def test_desktop_repeated_failed_result_stops_after_180_active_seconds(self):
        clock, current = Clock(), frame()
        steps = [(60, 0, current, shared.CurrencyWarsReadTimeout)] * 4
        run = Replay(clock, steps, False)
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "180 秒"):
            run.run(current)
        # The first failed observation starts the stall clock at t=60.
        self.assertEqual(clock.wall, 240)
        self.assertEqual(run.calls, 4)
        self.assertTrue(run.result)

    def test_desktop_pause_and_confirmed_transition_are_not_stall(self):
        clock = Clock()
        current, home = frame(), frame(shared.Page.HOME)
        steps = [
            (1, 0, current, shared.CurrencyWarsReadTimeout),
            (10, 200, current, shared.CurrencyWarsReadTimeout),
            (1, 0, home, shared.CurrencyWarsReceiptTimeout),
        ]
        run = Replay(clock, steps, False)
        self.assertIs(run.run(current), home)
        self.assertEqual(run.calls, 3)
        self.assertTrue(run.result)


if __name__ == "__main__":
    unittest.main()
