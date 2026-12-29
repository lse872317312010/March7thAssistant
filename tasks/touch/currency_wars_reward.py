"""货币战争触屏结算后的积分核对与一次性领取。只操作本局已确认的周奖励。"""

import re
import time

from module.logger import log
from tasks.weekly import currency_wars as engine
from tasks.weekly.currency_wars_touch import observed_point, same_display_frames
from tasks.weekly.currency_wars_ui import Page


# 手机首页还显示创业指南、晋升等级等多个进度。必须读到积分标题附近唯一的分数。
HOME_REGION = (0, 690, 720, 1075)
PANEL_TITLE = (10, 20, 960, 510)
PANEL_SCORE = (10, 120, 840, 1020)
DISMISS = (410, 600, 1510, 1075)
REWARD_SECONDS = 95


def _score_label(frame, area):
    ratios = [label for label in frame.texts(area) if re.fullmatch(r"[0-9]{1,6}/[0-9]{4,6}", label.text)]
    if len(ratios) != 1 or not observed_point(frame, ratios[0]):
        return None
    points, cap = map(int, ratios[0].text.split("/"))
    if 0 <= points <= cap and cap >= 1000:
        return ratios[0]
    return None


def _panel_score(frame):
    if observed_point(frame, frame.find("积分奖励", area=PANEL_TITLE)):
        return _score_label(frame, PANEL_SCORE)
    return None


def _overlay(frame):
    return frame.has("确认", "取消", "清理", "销毁", "放弃并结算", "提示", "获得物品",
                     "获得奖励", "获得道具", "点击空白处关闭", "背包内助燃券", contains=True)


def touch_reward_page(frame, page):
    """手机端标题位置可变。排除同屏提示、同名入口和其他任务的领取按钮。"""
    if frame.image.size != (1280, 720) or page not in (Page.HOME, Page.UNKNOWN, Page.WEEKLY):
        return page
    if not frame.has("积分奖励", area=PANEL_TITLE):
        if page == Page.HOME and frame.has("清理", "销毁", "点击空白处关闭", "一键领取", "确认", "取消"):
            return Page.CONFLICT
        return page
    if not _overlay(frame) and _panel_score(frame) is not None:
        if page == Page.WEEKLY or frame.has("一键领取", "已全部领取", "全部已领取", "已领取", "返回", "关闭"):
            return Page.WEEKLY
    # 漏读面板上的控件时，不可将其下的开始按钮交给下一局。
    return Page.CONFLICT if page == Page.HOME else page


def _home_entry(frame):
    if frame.page == Page.HOME and frame.season and not _overlay(frame):
        return observed_point(frame, frame.find("积分", "周期积分", "本周积分", area=HOME_REGION))
    return None


def _score_anchor(frame):
    if frame.page == Page.WEEKLY and not _overlay(frame):
        return _panel_score(frame)
    if entry := _home_entry(frame):
        x, y = entry
        return _score_label(frame, (max(0, x - 340), max(690, y - 120), min(720, x + 340), min(1080, y + 150)))
    return None


def score_area(frame):
    """手势派发前只复核分数所在的小块，避开积分面板中滚动的奖励图标。"""
    if label := _score_anchor(frame):
        x, y = label.point
        return max(0, x - 122), max(0, y - 20), min(1920, x + 122), min(1080, y + 20)
    return None


def _points(frame):
    if label := _score_anchor(frame):
        return tuple(map(int, label.text.split("/")))
    return None


def _claim(frame):
    button = frame.find("一键领取")
    target = observed_point(frame, button)
    if target and 70 <= target[0] < 1850 and 560 <= target[1] < 1060 and frame.enabled_button(button):
        return target
    return None


def _back(frame):
    if frame.page != Page.WEEKLY or not _points(frame):
        return None
    buttons = frame.matching(("返回", "关闭", "返回货币战争"), (0, 0, 1920, 1080))
    if buttons:
        return observed_point(frame, buttons[0]) if len(buttons) == 1 else None
    # 只有已经确认了本局积分面板才允许匹配手机端的关闭图标。
    point = frame.panel_close_icon
    return point if point and point[0] >= 1430 and point[1] <= 360 else None


def _receipt(frame):
    if frame.page != Page.REWARD_RECEIPT or frame.has("清理", "销毁", "确认", "取消", "助燃券持有", contains=True):
        return None
    title = frame.find("获得物品", "获得奖励", "获得道具", area=(430, 65, 1490, 615))
    if observed_point(frame, title):
        return observed_point(frame, frame.find("点击空白处关闭", area=DISMISS))
    return None


