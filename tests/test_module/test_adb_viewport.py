"""以虚拟屏像素为基准验证画面测量、识别归一化和输入映射。"""
from PIL import Image, ImageDraw
import pytest

from module.game.adb_viewport import FULL_VIEWPORT, detect_viewport, map_point, normalize_viewport


def scene(rect, *, border=(0, 0, 0)):
    left, top, width, height = rect
    screen = Image.new("RGB", (1280, 720), border)
    game = Image.new("RGB", (width, height), (28, 50, 74))
    draw = ImageDraw.Draw(game)
    draw.rectangle((0, height // 2, width - 1, height - 1), fill=(96, 80, 64))
    for x, y in ((width // 4, height // 4), (3 * width // 4, 3 * height // 4)):
        draw.rectangle((x - 18, y - 12, x + 18, y + 12), fill="orange")
    screen.paste(game, (left, top))
    screen.info.update(adb_frame_seq=83, adb_input_floor=81)
    return screen


def test_full_screen_avoids_resizing_even_if_one_corner_is_masked():
    image = scene(FULL_VIEWPORT)
    ImageDraw.Draw(image).rectangle((0, 680, 560, 719), fill="black")
    assert detect_viewport(image) == FULL_VIEWPORT
    assert normalize_viewport(image, FULL_VIEWPORT) is image
    assert map_point(FULL_VIEWPORT, 640.25, 359.5) == (640.25, 359.5)


@pytest.mark.parametrize("rect", [
    (64, 36, 1152, 648), (95, 45, 1024, 576), (0, 0, 960, 540), (320, 180, 960, 540),
    (0, 270, 800, 450), (233, 0, 800, 450), (41, 39, 1138, 640),
])
def test_click_and_drag_points_use_the_same_calibration_as_the_frame(rect):
    image = scene(rect, border=(4, 5, 4))
    assert detect_viewport(image) == rect
    normalized = normalize_viewport(image, rect)
    assert normalized.size == (1280, 720)
    assert normalized.info == {"adb_frame_seq": 83, "adb_input_floor": 81}
    assert normalized.getpixel((0, 0)) == (28, 50, 74)
    assert normalized.getpixel((1279, 719)) == (96, 80, 64)
    left, top, width, height = rect
    for x, y in ((320, 180), (960, 540)):
        raw_x, raw_y = map_point(rect, x, y)
        assert (raw_x, raw_y) == (left + width * x / 1280, top + height * y / 720)
        assert image.getpixel((int(raw_x), int(raw_y))) == normalized.getpixel((x, y)) == (255, 165, 0)
    assert map_point(rect, 0, 0) == (left, top)
    right, bottom = map_point(rect, 1279, 719)
    assert left + width - 1 <= right < left + width
    assert top + height - 1 <= bottom < top + height


@pytest.mark.parametrize("rect", [
    (0, 80, 1280, 560), (40, 0, 1200, 720), (0, 0, 1280, 680), (70, 58, 1050, 600), (320, 180, 640, 360),
])
def test_letterbox_navigation_bar_wrong_aspect_and_small_panel_are_not_calibrated(rect):
    assert detect_viewport(scene(rect)) is None


@pytest.mark.parametrize("fill", [(0, 0, 0), (6, 4, 7)])
def test_dark_frame_is_not_calibrated_from_a_single_loading_icon(fill):
    image = Image.new("RGB", (1280, 720), fill)
    assert detect_viewport(image) is None
    ImageDraw.Draw(image).rectangle((616, 328, 651, 392), fill="white")
    assert detect_viewport(image) is None


def test_overlay_and_pure_or_outlined_panel_are_not_assumed_to_be_the_game():
    rect = (64, 36, 1152, 648)
    image = scene(rect)
    ImageDraw.Draw(image).ellipse((5, 302, 30, 329), fill="red")
    assert detect_viewport(image) is None
    for fill in (None, "white"):
        panel = Image.new("RGB", (1280, 720))
        ImageDraw.Draw(panel).rectangle((64, 36, 1215, 683), outline="white", fill=fill)
        assert detect_viewport(panel) is None


@pytest.mark.parametrize("size", [(720, 1280), (640, 360), (1920, 1080)])
def test_detector_only_accepts_complete_virtual_frames(size):
    assert detect_viewport(Image.new("RGB", size, "white")) is None


@pytest.mark.parametrize("x,y", [(-1, 0), (1, 720), (1280, 0), (1, -1), (float("nan"), 5), (6, float("inf"))])
def test_point_outside_canonical_image_is_not_mapped_into_a_border(x, y):
    with pytest.raises(ValueError):
        map_point((95, 45, 1024, 576), x, y)


@pytest.mark.parametrize("rect", [(64, 36, 1152, 648), (95, 45, 1024, 576), (0, 180, 960, 540), (270, 95, 800, 450)])
def test_touch_main_icon_is_found_at_its_real_position_after_calibration(monkeypatch, rect):
    from tests.touch_screen import install_touch_screen

    screen, auto = install_touch_screen(monkeypatch)
    content = scene(FULL_VIEWPORT)
    with Image.open("assets/touch_720/images/screen/main.png") as icon:
        content.paste(icon.convert("RGB"), (15, 50))
    x, y, width, height = rect
    raw = Image.new("RGB", content.size)
    raw.paste(content.resize((width, height)), (x, y))
    measured = detect_viewport(raw)
    assert measured == rect
    auto.screenshot = normalize_viewport(raw, measured)
    assert screen.check_screen("main", take_screenshot=False)
    point = screen._find_screen_image(screen.screen_map["main"], "image_position",
                                      screen.SCREEN_MATCH_THRESHOLD, take_screenshot=False)
    assert map_point(measured, *point) == pytest.approx((x + 31 * width / 1280, y + 66 * height / 720), abs=1)
