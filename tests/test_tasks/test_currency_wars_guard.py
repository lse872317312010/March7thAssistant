"""新截图上用真实棋盘控件和合成变化复核 720p 输入。"""
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageEnhance

from tasks.touch.currency_wars_guard import recheck_points


SIZE = (1280, 720)
SOURCE = (575, 280)
DESTINATION = (720, 280)


@pytest.fixture
def board():
    image = Image.new("RGB", SIZE, (51, 46, 113))
    with Image.open(Path(__file__).parent / "fixtures/currency_wars_1398_board.webp") as crop:
        image.paste(crop, (200, 90))
    return image


def test_same_control_tolerates_brightness_and_background_motion(board):
    current = ImageEnhance.Brightness(board).enhance(1.06)
    ImageDraw.Draw(current).ellipse((200, 200, 268, 248), fill="yellow")
    assert recheck_points(board, current, [SOURCE, DESTINATION]) == [SOURCE, DESTINATION]


@pytest.mark.parametrize("dx,dy", [(8, 7), (-5, -8), (1, 3)])
def test_small_offset_follows_distinct_controls_and_preserves_subpixels(board, dx, dy):
    current = Image.new("RGB", SIZE)
    current.paste(board, (dx, dy))
    points = [(575.25, 280.5), DESTINATION]
    assert recheck_points(board, current, points) == [(x + dx, y + dy) for x, y in points]


def test_local_offset_only_adjusts_the_moving_end_of_the_drag(board):
    current = board.copy()
    current.paste(board.crop((515, 220, 635, 340)), (511, 225))
    assert recheck_points(board, current, [SOURCE, DESTINATION]) == [(571, 285), DESTINATION]


@pytest.mark.parametrize("viewport", [(1152, 648), (1024, 576), (800, 450)])
def test_shifted_card_on_resampled_virtual_screen(board, viewport):
    def resample(image):
        return image.resize(viewport).resize(SIZE)

    current = board.copy()
    current.paste(board.crop((515, 220, 635, 340)), (519, 217))
    assert recheck_points(resample(board), resample(current), [SOURCE]) == [(579, 277)]


@pytest.mark.parametrize("defect", ["missing", "other_card", "too_far", "obscured", "disabled"])
def test_changed_destination_aborts_the_whole_drag(board, defect):
    current = board.copy()
    if defect == "missing":
        current.paste((50, 55, 110), (682, 255, 758, 305))
    elif defect == "other_card":
        current.paste(board.crop((515, 220, 635, 340)), (660, 220))
    elif defect == "too_far":
        current.paste(board.crop((660, 220, 780, 340)), (672, 219))
    elif defect == "obscured":
        ImageDraw.Draw(current).rectangle((715, 276, 722, 283), fill="black")
    else:
        current.paste(ImageEnhance.Brightness(board.crop((660, 220, 780, 340))).enhance(.5), (660, 220))
    assert recheck_points(board, current, [SOURCE]) == [SOURCE]
    assert recheck_points(board, current, [SOURCE, DESTINATION]) is None


@pytest.mark.parametrize("change", ["new_scene", "modal", "dimming"])
def test_same_target_does_not_override_page_or_overlay_change(board, change):
    if change == "new_scene":
        current = Image.new("RGB", SIZE, "white")
    elif change == "modal":
        current = board.copy()
        ImageDraw.Draw(current).rectangle((470, 315, 810, 495), fill="white")
    else:
        current = ImageEnhance.Brightness(board).enhance(.45)
    current.paste(board.crop((540, 255, 611, 306)), (540, 255))
    assert recheck_points(board, current, [SOURCE]) is None


def test_stable_flat_target_keeps_position_but_cannot_suggest_an_offset():
    flat = Image.new("RGB", SIZE, (90, 98, 105))
    assert recheck_points(flat, flat.copy(), [(0, 0), (1279, 719)]) == [(0, 0), (1279, 719)]
    changed = flat.copy()
    ImageDraw.Draw(changed).ellipse((540, 265, 571, 295), fill="orange")
    assert recheck_points(flat, changed, [SOURCE]) is None


def test_repeated_controls_do_not_authorize_tracking_to_a_neighbour():
    row = Image.new("RGB", SIZE, "black")
    draw = ImageDraw.Draw(row)
    for x in range(515, 640, 8):
        draw.rectangle((x, 274, x + 4, 286), fill="white")
    moved = Image.new("RGB", SIZE)
    moved.paste(row, (4, 0))
    assert recheck_points(row, row.copy(), [SOURCE]) == [SOURCE]
    assert recheck_points(row, moved, [SOURCE]) is None


@pytest.mark.parametrize("points", [
    None, [], [SOURCE] * 3, [(15,)], [(-1, 5)], [(1280, 4)], [(1000, 720)], [(False, 1)],
    [(float("nan"), 30)], [SOURCE, (35, float("inf"))],
])
def test_invalid_input_is_rejected_before_matching(points):
    image = Image.new("RGB", SIZE)
    assert recheck_points(image, image, points) is None


@pytest.mark.parametrize("size,mode", [((720, 1280), "RGB"), ((1920, 1080), "RGB"), (SIZE, "L")])
def test_only_normalized_screens_can_be_compared(board, size, mode):
    assert recheck_points(board, Image.new(mode, size), [SOURCE]) is None
