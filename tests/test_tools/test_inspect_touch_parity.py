import json
import sys

from PIL import Image
import pytest

from tools.inspect_touch_parity import REQUIRED, inspect_captures, main


def save(root, filename, *, size=(1280, 720), color=(10, 20, 30), **kwargs):
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, **kwargs)
    return path


def test_empty_inventory_is_not_device_verified(tmp_path):
    report = inspect_captures(tmp_path)
    assert report["required"] == sum(map(len, REQUIRED.values()))
    assert report["review_required"] == 0
    assert not report["device_verified"]
    assert all(r["status"] == "missing" for r in report["records"])


def test_original_size_and_pixel_duplicate(tmp_path):
    save(tmp_path, "currency/entry.png", compress_level=0)
    save(tmp_path, "currency/home.png", compress_level=9)
    save(tmp_path, "currency/modes.png", color=(10, 20, 31))
    records = inspect_captures(tmp_path)["records"]
    assert [r["status"] for r in records[:3]] == ["review_required", "duplicate", "review_required"]
    assert records[0]["sha256"] != records[1]["sha256"]
    assert records[0]["pixel_sha256"] == records[1]["pixel_sha256"]
    assert records[1]["duplicate_of"] == "currency/entry.png"


def test_invalid_size_format_and_corrupt_image(tmp_path):
    save(tmp_path, "currency/entry.png", size=(1920, 1080))
    save(tmp_path, "currency/home.png", format="JPEG")
    (tmp_path / "currency/modes.png").write_bytes(b"not a picture")
    records = inspect_captures(tmp_path)["records"]
    assert [r["status"] for r in records[:3]] == ["invalid_format_or_size", "invalid_format_or_size", "unreadable"]


def test_complete_inventory_still_requires_human_review(tmp_path):
    index = 0
    for group, names in REQUIRED.items():
        for name in names:
            save(tmp_path, f"{group}/{name}.png", color=(index, 20, 30))
            index += 1
    report = inspect_captures(tmp_path)
    assert report["review_required"] == report["required"] == index
    assert not report["device_verified"]


def test_activity_requires_departure_and_post_run_receipt(tmp_path):
    report = inspect_captures(tmp_path, group="activity")
    assert report["groups"] == ["activity"]
    assert report["required"] == 7
    assert {r["file"] for r in report["records"]} >= {
        "activity/double_drop.png", "activity/double_drop_departure.png",
        "activity/double_drop_receipt.png",
    }


def test_group_cli_passes_without_other_milestones(tmp_path, monkeypatch, capsys):
    for index, name in enumerate(REQUIRED["activity"]):
        save(tmp_path, f"activity/{name}.png", color=(index, 20, 30))
    monkeypatch.setattr(sys, "argv", ["inspect_touch_parity", str(tmp_path), "--group", "activity"])
    assert main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["groups"] == ["activity"]
    assert report["review_required"] == report["required"] == 7
    assert not report["device_verified"]
    monkeypatch.setattr(sys, "argv", ["inspect_touch_parity", str(tmp_path)])
    assert main() == 1
    assert json.loads(capsys.readouterr().out)["required"] == 23


def test_group_rejects_unknown_scope(tmp_path):
    with pytest.raises(ValueError, match="Unknown capture group"):
        inspect_captures(tmp_path, group="invalid")


def test_full_inventory_still_detects_cross_group_duplicate(tmp_path):
    save(tmp_path, "currency/entry.png")
    save(tmp_path, "activity/entry.png")
    group = inspect_captures(tmp_path, group="activity")
    assert group["records"][0]["status"] == "review_required"
    full = inspect_captures(tmp_path)
    record = next(r for r in full["records"] if r["file"] == "activity/entry.png")
    assert record["status"] == "duplicate"
    assert record["duplicate_of"] == "currency/entry.png"
