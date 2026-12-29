"""手机首局职级、基于回执的恢复、导入配置与操作前的新帧复核。"""

from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from tasks.touch.currency_wars import TouchCurrencyWars, TouchFrame
from tasks.touch.currency_wars_guard import protect_decision, recheck_points
from tasks.touch.currency_wars_rank import rank_evidence
from tasks.touch.currency_wars_runtime import run_session
from tasks.weekly import currency_wars as engine
from tasks.weekly import currency_wars_strategy as strategy
from tasks.weekly.currency_wars_ui import Label, Page
from tests.test_tasks.test_currency_wars_s2 import drive, world
from tests.test_tasks.test_touch_currency_wars_reward import HOME, mobile, screen


def rank(number, *, tier=0, mode="overclock", highest=False):
    labels = [Label("入画奇航", (153, 121)), Label("开始对局", (1667, 953)),
              Label("敌人难度", (546, 1022)), Label("A" + str(tier), (190, 322)),
              Label("超频博弈" if mode == "overclock" else "标准博弈", (154, 885))]
    if number is not None:
        labels.append(Label(str(number), (546, 957)))
    if not highest:
        labels.append(Label("返回最高职级", (1365, 953)))
    frame = screen(*labels)
    assert frame.page == Page.RANK
    return frame


@pytest.mark.parametrize("number,tier,goal,valid", [
    (1, 0, "lowest", True), (1, 4, "lowest", False), (26, 4, "lowest", False),
    (26, 4, "current", True), (26, 4, "highest", False),
    (28, 4, "promotion_cap", True), (29, 4, "promotion_cap", False),
    (26, 4, "promotion_cap", False),
])
def test_rank_evidence_requires_actual_difficulty(number, tier, goal, valid):
    f = rank(number, tier=tier)
    assert rank_evidence(f, "overclock", goal) == (number if valid else None)
    assert rank_evidence(f, "normal", goal) is None


def test_rank_cannot_fall_through_to_current_after_unsuccessful_downgrade(monkeypatch, mobile):
    mobile.cfg.currencywars_rank_difficulty = "lowest"
    mobile.war.result = None
    mobile.war.mode = "overclock"
    initial = rank(26, tier=4, highest=True)
    state = drive(monkeypatch, mobile, initial)
    with pytest.raises(engine.CurrencyWarsUnavailable, match="未开局"):
        mobile.war._enter_with_recovery(initial, resume=False)
    assert not state.clicks and not mobile.war._start_match_sent


def test_rank_rechecked_immediately_before_dispatch(monkeypatch, mobile):
    war = mobile.war
    war.mode = "overclock"
    mobile.cfg.currencywars_rank_difficulty = "lowest"
    low, wrong = rank(1), rank(26, tier=4)
    ready = screen()
    ready.page = Page.BOARD
    state = drive(monkeypatch, mobile, low, lambda s, p: setattr(s, "frame", ready))
    assert war._launch(low, False) is ready
    assert war._rank_start_target(wrong) is None
    assert state.clicks == [(Page.RANK, (1667, 953))]
    assert war.progress.actions == war.progress.confirmed == 1


