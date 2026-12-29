from types import SimpleNamespace

import pytest

from PIL import Image

from tasks.weekly.currency_wars_ui import Frame, Label, Page
from tasks.touch import currency_wars as touch


def test_wins_saved_on_first_result_even_if_last_run_stops(monkeypatch):
    outcomes = iter([True, False])
    calls = []
    summaries = []
    def start(war, *, loop, run_deadline):
        calls.append(loop)
        war.result = None
        frame = touch.TouchFrame(Image.new("RGB", (1280, 720)), (Label("对局胜利", (900, 255)),))
        frame.__dict__["page"] = Page.MATCH_RESULT
        war._record_match_result(frame)
        war._record_match_result(frame)
        assert len(summaries) == len(calls)
        return next(outcomes)
    monkeypatch.setattr(touch.TouchCurrencyWars, "start", start)
    assert touch.run_loop(on_summary=summaries.append) is False
    assert calls == [True, True]
    assert summaries == ["货币战争已胜利 1 局", "货币战争已胜利 2 局"]


def test_loop_reports_confirmed_loss_after_win_before_settlement_is_interrupted(monkeypatch):
    from utils.pause import RunStopRequested

    summaries = []
    titles = iter(("对局胜利", "对局未完成"))
    image = Image.new("RGB", (1280, 720))

    def start(war, *, loop, run_deadline):
        war.result = None
        # 只有翻页控件时，保留此前的累计胜局。
        war._record_match_result(touch.TouchFrame(image, (Label("下一页", (962, 991)),)))
        assert len(summaries) == war.wins
        title = next(titles)
        frame = touch.TouchFrame(image, (Label(title, (900, 255)), Label("下一页", (962, 991))))
        assert frame.page == Page.MATCH_RESULT
        war._record_match_result(frame)
        war._record_match_result(frame)
        if war.result is True:
            return True
        raise RunStopRequested()

    monkeypatch.setattr(touch.TouchCurrencyWars, "start", start)
    with pytest.raises(RunStopRequested):
        touch.run_loop(on_summary=summaries.append)
    assert summaries == ["货币战争已胜利 1 局", "货币战争本局战败，本轮已胜利 1 局"]


def test_visible_control_requires_two_fresh_matching_frames(monkeypatch):
    war = touch.TouchCurrencyWars()
    points = [None, (400, 600), (960, 540), (961, 541)]
    frames = [SimpleNamespace(image=SimpleNamespace(size=(1280, 720)),
                              label=SimpleNamespace(text="货币战争", point=p, confidence=0.94) if p else None)
              for p in points]
    def expect(predicate, timeout, message):
        assert [bool(predicate(frame)) for frame in frames] == [False, False, False, True]
        return frames[-1]
    monkeypatch.setattr(war, "_expect", expect)
    taps = []
    def click(point, kind, **kwargs):
        taps.append(point)
        return True
    monkeypatch.setattr(touch.auto, "click_element", click)
    war._tap_visible(lambda f: f.label, "入口未确认")
    assert taps == [(961 / 1920, 541 / 1080, 0, 0)]


def test_mobile_entry_does_not_dispatch_after_deadline(monkeypatch):
    from tasks.weekly.currency_wars import CurrencyWarsBudgetExceeded

    war = touch.TouchCurrencyWars()
    frames = [SimpleNamespace(image=SimpleNamespace(size=(1280, 720)),
                              label=SimpleNamespace(text="货币战争", point=(960, 540), confidence=0.94))
              for _ in range(2)]
    def expect(predicate, timeout, message):
        assert not predicate(frames[0])
        assert predicate(frames[1])
        war.deadline = 0
        return frames[1]
    monkeypatch.setattr(war, "_expect", expect)
    taps = []
    monkeypatch.setattr(touch.auto, "click_element", lambda *a, **kw: taps.append(a) or True)
    with pytest.raises(CurrencyWarsBudgetExceeded):
        war._tap_visible(lambda f: f.label, "入口未确认")
    assert not taps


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


