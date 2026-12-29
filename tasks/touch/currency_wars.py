"""安卓 S2 循环入口。沿触屏指南进入，每局复用共享的识别和策略。"""
import re
import time
from copy import deepcopy
from functools import cached_property

from module.automation import auto
from module.game.adb_transport import AdbError
from module.logger import log
from module.screen import screen
from tasks.touch import currency_wars_ocr as recognition
from tasks.touch.currency_wars_rank import TouchRankFrame, TouchRankMixin
from tasks.touch.currency_wars_runtime import Progress, TouchRuntimeMixin, run_session
from tasks.touch.currency_wars_reward import TouchRewardMixin, touch_reward_page
from tasks.weekly.currency_wars import ACTIVE_PAGES, CurrencyWars, CurrencyWarsReadTimeout, CurrencyWarsRecoverable, CurrencyWarsUnavailable
from tasks.weekly.currency_wars_touch import observed_point, same_display_frames
from tasks.weekly.currency_wars_ui import (
    DETAIL_EQUIP, DETAIL_RECOMMEND, DETAIL_SELL, EMPLOYEE_NAME, HALO_CONFIRM, INVESTMENT_CONFIRM, SUPPLY_CONFIRM,
    TEA_RETURN, BoardLayout, EmployeeHeader, Frame, Page, ShopLayout, template,
)


