"""Inventory original touch screenshots before authoring Android templates.

Run: uv run python -m tools.inspect_touch_parity <private capture directory>
This tool never connects to a device, sends input, resizes images or copies them
into tracked assets. Filenames are human annotations, not proof of UI identity.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from PIL import Image


RESOLUTION = (1280, 720)
REQUIRED = {
    "currency": (
        "entry", "home", "modes", "rank", "board", "shop", "battle",
        "node_result", "match_result", "weekly", "weekly_receipt", "exit_prompt",
    ),
    "activity": (
        "entry", "journal", "sign_in", "sign_in_receipt", "double_drop",
        "double_drop_departure", "double_drop_receipt",
    ),
    "kitchen": ("entry", "intro", "business", "settlement"),
}


def inspect_captures(root, *, group=None):
    """Validate file format/dimensions and identify accidental duplicates.

    A complete inventory still requires human review of provenance, content and
    action receipts. Never interpret the resulting status as a release gate.
    Group mode checks only that milestone; run without it for cross-group duplicates.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Capture directory does not exist")
    if group is not None and group not in REQUIRED:
        raise ValueError("Unknown capture group")
    groups = REQUIRED if group is None else {group: REQUIRED[group]}
    records = []
    seen = {}
    for group, names in groups.items():
        for name in names:
            relative = f"{group}/{name}.png"
            path = root / relative
            record = {"file": relative, "status": "missing"}
            records.append(record)
            if not path.is_file():
                continue
            try:
                data = path.read_bytes()
                with Image.open(BytesIO(data)) as image:
                    record["size"] = list(image.size)
                    if image.format != "PNG" or image.size != RESOLUTION:
                        record["status"] = "invalid_format_or_size"
                        continue
                    image.load()
                    # Detect the same screenshot even if metadata or PNG compression differs.
                    pixel_hash = sha256(image.convert("RGB").tobytes()).hexdigest()
                record["sha256"] = sha256(data).hexdigest()
                record["pixel_sha256"] = pixel_hash
                if pixel_hash in seen:
                    record.update(status="duplicate", duplicate_of=seen[pixel_hash])
                else:
                    seen[pixel_hash] = relative
                    record["status"] = "review_required"
            except (OSError, ValueError, Image.DecompressionBombError):
                record["status"] = "unreadable"
    return {
        "groups": list(groups),
        "resolution": list(RESOLUTION),
        "review_required": sum(r["status"] == "review_required" for r in records),
        "required": len(records),
        "records": records,
        "device_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--group", choices=tuple(REQUIRED), help="Check only one milestone")
    args = parser.parse_args()
    report = inspect_captures(args.directory, group=args.group)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["review_required"] == report["required"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