def test_mobile_investment_requires_visible_unique_confirm_on_a_lit_button():
    from PIL import ImageDraw

    image = Image.new("RGB", (1280, 720))
    ImageDraw.Draw(image).rectangle((592, 637, 704, 678), fill="white")
    button = Label("确认", (962, 984), 0.99)
    def confirm(image, labels):
        return touch.TouchFrame(image, labels).investment_confirm(enabled_only=True)

    assert confirm(image, [button]) == button
    assert confirm(image, []) is None
    assert confirm(image, [button, button]) is None
    assert confirm(image, [Label("确认", button.point, 0.55)]) is None
    assert confirm(Image.new("RGB", image.size), [button]) is None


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


def test_cancel_active_exit_requires_the_visible_close_icon(monkeypatch):
    labels = tuple(Label(text, point) for text, point in (
        ("提示", (735, 291)), ("是否中断挑战并保存当前进度？", (1028, 382)),
        ("放弃并结算", (723, 795)), ("暂时离开", (1245, 795)),
    ))
    image = Image.new("RGB", (1280, 720), (217, 216, 226))
    war = touch.TouchCurrencyWars()
    blank = war.frame_type(image, labels)
    assert blank.page == Page.END_MATCH_CONFIRM
    assert blank.exit_dialog_close_point() is None

    image = image.copy()
    with Image.open("assets/images/share/plot/close_phone.png") as icon:
        image.paste(icon.convert("RGB").resize((32, 32)), (1042, 180))
    dialog = war.frame_type(image, labels)
    assert war._native_exit_prompt(dialog)
    assert war.frame_type(image, labels[:-1]).exit_dialog_close_point() is None
    board = war.frame_type(image, ())
    board.__dict__.update(page=Page.BOARD, stage="1-2")
    captured = iter([dialog, board])
    monkeypatch.setattr(war, "_observe", lambda: next(captured))
    taps = []
    def tap(frame, point, *, mark_sent, **kwargs):
        mark_sent()
        taps.append(point)
        return True
    monkeypatch.setattr(war, "_tap", tap)
    assert war._play_step(dialog) is board
    assert len(taps) == 1
    x, y = taps[0]
    assert abs(x - 1587) <= 2 and abs(y - 294) <= 2


def test_mobile_detail_dismisses_via_visible_board_label():
    image = Image.new("RGB", (1280, 720))
    frame = touch.TouchFrame(image, (Label("吕后台区域", (961, 580)),))
    frame.__dict__["page"] = Page.DETAIL
    assert frame.detail_dismiss_point() == (961, 580)
    frame.__dict__["page"] = Page.BOARD
    assert frame.detail_dismiss_point() is None
    missing = touch.TouchFrame(image, ())
    missing.__dict__["page"] = Page.DETAIL
    assert missing.detail_dismiss_point() is None


def test_touch_deployment_allows_slow_ocr_before_dispatch(monkeypatch):
    from tasks.weekly import currency_wars as shared

    war = touch.TouchCurrencyWars()
    board = touch.TouchFrame(Image.new("RGB", (1280, 720)), ())
    board.__dict__.update(page=Page.BOARD, stage="1-2")
    elapsed = 0.0
    sends = []

    def observe():
        nonlocal elapsed
        elapsed += 7
        return board

    def send(frame, source, destination, *, mark_sent):
        mark_sent()
        sends.append((source, destination))
        return True

    monkeypatch.setattr(shared, "time", SimpleNamespace(monotonic=lambda: elapsed, sleep=lambda _: None))
    monkeypatch.setattr(war, "_observe", observe)
    targets = ((310, 899), (730, 397))
    assert war._action(board, lambda _: targets, send, lambda _: bool(sends),
                       "部署未确认", seconds=4, attempts=1, track_control=False) is board
    assert sends == [targets]


