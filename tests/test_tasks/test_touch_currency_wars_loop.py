from types import SimpleNamespace

from PIL import Image

from tasks.weekly.currency_wars_ui import Frame, Label, Page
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



def test_phone_preparation_board_uses_mobile_shop_and_bench():
    labels = tuple(Label(text, point, 0.99) for text, point in (
        ("备战阶段", (517, 31)), ("1-1", (515, 70)), ("前台区域", (961, 302)),
        ("后台区域", (961, 580)), ("出战", (1792, 722)), ("商店", (1790, 985)),
    ))
    image = Image.new("RGB", (1280, 720))
    frame = touch.TouchCurrencyWars.frame_type(image, labels)
    assert frame.page == Page.BOARD
    assert frame.find("商店", area=frame.board_layout.shop).point == (1790, 985)
    assert [slot.point for slot in frame.bench_slots()][::4] == [(310, 899), (934, 899), (1558, 899)]
    assert Frame(image, labels).page == Page.UNKNOWN
    assert touch.TouchCurrencyWars.frame_type(image, labels[:-1]).page == Page.UNKNOWN


def test_investment_followed_by_open_mobile_shop(monkeypatch):
    image = Image.new("RGB", (1280, 720))
    labels = tuple(Label(text, point) for text, point in (
        ("备战阶段", (120, 61)), ("1-2", (119, 110)), ("收起", (1790, 984)),
        ("刷新", (1784, 584)), ("2", (1806, 638)),
        ("三月七1", (960, 356)), ("刻律德1", (1307, 357)),
    ))
    war = touch.TouchCurrencyWars()
    frame = war.frame_type(image, labels)
    assert (frame.page, frame.stage, frame.shop_refresh_price) == (Page.SHOP, "1-2", 2)
    assert [(o.column, o.name, o.cost, o.point) for o in frame.offers] == [
        (2, "三月七", 1, (1023, 214)), (3, "刻律德菈", 1, (1359, 214)),
    ]
    assert frame.shop_column_name(3) == "刻律德菈"
    assert war.frame_type(image, tuple(l for l in labels if l.text != "刷新")).page == Page.UNKNOWN
    monkeypatch.setattr(war, "_remember_open_shop", lambda f: f)
    def close(f, locate, advanced, *args, **kwargs):
        return locate(f)
    monkeypatch.setattr(war, "_click_to", close)
    assert war._play_step(frame) == (1790, 984)
