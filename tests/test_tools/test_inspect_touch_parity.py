from PIL import Image

from tools.inspect_touch_parity import REQUIRED, inspect_captures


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