@pytest.mark.parametrize("factor", [1., 1.25])
def test_phone_rank_icons_with_shift_and_scale(factor):
    canvas = Image.new("RGB", (1280, 720), "#333333")
    for name, point in [("s2_lowest_rank", (330, 619)), ("level_down", (640, 543))]:
        with Image.open(f"assets/images/screen/currency_wars/{name}.png") as src:
            icon = src.resize(tuple(round(v * factor / 1.5) for v in src.size))
            canvas.paste(icon, (point[0] - icon.width // 2, point[1] - icon.height // 2))
    frame = TouchFrame(canvas, ())
    frame.enemy_rank = None
    assert frame.lowest_rank
    assert frame.rank_down == pytest.approx((960, 815), abs=3)


@pytest.mark.parametrize("outcomes,limit,expected", [
    ([False] * 5, 3, 3), ([False], 1, 1), ([False, True, False, False], 2, 4),
    ([None], 5, 1), (["aborted"], 5, 1),
])
def test_loop_only_retries_confirmed_losses_from_home(monkeypatch, mobile, outcomes, limit, expected):
    war = mobile.war
    mobile.cfg.currencywars_loss_limit = limit
    calls = []
    def start(*, loop, run_deadline):
        assert loop
        result = outcomes[len(calls)]
        calls.append(run_deadline)
        war.result = False if result == "aborted" else result
        war.frame = screen(*HOME)
        if result != "aborted":
            war._check_weekly_reward(war.frame)
        return result is True
    mobile.cfg.currencywars_claim_weekly = False
    monkeypatch.setattr(war, "_wait", lambda pred, *a, **kw: war.frame if pred(war.frame) else None)
    monkeypatch.setattr(war, "start", start)
    monkeypatch.setattr(war, "run_deadline", lambda: 123)
    assert run_session(war) is False
    assert calls == [123] * expected


@pytest.mark.parametrize("error", [engine.CurrencyWarsBudgetExceeded, engine.CurrencyWarsUnavailable])
def test_budget_and_lost_touch_session_do_not_restart(monkeypatch, mobile, error):
    start = Mock(side_effect=error("停"))
    monkeypatch.setattr(mobile.war, "start", start)
    with pytest.raises(error):
        run_session(mobile.war)
    start.assert_called_once()


def test_unknown_page_recovery_read_only_and_bounded(monkeypatch, mobile):
    war = mobile.war
    before = screen()
    before.page = Page.CONFLICT
    error = engine.CurrencyWarsPageBlocked(before, "确认超时")
    attempted = set()
    state = drive(monkeypatch, mobile, screen(*HOME))
    assert war._escape_blocked_page(error, attempted) is state.frame
    with pytest.raises(engine.CurrencyWarsPageBlocked):
        war._escape_blocked_page(error, attempted)
    assert not state.clicks and not state.keys


def test_custom_profile_survives_mode_checks_without_mutating_shared_lineup(mobile):
    war = mobile.war
    war.configured_strategy = strategy.HIGH_ANAXA
    mobile.cfg.currencywars_profile = '{"version":1,"base":"s2_anaxa_high","level_from":"1-8"}'
    assert war._set_strategy_for_mode("normal") == strategy.HIGH_ANAXA
    assert war.lineup.level_from == (1, 8)
    assert strategy.LINEUPS[strategy.HIGH_ANAXA].level_from == (1, 4)
    with pytest.raises(engine.CurrencyWarsUnavailable, match="超出"):
        war._set_strategy_for_mode("overclock")


@pytest.mark.parametrize("page", [Page.BOARD, Page.SHOP, Page.BENCH_FULL])
def test_irreversible_receipt_requires_two_matching_samples(page):
    receipt = TouchCurrencyWars()._settled_receipt(lambda f: f.stage == "1-3", {page})
    for seq, stage, floor, ok in [(1, "1-3", 0, False), (1, "1-3", 0, False), (2, "1-3", 2, False),
                                  (3, "1-2", 2, False), (4, "1-3", 2, False), (5, "1-3", 2, True)]:
        f = screen(seq=seq, floor=floor)
        f.page, f.stage = page, stage
        assert receipt(f) is ok


@pytest.mark.parametrize("page,points,box", [
    (Page.SHOP, [(234, 144)], (170, 226, 181, 237)),
    (Page.SHOP, [(234, 144)], (1204, 600, 1213, 608)),
    (Page.RANK, [(1110, 640)], (352, 634, 366, 646)),
    (Page.BOARD, [(90, 542)], (1204, 600, 1213, 608)),
    (Page.BOARD, [(300, 600), (490, 255)], (461, 219, 480, 231)),
])
def test_changed_evidence_blocks_input_even_when_touch_point_unchanged(page, points, box):
    frame = screen(color="#555555")
    frame.page = page
    changed = frame.image.copy()
    ImageDraw.Draw(changed).rectangle(box, fill="white")
    assert recheck_points(frame.image, changed, points)
    with protect_decision(frame):
        assert recheck_points(frame.image, frame.image.copy(), points)
        assert recheck_points(frame.image, changed, points) is None
    assert recheck_points(frame.image, changed, points)


def test_same_node_after_unknown_does_not_reissue_unconfirmed_operations(monkeypatch, mobile):
    war = mobile.war
    war.last_result_stage = "1-3"
    before = screen()
    before.page = Page.UNKNOWN
    next_frame = screen(Label("备战阶段", (343, 32)))
    next_frame.page, next_frame.stage = Page.BOARD, "1-3"
    next_frame.field_slots = lambda: (object(),)
    next_frame.field_count_matches = lambda slots: True
    drive(monkeypatch, mobile, next_frame)
    assert war._escape_blocked_page(engine.CurrencyWarsPageBlocked(before, "停滞"), set()) is next_frame
    assert {("1-3", key) for key in ("商店", "晶矿", "武装箱", "经验", "备战腾位", "部署")} <= war.deferred_operations


@pytest.mark.parametrize("x,y", [(195, 322), (180, 888), (760, 916)])
def test_rank_evidence_outside_button_is_protected(x, y):
    f = screen(Label("A0", (195, 322)), Label("超频博弈", (180, 888)), Label("敌人难度", (760, 986)),
               Label("1", (760, 916)), Label("开始对局", (1667, 953)), Label("入画奇航", (153, 121)))
    assert rank_evidence(f, "overclock", "lowest") == 1
    changed = f.image.copy()
    x, y = round(x / 1.5), round(y / 1.5)
    ImageDraw.Draw(changed).rectangle((x - 7, y - 7, x + 7, y + 7), fill="black")
    with protect_decision(f):
        assert recheck_points(f.image, changed, [(1110, 635)]) is None


def test_two_upgrade_arrows_are_not_absence_of_an_upgrade():
    image = Image.new("RGB", (1920, 1080), "#333333")
    with Image.open("assets/images/screen/currency_wars/level_down.png") as src:
        for x in (910, 1000):
            image.paste(src.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (x, 143))
    f = TouchFrame(image.resize((1280, 720)), rank(5, highest=True).labels)
    assert f.rank_up is None
    assert rank_evidence(f, "overclock", "highest") is None
    assert rank_evidence(f, "overclock", "promotion_cap") is None


def test_custom_economy_enforces_reserve_in_shop_refresh_and_xp(monkeypatch, mobile):
    from tests.test_tasks.test_currency_wars_s2 import board

    war = mobile.war
    war.configured_strategy = strategy.HIGH_ANAXA
    mobile.cfg.currencywars_profile = (
        '{"version":1,"base":"s2_anaxa_high","reserve_gold":10,"equipment_focus":["花火"]}'
    )
    war._set_strategy_for_mode("normal")
    assert war.equipment_focus == frozenset(("花火",))
    assert war.reserve_gold == 10
    assert war._can_spend(9, 0)
    assert not war._can_spend(None, 1)
    current = board(gold=12)
    card = strategy.Offer("花火", 3, (442, 153), 0)
    war.shop_catalog = engine.ShopCatalog(current.stage, (card,), 3, 0)
    monkeypatch.setattr(strategy, "shop_purchase", lambda b, offers, **k: next(iter(offers), None))
    monkeypatch.setattr(strategy, "should_refresh", lambda *a, **k: True)
    monkeypatch.setattr(strategy, "should_buy_exp", lambda *a: True)
    assert not war._shop_needs_visit(current, 0, 4)
    assert not war._can_buy_exp(current, 4)
    assert war._shop_needs_visit(board(gold=13), 0, 4)
    assert war._can_buy_exp(board(gold=14), 4)
    with pytest.raises(engine.CurrencyWarsActionUnready):
        war._buy_exp(screen(), current, 4)
    mobile.cfg.currencywars_profile = ""
    war._set_strategy_for_mode("normal")
    assert war.reserve_gold == 0 and war.equipment_focus == strategy.EQUIPMENT_FOCUS[strategy.HIGH_ANAXA]
