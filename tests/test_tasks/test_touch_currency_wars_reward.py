"""只用真实的触屏判页、双帧定位、输入及回执流程，模拟设备返回的 OCR 帧。"""

from types import SimpleNamespace

from PIL import Image
import pytest

from tasks.touch import currency_wars_reward as reward
from tasks.touch.currency_wars import TouchCurrencyWars, TouchFrame
from tasks.weekly import currency_wars as engine
from tasks.weekly.currency_wars_ui import Label, Page
from tests.test_tasks.test_currency_wars_s2 import drive, world


HOME = (Label("入画奇航", (156, 120)), Label("开始货币战争", (1640, 966)), Label("2/45", (190, 750)),
        Label("积分", (200, 925)), Label("1200/18000", (307, 1000)))
PANEL = (Label("积分奖励", (313, 276)), Label("1200/18000", (311, 741)), Label("返回", (97, 63)))
CLAIM = Label("一键领取", (1520, 956))
RECEIPT = (Label("获得奖励", (961, 254)), Label("点击空白处关闭", (966, 953)))
FULL = (Label("背包内助燃券持有数量已达上限", (870, 483)),
        Label("清理", (760, 780)), Label("取消", (1200, 780)))


def screen(*labels, size=(1280, 720), seq=None, floor=0, color="white"):
    image = Image.new("RGB", size, color)
    if seq is not None:
        image.info.update(adb_frame_seq=seq, adb_input_floor=floor)
    return TouchFrame(image, labels)


@pytest.fixture
def mobile(monkeypatch, world):
    monkeypatch.setattr(engine, "get_ui_profile", lambda _: SimpleNamespace(name="touch_720"))
    monkeypatch.setattr(reward, "time", engine.time)
    world.war = TouchCurrencyWars()
    world.war.result = True
    return world


@pytest.mark.parametrize("won", (True, False))
def test_weekly_points_claim_once_after_verified_match(monkeypatch, mobile, won):
    home, panel = screen(*HOME), screen(*PANEL, CLAIM)
    assert home.page == Page.HOME and panel.page == Page.WEEKLY
    war = mobile.war
    war.result = won
    sequence = iter((panel, screen(*RECEIPT), screen(*PANEL, Label("已全部领取", (1410, 952))), home))
    state = drive(monkeypatch, mobile, home, lambda s, _: setattr(s, "frame", next(sequence)))
    assert war._check_weekly_reward(home) == (home, (1200, 18000), True)
    assert war.result is won and war.weekly_claim_attempts == war.weekly_claim_receipts == 1
    assert not war.weekly_reward_pending
    assert war._check_weekly_reward(home) == (home, (1200, 18000), False)
    assert not war.weekly_reward_pending
    assert state.clicks == [(Page.HOME, HOME[3].point), (Page.WEEKLY, CLAIM.point),
                            (Page.REWARD_RECEIPT, RECEIPT[1].point), (Page.WEEKLY, PANEL[-1].point)]
    assert not state.keys
    mobile.cfg.save_timestamp.assert_not_called()


@pytest.mark.parametrize("case", ("unconfirmed", "disabled", "zero", "duplicate", "weak", "inverted", "wrong_screen",
                                 "same_frame", "migration", "prompt", "stale", "pc"))
def test_weekly_skip_uncertain_entry(monkeypatch, mobile, case):
    war = mobile.war
    home = screen(*HOME)
    if case == "unconfirmed":
        war.result = None
    elif case == "disabled":
        mobile.cfg.currencywars_claim_weekly = False
    elif case == "zero":
        home = screen(*HOME[:-1], Label("0/18000", (307, 1000)))
    elif case == "duplicate":
        home = screen(*HOME, HOME[-1])
    elif case == "weak":
        home = screen(*HOME[:-1], Label("1200/18000", (307, 1000), 0.69))
    elif case == "inverted":
        home = screen(*HOME[:-1], Label("18001/18000", (307, 1000)))
    elif case == "wrong_screen":
        home = screen(*HOME, size=(1920, 1080))
    elif case in ("same_frame", "migration"):
        home = screen(*HOME, seq=5)
    elif case == "prompt":
        home = screen(*HOME, Label("清理", (1140, 740)))
    elif case == "pc":
        monkeypatch.setattr(engine, "get_ui_profile", lambda _: SimpleNamespace(name="pc_1080"))
    state = drive(monkeypatch, mobile, home)
    if case == "migration":
        state.frame = screen(*HOME, seq=8, floor=7)
    if case == "stale":
        war.frame = screen(*HOME)
    _, _, claimed = war._check_weekly_reward(home)
    assert not claimed and not state.clicks and not state.keys
    assert mobile.now[0] < 10


