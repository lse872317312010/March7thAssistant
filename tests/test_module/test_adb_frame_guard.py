"""通过真实 ADB TCP 客户端检查校准、慢 OCR、输入前复核和触点释放。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from module.automation.input_base import limit_input_deadline, observe_input_dispatch
from module.game.adb_transport import AdbError
from module.game.adb_viewport import FULL_VIEWPORT, normalize_viewport
from tasks.touch import currency_wars
from tasks.touch.currency_wars_guard import recheck_points
from tasks.weekly.currency_wars_touch import same_display_frames
from tests.test_module.test_adb_backend import adb, s1


def board(move=0):
    image = Image.new("RGB", (1280, 720), "#635652")
    draw = ImageDraw.Draw(image)
    for x in range(120, 1200, 110):
        draw.rectangle((x, 150, x + 50, 210), fill="#405070")
    draw.rectangle((540 + move, 320, 740 + move, 400), fill="#131c33")
    draw.polygon([(634 + move, 347), (654 + move, 360), (634 + move, 373)], fill="white")
    draw.rectangle((615 + move, 351, 622 + move, 365), fill="#26caff")
    draw.rectangle((800, 410, 876, 480), fill="yellow")
    return image


def scaled(viewport=FULL_VIEWPORT, move=0):
    left, top, width, height = viewport
    raw = Image.new("RGB", (1280, 720))
    raw.paste(board(move).resize((width, height)), (left, top))
    return raw


@pytest.fixture
def device(adb, s1, monkeypatch):
    controller, _ = adb
    s1.features.extend(["touch_release_receipt", "input_frame_guard", "input_frame_age_guard"])
    assert controller.start_game_process()
    controller.enable_touch_calibration(recheck_points)
    state = SimpleNamespace(image=board(), age=5, calls=[], on_frame=None, error=None, stuck=False,
                            controller=controller, inputs=controller.get_input_handler())
    original = s1.reply

    def reply(request):
        cmd = request["cmd"]
        if cmd == "frame":
            if state.on_frame:
                state.on_frame()
            if not state.stuck:
                s1.sequence += 1
                s1.image_ns += 1000
            header, raw = original(request)
            if "error" in header:
                return header, raw
            header["age_ms"] = state.age
            return header, state.image.tobytes()
        if cmd in ("tap", "touch", "swipe"):
            state.calls.append(request)
            if state.error:
                return {"error": {"code": state.error, "message": "拒绝"}}, b""
            response = dict(input_ns=s1.image_ns + 1, display_id=s1.display_id, delivered=True)
            if request.get("action") not in ("down", "move"):
                response["release"] = "up"
            return response, b""
        return original(request)

    monkeypatch.setattr(s1, "reply", reply)
    return state


@pytest.mark.parametrize("viewport", [FULL_VIEWPORT, (160, 90, 960, 540), (40, 120, 1024, 576), (0, 0, 800, 450)])
def test_calibrated_crop_tap_drag_and_clock(device, viewport):
    c = device.controller
    device.image = scaled(viewport)
    image, crop, scale = c.capture_frame((.25, .25, .5, .5))
    assert crop == (320, 180, 640, 360) and scale == 1
    assert image.info["adb_viewport"] == viewport
    assert image.tobytes() == normalize_viewport(device.image, viewport).crop((320, 180, 960, 540)).tobytes()
    image, *_ = c.capture_frame(fresh=True)
    seq = image.info["adb_frame_seq"]
    image.info["adb_captured_at"] -= 12.43
    observer = Mock()
    with observe_input_dispatch(observer, frame_sequence=seq):
        assert device.inputs.mouse_click(640, 360)
    observer.assert_called_once()
    tap, = device.calls
    left, top, width, height = viewport
    assert (tap["x"], tap["y"]) == (left + width / 2, top + height / 2)
    assert tap["source_frame_seq"] == seq + 1 and tap["require_recent_frame"] is True
    after = c.capture_frame()[0]
    assert after.info["adb_frame_seq"] >= after.info["adb_ocr_floor"] > tap["source_frame_seq"]
    assert same_display_frames(SimpleNamespace(image=image), SimpleNamespace(image=after))
    assert device.inputs.mouse_drag(640, 360, 832, 450)
    swipe = device.calls[-1]
    assert swipe["points"] == [[tap["x"], tap["y"]], [left + width * .65, top + height * .625]]
    assert swipe["source_frame_seq"] > after.info["adb_frame_seq"]
    assert not device.inputs.mouse_click(640, 360)  # 一次复核不可重复消费。
    assert len(device.calls) == 2


@pytest.mark.parametrize("case", ["black", "popup", "page", "control", "expired", "frozen",
                                  "moved", "wake", "timeout", "old_source", "stale_input_frame"])
def test_changed_page_or_touch_target_rejected_before_dispatch(device, s1, case):
    c = device.controller
    frame = c.capture_frame()[0]
    frame.info["adb_captured_at"] -= 12.43
    if case == "black":
        device.image = Image.new("RGB", (1280, 720))
    if case == "popup":
        ImageDraw.Draw(device.image).rectangle((350, 200, 820, 310), fill="white")
    if case == "page":
        device.image = Image.new("RGB", (1280, 720), "white")
    if case == "control":
        ImageDraw.Draw(device.image).rectangle((620, 347, 670, 372), fill="red")
    if case == "expired":
        device.age = 950
    if case == "frozen":
        device.stuck = True
    if case == "moved":
        device.image = scaled((144, 70, 960, 540))
    if case == "wake":
        device.on_frame = lambda: s1.event("task_display_changed", to=0)
    if case == "old_source":
        c.capture_frame(fresh=True)
    if case == "stale_input_frame":
        device.error = case
    observer = Mock()
    with (observe_input_dispatch(observer, frame_sequence=frame.info["adb_frame_seq"]),
          limit_input_deadline(0 if case == "timeout" else None)):
        assert not device.inputs.mouse_click(640, 360)
    observer.assert_not_called()
    assert len(device.calls) == int(case == "stale_input_frame")
    assert c._failure is None
    assert not device.inputs.mouse_click(640, 360)


def test_new_viewport_requires_new_pair_and_release_is_not_blocked(device):
    c = device.controller
    first = c.capture_frame()[0]
    device.image = scaled((100, 72, 1024, 576))
    current = c.capture_frame()[0]
    assert current.info["adb_input_floor"] > first.info["adb_frame_seq"]
    assert device.inputs.mouse_down(640, 360)
    assert device.inputs.mouse_move(800, 400)
    device.image = Image.new("RGB", (1280, 720))
    assert not c.capture_frame()
    assert not device.inputs.mouse_move(800, 400)
    assert device.inputs.mouse_up()
    assert [r["action"] for r in device.calls] == ["down", "move", "up"]
    assert device.calls[1]["x"] == 740 and device.calls[1]["y"] == 392
    assert "require_recent_frame" not in device.calls[-1]
    c.close()
    assert c._touch_guard is None


def test_touch_guard_relocates_a_unique_control(device):
    frame = device.controller.capture_frame()[0]
    frame.info["adb_captured_at"] -= 12
    device.image = board(5)
    assert device.inputs.mouse_click(640, 360)
    assert device.calls[0]["x"] == 645


@pytest.mark.parametrize("case", ["match", "new_pixel", "timeout", "floor", "repeated", "empty", "resized", "tap"])
def test_ocr_only_reused_once_for_identical_new_samples(device, monkeypatch, case):
    war = currency_wars.TouchCurrencyWars()
    c = device.controller
    auto = currency_wars.auto
    raw = [("button", 1.0)] if case != "empty" else []
    perform = Mock(side_effect=lambda **kw: setattr(auto, "ocr_result", list(raw)))
    monkeypatch.setattr(auto, "perform_ocr", perform)
    monkeypatch.setattr(auto, "ocr_result", [], raising=False)
    monkeypatch.setattr(auto, "screenshot", c.capture_frame()[0], raising=False)
    war._perform_frame_ocr()
    if case == "new_pixel":
        device.image.putpixel((409, 231), (80, 90, 99))
    if case == "timeout":
        finish, previous, result = war._ocr_sample
        war._ocr_sample = finish - 4, previous, result
    if case == "floor":
        c._invalidate_input_frame()
    if case == "tap":
        assert device.inputs.mouse_click(640, 360)
    if case == "resized":
        device.image = scaled((45, 20, 1024, 576))
    if case != "repeated":
        auto.screenshot = c.capture_frame()[0]
    war._perform_frame_ocr()
    assert perform.call_count == (1 if case == "match" else 2)
    if case == "match":
        assert auto.screenshot.info["adb_ocr_reused"]
        auto.screenshot = c.capture_frame()[0]
        war._perform_frame_ocr()
        assert perform.call_count == 2


@pytest.mark.parametrize("during_check", [False, True])
@pytest.mark.parametrize("asleep", [False, True])
def test_lock_and_unlock_in_same_event_batch_invalidates_source(device, s1, during_check, asleep):
    c = device.controller
    original = c.capture_frame()[0].info["adb_frame_seq"]

    def lock_unlock():
        s1.event("device_state", interactive=not asleep, keyguard_locked=True, frame_seq=s1.sequence)
        s1.event("device_state", interactive=True, keyguard_locked=False, frame_seq=s1.sequence)
        device.on_frame = None

    if during_check:
        device.on_frame = lock_unlock
    else:
        lock_unlock()
    sent = Mock()
    with observe_input_dispatch(sent, frame_sequence=original):
        assert not device.inputs.mouse_click(640, 360)
    sent.assert_not_called()
    assert c._input_frame_floor > original and not device.calls
    assert c.capture_frame(fresh=True)
    assert device.inputs.mouse_click(640, 360)


@pytest.mark.parametrize("bad_clock", [
    {"timestamp_comparable": False}, {"timestamp_comparable": 1}, {"image_ns": True}, {"image_ns": 0},
])
def test_new_touch_requires_comparable_clock_on_verification_frame(device, s1, monkeypatch, bad_clock):
    assert device.controller.capture_frame()
    original = s1.reply

    def reply(request):
        header, data = original(request)
        if request["cmd"] == "frame":
            header.update(bad_clock)
        return header, data

    monkeypatch.setattr(s1, "reply", reply)
    assert not device.inputs.mouse_click(640, 360)
    assert not device.calls and device.controller._failure is None


@pytest.mark.parametrize("release", ["up", "cancel", "error"])
@pytest.mark.parametrize("offset", [-1, 0])
def test_receipt_must_postdate_actual_verified_frame(device, s1, monkeypatch, release, offset):
    c = device.controller
    source_ns = c.capture_frame()[0].info["adb_image_ns"]
    original = s1.reply

    def reply(request):
        header, data = original(request)
        if request["cmd"] == "tap":
            assert s1.image_ns + offset > source_ns
            header.update(input_ns=s1.image_ns + offset)
            if release != "up":
                header.update(delivered=False, release="cancel")
            if release == "error":
                header = {"error": dict(header, code="inject_failed", message="test")}
        return header, data

    monkeypatch.setattr(s1, "reply", reply)
    for _ in range(2):
        with pytest.raises(AdbError) as caught:
            device.inputs.mouse_click(640, 360)
        assert caught.value.code == "touch_release_uncertain"
    assert len(device.calls) == 1
