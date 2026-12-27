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


def frame(page=None, heading="对局评价", buttons=("下一页",), *, sequence=None, floor=0):
    # Cache page/stage so a synthetic frame never invokes screenshot recognition.
    # Result headings, actions, and action_context use the production OCR model.
    page = shared.Page.MATCH_RESULT if page is None else page
    labels = [shared.ui.Label(title, (960, 180 + i * 30))
              for i, title in enumerate((heading or "").split("|")) if title]
    if heading == "职级提升":
        labels.append(shared.ui.Label("黑铁", (960, 770)))
    labels += [shared.ui.Label(button, (960 + i * 140, 950))
               for i, button in enumerate(buttons)]
    image = None if sequence is None else SimpleNamespace(
        info={"adb_frame_seq": sequence, "adb_input_floor": floor})
    f = shared.ui.Frame(image, tuple(labels))
    f.page, f.stage = page, "1-1"
    return f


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


class ConfirmedReplay(Replay):
    """Exercise the actual result-page receipt predicate with synthetic OCR rows."""

    _result_page = shared.CurrencyWars._result_page
    _recover_transit = shared.CurrencyWars._recover_transit
    if hasattr(shared.CurrencyWars, "_distinct_result_heading"):
        _distinct_result_heading = staticmethod(shared.CurrencyWars._distinct_result_heading)

    def __init__(self, clock, steps, touch=True):
        super().__init__(clock, steps, touch)
        self.observations = []
        self.clicks = 0
        self.confirmed_calls = {0}

    def _supports_board_and_result_frame(self, current):
        return True

    def _record_match_result(self, current):
        # The timer fixture starts with a previously recorded win.
        pass

    def _wait(self, predicate, seconds):
        for active, paused, current, error in self.steps:
            self.clock.advance(active, paused)
            self.observed = current
            if error:
                raise error("Synthetic observation failure")
            accepted = predicate(current)
            self.observations.append((current, accepted))
            if accepted:
                return current
        return None

    def _click_to(self, current, target, after, message, **kwargs):
        self.clicks += 1
        assert target(current) is not None
        advanced = self._wait(after, kwargs["seconds"])
        if advanced is None:
            raise shared.CurrencyWarsReceiptTimeout(message)
        return advanced

    def _play_step(self, current):
        # First call obtains a real receipt, then subsequent reobservations use
        # the outer replay so the renewed deadline is tested past second 90.
        if self.calls in self.confirmed_calls:
            self.calls += 1
            return self._result_page(current)
        return super()._play_step(current)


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

    def test_touch_missing_heading_does_not_renew_deadline(self):
        clock = Clock()
        first, missed, home = frame(), frame(heading=None), frame(shared.Page.HOME)
        self.assertEqual(first.result_heading, "对局评价")
        self.assertIsNone(missed.result_heading)
        self.assertEqual(first.action_context, missed.action_context)
        run = Replay(clock, [(89, 0, missed, None), (1, 0, first, None), (1, 0, home, None)], True)
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
            run.run(first)
        self.assertEqual(clock.wall, 90)
        self.assertEqual(run.calls, 2)
        self.assertTrue(run.weekly_reward_pending)
        self.assertTrue(run.result)

    def test_touch_unconfirmed_new_heading_does_not_renew_deadline(self):
        clock = Clock()
        first, second, home = frame(), frame(heading="职级提升"), frame(shared.Page.HOME)
        self.assertEqual(second.result_heading, "职级提升")
        run = Replay(clock, [(89, 0, second, None), (1, 0, second, None), (1, 0, home, None)], True)
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
            run.run(first)
        self.assertEqual(clock.wall, 90)
        self.assertTrue(run.weekly_reward_pending)

    def test_touch_new_verified_section_gets_fresh_window(self):
        clock = Clock()
        first = frame(heading="对局评价|对局胜利")
        partial = frame(heading="对局胜利")
        missed = frame(heading=None)
        second, home = frame(heading="职级提升"), frame(shared.Page.HOME)
        self.assertEqual(first.action_context, second.action_context)
        self.assertEqual(second.result_heading, "职级提升")
        run = ConfirmedReplay(clock, [
            (20, 0, partial, None), (20, 0, missed, None),
            (49, 0, second, None), (11, 0, second, None), (78, 0, home, None),
        ])
        self.assertIs(run.run(first), home)
        self.assertEqual([accepted for _, accepted in run.observations], [False, False, True])
        self.assertEqual(run.calls, 3)
        self.assertEqual(clock.wall, 178)
        self.assertFalse(run.weekly_reward_pending)

    def test_touch_secondary_only_fallback_does_not_renew_deadline(self):
        clock = Clock()
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        missed1 = frame(buttons=("返回货币战争",), sequence=71, floor=69)
        missed2 = frame(buttons=("返回货币战争",), sequence=72, floor=69)
        restored = frame(buttons=("下一页", "返回货币战争"), sequence=73, floor=69)
        run = ConfirmedReplay(clock, [
            (40, 0, missed1, None), (49, 0, missed2, None),
            (1, 0, restored, None), (1, 0, frame(shared.Page.HOME), None),
        ])
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
            run.run(first)
        self.assertEqual([accepted for _, accepted in run.observations], [False, True])
        self.assertEqual(clock.wall, 90)
        self.assertEqual(run.calls, 2)
        self.assertTrue(run.result)
        self.assertTrue(run.weekly_reward_pending)

    def test_touch_secondary_only_fallback_keeps_retry_eligibility_not_receipt(self):
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        missed1 = frame(buttons=("返回货币战争",), sequence=71, floor=69)
        missed2 = frame(buttons=("返回货币战争",), sequence=72, floor=69)
        run = ConfirmedReplay(Clock(), [(1, 0, missed1, None), (1, 0, missed2, None)])
        self.assertIs(run._result_page(first), missed2)
        self.assertEqual([accepted for _, accepted in run.observations], [False, True])
        self.assertIsNone(getattr(run, "_confirmed_touch_result", None))

    def test_touch_secondary_only_fallback_rejects_duplicate_and_old_display(self):
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        missed = frame(buttons=("返回货币战争",), sequence=71, floor=69)
        for stale in (
            frame(buttons=("返回货币战争",), sequence=71, floor=69),
            frame(buttons=("返回货币战争",), sequence=72, floor=72),
            frame(buttons=("下一页", "返回货币战争"), sequence=72, floor=69),
        ):
            with self.subTest(metadata=stale.image.info, buttons=stale.result_buttons((520, 735, 1900, 1055))):
                run = ConfirmedReplay(Clock(), [(1, 0, missed, None), (1, 0, stale, None)])
                with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
                    run._result_page(first)
                self.assertEqual([accepted for _, accepted in run.observations], [False, False])
                self.assertIsNone(getattr(run, "_confirmed_touch_result", None))
                self.assertTrue(run.result)
                self.assertTrue(run.weekly_reward_pending)

    def test_touch_positive_new_control_gets_fresh_window(self):
        clock = Clock()
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        advanced = frame(buttons=("前往结算",), sequence=71, floor=69)
        home = frame(shared.Page.HOME)
        run = ConfirmedReplay(clock, [
            (89, 0, advanced, None), (11, 0, advanced, None), (78, 0, home, None),
        ])
        self.assertIs(run.run(first), home)
        self.assertEqual(clock.wall, 178)
        self.assertFalse(run.weekly_reward_pending)
        self.assertTrue(run.result)

    def test_touch_delayed_secondary_fallback_is_not_progress(self):
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        missed1 = frame(buttons=("返回货币战争",), sequence=71, floor=69)
        missed2 = frame(buttons=("返回货币战争",), sequence=72, floor=69)
        run = ConfirmedReplay(Clock(), [(1, 0, missed1, None), (1, 0, missed2, None)])
        with patch.object(run, "_click_to", side_effect=shared.CurrencyWarsReceiptTimeout("late")):
            self.assertIs(run._result_page(first), missed2)
        self.assertIsNone(getattr(run, "_confirmed_touch_result", None))
        self.assertEqual([accepted for _, accepted in run.observations], [False, True])

    def test_touch_new_heading_with_known_secondary_is_positive_progress(self):
        first = frame(buttons=("下一页", "返回货币战争"), sequence=70, floor=69)
        advanced = frame(heading="职级提升", buttons=("返回货币战争",), sequence=71, floor=69)
        run = ConfirmedReplay(Clock(), [(1, 0, advanced, None)])
        self.assertIs(run._result_page(first), advanced)
        self.assertIs(run._confirmed_touch_result, advanced)

    def test_touch_recovery_heading_restoration_is_not_receipt(self):
        clock = Clock()
        first, missed = frame(), frame(heading=None)
        run = ConfirmedReplay(clock, [(1, 0, first, None)])
        self.assertIsNone(run._recover_transit(missed, "OCR heading restoration"))
        self.assertEqual([accepted for _, accepted in run.observations], [False])

    def test_touch_confirmed_recovery_with_new_control_is_receipt(self):
        clock = Clock()
        first = frame(heading=None)
        second = frame(heading=None, buttons=("前往结算",))
        run = ConfirmedReplay(clock, [(1, 0, second, None)])
        self.assertIs(run._recover_transit(first, "Delayed next-page receipt"), second)
        self.assertIs(getattr(run, "_confirmed_touch_result", None), second)

    def test_touch_revisited_confirmed_section_does_not_renew_again(self):
        clock = Clock()
        first, second = frame(), frame(heading="职级提升")
        run = ConfirmedReplay(clock, [
            (89, 0, second, None), (89, 0, first, None), (1, 0, first, None),
        ])
        run.confirmed_calls = {0, 1}
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "已保留现场"):
            run.run(first)
        self.assertEqual(clock.wall, 179)
        self.assertEqual(run.calls, 3)
        self.assertTrue(run.weekly_reward_pending)

    def test_touch_missing_buttons_preserves_result_without_clicking(self):
        current = frame(buttons=())
        run = ConfirmedReplay(Clock(), [])
        with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "周奖励待核对"):
            run._result_page(current)
        self.assertEqual(run.clicks, 0)
        self.assertTrue(run.result)
        self.assertTrue(run.weekly_reward_pending)

    def test_touch_uncertain_release_does_not_retry_result(self):
        current = frame()
        run = Replay(Clock(), [], True)
        error = shared.AdbError("touch_release_uncertain", "uncertain release")
        with patch.object(run, "_play_step", side_effect=error) as play_step, \
                patch.object(run, "_observe") as observe:
            with self.assertRaisesRegex(shared.CurrencyWarsUnavailable, "uncertain release"):
                run.run(current)
        play_step.assert_called_once_with(current)
        observe.assert_not_called()
        self.assertTrue(run.result)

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
