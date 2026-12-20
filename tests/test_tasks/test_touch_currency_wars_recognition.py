from itertools import combinations
from unittest.mock import Mock

from PIL import Image
import pytest

from module.ocr import ocr
from tasks.touch import currency_wars as touch, currency_wars_ocr as recognition
from tasks.weekly.currency_wars_ui import Label, Page
from utils.pause import RunStopRequested


BOARD = (("备战阶段", 517, 19), ("1-1", 515, 58), ("前台区域", 961, 302), ("后台区域", 961, 580),
         ("商店", 1790, 985), ("出战", 1792, 722))
SHOP = (("备战阶段", 120, 61), ("1-2", 119, 110), ("收起", 1790, 984), ("刷新", 1784, 584))
EXIT = (("提示", 735, 291), ("是否中断挑战并保存当前进度？", 1028, 382),
        ("放弃并结算", 723, 795), ("暂时离开", 1245, 795))
SUMMARY = (("对局未完成", 412, 168), ("我的阵容", 790, 360), ("积分", 180, 716), ("下一页", 962, 991))
INTRO = (("本场对局首领", 632, 116), ("本局奇遇", 1272, 650), ("下一步", 1510, 988))
PANEL = (("镜流", 1422, 254), ("前后台", 1471, 303), ("输出", 1805, 302),
         ("16165/61651", 1579, 426), ("70/140", 1580, 470), ("推荐", 1408, 950))
DETAIL = BOARD[:4] + PANEL


def frame(rows, *, close=False, size=(1280, 720)):
    image = Image.new("RGB", size, "white")
    if close:
        with Image.open("assets/images/share/plot/close_phone.png") as icon:
            image.paste(icon.convert("RGB").resize((32, 32)), (1042, 180))
    image.info["adb_frame_seq"] = 57
    return touch.TouchFrame(image, tuple(Label(text, (x, y)) for text, x, y in rows))


def detection(marker, row, confidence=0.98):
    text, x, y = row
    left, top, _, _ = marker.area
    x -= max(0, left - 26)
    y -= max(0, top - 18)
    box = [(x - 15, y - 6), (x + 15, y - 6), (x + 15, y + 6), (x - 15, y + 6)]
    return box, (text, confidence)


@pytest.mark.parametrize("rows, expected, target, marker", [
    (rows, page, row, marker)
    for rows, page, markers in (
        (BOARD, Page.BOARD, recognition.BOARD),
        (SHOP, Page.SHOP, recognition.SHOP),
        (INTRO, Page.REVEAL, recognition.INTRO),
        (SUMMARY, Page.MATCH_RESULT, (recognition.SUMMARY_TITLE,)),
        (DETAIL, Page.DETAIL, recognition.BOARD_HEADER),
    )
    for row, marker in zip(rows, markers)
])
def test_recheck_one_missing_label_on_same_image(monkeypatch, rows, expected, target, marker):
    initial = frame([row for row in rows if row != target])
    initial.a820 = True
    assert initial.page == Page.UNKNOWN
    read = Mock(return_value=[detection(marker, target)])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    monkeypatch.setattr(touch.CurrencyWars, "_capture", lambda self: initial)
    checked = touch.TouchCurrencyWars()._capture()
    assert checked.page == expected
    assert checked.currency_wars_start_page()
    assert checked.a820 and checked.image is initial.image and checked.image.info["adb_frame_seq"] == 57
    assert checked.labels == (*initial.labels, Label(target[0], target[1:], 0.98))
    assert initial.page == Page.UNKNOWN
    assert recognition.recheck(checked) is checked
    read.assert_called_once()