class TouchRewardMixin:
    """主循环跨局复用同一实例，未收到回执也不能在同一积分上重复发送领取。"""

    def __init__(self):
        super().__init__()
        self.weekly_claim_attempts = 0
        self.weekly_claim_receipts = 0
        # 本轮已尝试的积分和是否收到回执。分数漏字、下移再恢复也不能重复领取。
        self._claim_receipts: dict[tuple[int, int], bool] = {}

    def _check_weekly_reward(self, frame):
        self._check_budget()
        self.weekly_score = None
        self.weekly_reward_pending = True
        if (self.result is None or frame is not self.frame or not isinstance(frame, self.frame_type)
                or engine.get_ui_profile(engine.cfg).name != "touch_720"
                or frame.image.size != (1280, 720) or frame.page not in (Page.HOME, Page.WEEKLY)):
            return frame, None, False

        until = time.monotonic() + REWARD_SECONDS
        enabled = engine.cfg.get_value("currencywars_claim_weekly", True) is True
        before = self.weekly_claim_receipts
        try:
            frame = self._touch_weekly(frame, enabled, until)
        except engine.CurrencyWarsRecoverable as error:
            # 不重发。输入可能已生效，只有重读到明确页面才能交还主循环。
            frame = self.frame
            log.warning(f"触屏周奖励待核对，未重复操作。{error}")
        if frame.page != Page.HOME:
            raise engine.CurrencyWarsUnavailable("周奖励操作后未确认返回货币战争首页，已保留现场，请手动核对")
        return frame, self.weekly_score, self.weekly_claim_receipts > before

    def _touch_weekly(self, frame, enabled, until):
        page = frame.page
        score = _points(frame)
        if score is None:
            log.warning("未从当前触屏页面识别到唯一的周积分，跳过领取")
            return frame

        def stable(f):
            return f.page == page and _points(f) == score and same_display_frames(frame, f)

        checked = self._wait(stable, 5, until=until)
        if checked is None:
            log.warning("两帧周积分未能相互印证，跳过领取")
            return self.frame
        frame = checked
        self.weekly_score = score
        log.info(f"触屏货币战争周积分 {score[0]}/{score[1]}")
        should_claim = enabled and score[0] > 0 and score not in self._claim_receipts
        if not should_claim:
            self.weekly_reward_pending = enabled and score[0] > 0 and not self._claim_receipts.get(score, False)
        elif frame.page == Page.HOME:
            frame = self._click_to(
                frame, lambda f: _home_entry(f) if _points(f) == score else None,
                lambda f: f.page == Page.WEEKLY and _points(f) == score,
                "未确认进入同一积分的奖励面板", attempts=1, until=until,
            )

        if frame.page == Page.WEEKLY and should_claim:
            if frame.has("已全部领取", "全部已领取"):
                def settled(f):
                    return (f.page == Page.WEEKLY and _points(f) == score and same_display_frames(frame, f)
                            and not f.has("一键领取") and observed_point(f, f.find("已全部领取", "全部已领取")))

                if (not frame.has("一键领取") and observed_point(frame, frame.find("已全部领取", "全部已领取"))
                        and self._wait(settled, 4, until=until) is not None):
                    self.weekly_reward_pending = False
                    self._claim_receipts[score] = True
                frame = self.frame
            elif _claim(frame):
                try:
                    frame = self._claim_touch_reward(frame, score, until)
                except engine.CurrencyWarsRecoverable:
                    # 没看到领取展示，但已在原积分页时，仍可安全地重新定位返回键。
                    frame = self.frame
                    if frame.page != Page.WEEKLY or _points(frame) != score:
                        raise
                    log.warning("未收到完整的领奖回执，退出已确认的积分页，不重复领取")
            else:
                log.warning("未定位点亮的「一键领取」，保留周奖励待核对状态")

        if frame.page == Page.REWARD_LIMIT:
            self._claim_receipts[score] = False
            self.weekly_reward_pending = True
            log.warning("助燃券容量已满，跳过清理，请手动核对")
            frame = self._click_to(
                frame, lambda f: observed_point(f, f.find("取消", "稍后再说", area=(200, 550, 1720, 990))),
                lambda f: f.page in (Page.HOME, Page.WEEKLY) and _points(f) == score,
                "无法安全退出助燃券容量提示", attempts=1, until=until,
            )
        if frame.page == Page.WEEKLY:
            frame = self._click_to(
                frame, lambda f: _back(f) if _points(f) == score else None,
                lambda f: f.page == Page.HOME and _points(f) == score,
                "周奖励核对后未返回首页", attempts=1, until=until,
            )
        return frame

    def _claim_touch_reward(self, frame, score, until):
        def mark_attempt():
            self.weekly_claim_attempts += 1
            self._claim_receipts[score] = False

        def received(f):
            if score not in self._claim_receipts:
                return False
            return (_receipt(f) is not None or f.page == Page.REWARD_LIMIT
                    or f.page == Page.HOME and _points(f) == score)

        frame = self._click_to(
            frame, lambda f: _claim(f) if _points(f) == score else None, received,
            "未确认周奖励到账", before_click=mark_attempt, attempts=1, until=until,
        )
        if frame.page != Page.REWARD_RECEIPT:
            return frame

        # _click_to 会再次核对同一层的关闭文字，两次看到领取展示才计为成功。
        def mark_receipt():
            self.weekly_claim_receipts += 1
            self._claim_receipts[score] = True
            self.weekly_reward_pending = False
            log.info("已确认触屏周奖励到账")

        return self._click_to(
            frame, _receipt, lambda f: f.page == Page.REWARD_LIMIT or (
                f.page in (Page.WEEKLY, Page.HOME) and _points(f) == score),
            "未确认退出周奖励展示", before_click=mark_receipt, attempts=1, until=until,
        )