def test_mobile_encounter_confirms_the_lowest_highlighted_card(monkeypatch):
    from PIL import ImageDraw

    war = touch.TouchCurrencyWars()
    labels = tuple(Label(text, point) for text, point in (
        ("遭遇其二", (592, 352)), ("遭遇其一", (1326, 352)), ("选择", (961, 990)),
    ))

    def encounter(columns, *, enabled=True, captions=labels):
        image = Image.new("RGB", (1920, 1080), "black")
        draw = ImageDraw.Draw(image)
        for x in columns:
            for edge in (x - 240, x + 240):
                draw.rectangle((edge - 4, 390, edge + 4, 720), fill="white")
        if enabled:
            draw.rectangle((742, 960, 1176, 1020), fill="white")
        frame = touch.TouchFrame(image.resize((1280, 720)), captions)
        frame.__dict__.update(page=Page.CHOICE, choice="遭遇节点")
        return frame

    wrong = encounter([594])
    correct = encounter([1326])
    assert wrong.encounter_submit_point() is None
    assert encounter([594, 1326]).encounter_submit_point() is None
    assert encounter([1326], enabled=False).encounter_submit_point() is None
    assert encounter([1326], captions=labels[:-1]).encounter_submit_point() is None
    assert correct.encounter_submit_point() == (961, 990)
    board = touch.TouchFrame(correct.image, ())
    board.__dict__.update(page=Page.BOARD, stage="1-3")
    clicks = []

    def tap(frame, point, *, mark_sent, **kwargs):
        mark_sent()
        clicks.append(point)
        return True

    monkeypatch.setattr(war, "_tap", tap)
    observations = iter([wrong, correct, correct, board])
    monkeypatch.setattr(war, "_observe", lambda: next(observations))
    assert war._play_step(wrong) is board
    assert clicks == [(1326, 390), (961, 990)]
    clicks.clear()
    observations = iter([correct, board])
    assert war._play_step(correct) is board
    assert clicks == [(961, 990)]


def test_world_entry_uses_visible_interaction_before_guide(monkeypatch):
    war = touch.TouchCurrencyWars()
    image = Image.new("RGB", (1280, 720))
    world = touch.TouchFrame(image, (Label("朝露公馆", (120, 50)), Label("货币战争", (1300, 600))))
    home = touch.TouchFrame(image, ())
    home.__dict__["page"] = Page.HOME
    observations = iter([world, world, home])
    monkeypatch.setattr(war, "_observe", lambda: next(observations))
    clicks = []
    def click(point, *args, **kwargs):
        clicks.append(point)
        return True
    monkeypatch.setattr(touch.auto, "click_element", click)
    assert war._open_homepage(world) is home
    assert clicks == [(1300 / 1920, 600 / 1080, 0, 0)]


def test_mobile_click_uses_device_tap_but_preserves_box_hold(monkeypatch):
    from tasks.weekly import currency_wars as shared
    war = touch.TouchCurrencyWars()
    frame = touch.TouchFrame(Image.new("RGB", (1280, 720)), ())
    frame.__dict__["page"] = Page.BOARD
    war.frame = frame
    monkeypatch.setattr(touch.auto, "find_element", lambda *args, **kwargs: (100, 100))
    durations = []
    def click(pos, *, press_duration):
        durations.append(press_duration)
        return True
    monkeypatch.setattr(touch.auto, "click_element_with_pos", click)
    assert war._tap(frame, (150, 150))
    assert war._tap(frame, (150, 150), hold=shared.BOX_HOLD)
    assert durations == [0, shared.BOX_HOLD]


def test_mobile_event_shops_and_halo_close_only_on_a_visible_control(monkeypatch):
    war = touch.TouchCurrencyWars()
    board = touch.TouchFrame(Image.new("RGB", (1280, 720)), ())
    board.__dict__.update(page=Page.BOARD, stage="2-2")
    for layer in (Page.RAIL_SHOP, Page.BLACK_MARKET, Page.HALO_DETAIL):
        f = touch.TouchFrame(board.image, (Label("返回备战界面", (1700, 80)),))
        f.__dict__.update(page=layer, stage="2-2")
        assert war._overlay_close_point(f, (12, 12)) == (1700, 80)
        if layer == Page.RAIL_SHOP:
            monkeypatch.setattr(f, "rail_catalog_ready", lambda: True)
        receipt = board
        if layer == Page.HALO_DETAIL:
            receipt = touch.TouchFrame(board.image, ())
            receipt.__dict__.update(page=Page.HALO, stage="2-2")
        clicks = []
        def tap(frame, point, *, mark_sent, before_click=None, **kwargs):
            mark_sent()
            if before_click:
                before_click()
            clicks.append(point)
            return True
        monkeypatch.setattr(war, "_tap", tap)
        frames = iter(([f] if layer == Page.RAIL_SHOP else []) + [f, receipt])
        monkeypatch.setattr(war, "_observe", lambda: next(frames))
        assert war._play_step(f) is receipt
        assert clicks == [(1700, 80)]
    empty = touch.TouchFrame(board.image, (Label("详情", (1500, 200)),))
    empty.__dict__["page"] = Page.BLACK_MARKET
    assert war._overlay_close_point(empty, (12, 12)) is None