@pytest.mark.parametrize("index", range(len(EXIT)))
@pytest.mark.parametrize("close", [False, True])
def test_partial_dialog_masks_board_and_cannot_abandon_or_leave(monkeypatch, index, close):
    initial = frame(BOARD + EXIT[:index] + EXIT[index + 1:], close=close)
    assert initial.page == Page.CONFLICT
    read = Mock(return_value=[detection(recognition.EXIT[index], EXIT[index])])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    checked = recognition.recheck(initial)
    read.assert_called_once()
    if close:
        assert checked.page == Page.END_MATCH_CONFIRM and checked.exit_dialog_close_point()
        assert checked.enabled_button(checked.find("暂时离开")) is None
        assert frame(EXIT).end_match_confirm() is not None
    else:
        assert checked is initial and checked.exit_dialog_close_point() is None
    assert checked.end_match_confirm() is None


@pytest.mark.parametrize("background", [BOARD, SHOP, DETAIL, SUMMARY])
def test_any_incomplete_exit_prompt_blocks_the_underlying_page(monkeypatch, background):
    read = Mock(return_value=[])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    for count in (1, 2, 3):
        for visible in combinations(EXIT, count):
            partial = frame(background + visible)
            assert recognition.recheck(partial) is partial
            assert partial.page == Page.CONFLICT and not partial.currency_wars_start_page()
            assert partial.detail_dismiss_point() is None and partial.end_match_confirm() is None
    assert read.call_count == 4  # 只有恰好缺一个标志的四种情况可以补读。


@pytest.mark.parametrize("issue", [
    "weak", "duplicate", "outside", "contradiction", "error", "empty", "no_box", "local_conflict", "partial_box",
])
def test_bad_local_reads_never_authorize_input(monkeypatch, issue):
    initial = frame(BOARD[:4] + BOARD[5:] + ((("收起", 1790, 985),) if issue == "contradiction" else ()))
    assert initial.page == Page.UNKNOWN
    hit = detection(recognition.BOARD[4], BOARD[4], 0.89 if issue == "weak" else 0.98)
    read = Mock(return_value={
        "duplicate": [hit, hit], "empty": [], "no_box": [(None, ("商店", 0.99))],
        "local_conflict": [hit, detection(recognition.BOARD[4], ("收起", 1790, 985))],
        "partial_box": [([hit[0][0]], hit[1])],
        "outside": [detection(recognition.BOARD[4], ("商店", 1685, 985))],
    }.get(issue, [hit]))
    if issue == "error":
        read.side_effect = RuntimeError("OCR unavailable")
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    assert recognition.recheck(initial) is initial
    read.assert_called_once()


def test_no_recheck_for_healthy_unknown_ambiguous_or_wrong_resolution(monkeypatch):
    read = Mock()
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    for current in (frame(BOARD), frame(SHOP), frame(DETAIL), frame(()), frame(SUMMARY[-1:]),
                    frame(BOARD[2:]), frame(BOARD[1:] + (BOARD[1],)), frame(BOARD + EXIT[:1]),
                    frame(BOARD + EXIT[2:]), frame(BOARD[1:], size=(1920, 1080))):
        assert recognition.recheck(current) is current
    assert frame(SUMMARY[-1:]).page != Page.MATCH_RESULT
    assert frame(BOARD + EXIT[:1]).page == Page.CONFLICT
    assert frame(BOARD + EXIT[2:]).page == Page.CONFLICT
    read.assert_not_called()


def test_panel_with_shifted_header_uses_only_observed_dismiss_point(monkeypatch):
    initial = frame(BOARD[:2] + PANEL)
    assert initial.page == Page.DETAIL and initial.employee_name() == "镜流"
    assert initial.detail_dismiss_point() is None
    read = Mock(return_value=[detection(recognition.BACK, BOARD[3])])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    checked = recognition.recheck(initial)
    assert checked.detail_dismiss_point() == (961, 580)
    assert checked.equipment_recommend.point == (1408, 950)
    mixed = frame(BOARD + PANEL + (("后台", 1471, 178),))
    assert mixed.page == Page.CONFLICT and mixed.employee_name() is None
    assert recognition.recheck(mixed) is mixed
    read.assert_called_once()


def test_start_page_rechecks_only_the_missing_header(monkeypatch):
    rows = [([(x / 1.5, y / 1.5)] * 4, (text, 0.98)) for text, x, y in BOARD[1:]]
    read = Mock(side_effect=[rows, [detection(recognition.BOARD_HEADER[0], BOARD[0])]])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    assert touch.recognize_start_page(frame(()).image) == Page.BOARD.value
    assert read.call_count == 2
    assert read.call_args.args[0].shape[1] < 500