@pytest.mark.parametrize("case", ["missing", "disabled", "duplicate", "weak", "done"])
def test_unavailable_claim_returns_via_observed_control(monkeypatch, mobile, case):
    panel = {
        "missing": screen(*PANEL),
        "disabled": screen(*PANEL, CLAIM, color="black"),
        "duplicate": screen(*PANEL, CLAIM, CLAIM),
        "weak": screen(*PANEL, Label(CLAIM.text, CLAIM.point, 0.69)),
        "done": screen(*PANEL, Label("全部已领取", CLAIM.point)),
    }[case]
    home = screen(*HOME)
    state = drive(monkeypatch, mobile, panel, lambda s, _: setattr(s, "frame", home))
    assert mobile.war._check_weekly_reward(panel) == (home, (1200, 18000), False)
    assert mobile.war.weekly_reward_pending is (case != "done")
    assert state.clicks == [(Page.WEEKLY, PANEL[-1].point)]


def test_limit_never_destroys_tickets(monkeypatch, mobile):
    panel, home = screen(*PANEL, CLAIM), screen(*HOME)
    sequence = iter((screen(*FULL), panel, home))
    state = drive(monkeypatch, mobile, panel, lambda s, _: setattr(s, "frame", next(sequence)))
    assert mobile.war._check_weekly_reward(panel) == (home, (1200, 18000), False)
    assert mobile.war.weekly_reward_pending
    assert state.clicks == [(Page.WEEKLY, CLAIM.point), (Page.REWARD_LIMIT, FULL[-1].point),
                            (Page.WEEKLY, PANEL[-1].point)]
    assert mobile.war._check_weekly_reward(home) == (home, (1200, 18000), False)
    assert mobile.war.weekly_claim_attempts == 1 and mobile.war.weekly_claim_receipts == 0


@pytest.mark.parametrize("problem", (RECEIPT[1:], FULL[:-1], (Label("销毁", (900, 714)), Label("确认", (1210, 777)))))
def test_partial_receipt_or_destructive_prompt_stops_without_retry(monkeypatch, mobile, problem):
    panel = screen(*PANEL, CLAIM)
    state = drive(monkeypatch, mobile, panel, lambda s, _: setattr(s, "frame", screen(*problem)))
    with pytest.raises(engine.CurrencyWarsUnavailable, match="手动核对"):
        mobile.war._check_weekly_reward(panel)
    assert state.clicks == [(Page.WEEKLY, CLAIM.point)]
    assert mobile.war.weekly_claim_attempts == 1 and mobile.war.weekly_claim_receipts == 0
    assert mobile.war.weekly_reward_pending and mobile.now[0] <= reward.REWARD_SECONDS


def test_spontaneous_receipt_cannot_confirm_an_unsent_claim(monkeypatch, mobile):
    panel, receipt = screen(*PANEL, CLAIM), screen(*RECEIPT)
    frames = iter((panel, panel))
    state = drive(monkeypatch, mobile, panel, after_capture=lambda s: setattr(s, "frame", next(frames, receipt)))
    with pytest.raises(engine.CurrencyWarsUnavailable):
        mobile.war._check_weekly_reward(panel)
    assert not state.clicks and mobile.war.weekly_claim_receipts == 0


def test_weekly_claim_propagates_run_deadline(monkeypatch, mobile):
    panel = screen(*PANEL, CLAIM)
    state = drive(monkeypatch, mobile, panel)
    mobile.war.deadline = 1.5
    with pytest.raises(engine.CurrencyWarsBudgetExceeded):
        mobile.war._check_weekly_reward(panel)
    assert state.clicks == [(Page.WEEKLY, CLAIM.point)]
    assert mobile.war.weekly_claim_receipts == 0


