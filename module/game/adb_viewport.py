"""测量虚拟屏上完整的游戏画面，用同一个矩形还原截图和反算触点。"""
import numpy as np
from PIL import Image

from module.game.adb_transport import RESOLUTION


Viewport = tuple[int, int, int, int]  # left, top, width, height
FULL_VIEWPORT: Viewport = (0, 0, *RESOLUTION)
_BLACK = 8


def _occupied(strip, axis):
    r, g, b = np.asarray(strip).transpose(2, 0, 1)
    visible = (r > _BLACK) | (g > _BLACK) | (b > _BLACK)
    return np.count_nonzero(visible, axis=axis) >= visible.shape[axis] * 0.20


def _span(image, *, horizontal):
    """沿待测方向逐像素定位边界，垂直方向抽样以控制每次截图的开销。"""
    w, h = image.size
    if horizontal:
        sides = ((0, 0, 3, h), (w - 3, 0, w, h))
        axis, length, size = 0, w, (w, h // 8)
    else:
        sides = ((0, 0, w, 3), (0, h - 3, w, h))
        axis, length, size = 1, h, (w // 8, h)
    # 正常满屏只检查最外侧三行、三列。孤立的描边不算内容边界。
    if all(_occupied(image.crop(box), axis).all() for box in sides):
        return 0, length
    lines = _occupied(image.resize(size, Image.Resampling.NEAREST), axis)
    occupied = np.flatnonzero(lines)
    if not occupied.size:
        return None
    first, end = int(occupied[0]), int(occupied[-1]) + 1
    if not lines[first:first + 3].all() or not lines[end - 3:end].all():
        return None
    return first, end


def detect_viewport(image: Image.Image) -> Viewport | None:
    """返回原始虚拟屏坐标下的内容区域。仅测量整帧，无法确认时不推断点击偏移。"""
    if image.size != RESOLUTION or image.mode != "RGB":
        return None
    horizontal = _span(image, horizontal=True)
    vertical = _span(image, horizontal=False)
    if horizontal is None or vertical is None:
        return None
    x, right = horizontal
    y, bottom = vertical
    width, height = right - x, bottom - y
    if (width, height) == RESOLUTION:
        return FULL_VIEWPORT

    # 两个方向都要缩小且保持 16:9，允许边界取整误差。排除视频上下黑边、导航栏及小弹窗。
    if (width < 800 or height < 450 or width == image.width or height == image.height
            or abs(9 * width - 16 * height) > 16):
        return None
    margins = ((0, 0, image.width, y), (0, bottom, image.width, image.height),
               (0, y, x, bottom), (right, y, image.width, bottom))
    for box in margins:
        if box[2] > box[0] and box[3] > box[1]:
            if any(high > _BLACK for _, high in image.crop(box).getextrema()):
                return None

    # 不用暗场中的孤立亮块、过场的纯色面板推导缩放比例。
    sample = image.resize((96, 54), Image.Resampling.NEAREST, box=(x, y, right, bottom)).convert("L")
    if np.asarray(sample).std() < 6:
        return None
    return x, y, width, height


def normalize_viewport(image: Image.Image, viewport: Viewport) -> Image.Image:
    """恢复识别使用的标准画面，保留帧号、输入下限等原始采样信息。"""
    if viewport == FULL_VIEWPORT:
        return image
    x, y, width, height = viewport
    # 先裁后缩放，避免插值把框外的黑边混入边缘控件。
    result = image.crop((x, y, x + width, y + height)).resize(RESOLUTION, Image.Resampling.BICUBIC)
    result.info.update(image.info)
    return result


def map_point(viewport: Viewport, x: float, y: float) -> tuple[float, float]:
    """把标准画面的点按或拖动端点还原到设备像素。越界时不夹到屏幕边缘。"""
    if not (0 <= x < RESOLUTION[0] and 0 <= y < RESOLUTION[1]):
        raise ValueError("触点超出虚拟屏画面范围")
    left, top, width, height = viewport
    return left + x * width / RESOLUTION[0], top + y * height / RESOLUTION[1]
