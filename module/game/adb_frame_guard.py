"""Android 触屏会话的画面校准与输入复核。始终在控制器锁内使用。"""
import time

from module.automation.input_base import input_deadline
from module.game.adb_transport import AdbError
from module.game.adb_viewport import FULL_VIEWPORT, detect_viewport, map_point, normalize_viewport
from utils.pause import pause_ctl


class TouchFrameGuard:
    def __init__(self, recheck):
        self.recheck = recheck
        self.viewport = None
        self.source = None
        self.held_viewport = None

    def observe(self, controller, seq, raw, pixels):
        """只有本次整帧可以作为下一笔操作的来源。裁剪一律在还原标准画面后执行。"""
        viewport = detect_viewport(raw)
        if viewport != self.viewport:
            controller._invalidate_input_frame(seq)
            controller.log_info(f"触屏画面校准：display={controller.display_id} seq={seq} 区域={viewport or '待确认'}")
            self.viewport = viewport
        if viewport is None:
            self.source = None
            return None
        image = normalize_viewport(raw, viewport)
        image.info["adb_viewport"] = viewport
        image.info["adb_frame_seq"] = seq
        image.info["adb_input_floor"] = controller._input_frame_floor
        # 点击后不复用旧 OCR，但仍保留同屏关系以核验点开的是哪个角色的详情。
        image.info["adb_ocr_floor"] = controller._min_seq
        self.source = image
        if pixels == FULL_VIEWPORT:
            return image
        x, y, w, h = pixels
        return image.crop((x, y, x + w, y + h))

    def verify(self, controller, command, params, source_seq) -> tuple[str | None, int | None]:
        """返回拒绝原因及新手势的设备端复核帧时间。MOVE 沿用已按下的触点。"""
        if params.get("action") == "move":
            if self.held_viewport is None or self.held_viewport != self.viewport:
                return "gesture_viewport_changed", None
            params["x"], params["y"] = map_point(self.held_viewport, params["x"], params["y"])
            return None, None
        source, self.source = self.source, None
        if source is None:
            return "no_calibrated_frame", None
        original = source.info["adb_frame_seq"]
        if (source_seq is not None and source_seq != original or original != controller.frame_sequence
                or original < max(controller._input_frame_floor, controller._min_seq)):
            return "stale_source_frame", None

        pause_ctl.check_stop()
        now = time.monotonic()
        deadline = min(v for v in (input_deadline.get(), now + 1.5) if v is not None)
        if deadline - now < 0.10:
            return "budget_expired", None
        try:
            captured = controller._capture_virtual(FULL_VIEWPORT, True, deadline=deadline)
        except AdbError as error:
            if error.frame_only or error.code == "frame_timeout":
                return "verification_frame_unavailable", None
            raise
        if not captured:
            return "verification_frame_unavailable", None
        seq, raw = captured
        image_ns = raw.info.get("adb_image_ns")
        if image_ns is None:
            return "verification_clock_unavailable", None
        controller._poll_events(force=True)
        pause_ctl.check_stop()
        if (not controller._display_available() or controller._interactive is False
                or original < controller._input_frame_floor or seq <= original):
            return "display_changed_during_verification", None
        controller._frame_seq = seq
        if detect_viewport(raw) != self.viewport:
            return "viewport_changed", None
        current = normalize_viewport(raw, self.viewport)
        points = params["points"] if command == "swipe" else [(params["x"], params["y"])]
        checked = self.recheck(source, current, points)
        if not checked or len(checked) != len(points):
            return "control_changed", None
        age = time.monotonic() - raw.info["adb_captured_at"]
        if age < 0 or age > .85 or time.monotonic() >= deadline:
            return "verification_expired", None
        mapped = [map_point(self.viewport, x, y) for x, y in checked]
        if command == "swipe":
            params["points"] = mapped
        else:
            params["x"], params["y"] = mapped[0]
        if params.get("action") == "down":
            self.held_viewport = self.viewport
        params.update(source_frame_seq=seq, require_recent_frame=True)
        delay = time.monotonic() - source.info["adb_captured_at"]
        moved = any(tuple(p) != tuple(q) for p, q in zip(points, checked))
        controller.log_debug(f"触屏复核通过：{command} seq={original}->{seq} 原图耗时={delay:.2f}s "
                             f"新帧耗时={age:.3f}s 局部重定位={moved}")
        return None, image_ns
