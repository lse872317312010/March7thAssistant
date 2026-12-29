"""在货币战争触屏输入前，用新帧复核 OCR 定位的控件，避免再做一轮整屏 OCR。"""
from contextlib import contextmanager
from contextvars import ContextVar
from numbers import Real

import cv2
import numpy as np
from PIL import Image


_SIZE = (1280, 720)
_SEARCH = 8


_decision = ContextVar("currency_wars_decision", default=None)


@contextmanager
def protect_decision(frame):
    """仅在当前手势内携带本次决策所依赖的观察。"""
    token = _decision.set(frame)
    try:
        yield
    finally:
        _decision.reset(token)


def _evidence(frame, points):
    from tasks.weekly.currency_wars_ui import Page

    page = frame.page
    if page == Page.RANK:
        from tasks.touch.currency_wars_rank import BADGE, RETURN, UP
        from tasks.weekly.currency_wars_ui import RANK_MODE, RANK_TIER
        yield BADGE
        if frame.badge_area:
            yield frame.badge_area
        yield RANK_MODE
        yield RANK_TIER
        yield UP
        yield RETURN
    elif page in (Page.BOARD, Page.BENCH_FULL, Page.SHOP):
        layout = frame.board_layout
        yield frame.stage_area
        # 商店卡的落点在肖像上，远离商品名、星级和价格，单查落点无法排除自动刷新。
        if page == Page.SHOP:
            yield layout.gold
            shop = frame.shop_layout
            x, y = (v * 1.5 for v in points[0])
            column = int((x - shop.left) // shop.pitch)
            if 0 <= column < 5 and y < 440:
                yield shop.area(column, 0, 282, 245, 335)
                yield shop.area(column, 61, 61, 181, 125)
            else:
                yield shop.refresh_cost
        elif len(points) == 2:
            # 拖动时同时检查起点和目标格周围的角色外观。
            for x, y in points:
                x, y = int(x * 1.5), int(y * 1.5)
                yield max(0, x - 53), max(0, y - 60), min(1920, x + 53), min(1080, y + 50)
        elif points[0][0] < 180 and points[0][1] > 490:
            yield layout.gold
            yield layout.exp
            yield layout.xp_cost
    elif page in (Page.DETAIL, Page.PARTNER_DETAIL):
        yield frame.employee_header.name
    elif page in (Page.WEEKLY, Page.HOME):
        from tasks.touch.currency_wars_reward import score_area
        if area := score_area(frame):
            yield area


def _same_evidence(previous, current, points):
    frame = _decision.get()
    if frame is None:
        return True
    for area in _evidence(frame, points):
        box = tuple(round(v / 1.5) for v in area)
        delta = cv2.absdiff(np.asarray(previous.crop(box)), np.asarray(current.crop(box)))
        # 局部字形或徽章改变即放弃旧决策，不能被大面积不变的底色稀释。
        if cv2.blur((delta.max(axis=2) > 48).astype(np.float32), (9, 9)).max() > .20:
            return False
    return True


def _same_scene(previous, current):
    # 比较 160×90 缩图，滤掉粒子、文字闪烁和几像素的布局变化。
    def thumbnail(image):
        return cv2.blur(np.asarray(image.reduce(8)), (3, 3))

    delta = cv2.absdiff(thumbnail(previous), thumbnail(current)).max(axis=2)
    if delta.mean() > 22 or (delta > 55).mean() > .10:
        return False
    # 遮罩已有可能拦截触摸，即使屏幕边缘的原控件仍然完全可见。
    return cv2.blur(delta, (20, 14))[14:-14, 20:-20].max() <= 55


def _unique_match(source, template):
    """只接受独特的二维纹理。纯色块、长直线或重复图案不提供位移依据。"""
    gray = cv2.cvtColor(template, cv2.COLOR_RGB2GRAY)
    if gray.std() < 12:
        return None
    scores = cv2.matchTemplate(cv2.cvtColor(source, cv2.COLOR_RGB2GRAY), gray, cv2.TM_CCOEFF_NORMED)
    _, peak, _, (x, y) = cv2.minMaxLoc(scores)
    if peak < .91:
        return None
    # 同一处抗锯齿边缘会产生相邻高分，只排除这一小簇。
    scores[max(0, y - 2):y + 3, max(0, x - 2):x + 3] = -1
    return (x, y) if scores.max() < peak - .05 else None


def _locate(previous, current, x, y):
    width, height = _SIZE
    cx, cy = int(x), int(y)
    left, top = max(0, cx - 26), max(0, cy - 16)
    right, bottom = min(width, cx + 27), min(height, cy + 17)
    box = (left, top, right, bottom)
    template = np.asarray(previous.crop(box))
    if cv2.norm(template, np.asarray(current.crop(box)), cv2.NORM_INF) <= 16:
        return x, y

    sx, sy = max(0, left - _SEARCH), max(0, top - _SEARCH)
    search = sx, sy, min(width, right + _SEARCH), min(height, bottom + _SEARCH)
    source = np.asarray(current.crop(search))
    match = _unique_match(source, template)
    if match is None:
        return None
    mx, my = match
    dx, dy = sx + mx - left, sy + my - top
    candidate = source[my:my + bottom - top, mx:mx + right - left]
    # 方框、底色相同也可能是另一项。核对按钮中心的字形和颜色，防止匹配到禁用状态。
    delta = cv2.absdiff(template, candidate).max(axis=2)
    core = delta[max(0, cy - top - 8):cy - top + 9, max(0, cx - left - 14):cx - left + 15]
    # 缩小过的画面在文字移动时，笔画边缘会因插值产生小片色差。
    # 位移须经双向复核，允许稍大的边缘误差，但仍限制变色面积和整体色差。
    edge_limit = 44 if dx or dy else 32
    if delta.mean() > 18 or (core > edge_limit).mean() > .03 or core.mean() > 16:
        return None
    if dx or dy:
        # 原来的两个相似目标只剩一个时，单向搜索容易误跟踪到幸存的邻居。
        if _unique_match(np.asarray(previous.crop(search)), candidate) != (left - sx, top - sy):
            return None
    return x + dx, y + dy


def recheck_points(previous, current, points):
    """复核归一到 720p 后的点击点或拖动两端。任何一点不确定时整次输入作废。"""
    if any(not isinstance(image, Image.Image) or image.size != _SIZE or image.mode != "RGB"
           for image in (previous, current)):
        return None
    if not isinstance(points, (tuple, list)) or len(points) not in (1, 2):
        return None
    for point in points:
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            return None
        if any(not isinstance(v, Real) or isinstance(v, bool) or not 0 <= v < limit for v, limit in zip(point, _SIZE)):
            return None
    if not _same_scene(previous, current) or not _same_evidence(previous, current, points):
        return None
    result = []
    for x, y in points:
        point = _locate(previous, current, x, y)
        if point is None:
            return None
        result.append(point)
    return result
