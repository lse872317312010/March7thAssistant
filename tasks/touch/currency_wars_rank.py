"""手机职级选择。视觉证据和开局策略独立于桌面版的批量调档逻辑。"""

from functools import cached_property

import cv2
import numpy as np

from module.logger import log
from tasks.weekly import currency_wars as engine
from tasks.weekly import currency_wars_strategy as strategy
from tasks.weekly import currency_wars_ui as ui
from tasks.weekly.currency_wars_touch import observed_point


BADGE = (398, 856, 690, 1010)
DOWN = (809, 722, 1111, 903)
UP = (809, 93, 1111, 307)
RETURN = (1000, 838, 1550, 1052)


def _icon(frame, area, name, *, flip=False, threshold=.89, presence_only=False):
    """在限定区找唯一图标。把不同尺度命中同一个中心的结果合并。"""
    patch = frame.crop(area)
    base = ui.template("screen/currency_wars/" + name)
    if flip:
        base = cv2.flip(base, 0)
    best = None
    for scale in (1., 1.25, .9, 1.10, 1.4):
        ref = cv2.resize(base, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        h, w = ref.shape[:2]
        scores = cv2.matchTemplate(patch, ref, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (x, y) = cv2.minMaxLoc(scores)
        if peak < threshold:
            continue
        point = area[0] + x + w // 2, area[1] + y + h // 2
        if presence_only:
            return point
        if best and max(abs(a - b) for a, b in zip(point, best[1])) > 12:
            return None
        rows, columns = np.where(scores >= threshold)
        if max(np.max(abs(rows - y)), np.max(abs(columns - x))) > 12:
            return None
        if best is None or peak > best[0]:
            best = peak, point
    return best[1] if best else None


class TouchRankFrame:
    @cached_property
    def badge_area(self):
        # 只读「敌人难度」上方的徽章，排除邻列的词缀数量、积分和侧栏的 +1。
        anchor = self.find("敌人难度", area=(300, 902, 835, 1080))
        if anchor is None or anchor.confidence < .70:
            return None
        x, y = anchor.point
        return x - 55, y - 124, x + 55, y - 14

    @cached_property
    def _badge_number(self):
        if self.badge_area:
            return self.number(self.badge_area, 999, local=True, badge=True)
        return None

    @cached_property
    def enemy_rank(self):
        anchored = self._badge_number
        return anchored if anchored is not None else super().enemy_rank

    @cached_property
    def lowest_rank(self):
        if self.rank_tier not in (None, 0) or self.enemy_rank not in (None, 1):
            return False
        if _icon(self, BADGE, "s2_lowest_rank.png", threshold=.91):
            return True
        # 识别到 1 还要确认 A0，单个数字可能来自相邻栏。
        return self._badge_number == 1 and self.rank_tier == 0

    @cached_property
    def rank_down(self):
        return _icon(self, DOWN, "level_down.png")

    @cached_property
    def rank_up(self):
        return _icon(self, UP, "level_down.png", flip=True)


def rank_evidence(frame, mode, goal):
    """返回可重验的档位。最低档要求正面证据，最高档还需排除可见的升档控件。"""
    if (frame.page != ui.Page.RANK or frame.rank_mode != mode or frame.image.size != (1280, 720)
            or frame.has("取消", "暂时离开", "放弃并结算", "确认")):
        return None
    if goal == "lowest":
        return 1 if frame.lowest_rank else None
    rank = frame.enemy_rank
    if rank is None or rank < 1:
        return None
    if goal == "current":
        return rank
    if goal == strategy.PROMOTION_CAP_DIFFICULTY:
        if mode != "overclock" or rank > engine.PROMOTION_CAP_ENEMY_RANK:
            return None
        if rank == engine.PROMOTION_CAP_ENEMY_RANK:
            return rank
    elif goal != "highest":
        return None
    if (frame.has("返回最高", area=RETURN, contains=True)
            or _icon(frame, UP, "level_down.png", flip=True, presence_only=True)):
        return None
    return rank


class TouchRankMixin:
    rank_return_area = RETURN
    _selected_rank = None

    @staticmethod
    def _rank_arrow(frame, direction, *, adjusting=False):
        return frame.rank_up if direction > 0 else frame.rank_down

    def _select_rank(self, frame, difficulty=None):
        self._selected_rank = None
        goal = difficulty or engine.cfg.currencywars_rank_difficulty
        if goal == strategy.PROMOTION_CAP_DIFFICULTY and self.mode != "overclock":
            raise engine.CurrencyWarsUnavailable("晋升点封顶档只适用于超频博弈，请调整职级设置")
        try:
            current = super()._select_rank(frame, goal)
        except engine.CurrencyWarsRecoverable as error:
            # 调档本身已做过受限重试，禁止入口重试再次执行整批调档。
            raise engine.CurrencyWarsUnavailable(f"手机职级调整未确认，未开局。{error}") from error
        level = rank_evidence(current, self.mode, goal)
        if level is None:
            current = self._wait(lambda f: rank_evidence(f, self.mode, goal) is not None, 4)
            if current is None:
                raise engine.CurrencyWarsUnavailable("无法核实所选职级，未开局。请检查游戏当前职级或改选「当前职级」")
            level = rank_evidence(current, self.mode, goal)
        self._selected_rank = goal, level
        log.info(f"手机职级预检通过，{ui.MODE_NAMES[self.mode]}，目标 {goal}，敌人难度 {level}，开局前再次复核")
        return current

    def _rank_start_target(self, frame):
        # _action 在连续两张有效新帧上调用，调档结果不能给后续不同的画面放行。
        if self._selected_rank is None or self._start_match_sent:
            return None
        goal, level = self._selected_rank
        if rank_evidence(frame, self.mode, goal) != level:
            return None
        return observed_point(frame, frame.find("开始对局", area=ui.BOTTOM_RIGHT))