def test_mobile_supply_waits_for_visible_enabled_confirm(monkeypatch):
    from PIL import ImageDraw
    war = touch.TouchCurrencyWars()
    def supply(texts, *, lit=True):
        image = Image.new("RGB", (1280, 720))
        if lit:
            ImageDraw.Draw(image).rectangle((1030, 634, 1220, 683), fill="white")
        frame = touch.TouchFrame(image, tuple(Label(t, pt) for t, pt in texts))
        frame.__dict__.update(page=Page.CHOICE, choice="补给阶段", supply_layout=(605, 960, 1315), stage="1-3")
        return frame
    def labels(count):
        return [(count, (1650, 918)), ("确认", (1658, 988))]
    correct = supply(labels("已选择1/1"))
    missing = supply(labels("已选择1/1")[:1])
    for blocked in (missing, supply(labels("已选择1/1"), lit=False), supply(labels("已选择0/1"))):
        assert war._supply_confirm(blocked, 1) is None
    assert war._supply_confirm(correct, 1).point == (1658, 988)
    board = touch.TouchFrame(correct.image, ())
    board.__dict__.update(page=Page.BOARD, stage="1-3")
    frames = iter([correct, correct, board])
    monkeypatch.setattr(war, "_observe", lambda: next(frames))
    clicks = []
    def tap(frame, point, *, mark_sent, before_click=None, **kwargs):
        mark_sent()
        if before_click:
            before_click()
        clicks.append(point)
        return True
    monkeypatch.setattr(war, "_tap", tap)
    assert war._play_step(missing) is board
    assert clicks == [(1658, 988)]


def test_compact_employee_detail_reads_name_above_role_and_closes_on_board(monkeypatch):
    image = Image.new("RGB", (1280, 720))
    labels = tuple(Label(text, point) for text, point in (
        ("备战阶段", (517, 31)), ("1-6", (516, 70)), ("返回主角选择", (1756, 50)),
        ("试用", (1348, 95)), ("遐蝶", (1424, 128)), ("前后台", (1470, 178)),
        ("输出", (1805, 178)), ("召唤", (1526, 235)), ("11116/11116", (1580, 299)),
        ("0/120000", (1580, 345)), ("推荐", (1408, 954)), ("后台区域", (970, 578)),
    ))
    def frame_without(*texts):
        return touch.TouchFrame(image, tuple(label for label in labels if label.text not in texts))

    detail = frame_without()
    for frame in (detail, frame_without("返回主角选择", "推荐"), frame_without("前后台"),
                  frame_without("11116/11116", "0/120000")):
        assert frame.page == Page.DETAIL
        assert frame.employee_name() == "遐蝶"
        assert frame.employee_output()
    unnamed = frame_without("遐蝶")
    assert unnamed.page == Page.DETAIL and unnamed.employee_name() is None
    incomplete = frame_without("前后台", "11116/11116", "0/120000")
    assert incomplete.page == Page.UNKNOWN and incomplete.detail_dismiss_point() is None

    war = touch.TouchCurrencyWars()
    board = frame_without()
    board.__dict__.update(page=Page.BOARD, stage="1-6")
    observations = iter([detail, board])
    clicks = []
    def tap(frame, point, *, mark_sent, **kwargs):
        mark_sent()
        clicks.append(point)
        return True
    monkeypatch.setattr(war, "_observe", lambda: next(observations))
    monkeypatch.setattr(war, "_tap", tap)
    assert war._play_step(detail) is board
    assert clicks == [(970, 578)]