def test_settlement_can_land_directly_on_points_panel(monkeypatch, mobile):
    result = screen(Label("对局胜利", (900, 255)), Label("返回货币战争", (1510, 980)))
    panel = screen(*PANEL, CLAIM)
    mobile.war.result = None
    state = drive(monkeypatch, mobile, result, lambda s, _: setattr(s, "frame", panel))
    assert mobile.war._result_page(result) is panel
    assert mobile.war.wins == 1 and mobile.war.result is True
    assert state.clicks == [(Page.MATCH_RESULT, (1510, 980))]


@pytest.mark.parametrize("landing", ("weekly", "home"))
def test_missing_receipt_can_return_home_but_never_retries(monkeypatch, mobile, landing):
    panel, home = screen(*PANEL, CLAIM), screen(*HOME)

    def no_receipt(state, point):
        if landing == "home" or point == PANEL[-1].point:
            state.frame = home

    state = drive(monkeypatch, mobile, panel, no_receipt)
    assert mobile.war._check_weekly_reward(panel) == (home, (1200, 18000), False)
    assert mobile.war.weekly_reward_pending
    assert mobile.war._check_weekly_reward(home) == (home, (1200, 18000), False)
    assert mobile.war.weekly_reward_pending
    assert state.clicks.count((Page.WEEKLY, CLAIM.point)) == 1 and not state.keys


def test_missed_home_navigation_does_not_block_next_game(monkeypatch, mobile):
    home = screen(*HOME)
    state = drive(monkeypatch, mobile, home)
    assert mobile.war._check_weekly_reward(home) == (home, (1200, 18000), False)
    assert mobile.war.weekly_reward_pending
    assert state.clicks == [(Page.HOME, HOME[3].point)] and not state.keys
    assert mobile.war.weekly_claim_attempts == mobile.war.weekly_claim_receipts == 0


@pytest.mark.parametrize("count", (0, 1, 2))
def test_weekly_panel_return_requires_unique_mobile_icon(monkeypatch, mobile, count):
    panel = screen(*PANEL[:-1], Label("已全部领取", CLAIM.point))
    with Image.open("assets/images/share/plot/close_phone.png") as icon:
        for i in range(count):
            panel.image.paste(icon.convert("RGB").resize((32, 32)), (1120 + 80 * i, 116))
    home = screen(*HOME)
    state = drive(monkeypatch, mobile, panel, lambda s, _: setattr(s, "frame", home))
    if count == 1:
        assert mobile.war._check_weekly_reward(panel) == (home, (1200, 18000), False)
        assert len(state.clicks) == 1 and state.clicks[0][1] == panel.panel_close_icon
        assert mobile.war.settled_home is home
    else:
        with pytest.raises(engine.CurrencyWarsUnavailable):
            mobile.war._check_weekly_reward(panel)
        assert not state.clicks and mobile.war.settled_home is None


def test_weekly_panel_cannot_leak_home_behind_overlay(monkeypatch, mobile):
    blocked = screen(*HOME, Label("清理", (1150, 741)))
    assert blocked.page == Page.CONFLICT
    state = drive(monkeypatch, mobile, blocked)
    assert mobile.war._check_weekly_reward(blocked) == (blocked, None, False)
    assert mobile.war.settled_home is None and not state.clicks


@pytest.mark.parametrize("labels,expected", [
    (HOME, (185, 980, 429, 1020)),
    ((*PANEL, CLAIM), (189, 721, 433, 761)),
    ((*HOME, HOME[-1]), None),
    (RECEIPT, None),
])
def test_score_guard_only_tracks_verified_label(labels, expected):
    assert reward.score_area(screen(*labels)) == expected


@pytest.mark.parametrize("extra", [
    (Label("已全部领取", CLAIM.point, 0.6),),
    (Label("已全部领取", CLAIM.point), CLAIM),
])
def test_weak_or_conflicting_done_status_is_not_a_claim(monkeypatch, mobile, extra):
    panel, home = screen(*PANEL, *extra), screen(*HOME)
    state = drive(monkeypatch, mobile, panel, lambda s, _: setattr(s, "frame", home))
    assert mobile.war._check_weekly_reward(panel) == (home, (1200, 18000), False)
    assert state.clicks == [(Page.WEEKLY, PANEL[-1].point)] and mobile.war.weekly_reward_pending