class TouchFrame(TouchRankFrame, Frame):
    encounter_centers = (594, 1326)
    rechecked_exit = False
    active_exit_settle_area = recognition.EXIT_SETTLE.area
    temporary_leave_area = recognition.EXIT_LEAVE.area
    shop_layout = ShopLayout(
        stage=recognition.SHOP_STAGE, refresh=recognition.SHOP_REFRESH,
        refresh_cost=(1789, 616, 1846, 666),
        left=219, pitch=336, top=-28, scale=1.25,
    )
    board_layout = BoardLayout(
        shop=recognition.SHOP_TOGGLE,
        gold=(1790, 874, 1869, 938), gold_digits=(1800, 880, 1863, 937),
        gold_single=(1803, 881, 1859, 936), coin=(1692, 869, 1806, 944),
        hp=(1362, 48, 1454, 94), xp=(45, 799, 220, 868),
        xp_gain=(35, 735, 230, 800), level=(61, 858, 207, 927),
        exp=(75, 920, 193, 967), xp_cost=(141, 977, 188, 1022),
        front_label=recognition.FRONT.area,
        front_x=(730, 883, 1037, 1190), front_y=397, back_y=670, back_pitch=153,
        bench_y=899, bench_points=tuple((310 + 156 * i, 899) for i in range(9)),
        bench_box=(236, 925, 1640, 981), bench_role_x=47, bench_role_y=-13,
        bench_cost_offset=15, bench_star_offset=9,
    )

    @property
    def stage_area(self):
        # 手机上的备战标题中心在 y≈31，整屏 OCR 的分框稍高就会落在桌面区域外。
        return self.shop_layout.stage if self.shop_open else recognition.BOARD_STAGE

    @cached_property
    def easiest_encounter(self):
        levels = self.encounter_levels
        if levels:
            level, label = min(levels, key=lambda item: (item[0], item[1].point))
            if level == 1 or len(levels) == len(self.encounter_centers):
                return label
        return None

    @cached_property
    def selected_encounter_x(self):
        # 已选卡片两侧有连续的白色竖边，未选卡片只有暗边。
        selected = []
        for x in self.encounter_centers:
            for edge in (x - 240, x + 240):
                strip = self.crop((edge - 10, 430, edge + 11, 688))
                bright = strip.min(axis=2) > 222
                if (bright.sum(axis=1) >= 4).mean() < 0.8:
                    break
            else:
                selected.append(x)
        return selected[0] if len(selected) == 1 else None

    def encounter_submit_point(self):
        if self.easiest_encounter and self.selected_encounter_x == self.easiest_encounter.point[0]:
            label = self.find("选择", area=(610, 935, 1730, 1035))
            if label and label.confidence >= 0.70 and self.enabled_button(label):
                return label.point
        return None

    def investment_confirm(self, *, enabled_only=False):
        button = self.find("确认", area=INVESTMENT_CONFIRM)
        if observed_point(self, button) is None:
            return None
        return self.enabled_button(button) if enabled_only else button

    @cached_property
    def exit_overlay(self):
        # 弹窗可能只识别到部分文字。不能把弹窗背后的棋盘、商店或结算当作当前层。
        if (self.has("中断挑战并保存当前进度", "选择放弃挑战将放弃", area=(580, 270, 1670, 515), contains=True)
                or self.has("暂时离开", area=(440, 675, 1490, 894))):
            return True
        if self.has("结算并重置进度", "确定结束进程", area=(740, 377, 1490, 465), contains=True):
            return False
        return bool(recognition.EXIT_TITLE.matches(self) or self.has("放弃并结算", area=(440, 675, 1490, 894)))

    @cached_property
    def end_match_confirm_area(self):
        if self.exit_overlay:
            for marker in recognition.EXIT:
                hits = marker.matches(self)
                if len(hits) != 1 or hits[0].confidence < 0.70:
                    return None
            return self.active_exit_settle_area
        return super().end_match_confirm_area

    def enabled_button(self, label):
        # 缺字的退局弹窗只允许关闭，不能放弃对局或暂时离开。
        return None if self.rechecked_exit else super().enabled_button(label)

    def exit_dialog_close_point(self):
        if self.end_match_confirm_area == self.active_exit_settle_area:
            return self.match("share/plot/close_phone.png", (1515, 242, 1649, 339), 0.92, scale=1.25)
        return None

    @cached_property
    def summary_layout(self):
        # 三组独立区域至少命中两组，不用翻页按钮推断胜负。
        return sum((
            self.has("奖励信息", "对手信息", area=(130, 460, 660, 620)),
            self.has("我的阵容", area=(705, 285, 1040, 435)),
            self.has("积分", "晋升点", area=(95, 630, 360, 940)),
        )) >= 2

    @cached_property
    def result_title_area(self):
        return recognition.SUMMARY_TITLE.area if self.summary_layout else super().result_title_area

    @cached_property
    def result_heading(self):
        heading = super().result_heading
        if heading and self.result_title_area != super().result_title_area:
            # 动画与明细可能同为“对局未完成 / 下一页”，明细出现就已收到翻页回执。
            return f"对局明细/{heading}"
        return heading

    @cached_property
    def _compact_vitals_offset(self):
        # 只用两条上下相邻的属性读数定位，不依赖血量、能量的数值是否识别正确。
        bars = sorted((label.point[1], label.point[0]) for label in self.texts((1430, 232, 1740, 528))
                      if re.fullmatch(r"\d{1,7}/\d{1,7}", label.text))
        if len(bars) == 2:
            (y1, x1), (y2, x2) = bars
            if 30 <= y2 - y1 <= 62 and abs(x1 - x2) <= 60:
                return y1 - 300
        return None

    @cached_property
    def _compact_offset(self):
        # 紧凑面板的上半部随角色而上下移动，底部的推荐和装备槽不动。
        roles = self.matching(("前台", "后台", "前后台"), (1380, 116, 1640, 342))
        functions = self.matching(("输出", "辅助", "治疗", "守护"), (1720, 116, 1857, 342))
        # 原有紧凑区域之外必须有同排的职能或两条属性读数佐证，避免与普通详情混淆。
        offsets = [l.point[1] - 178 for l in (*roles, *functions)
                   if l.confidence >= 0.70 and (150 <= l.point[1] < 251
                                                or self._compact_vitals_offset is not None
                                                or roles and functions and self.compact_recommend)]
        if self._compact_vitals_offset is not None:
            offsets.append(self._compact_vitals_offset)
        if not offsets:
            return 0
        if max(offsets) - min(offsets) > 18:
            return None  # 转场期间不同高度的资料不能拼成同一个角色。
        return offsets[0]

    @cached_property
    def compact_header(self):
        dy = self._compact_offset or 0
        name = (1380, 102 + dy, 1740, 157 + dy)
        return EmployeeHeader(
            name=name, role=(1380, 150 + dy, 1640, 204 + dy),
            function=(1720, 150 + dy, 1857, 204 + dy), preview_name=name,
        )

    @cached_property
    def compact_role(self):
        return self.find("前台", "后台", "前后台", area=self.compact_header.role)

    @property
    def compact_vitals(self):
        return self._compact_vitals_offset is not None

    @cached_property
    def compact_recommend(self):
        return self.find("推荐", "装备推荐", area=(1260, 910, 1500, 990))

    @cached_property
    def equipped_centers(self):
        if self.employee_header is self.compact_header:
            return ((1575, 954), (1685, 954), (1794, 954))
        return super().equipped_centers

    @cached_property
    def equipment_recommend(self):
        button = self.compact_recommend if self.employee_header is self.compact_header else super().equipment_recommend
        return button if observed_point(self, button) is not None else None

    @cached_property
    def compact_identity_row(self):
        function = self.find("输出", "辅助", "治疗", "守护", area=self.compact_header.function)
        return bool(function and function.confidence >= 0.70
                    and self.value(EMPLOYEE_NAME, self.compact_header.name))

    @cached_property
    def employee_header(self):
        # 紧凑面板的羁绊恰好落在桌面姓名栏。站位或属性条可用于确定姓名读取区域。
        if self.compact_role or self.compact_vitals or self.compact_recommend or self.compact_identity_row:
            return self.compact_header
        return super().employee_header

    def employee_panel_visible(self):
        if self._compact_offset is None:
            return False
        if self.employee_header is self.compact_header:
            return bool(self.compact_role and self.compact_vitals
                        or (self.compact_role or self.compact_vitals)
                        and (self.compact_recommend or self.compact_identity_row))
        return super().employee_panel_visible()

    def employee_name(self, *, local=False):
        if self._compact_offset is None:
            return None
        header = self.employee_header
        if header is not self.compact_header and not (
            self.has("前台", "后台", "前后台", area=header.role)
            or self.has(*DETAIL_RECOMMEND, area=DETAIL_EQUIP) or self.has("出售", area=DETAIL_SELL)
        ):
            return None
        return super().employee_name(local=local)

    @cached_property
    def halo_detail_role(self):
        # 拖入主角后打开的独立卡片没有备战标题。由卡片底部文字和站位行定位，
        # 职能或两条相邻属性读数提供第二组证据，不依赖某个角色的固定高度。
        title = self.find("角色详情", area=(25, 800, 1895, 1060))
        if observed_point(self, title) is None:
            return None
        # 站位前的黑白方块有时和文字合并，被识别为“日”。仍要求整行唯一。
        role = self.find("前台", "后台", "前后台", "日前台", "日后台", "日前后台",
                         area=(260, 88, 1690, 462))
        if observed_point(self, role) is None:
            return None
        x, y = role.point
        function = self.find("输出", "辅助", "治疗", "守护", area=(x + 52, y - 26, x + 500, y + 27))
        if observed_point(self, function):
            return role
        bars = sorted((l.point[1], l.point[0]) for l in self.texts((x - 150, y + 55, x + 450, y + 310))
                      if re.fullmatch(r"\d{1,7}/\d{1,7}", l.text))
        if len(bars) == 2 and 24 <= bars[1][0] - bars[0][0] <= 80 and abs(bars[0][1] - bars[1][1]) <= 75:
            return role
        return None

    @cached_property
    def halo_detail_name(self):
        if self.halo_detail_role is None:
            return None
        x, y = self.halo_detail_role.point
        names = [label for label in self.texts((x - 170, y - 92, x + 290, y - 17))
                 if label.text not in ("试用", "角色详情") and re.fullmatch(EMPLOYEE_NAME, label.text)]
        if len(names) == 1 and observed_point(self, names[0]):
            return names[0].text
        return None

    def halo_detail_matches(self, name):
        return self.halo_detail_name == name if self.halo_detail_name else None

    @cached_property
    def halo_detail_close(self):
        return self.panel_close_icon

    @cached_property
    def panel_close_icon(self):
        # 独立卡片的叉号可能在卡片右上角而非屏幕最右侧。只使用实际匹配且唯一的图标。
        import cv2
        import numpy as np

        if self.image.size != (1280, 720):
            return None
        # 直接匹配手机原始像素，避免 1.5 倍放大后细线偏移。最终再换算到控制器设计坐标。
        left = 706
        source = cv2.cvtColor(np.asarray(self.image.crop((left, 0, 1280, 254))), cv2.COLOR_RGB2GRAY)
        icon = cv2.cvtColor(template("share/plot/close_phone.png"), cv2.COLOR_RGB2GRAY)
        point, best = None, 0.0
        for size in range(23, 41):
            target = cv2.resize(icon, (size, size), interpolation=cv2.INTER_AREA)
            # 深色卡片上是白叉，浅色卡片上是黑叉。两种极性共同参与唯一性检查。
            scores = np.abs(cv2.matchTemplate(source, target, cv2.TM_CCOEFF_NORMED))
            _, peak, _, (x, y) = cv2.minMaxLoc(scores)
            if peak < 0.93:
                continue
            candidate = (round((left + x + size / 2) * 1.5), round((y + size / 2) * 1.5))
            if point and max(abs(a - b) for a, b in zip(point, candidate)) > 6:
                return None
            scores[max(0, y - 4):y + 5, max(0, x - 4):x + 5] = 0
            if scores.max() >= 0.93:
                return None
            if peak > best:
                point, best = candidate, peak
        return point

    @cached_property
    def action_context(self):
        if self.page == Page.HALO_DETAIL and self.halo_detail_role:
            # 关闭前的新帧也必须属于同一张角色卡。
            return self.page, self.stage, self.halo_detail_name
        return super().action_context

    def halo_target_present(self):
        if self.has("尚未选择主角角色和光环"):
            return False
        return super().halo_target_present()

    @cached_property
    def page(self):
        page = super().page
        if self.exit_overlay and page not in (Page.DISCONNECTED, Page.END_MATCH_CONFIRM):
            return Page.CONFLICT
        if page == Page.HALO_DETAIL and self.image.size == (1280, 720) and not self.halo_detail_role:
            # 桌面矩形恰好命中也不能绕过手机端的唯一性检查。
            return Page.CONFLICT
        if self.halo_detail_role and page in (Page.UNKNOWN, Page.HALO_DETAIL, Page.HALO, Page.DETAIL, Page.BOARD, Page.SHOP):
            if page not in (Page.UNKNOWN, Page.HALO_DETAIL) or self.has(
                    "备战阶段", "返回主角选择", "选择一个角色获得主角光环", "返回备战界面"):
                return Page.CONFLICT
            return Page.HALO_DETAIL
        if page == Page.UNKNOWN and self.has("角色详情"):
            anchors = self.matching(("角色详情", "前台", "后台", "前后台", "输出", "辅助", "治疗", "守护"),
                                    (0, 0, 1920, 1080))
            log.debug(f"主角光环详情待复核，标志位置 {[(l.text, l.point) for l in anchors]}")
        if self._compact_offset is None and page in (Page.DETAIL, Page.BOARD, Page.BENCH_FULL, Page.SHOP):
            return Page.CONFLICT
        # 面板淡入或 OCR 漏字时，背景的商店、出战仍可能可读。等下一帧核实再操作。
        if page in (Page.BOARD, Page.BENCH_FULL, Page.SHOP) and self.employee_header is self.compact_header:
            return Page.CONFLICT
        return touch_reward_page(self, page)

    def detail_dismiss_point(self):
        if self.page not in (Page.DETAIL, Page.PARTNER_DETAIL, Page.EQUIPMENT):
            return None
        # 触屏左上角会退出对局。点选详情面板外的棋盘行标题。
        for text, area in (("后台区域", recognition.BACK.area),
                           ("前台区域", self.board_layout.front_label)):
            label = self.find(text, area=area, contains=True)
            if label and label.confidence >= 0.70:
                return label.point
        return None

    def currency_wars_start_page(self):
        """只有本玩法独有的标记可以放行冷启动或接管。普通战斗和领奖页也会出现相似按钮。"""
        if self.image.size != (1280, 720):
            return False
        page = self.page
        if page in (Page.HOME, Page.MODES, Page.RANK):
            return self.season
        if page == Page.END_MATCH_CONFIRM:
            return CurrencyWars._native_exit_prompt(self)
        if page == Page.HALO_DETAIL:
            return bool(self.halo_detail_name and self.halo_detail_close)
        if page == Page.MATCH_RESULT:
            return (self.result_title_area != Frame.result_title_area
                    or self.has("返回货币战争", area=(500, 735, 1900, 1055)))
        if page not in ACTIVE_PAGES or page == Page.BATTLE:
            return False
        if self.stage and self.has("备战阶段", area=self.stage_area):
            return True
        if page == Page.REVEAL:
            return self.intro_button() is not None or self.has("入画奇航", contains=True)
        if page == Page.HALO:
            return True  # 此页面要求出现“选择一个角色获得主角光环”。
        return page in (Page.CHOICE, Page.TEA) and self.has("返回备战界面", area=TEA_RETURN, contains=True)