def shifted_employee(*, offset=55, missing=(), extra=()):
    # 1-9 光环预览的镜流详情。上方角色资料下移，推荐按钮和棋盘行标题不动。
    fixed = (("备战阶段", 518, 31), ("1-9", 516, 69), ("返回主角选择", 1757, 56),
             ("前台区域", 961, 303), ("后台区域", 961, 578), ("推荐", 1408, 950))
    panel = (("试用", 1357, 95), ("镜流", 1422, 129), ("前后台", 1471, 178), ("输出", 1805, 177),
             ("云上五骁", 1358, 234), ("连击", 1499, 235), ("16165/61651", 1579, 301), ("70/140", 1580, 345))
    rows = (*fixed, *((text, x, y + offset) for text, x, y in panel), *extra)
    return touch.TouchFrame(Image.new("RGB", (1280, 720)), tuple(
        Label(text, (x, y)) for text, x, y in rows if text not in missing
    ))


@pytest.mark.parametrize("offset", [0, 26, 55, 63])
@pytest.mark.parametrize("missing", [
    (), ("前后台",), ("前后台", "输出"), ("16165/61651", "70/140"), ("推荐", "返回主角选择"),
])
def test_touch_employee_header_tracks_vertical_layout(offset, missing):
    frame = shifted_employee(offset=offset, missing=missing)
    assert frame.page == Page.DETAIL and frame.stage == "1-9"
    assert frame.employee_name() == "镜流"
    if "输出" not in missing:
        assert frame.employee_output()
    assert frame.detail_dismiss_point() == (961, 578)
    if "推荐" not in missing:
        assert frame.equipment_recommend.point == (1408, 950)
    assert frame.equipped_centers == ((1575, 954), (1685, 954), (1794, 954))


def test_shifted_detail_never_reads_a_trait_or_mixes_two_panels():
    unnamed = shifted_employee(missing=("镜流",))
    assert unnamed.page == Page.DETAIL and unnamed.employee_name() is None
    # 淡入时旧面板与新面板同时可见，不能把旧姓名交给新角色或点击背后棋盘。
    mixed = shifted_employee(extra=(("前后台", 1470, 178), ("遐蝶", 1424, 128),
                                    ("选择主角", 1792, 722), ("商店", 1790, 985)))
    assert mixed.page == Page.CONFLICT
    assert mixed.employee_name() is None
    assert mixed.detail_dismiss_point() is None
    incomplete = shifted_employee(missing=("前后台", "16165/61651", "70/140"))
    assert incomplete.page == Page.UNKNOWN and incomplete.detail_dismiss_point() is None


def test_shifted_employee_detail_rejoins_halo_preview_after_resume(monkeypatch):
    detail = shifted_employee()
    assert detail.currency_wars_start_page()
    war = touch.TouchCurrencyWars()
    assert war._resume_on_launch(detail)
    board = shifted_employee(missing=("推荐", "前后台", "镜流", "输出", "16165/61651", "70/140"),
                             extra=(("选择主角", 1792, 722), ("商店", 1790, 985)))
    assert board.page == Page.BOARD and board.halo_preview()
    frames = iter([shifted_employee(), board])
    monkeypatch.setattr(war, "_observe", lambda: next(frames))
    clicks = []

    def tap(frame, point, *, mark_sent, **kwargs):
        mark_sent()
        clicks.append(point)
        return True

    monkeypatch.setattr(war, "_tap", tap)
    assert war._play_step(detail) is board
    assert clicks == [(961, 578)]


def test_partial_mobile_employee_panel_blocks_background_input_and_recovers(monkeypatch):
    image = Image.new("RGB", (1280, 720))
    board_labels = tuple(Label(text, point) for text, point in (
        ("备战阶段", (517, 31)), ("1-6", (516, 70)), ("前台区域", (961, 302)),
        ("后台区域", (970, 578)), ("选择主角", (1792, 722)), ("商店", (1790, 985)),
    ))
    board = touch.TouchFrame(image, board_labels)
    assert board.page == Page.BOARD
    role = Label("前后台", (1470, 178))
    recommend = Label("推荐", (1408, 954))
    name = Label("遐蝶", (1424, 128))
    function = Label("输出", (1805, 178))
    trait = Label("召唤", (1526, 235))
    partial = touch.TouchFrame(image, (*board_labels, trait, recommend))
    assert partial.page == Page.CONFLICT
    assert partial.employee_name() is None
    war = touch.TouchCurrencyWars()
    war.frame = partial
    from tasks.weekly.currency_wars import CurrencyWarsActionUnready
    import pytest
    with pytest.raises(CurrencyWarsActionUnready):
        war._tap(partial, (1790, 985))
    with pytest.raises(CurrencyWarsActionUnready):
        war._drag(partial, (730, 397), (310, 899))
    reread = touch.TouchFrame(image, (*board_labels, name, function, trait, role))
    assert reread.page == Page.DETAIL and reread.employee_name() == "遐蝶"
    assert war._locate_game_action(reread, "back") == ((970, 578),)
    resized = touch.TouchFrame(image.resize((1920, 1080)), reread.labels)
    assert war._locate_game_action(resized, "back") is None
    opened = touch.TouchFrame(image, (role, recommend, Label("返回", (990, 510))))
    opened.__dict__["page"] = Page.DETAIL
    assert war._locate_game_action(opened, "back") is None
    monkeypatch.setattr(war, "_observe", lambda: board)
    assert war._play_step(partial) is board


