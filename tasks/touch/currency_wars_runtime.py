"""手机循环的会话状态，处理策略、输入回执、现场恢复和跨局退出条件。"""
from dataclasses import dataclass

from module.logger import log
from tasks.touch.currency_wars_guard import protect_decision
from tasks.touch import currency_wars_profile
from tasks.weekly import currency_wars as engine
from tasks.weekly import currency_wars_strategy as strategy
from tasks.weekly.currency_wars_touch import same_display_frames
from tasks.weekly.currency_wars_ui import MODE_NAMES, Page
from utils.pause import pause_ctl


@dataclass
class Progress:
    actions: int = 0
    confirmed: int = 0
    outcomes: int = 0
    completed: int = 0
    loss_streak: int = 0
    observations_recovered: int = 0

    def summary(self, war):
        return (f"触屏统计，操作已核对 {self.confirmed}/{self.actions}，"
                f"结算回到首页 {self.completed}/{war._loop_matches}，"
                f"已判胜负中胜利 {war.wins}/{self.outcomes}，"
                f"周奖励回执 {war.weekly_claim_receipts}/{war.weekly_claim_attempts}，"
                f"自动恢复 {self.observations_recovered} 次")


class TouchRuntimeMixin:
    settled_home = None
    reserve_gold = 0

    def _can_spend(self, gold, price):
        if not self.reserve_gold or price == 0:
            return True
        return gold is not None and price is not None and gold - price >= self.reserve_gold

    def _set_strategy_for_mode(self, mode):
        selected = super()._set_strategy_for_mode(mode)
        if selected is not None:
            raw = engine.cfg.get_value("currencywars_profile", "")
            try:
                profile = currency_wars_profile.resolve_profile(raw, selected, mode)
                self.lineup = profile.lineup
                self.reserve_gold = profile.reserve_gold
                self.equipment_focus = profile.equipment_focus
            except ValueError as error:
                raise engine.CurrencyWarsUnavailable(f"无法应用手机策略，请检查货币战争设置。{error}") from error
            source = "导入配置" if raw else "内置配置"
            log.info(f"手机策略，{MODE_NAMES[mode]}，{strategy.STRATEGY_NAMES[selected]}，{source}（{selected}）")
        return selected

    @staticmethod
    def _inmatch_guide_enabled():
        # 目前上游推荐攻略直接裁剪 1080p 头像，手机不可让它覆盖手动选择的阵容。
        return False

    def _dispatch_input(self, send, *args, **kwargs):
        with protect_decision(self.frame):
            return super()._dispatch_input(send, *args, **kwargs)

    def _settled_receipt(self, predicate, pages):
        previous = None

        def confirmed(frame):
            nonlocal previous
            if not predicate(frame):
                previous = None
                return False
            if frame.page not in pages:
                # 进入另一层时将控制权交给其处理流程，原操作的结果由调用方核对。
                return True
            matched = (previous is not None and frame.action_context == previous.action_context
                       and same_display_frames(previous, frame))
            previous = frame
            return matched
        return confirmed

    def _action(self, frame, locate, send, after, message, **options):
        # 以有实际派发的操作为单位。画面提前转场、派发前被拦截均不计为操作成功。
        attempted = False

        def tracked_send(f, *target, mark_sent):
            def dispatched(*args):
                nonlocal attempted
                if not attempted:
                    self.progress.actions += 1
                    attempted = True
                mark_sent(*args)
            return send(f, *target, mark_sent=dispatched)

        result = super()._action(frame, locate, tracked_send, after, message, **options)
        if attempted:
            self.progress.confirmed += 1
        return result

    def _escape_blocked_page(self, error, attempted):
        before = error.frame
        if before is None or before.page not in (Page.UNKNOWN, Page.CONFLICT):
            return super()._escape_blocked_page(error, attempted)
        # 未知层不能套用桌面 ESC。每个节点只额外观察一次，要求连续两张新帧能接管。
        key = (Page.UNKNOWN, self.last_result_stage, None)
        if key in attempted:
            raise error
        attempted.add(key)
        self.unidentified_since = None
        previous = None

        def recovered(f):
            nonlocal previous
            home = f.page == Page.HOME and f.season and self.result is not None
            # 不把未核实的购买、领取或确认按钮重新交回同一弹层。
            board = (f.page == Page.BOARD and f.stage and f.currency_wars_start_page()
                     and (slots := f.field_slots()) and f.field_count_matches(slots))
            if not (home or board or f.page == Page.MATCH_RESULT and f.currency_wars_start_page()):
                previous = None
                return False
            stable = (previous is not None and previous.action_context == f.action_context
                      and same_display_frames(previous, f))
            previous = f
            return stable

        updated = self._wait(recovered, 8)
        if updated is None:
            raise error
        self.progress.observations_recovered += 1
        self.deployment_moves = ()
        if updated.page == Page.BOARD:
            self.slot_cache.clear()
            self.shop_catalog = None
            if self.last_result_stage in (None, updated.stage) or before.stage == updated.stage:
                self.deferred_operations.update((updated.stage, name) for name in (
                    "商店", "晶矿", "武装箱", "经验", "备战腾位", "出售", "部署", engine.DEFAULT_OPENING_RECRUITMENT,
                ))
        log.info(f"触屏重新识别到{updated.page.value}，按当前画面恢复")
        return updated

    def _check_weekly_reward(self, frame):
        updated, score, claimed = super()._check_weekly_reward(frame)
        if (self.result is not None and updated is self.frame and updated.page == Page.HOME
                and isinstance(updated, self.frame_type) and updated.season):
            self.settled_home = updated
        return updated, score, claimed


def run_session(war):
    deadline = war.run_deadline()
    limit = engine.cfg.get_value("currencywars_loss_limit", 3)
    if type(limit) is not int or not 1 <= limit <= 5:
        raise engine.CurrencyWarsUnavailable("请将手机货币战争连续战败上限设置为 1 到 5 局")
    progress = war.progress
    try:
        while True:
            pause_ctl.checkpoint()
            war.settled_home = None
            success = war.start(loop=True, run_deadline=deadline)
            if war.settled_home is not None:
                progress.completed += 1
            log.info(progress.summary(war))
            if success:
                progress.loss_streak = 0
                continue
            # start(False) 也可能是开局、操作或结算异常。只对已确认的战败自动续刷。
            home = war.settled_home
            if war.result is False and home is not None and home is war.frame:
                progress.loss_streak += 1
                if progress.loss_streak >= limit:
                    log.warning(f"已连续战败 {limit} 局，达到停止上限")
                    break
                war._check_budget()
                confirmed = war._wait(lambda f: f.page == Page.HOME and f.season
                                      and same_display_frames(home, f), 5)
                if confirmed is not None:
                    log.info(f"确认战败且已返回首页，连续战败 {progress.loss_streak}/{limit}，继续下一局")
                    continue
            log.error(f"货币战争自动刷取已停止，本轮已胜利 {war.wins} 局。请查看上一条对局记录。")
            break
        return False
    finally:
        log.info(progress.summary(war))