class TouchCurrencyWars(TouchRuntimeMixin, TouchRankMixin, TouchRewardMixin, CurrencyWars):
    frame_type = TouchFrame
    ui_profile = "touch_720"

    def __init__(self, *, on_summary=None):
        super().__init__()
        self.progress = Progress()
        self.wins = 0
        self.on_summary = on_summary
        self._ocr_sample = None
        self._ocr_lines = {}

    def _perform_frame_ocr(self):
        # 静态菜单常连续产生相同画面。只复用一次完整识别，始终重新分类并使用新帧的时序。
        image = auto.screenshot
        viewport = image.info.get("adb_viewport")
        cached, self._ocr_sample = self._ocr_sample, None
        if viewport is None:
            return super()._perform_frame_ocr()
        if cached is not None:
            finished, previous, result = cached
            if (0 <= time.monotonic() - finished <= 3 and previous.info.get("adb_viewport") == viewport
                    and image.info["adb_ocr_floor"] <= previous.info["adb_frame_seq"] < image.info["adb_frame_seq"]
                    and previous.tobytes() == image.tobytes()):
                image.info["adb_ocr_reused"] = True
                auto.ocr_result = result
                return
        from module.ocr.ncnn_engine import reuse_unchanged_lines

        with reuse_unchanged_lines(self._ocr_lines):
            super()._perform_frame_ocr()
        if auto.ocr_result:
            self._ocr_sample = time.monotonic(), image, deepcopy(auto.ocr_result)

    def _capture(self):
        return recognition.recheck(super()._capture())

    def _on_match_result(self, frame):
        # 共享控制器只在本局首次确认胜负时触发；领奖或返回首页可能稍后被停止。
        if self.result is True:
            self.wins += 1
            summary = f"货币战争已胜利 {self.wins} 局"
        elif self.result is False:
            summary = f"货币战争本局战败，本轮已胜利 {self.wins} 局"
        else:
            return
        self.progress.outcomes += 1
        log.info(summary)
        if self.on_summary:
            self.on_summary(summary)

    def _resume_on_launch(self, frame):
        return (isinstance(frame, TouchFrame) and frame.currency_wars_start_page()
                and (frame.page in ACTIVE_PAGES or self._native_exit_prompt(frame)))

    def _locate_game_action(self, frame, action):
        if action == "back":
            if frame.image.size != (1280, 720):
                return None
            if frame.page in (Page.DETAIL, Page.PARTNER_DETAIL, Page.EQUIPMENT):
                point = frame.detail_dismiss_point()
                return (point,) if point is not None else None
            if frame.page in (Page.RAIL_SHOP, Page.BLACK_MARKET, Page.HALO_DETAIL):
                point = self._overlay_close_point(frame, None)
                return (point,) if point is not None else None
        return super()._locate_game_action(frame, action)

    def _overlay_close_point(self, frame, desktop_point):
        if frame.page not in (Page.RAIL_SHOP, Page.BLACK_MARKET, Page.HALO_DETAIL):
            return None
        for area, names in (
            ((0, 0, 1920, 165), ("返回备战界面", "返回", "关闭")),
            ((250, 860, 1880, 1060), ("点击空白处关闭", "返回备战界面", "返回", "关闭")),
        ):
            label = frame.find(*names, area=area)
            if label and label.confidence >= 0.70:
                return label.point
        if frame.page == Page.HALO_DETAIL and isinstance(frame, TouchFrame):
            if frame.halo_detail_close is None:
                role = frame.halo_detail_role
                log.debug(f"主角光环详情未定位唯一关闭图标，站位行 {role.point if role else None}，等待新帧")
            return frame.halo_detail_close
        return frame.match("share/plot/close_phone.png", (1500, 0, 1920, 340), 0.94, scale=1.25)

    @staticmethod
    def _supply_confirm(frame, required=None):
        count = frame.supply_selection()
        if count is None and required is not None:
            return None
        if count is not None and (count[0] != count[1] or required not in (None, count[1])):
            return None
        button = frame.find("确认", area=SUPPLY_CONFIRM)
        if observed_point(frame, button) is not None:
            return frame.enabled_button(button)
        return None

    def _choose_halo_effect(self, frame, option, advanced, can_confirm):
        planned = option(frame, 0)
        column = int(planned.point[0] > 960) if planned is not None else None
        title = frame.halo_title(column) if column is not None else None
        selected = None
        was_empty = False

        def same_target(f):
            return can_confirm(f) and (title is None or f.halo_title(column) == title)

        def empty(f):
            return f.has("尚未选择主角角色和光环", "尚未选择主角光环")

        def choose(f, _):
            # 等待回执和补点时保持策略首选，避免下一次重试切到另一张卡。
            if f.has("尚未选择主角角色和光环") or not same_target(f):
                return None
            candidate = option(f, 0)
            if candidate is not None and (column is None or int(candidate.point[0] > 960) == column):
                return candidate
            return None

        def mark_selection(f, point):
            nonlocal selected, was_empty
            index = int(point[0] > 960)
            button = f.find("确认", area=HALO_CONFIRM)
            was_disabled = observed_point(f, button) is not None and not f.enabled_button(button)
            was_empty = (empty(f) and was_disabled) or (selected == index and was_empty)
            selected = index

        def confirm(f):
            nonlocal was_empty
            if selected is None or not same_target(f) or empty(f):
                return None
            button = f.find("确认", area=HALO_CONFIRM)
            if not observed_point(f, button) or not f.enabled_button(button):
                return None
            if f.halo_effect_selected(1 - selected):
                was_empty = False
                return None
            if was_empty or f.halo_effect_selected(selected):
                return button.point
            return None

        return self._choose_single(
            frame, choose, confirm, advanced, "手机主角光环选中或提交后未确认",
            ready_confirm=confirm, on_select=mark_selection,
        )

    def _choose(self, frame):
        if frame.choice != "遭遇节点":
            return super()._choose(frame)
        if self.lineup and self.lineup.a820:
            frame = self._prepare_a820_encounter(frame)
            if frame.page != Page.CHOICE or frame.choice != "遭遇节点":
                return frame
        stage = frame.stage
        submitted = None

        def same_encounter(f):
            return f.page == Page.CHOICE and f.choice == "遭遇节点" and (stage is None or f.stage in (None, stage))

        def advanced(f):
            return f.page in ACTIVE_PAGES and not same_encounter(f)

        def selected_card(f):
            if f.easiest_encounter and f.selected_encounter_x == f.easiest_encounter.point[0]:
                return min(level for level, _ in f.encounter_levels), f.selected_encounter_x
            return None

        def card(f):
            if f.easiest_encounter and selected_card(f) is None:
                return f.easiest_encounter.point
            return None

        def confirmation(f):
            point = f.encounter_submit_point()
            if point is not None and (submitted is None or selected_card(f) == submitted):
                return (point,)

        def submit(f, point, *, mark_sent):
            def mark_submit():
                nonlocal submitted
                submitted = selected_card(f)

            return self._tap(f, point, mark_sent=mark_sent, before_click=mark_submit)

        try:
            for _ in range(3):
                if selected_card(frame) is None:
                    frame = self._click_to(
                        frame, card, lambda f: advanced(f) or same_encounter(f) and selected_card(f) is not None,
                        "未确认手机遭遇卡片已选中", seconds=12, attempts=2, same_view=same_encounter,
                    )
                    if advanced(frame):
                        return frame
                # 发出确认前可重新选卡；发出后只允许在同一难度、同一栏补点确认。
                frame = self._action(
                    frame, confirmation, submit,
                    lambda f: advanced(f) or submitted is None and same_encounter(f) and card(f) is not None,
                    "未确认手机遭遇选择后转场", seconds=14, attempts=2,
                    same_view=same_encounter,
                )
                if advanced(frame):
                    return frame
            raise CurrencyWarsUnavailable("遭遇卡选中状态反复变化，已保留现场")
        except CurrencyWarsRecoverable as error:
            raise CurrencyWarsUnavailable(f"遭遇选择未完成，已保留现场：{error}") from error

    def _tap_visible(self, locate, message, *, arrival=None, seconds=12):
        previous = None

        def stable(frame):
            nonlocal previous
            label = locate(frame)
            point = observed_point(frame, label)
            current = (label.text, point, frame) if point is not None else None
            matched = (current is not None and previous is not None
                       and current[0] == previous[0]
                       and same_display_frames(previous[2], frame)
                       and max(abs(a - b) for a, b in zip(current[1], previous[1])) <= 8)
            previous = current
            return matched

        dispatched = False

        def mark_sent(*_):
            nonlocal dispatched
            dispatched = True

        for _ in range(2):
            previous = None
            self._expect(stable, 12, message)
            x, y = previous[1]
            try:
                delivered = self._dispatch_input(auto.click_element, (x / 1920, y / 1080, 0, 0), "crop",
                                                 take_screenshot=False, need_ocr=False, mark_sent=mark_sent)
            except (AdbError, TimeoutError) as error:
                if not dispatched or (isinstance(error, AdbError)
                                      and (error.touch_receipt is None or error.code == "inject_denied")):
                    raise
                log.warning(f"货币战争入口等待画面回执：{error}")
                delivered = False
            if delivered:
                return self._expect(arrival, seconds, message) if arrival is not None else None
            if dispatched:
                # 已尝试注入，后端返回 False 并不能证明游戏没有收到。只读新画面，不重发。
                if arrival is not None:
                    current = self._wait(arrival, seconds)
                    if current is not None:
                        return current
                raise CurrencyWarsUnavailable(f"{message}（触屏输入回执不明，已保留现场，未重发）")
        raise CurrencyWarsUnavailable(message)

    def _guide_label(self, frame, *labels, area):
        if screen.check_screen("guide5", take_screenshot=False):
            return frame.find(*labels, area=area)
        return None

    def _open_homepage(self, frame, *, autotry=False):
        if self._world_interaction(frame):
            try:
                return self._enter_from_world()
            except CurrencyWarsReadTimeout:
                if self.frame is not None and self.frame.page == Page.HOME:
                    return self.frame
                log.info("公馆交互未确认，改由星际和平指南进入")
        screen.change_to("guide5", max_recursion=0, autotry=False)

        def participate(f):
            if f.has("货币战争", "入画奇航", area=(640, 140, 1920, 1060), contains=True):
                return self._guide_label(f, "前往参与", area=(600, 140, 1920, 1060))
            return None

        self._tap_visible(
            lambda f: self._guide_label(f, "货币战争", area=(0, 130, 950, 1050)),
            "旷宇纷争中未确认货币战争详情", arrival=participate,
        )
        frame = self._tap_visible(
            participate, "未确认前往参与并进入货币战争首页或朝露公馆",
            arrival=lambda f: f.page == Page.HOME or self._world_interaction(f), seconds=25,
        )
        return frame if frame.page == Page.HOME else self._enter_from_world()

    def _enter_from_world(self):
        return self._tap_visible(
            self._world_interaction, "未确认从朝露公馆进入货币战争首页",
            arrival=lambda f: f.page == Page.HOME, seconds=15,
        )

    @staticmethod
    def _world_interaction(frame):
        if frame.page == Page.UNKNOWN and frame.has("朝露公馆", area=(0, 0, 700, 240), contains=True):
            return frame.find("货币战争", area=(900, 270, 1920, 1000))
        return None


def recognize_start_page(image):
    import numpy as np
    from module.ocr import ocr

    if image.size == (1280, 720):
        frame = TouchFrame.from_ocr(image, ocr.recognize_multi_lines(np.asarray(image)) or ())
        frame = recognition.recheck(frame)
        if frame.currency_wars_start_page():
            return frame.page.value
    return None


def run_loop(*, on_summary=None):
    return run_session(TouchCurrencyWars(on_summary=on_summary))