def test_mobile_name_requires_evidence_of_the_header_layout(monkeypatch):
    image = Image.new("RGB", (1280, 720))
    trait = Label("召唤", (1526, 235))
    frame = touch.TouchFrame(image, (trait,))
    monkeypatch.setattr(frame, "read_local", lambda *args, **kwargs: "召唤")
    assert frame.employee_name(local=True) is None
    frame = touch.TouchFrame(image, (trait, Label("遐蝶", (1424, 128)), Label("输出", (1805, 178))))
    assert frame.employee_name() == "遐蝶"
    standard = touch.TouchFrame(image, (Label("大丽花", (1590, 225)), Label("前台", (1560, 275))))
    assert standard.employee_name() == "大丽花"


def test_mobile_match_summary_progresses_even_with_the_same_next_button(monkeypatch):
    from tasks.weekly import currency_wars as shared
    monkeypatch.setattr(shared, "get_ui_profile", lambda _: SimpleNamespace(name="touch_720"))
    image = Image.new("RGB", (1280, 720))
    def frame(*labels):
        return touch.TouchFrame(image, tuple(Label(text, point) for text, point in labels))
    next_page = ("下一页", (962, 991))
    loss = ("对局未完成", (412, 116))
    tab = ("奖励信息", (268, 547))
    lineup = ("我的阵容", (790, 360))
    animation = frame(("对局未完成", (900, 255)), next_page)
    summary = frame(loss, tab, lineup, next_page)
    returned = frame(("返回货币战争", (960, 990)))
    assert animation.page == summary.page == returned.page == Page.MATCH_RESULT
    assert animation.result_heading != summary.result_heading
    for incomplete in (frame(loss, next_page), frame(tab, lineup, next_page), frame(loss, tab, next_page)):
        assert incomplete.page == Page.UNKNOWN
    war = touch.TouchCurrencyWars()
    assert war.result is None
    war._record_match_result(summary)
    assert war.result is False and war.wins == 0
    assert war.frame_type(image, ()).result_title_area == Frame.result_title_area

    clicks = []
    def tap(current, point, *, mark_sent, **kwargs):
        mark_sent()
        clicks.append((current, point))
        return True
    monkeypatch.setattr(war, "_tap", tap)
    observations = iter([animation, summary, summary, returned])
    monkeypatch.setattr(war, "_observe", lambda: next(observations))
    assert war._play_step(animation) is summary
    assert war._play_step(summary) is returned
    assert clicks == [(animation, next_page[1]), (summary, next_page[1])]

    win = frame(("对局胜利", loss[1]), tab, ("晋升点", (195, 866)), next_page)
    war = touch.TouchCurrencyWars()
    assert win.page == Page.MATCH_RESULT
    war._record_match_result(win)
    war._record_match_result(win)
    assert war.result is True and war.wins == 1


def test_only_mobile_controller_and_mobile_frames_can_read_touch_board(monkeypatch):
    import pytest
    from tasks.weekly import currency_wars as shared

    monkeypatch.setattr(shared, "get_ui_profile", lambda _: SimpleNamespace(name="touch_720"))
    image = Image.new("RGB", (1280, 720))
    board = touch.TouchFrame(image, ())
    board.__dict__.update(page=Page.BOARD, capacity=(1, 3))
    war = touch.TouchCurrencyWars()
    assert war._board_layout(board, bench_only=True) == (board, board.bench_slots())
    for controller, frame in ((shared.CurrencyWars(), board), (war, Frame(image, ())),
                              (war, touch.TouchFrame(Image.new("RGB", (1920, 1080)), ()))):
        with pytest.raises(shared.CurrencyWarsActionUnready):
            controller._board_layout(frame, bench_only=True)


