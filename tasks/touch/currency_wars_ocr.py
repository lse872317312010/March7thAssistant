"""触屏货币战争：只在当前画面少一个标志时局部复核，不沿用前一帧的文字或坐标。"""
import re
from dataclasses import dataclass

from module.logger import log
from tasks.weekly import currency_wars_ui as ui
from utils.pause import pause_ctl


@dataclass(frozen=True)
class Marker:
    area: ui.Area
    pattern: str

    def matches(self, frame):
        return tuple(l for l in frame.texts(self.area) if re.fullmatch(self.pattern, l.text))

    def reread(self, frame):
        from module.ocr import ocr

        left, top, right, bottom = self.area
        # 用与整屏相同的设计坐标，在文字周围留出检测边缘。只接受有实际检测框的结果。
        x, y = max(0, left - 26), max(0, top - 18)
        crop = frame.crop((x, y, min(1920, right + 26), min(1080, bottom + 18)))
        rows = ocr.recognize_multi_lines(crop.copy()) or ()
        found = []
        others = list(frame.labels)
        for box, (text, confidence) in rows:
            if box is None or len(box) != 4:
                return None
            cx = x + round(sum(p[0] for p in box) / 4)
            cy = y + round(sum(p[1] for p in box) / 4)
            label = ui.Label(ui.normalized(text), (cx, cy), confidence)
            if left <= cx < right and top <= cy < bottom and re.fullmatch(self.pattern, label.text):
                found.append(label)
            else:
                others.append(label)
        if len(found) != 1 or not 0.90 <= found[0].confidence <= 1:
            return None
        label = found[0]
        # 整屏或局部在同一位置还读出其他文本时，不猜按钮状态（如商店和收起）。
        if any(abs(l.point[0] - label.point[0]) < 85 and abs(l.point[1] - label.point[1]) < 20
               for l in others):
            return None
        return label


def _header(area):
    return Marker(area, "备战阶段"), Marker(area, r"[1-3]-[1-9]\d?")


BOARD_STAGE = (226, 0, 558, 133)
BOARD_HEADER = _header(BOARD_STAGE)
SHOP_STAGE = (28, 30, 203, 140)
SHOP_HEADER = _header(SHOP_STAGE)
SHOP_TOGGLE = (1690, 945, 1885, 1025)
SHOP_REFRESH = (1690, 537, 1882, 625)
FRONT = Marker((850, 284, 1100, 325), ".{0,2}前台区域")
BACK = Marker((820, 538, 1100, 651), ".{0,2}后台区域")
BOARD = (*BOARD_HEADER, FRONT, BACK, Marker(SHOP_TOGGLE, "商店"),
         Marker(ui.BOARD_FIGHT, "|".join(ui.BOARD_ADVANCE)))
SHOP = (*SHOP_HEADER, Marker(SHOP_TOGGLE, "收起"),
        Marker(SHOP_REFRESH, "|".join((*ui.SHOP_REFRESH_LABELS, "自动刷新"))))
INTRO = (Marker((325, 92, 855, 242), "本场对局首领"), Marker((1100, 566, 1450, 760), "本局奇遇"),
         Marker((1150, 922, 1670, 1030), "下一步"))
SUMMARY_TITLE = Marker((185, 48, 635, 192), "|".join((*ui.MATCH_WIN_TITLES, *ui.MATCH_LOSS_TITLES)))
EXIT_SETTLE = Marker((470, 755, 930, 840), "放弃并结算")
EXIT_LEAVE = Marker((990, 755, 1450, 840), "暂时离开")
EXIT_TITLE = Marker((670, 251, 810, 330), "提示")
EXIT = (EXIT_TITLE, Marker((680, 335, 1590, 444), ".*中断挑战并保存当前进度.*"),
        EXIT_SETTLE, EXIT_LEAVE)


def _missing(frame, markers):
    missing = None
    for marker in markers:
        hits = marker.matches(frame)
        if not hits:
            if missing is not None:
                return None
            missing = marker
        elif len(hits) != 1 or hits[0].confidence < 0.70:
            return None
    return missing


def _request(frame):
    if frame.page == ui.Page.CONFLICT and frame.exit_overlay:
        return _missing(frame, EXIT), ui.Page.END_MATCH_CONFIRM
    if frame.page == ui.Page.DETAIL and not frame.detail_dismiss_point() and not BACK.matches(frame):
        return BACK, ui.Page.DETAIL
    if frame.page != ui.Page.UNKNOWN:
        return None
    if frame.employee_panel_visible() and (BACK.matches(frame) or FRONT.matches(frame)):
        return _missing(frame, BOARD_HEADER), ui.Page.DETAIL
    if frame.summary_layout and frame.find("下一页", "下一步", "返回货币战争", area=(520, 735, 1900, 1055)):
        return _missing(frame, (SUMMARY_TITLE,)), ui.Page.MATCH_RESULT
    for markers, expected in ((BOARD, ui.Page.BOARD), (SHOP, ui.Page.SHOP), (INTRO, ui.Page.REVEAL)):
        if missing := _missing(frame, markers):
            return missing, expected
    return None


def recheck(frame):
    """只补一个缺失标志，保留原始截图、帧序号和所有全屏证据，重新走完整分类。"""
    if frame.image.size != (1280, 720):
        return frame
    request = _request(frame)
    if not request or request[0] is None:
        return frame
    marker, expected = request
    pause_ctl.check_stop()
    try:
        label = marker.reread(frame)
    except Exception as error:
        log.debug(f"货币战争局部复核失败（{marker.area}）：{error}")
        return frame
    pause_ctl.check_stop()
    if label is None:
        return frame
    checked = type(frame)(frame.image, (*frame.labels, label))
    checked.a820 = frame.a820
    if checked.page != expected:
        return frame
    if expected == ui.Page.END_MATCH_CONFIRM:
        if checked.exit_dialog_close_point() is None:
            return frame
        # 补读到的弹窗只能用于寻找关闭图标，不授权放弃当前对局。
        checked.rechecked_exit = True
    log.debug(f"货币战争从当前帧补读「{label.text}」，确认{expected.value}")
    return checked
