"""安卓 S2 循环入口。沿触屏指南进入，每局复用共享的识别和策略。"""
from functools import cached_property

from module.automation import auto
from module.logger import log
from module.screen import screen
from tasks.weekly.currency_wars import CurrencyWars, CurrencyWarsUnavailable
from tasks.weekly.currency_wars_ui import BoardLayout, Frame, Page, ShopLayout
from utils.pause import pause_ctl


class TouchFrame(Frame):
    active_exit_settle_area = (470, 755, 930, 840)
    temporary_leave_area = (990, 755, 1450, 840)
    shop_layout = ShopLayout(
        stage=(28, 30, 203, 140), refresh=(1690, 537, 1882, 625),
        refresh_cost=(1789, 616, 1846, 666),
        left=219, pitch=336, top=-28, scale=1.25,
    )
    board_layout = BoardLayout(
        shop=(1690, 945, 1885, 1025),
        gold=(1790, 874, 1869, 938), gold_digits=(1800, 880, 1863, 937),
        gold_single=(1803, 881, 1859, 936), coin=(1692, 869, 1806, 944),
        hp=(1362, 48, 1454, 94), xp=(45, 799, 220, 868),
        xp_gain=(35, 735, 230, 800), level=(61, 858, 207, 927),
        exp=(75, 920, 193, 967), xp_cost=(141, 977, 188, 1022),
        front_label=(850, 284, 1100, 325),
        front_x=(730, 883, 1037, 1190), front_y=397, back_y=670, back_pitch=153,
        bench_y=899, bench_points=tuple((310 + 156 * i, 899) for i in range(9)),
        bench_box=(236, 925, 1640, 981), bench_role_x=47, bench_role_y=-13,
        bench_cost_offset=15, bench_star_offset=9,
    )


    @cached_property
    def end_match_confirm_area(self):
        if (self.has("提示", area=(670, 251, 810, 330))
                and self.has("中断挑战并保存当前进度", area=(680, 335, 1590, 444), contains=True)
                and self.find("放弃并结算", area=self.active_exit_settle_area)
                and self.find("暂时离开", area=self.temporary_leave_area)):
            return self.active_exit_settle_area
        return super().end_match_confirm_area

    def exit_dialog_close_point(self):
        if self.end_match_confirm_area == self.active_exit_settle_area:
            return self.match("share/plot/close_phone.png", (1515, 242, 1649, 339), 0.92, scale=1.25)
        return None

    def detail_dismiss_point(self):
        if self.page not in (Page.DETAIL, Page.PARTNER_DETAIL, Page.EQUIPMENT):
            return None
        # 触屏左上角会退出对局。点选详情面板外的棋盘行标题。
        for text, area in (("后台区域", (820, 538, 1100, 651)),
                           ("前台区域", self.board_layout.front_label)):
            label = self.find(text, area=area, contains=True)
            if label and label.confidence >= 0.70:
                return label.point
        return None


class TouchCurrencyWars(CurrencyWars):
    frame_type = TouchFrame
    ui_profile = "touch_720"

    def _tap_visible(self, locate, message):
        previous = None

        def stable(frame):
            nonlocal previous
            label = locate(frame)
            point = label.point if label is not None and label.confidence >= 0.70 else None
            matched = point and previous and max(abs(a - b) for a, b in zip(point, previous)) <= 8
            previous = point
            return matched

        self._expect(stable, 12, message)
        x, y = previous
        if not auto.click_element((x / 1920, y / 1080, 0, 0), "crop",
                                  take_screenshot=False, need_ocr=False):
            raise CurrencyWarsUnavailable(message)

    def _guide_label(self, frame, *labels, area):
        if screen.check_screen("guide5", take_screenshot=False):
            return frame.find(*labels, area=area)
        return None

    def _open_homepage(self, frame):
        screen.change_to("guide5", max_recursion=0, autotry=False)
        self._tap_visible(
            lambda f: self._guide_label(f, "货币战争", area=(0, 130, 950, 1050)),
            "旷宇纷争中未找到货币战争",
        )

        def participate(f):
            if f.has("货币战争", "入画奇航", area=(640, 140, 1920, 1060), contains=True):
                return self._guide_label(f, "前往参与", area=(600, 140, 1920, 1060))
            return None

        self._tap_visible(participate, "未确认货币战争详情和前往参与按钮")
        frame = self._expect(lambda f: f.page == Page.HOME or self._world_interaction(f),
                             25, "未识别到货币战争首页或朝露公馆交互提示")
        if frame.page != Page.HOME:
            self._tap_visible(self._world_interaction, "未确认朝露公馆的货币战争交互提示")
            frame = self._expect(lambda f: f.page == Page.HOME, 15, "未识别到货币战争首页")
        return frame

    @staticmethod
    def _world_interaction(frame):
        if frame.page == Page.UNKNOWN and frame.has("朝露公馆", area=(0, 0, 700, 240), contains=True):
            return frame.find("货币战争", area=(900, 270, 1920, 1000))
        return None


def run_loop(*, on_summary=None):
    war = TouchCurrencyWars()
    wins = 0
    while True:
        pause_ctl.checkpoint()
        if not war.start(loop=True):
            log.error(f"货币战争自动刷取已停止，本轮已胜利 {wins} 局。请查看上一条对局记录。")
            return False
        wins += 1
        summary = f"货币战争已胜利 {wins} 局"
        log.info(summary)
        if on_summary:
            on_summary(summary)