@pytest.mark.parametrize("size,confidence,points,texts,accepted", [
    ((1280, 720), 0.9, [(960, 540), (965, 545)], ["货币战争", "货币战争"], True),
    ((1920, 1080), 0.9, [(960, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), 1.01, [(960, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), 0.69, [(960, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), float("nan"), [(960, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), 0.9, [(-1, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), 0.9, [(1920, 540)] * 2, ["货币战争"] * 2, False),
    ((1280, 720), 0.9, [(960, 540)] * 2, ["货币战争", "前往参与"], False),
    ((1280, 720), 0.9, [(960, 540), (980, 540)], ["货币战争"] * 2, False),
])
def test_mobile_entry_tap_requires_valid_stable_label(monkeypatch, size, confidence, points, texts, accepted):
    frames = [SimpleNamespace(image=SimpleNamespace(size=size),
                              label=SimpleNamespace(text=text, point=point, confidence=confidence))
              for point, text in zip(points, texts)]
    war = touch.TouchCurrencyWars()
    clicks = []

    def expect(predicate, seconds, message):
        for frame in frames:
            if predicate(frame):
                return frame
        raise touch.CurrencyWarsUnavailable(message)

    monkeypatch.setattr(war, "_expect", expect)
    monkeypatch.setattr(touch.auto, "click_element", lambda point, *a, **kw: clicks.append(point) or True)
    if accepted:
        war._tap_visible(lambda f: f.label, "entry unconfirmed")
        assert clicks == [(points[-1][0] / 1920, points[-1][1] / 1080, 0, 0)]
    else:
        with pytest.raises(touch.CurrencyWarsUnavailable):
            war._tap_visible(lambda f: f.label, "entry unconfirmed")
        assert not clicks


@pytest.mark.parametrize("count,required,size,confidence,point,enabled,accepted", [
    ((1, 1), 1, (1280, 720), 0.9, (1658, 988), True, True),
    (None, 1, (1280, 720), 0.9, (1658, 988), True, False),
    (None, None, (1280, 720), 0.9, (1658, 988), True, True),
    ((1, 2), 2, (1280, 720), 0.9, (1658, 988), True, False),
    ((2, 2), 1, (1280, 720), 0.9, (1658, 988), True, False),
    ((1, 1), 1, (1920, 1080), 0.9, (1658, 988), True, False),
    ((1, 1), 1, (1280, 720), 1.01, (1658, 988), True, False),
    ((1, 1), 1, (1280, 720), 0.9, (1920, 988), True, False),
    ((1, 1), 1, (1280, 720), 0.9, (1658, 988), False, False),
])
def test_mobile_supply_confirmation_rechecks_known_count_and_point(count, required, size, confidence, point, enabled, accepted):
    button = SimpleNamespace(point=point, confidence=confidence)
    frame = SimpleNamespace(image=SimpleNamespace(size=size),
                            supply_selection=lambda: count,
                            find=lambda *args, **kwargs: button,
                            enabled_button=lambda label: label if enabled else None)
    result = touch.TouchCurrencyWars._supply_confirm(frame, required)
    assert result is (button if accepted else None)


def test_double_observation_requires_distinct_frames_after_the_display_returned(monkeypatch):
    war = touch.TouchCurrencyWars()
    button = Label("货币战争", (950, 530))
    samples = []
    for sequence, floor in ((8, 0), (8, 0), (10, 10), (11, 10)):
        image = Image.new("RGB", (1280, 720))
        image.info.update(adb_frame_seq=sequence, adb_input_floor=floor)
        samples.append(touch.TouchFrame(image, (button,)))

    def observe(predicate, *_):
        assert [predicate(f) for f in samples] == [False, False, False, True]
        war.frame = samples[-1]
        return war.frame

    calls = []
    monkeypatch.setattr(war, "_expect", observe)
    monkeypatch.setattr(touch.auto, "click_element", lambda *args, **kwargs: calls.append(args) or True)
    war._tap_visible(lambda f: f.find("货币战争"), "入口未确认")
    assert len(calls) == 1


def test_cold_launch_only_recognizes_currency_wars_specific_anchors():
    image = Image.new("RGB", (1280, 720))
    labels = (Label("备战阶段", (517, 31)), Label("1-1", (515, 70)), Label("前台区域", (961, 302)),
              Label("后台区域", (961, 580)), Label("出战", (1792, 722)), Label("商店", (1790, 985)))
    assert touch.TouchFrame(image, labels).currency_wars_start_page()
    for page in (Page.BATTLE, Page.REWARD_RECEIPT, Page.CONFIRM_FIGHT, Page.MATCH_RESULT, Page.UNKNOWN):
        other = touch.TouchFrame(image, (Label("下一页", (962, 991)),))
        other.__dict__["page"] = page
        assert not other.currency_wars_start_page()


def test_equipment_uses_the_slots_beside_the_compact_recommend_button():
    from PIL import ImageDraw

    compact = (Label("前后台", (1470, 178)), Label("推荐", (1408, 954)))
    image = Image.new("RGB", (1280, 720), (28, 28, 30))
    draw = ImageDraw.Draw(image)
    for x in (1646, 1731, 1819):
        draw.rectangle((x / 1.5, 790 / 1.5, (x + 25) / 1.5, 844 / 1.5), fill="white")
    frame = touch.TouchFrame(image, compact)
    assert frame.equipment_recommend.point == (1408, 954)
    assert not frame.equipment_full()
    for x, y in frame.equipped_centers:
        draw.rectangle((x / 1.5, (y - 26) / 1.5, (x + 24) / 1.5, (y + 26) / 1.5), fill="white")
    assert touch.TouchFrame(image, compact).equipment_full()


@pytest.mark.parametrize("arrived", (False, True))
@pytest.mark.parametrize("failure", ("false", "timeout", "cancel"))
def test_world_entry_reconciles_missing_touch_receipt_without_replaying(monkeypatch, arrived, failure):
    from module.automation.input_base import begin_input_dispatch
    from tasks.weekly import currency_wars as shared

    war = touch.TouchCurrencyWars()
    image = Image.new("RGB", (1280, 720))
    world = touch.TouchFrame(image, (Label("朝露公馆", (120, 50)), Label("货币战争", (1300, 600))))
    home = touch.TouchFrame(image, ())
    home.__dict__["page"] = Page.HOME
    clock = [0.0]
    clicks = []
    monkeypatch.setattr(shared, "time", SimpleNamespace(
        monotonic=lambda: clock[0], sleep=lambda dt: clock.__setitem__(0, clock[0] + dt)))
    monkeypatch.setattr(war, "_observe", lambda: home if arrived and clock[0] > 3 else world)
    monkeypatch.setattr(touch.auto, "input_handler", SimpleNamespace(reports_dispatch=True))

    def click(*args, **kwargs):
        assert begin_input_dispatch(clock[0])
        clicks.append(clock[0])
        if failure == "timeout":
            raise TimeoutError("触屏回执超时")
        if failure == "cancel":
            error = touch.AdbError("inject_failed", "手势已取消")
            error.touch_receipt = {"release": "cancel", "input_ns": 100, "display_id": 9}
            raise error
        return False

    monkeypatch.setattr(touch.auto, "click_element", click)
    if arrived:
        assert war._open_homepage(world) is home
    else:
        with pytest.raises(touch.CurrencyWarsUnavailable, match="回执不明"):
            war._open_homepage(world)
    assert len(clicks) == 1


@pytest.mark.parametrize("bad_info", ({}, {"adb_frame_seq": 11}, {"adb_frame_seq": 11, "adb_input_floor": None}))
def test_missing_device_frame_identity_cannot_confirm_a_previous_control(bad_info):
    before = SimpleNamespace(image=SimpleNamespace(info={"adb_frame_seq": 10, "adb_input_floor": 0}))
    current = SimpleNamespace(image=SimpleNamespace(info=bad_info))
    assert not touch.same_display_frames(before, current)