def test_stop_during_local_read_prevents_recovery(monkeypatch):
    initial = frame(SHOP[1:])
    read = Mock(return_value=[detection(recognition.SHOP_HEADER[0], SHOP[0])])
    monkeypatch.setattr(ocr, "recognize_multi_lines", read)
    monkeypatch.setattr(recognition.pause_ctl, "check_stop", Mock(side_effect=[None, RunStopRequested()]))
    with pytest.raises(RunStopRequested):
        recognition.recheck(initial)
    read.assert_called_once()


def halo_detail(x=865, y=308, name="镜流", *, extra=(), close=False):
    # 光环页单独打开详情后没有关卡号、备战行标题和“推荐”，卡片内部各行相对排列。
    rows = (("试用", x - 100, y - 70), (name, x - 25, y - 52), ("前后台", x, y),
            ("输出", x + 319, y), ("云上五晓", x + 13, y + 49), ("连击", x + 142, y + 49),
            ("161165/611651", x + 85, y + 121), ("70/140", x + 85, y + 171),
            ("战技天赋", x + 29, y + 359), ("角色详情", 960, 990))
    return frame((*rows, *extra), close=close)


@pytest.mark.parametrize("x,y", [(865, 308), (915, 188), (763, 248), (921, 352)])
def test_touch_halo_detail_tracks_the_character_row(x, y):
    detail = halo_detail(x, y, close=True)
    assert detail.page == Page.HALO_DETAIL
    assert detail.halo_detail_matches("镜流") is True
    assert detail.halo_detail_matches("白露") is False
    assert detail.detail_dismiss_point() is None
    assert touch.TouchCurrencyWars()._overlay_close_point(detail, None) is not None


def test_touch_halo_detail_never_uses_a_trait_or_an_ambiguous_identity():
    for current in (halo_detail(name=""), halo_detail(extra=(("白露", 922, 251),))):
        assert current.page == Page.HALO_DETAIL
        assert current.halo_detail_matches("镜流") is None
        assert current.halo_detail_matches("云上五晓") is None
    assert halo_detail(extra=(("后台", 808, 228),)).page != Page.HALO_DETAIL
    duplicate = halo_detail(x=865, y=246, extra=(("后台", 813, 213),))
    assert duplicate.page == Page.CONFLICT and duplicate.halo_detail_matches("镜流") is None
    assert halo_detail(extra=(("选择一个角色获得主角光环", 960, 85),)).page == Page.CONFLICT
    assert halo_detail(extra=BOARD).page == Page.CONFLICT
    assert frame((("角色详情", 960, 990), ("镜流", 870, 301))).page == Page.UNKNOWN


@pytest.mark.parametrize("size", [23, 25, 28, 30, 31, 32, 37, 38, 40])
def test_touch_halo_detail_only_uses_one_visible_close_icon(size):
    war = touch.TouchCurrencyWars()
    blank = halo_detail()
    assert not blank.currency_wars_start_page()
    assert war._overlay_close_point(blank, (1863, 65)) is None
    detail = halo_detail()
    multiple = halo_detail(close=True)
    with Image.open("assets/images/share/plot/close_phone.png") as icon:
        for candidate in (detail, multiple):
            candidate.image.paste(icon.convert("RGB").resize((size, size)), (876, 83))
    assert detail.currency_wars_start_page() and war._resume_on_launch(detail)
    x, y = war._overlay_close_point(detail, (1863, 65))
    assert abs(x - (876 + size / 2) * 1.5) < 2 and abs(y - (83 + size / 2) * 1.5) < 2
    assert war._overlay_close_point(multiple, (1863, 65)) is None
    assert not multiple.currency_wars_start_page()


