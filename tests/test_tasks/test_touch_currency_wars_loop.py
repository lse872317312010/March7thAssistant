from types import SimpleNamespace

from tasks.touch import currency_wars as touch


def test_loop_repeats_only_after_confirmed_success(monkeypatch):
    calls = []
    outcomes = iter([True, True, False])
    def start(*, loop):
        calls.append(loop)
        return next(outcomes)
    monkeypatch.setattr(touch, "TouchCurrencyWars", lambda: SimpleNamespace(start=start))
    summaries = []
    assert touch.run_loop(on_summary=summaries.append) is False
    assert calls == [True, True, True]
    assert summaries == ["货币战争已胜利 1 局", "货币战争已胜利 2 局"]


def test_visible_control_requires_two_fresh_matching_frames(monkeypatch):
    war = touch.TouchCurrencyWars()
    labels = [None, (400, 600), (960, 540), (961, 541)]
    def expect(predicate, timeout, message):
        assert [bool(predicate(point)) for point in labels] == [False, False, False, True]
    monkeypatch.setattr(war, "_expect", expect)
    taps = []
    def click(point, kind, **kwargs):
        taps.append(point)
        return True
    monkeypatch.setattr(touch.auto, "click_element", click)
    war._tap_visible(lambda p: SimpleNamespace(point=p, confidence=0.94) if p else None, "入口未确认")
    assert taps == [(961 / 1920, 541 / 1080, 0, 0)]