@pytest.mark.parametrize("role", ["前后台", "日前后台"])
def test_halo_detail_white_close_on_dark_background(role):
    from PIL import ImageOps

    rows = (("试用", 759, 87), ("万敌", 827, 121), (role, 873, 170), ("输出", 1208, 170),
            ("奇兽花园", 757, 226), ("80/160", 982, 338), ("角色详情", 962, 988))
    detail, ambiguous = frame(rows), frame(rows, close=True)
    with Image.open("assets/images/share/plot/close_phone.png") as icon:
        white = ImageOps.invert(icon.convert("RGB")).resize((32, 32))
        for candidate in (detail, ambiguous):
            candidate.image.paste(white, (1216, 21))
    assert detail.page == Page.HALO_DETAIL
    assert detail.halo_detail_matches("万敌") is True
    assert detail.halo_detail_matches("奇兽花园") is False
    assert detail.currency_wars_start_page()
    assert detail.halo_detail_close == (1848, 56)
    assert ambiguous.halo_detail_close is None
    assert not ambiguous.currency_wars_start_page()


@pytest.mark.parametrize("outcome", ["matched", "different", "changed_face", "missing_close", "empty_again"])
def test_mobile_halo_drag_detail_and_return_require_same_employee(monkeypatch, outcome):
    from types import SimpleNamespace

    from PIL import ImageDraw
    from tasks.weekly import currency_wars as engine, currency_wars_strategy as strategy

    war = touch.TouchCurrencyWars()
    target = strategy.Slot("front", 2, (1037, 397), True, strategy.Unit("镜流", True, True, 1, equipment=0))
    halo = (("选择一个角色获得主角光环", 960, 84), ("角色详情", 184, 988), ("确认", 962, 961))
    empty = frame((*halo, ("尚未选择主角角色和光环", 960, 890)))
    placed = frame((*halo, ("尚未选择主角光环", 960, 890)))
    ImageDraw.Draw(placed.image).rectangle((620, 274, 641, 312), fill="black")
    detail = halo_detail(name="白露" if outcome == "different" else "镜流", close=outcome != "missing_close")
    returned = frame((*halo, ("尚未选择主角光环", 960, 890)))
    ImageDraw.Draw(returned.image).rectangle((620, 274, 641, 312), fill="red" if outcome == "changed_face" else "black")
    if outcome == "empty_again":
        returned.labels = empty.labels
    war.halo_candidate = engine.HaloSelection("1-9", ((target, empty.crop((0, 0, 50, 50))),))
    war.halo_identity_retries["1-9"] = 1
    current, now, seq = empty, 0.0, 0
    actions = []

    def advance(seconds):
        nonlocal now
        now += seconds

    def observe():
        nonlocal seq
        advance(1.8)
        seq += 1
        image = current.image.copy()
        image.info.update(adb_frame_seq=seq, adb_input_floor=0)
        war.frame = touch.TouchFrame(image, current.labels)
        return war.frame

    def drag(f, start, end, *, mark_sent, before_drag, **kwargs):
        nonlocal current
        mark_sent()
        before_drag()
        actions.append((start, end))
        current = placed
        return True

    def tap(f, point, *, mark_sent, **kwargs):
        nonlocal current
        mark_sent()
        actions.append((f.page, point))
        current = detail if current is placed else returned
        return True

    monkeypatch.setattr(engine, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance))
    monkeypatch.setattr(war, "_observe", observe)
    monkeypatch.setattr(war, "_drag", drag)
    monkeypatch.setattr(war, "_tap", tap)
    if outcome == "matched":
        result = war._recover_halo_identity(observe(), (0.1,) * 4, "肖像不清")
        assert result.page == Page.HALO and war.halo_candidate.same_face(result)
    else:
        with pytest.raises(engine.CurrencyWarsUnavailable):
            war._recover_halo_identity(observe(), (0.1,) * 4, "肖像不清")
        assert war.halo_candidate.selected_face is None
    assert actions[:2] == [((1013, 618), (960, 446)), (Page.HALO, (184, 988))]
    assert actions[2:] == ([] if outcome == "missing_close" else [(Page.HALO_DETAIL, detail.halo_detail_close)])
