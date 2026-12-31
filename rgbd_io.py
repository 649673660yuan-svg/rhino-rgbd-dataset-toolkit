"""Header-level checks for single-part, non-deep OpenEXR and paired RGB-D data.

No Rhino, NumPy or OpenEXR dependency is required. This verifies structure and
declared channel types, not decoded pixel values or geometric registration.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import struct
from collections import Counter
from pathlib import Path

EXR_MAGIC = 20000630
PIXEL_TYPES = {0: "UINT", 1: "HALF", 2: "FLOAT"}
DEPTH_NAMES = {"z", "depth", "distance"}
# Single-part deep/non-image and multipart layouts need the official decoder.
UNSUPPORTED_FLAGS = 0x800 | 0x1000


class ValidationError(ValueError):
    pass


def _read_exact(stream, size):
    value = stream.read(size)
    if len(value) != size:
        raise ValidationError("Unexpected end of file")
    return value


def _cstring(stream, limit=256):
    result = bytearray()
    for _ in range(limit):
        byte = _read_exact(stream, 1)
        if byte == b"\x00":
            return result.decode("utf-8", errors="replace")
        result.extend(byte)
    raise ValidationError("String in header exceeds supported length")


def read_exr_header(stream):
    magic, version = struct.unpack("<II", _read_exact(stream, 8))
    if magic != EXR_MAGIC:
        raise ValidationError("Not an OpenEXR file")
    if (version & 0xFF) != 2:
        raise ValidationError("Unsupported OpenEXR version")
    if version & UNSUPPORTED_FLAGS:
        raise ValidationError("Deep or multipart EXR: use the official OpenEXR decoder")
    attrs = {}
    for _ in range(4096):
        name = _cstring(stream)
        if not name:
            break
        attr_type = _cstring(stream)
        size = struct.unpack("<I", _read_exact(stream, 4))[0]
        if size > 64 * 1024 * 1024:
            raise ValidationError("Header attribute too large")
        if name in attrs:
            raise ValidationError("Duplicate EXR attribute: " + name)
        attrs[name] = (attr_type, _read_exact(stream, size))
    else:
        raise ValidationError("Too many EXR header attributes")
    if "dataWindow" not in attrs or "channels" not in attrs:
        raise ValidationError("Missing dataWindow or channels")
    kind, raw = attrs["dataWindow"]
    if kind != "box2i" or len(raw) != 16:
        raise ValidationError("Invalid dataWindow")
    x0, y0, x1, y1 = struct.unpack("<4i", raw)
    width, height = x1 - x0 + 1, y1 - y0 + 1
    if min(width, height) <= 0:
        raise ValidationError("Invalid dataWindow bounds")
    kind, raw = attrs["channels"]
    if kind != "chlist":
        raise ValidationError("Invalid channels attribute")
    channels = []
    names = set()
    stream_ch = io.BytesIO(raw)
    while name := _cstring(stream_ch):
        code, linear, sx, sy = struct.unpack("<iB3xii", _read_exact(stream_ch, 16))
        if code not in PIXEL_TYPES or min(sx, sy) <= 0 or name in names:
            raise ValidationError("Invalid or duplicate EXR channel: " + name)
        names.add(name)
        channels.append({"name": name, "type": PIXEL_TYPES[code],
                         "x_sampling": sx, "y_sampling": sy, "linear": bool(linear)})
    if not channels:
        raise ValidationError("Empty EXR channel list")
    display = None
    if "displayWindow" in attrs:
        kind, raw = attrs["displayWindow"]
        if kind != "box2i" or len(raw) != 16:
            raise ValidationError("Invalid displayWindow")
        display = list(struct.unpack("<4i", raw))
    return {"width": width, "height": height, "data_window": [x0, y0, x1, y1],
            "display_window": display, "channels": channels}


def inspect_exr(path):
    with Path(path).open("rb") as stream:
        return read_exr_header(stream)


def select_depth_channel(header, channel=None, allow_half=False):
    channels = header["channels"]
    if channel is None:
        candidates = [c for c in channels if c["name"].rsplit(".", 1)[-1].lower()
                      in DEPTH_NAMES]
    else:
        candidates = [c for c in channels if c["name"] == channel]
    if len(candidates) != 1:
        raise ValidationError("Expected exactly one explicit depth channel; found "
                              + ", ".join(c["name"] for c in channels)
                              + ". Inspect the EXR, or specify --channel for a verified convention.")
    item = candidates[0]
    if item["type"] != "FLOAT" and not (allow_half and item["type"] == "HALF"):
        raise ValidationError("Depth channel must be FLOAT (32-bit); found " + item["type"])
    if (item["x_sampling"], item["y_sampling"]) != (1, 1):
        raise ValidationError("Subsampled depth channel cannot be paired pixel-for-pixel")
    return item


def png_dimensions(path):
    with Path(path).open("rb") as f:
        signature = _read_exact(f, 8)
        length, tag = struct.unpack(">I4s", _read_exact(f, 8))
        if signature != b"\x89PNG\r\n\x1a\n" or tag != b"IHDR" or length != 13:
            raise ValidationError("Invalid PNG header")
        w, h = struct.unpack(">II", _read_exact(f, 8))
        if min(w, h) <= 0:
            raise ValidationError("Invalid PNG dimensions")
        return w, h


def check_pair(rgb_path, depth_path, channel=None, allow_half=False):
    header = inspect_exr(depth_path)
    depth = select_depth_channel(header, channel, allow_half)
    size = png_dimensions(rgb_path)
    if size != (header["width"], header["height"]):
        raise ValidationError(f"RGB {size} vs depth {(header['width'],header['height'])}: size mismatch")
    if header["data_window"] != [0, 0, size[0]-1, size[1]-1]:
        raise ValidationError("EXR dataWindow is offset; explicit alignment is required")
    if header["display_window"] != header["data_window"]:
        raise ValidationError("EXR displayWindow differs from dataWindow; explicit alignment is required")
    return {"width": size[0], "height": size[1], "depth_channel": depth["name"],
            "pixel_type": depth["type"], "check": "header_only"}


def next_index(root):
    pattern = re.compile(r"^view_(\d+)(?:\.[A-Za-z0-9]+)?$", re.IGNORECASE)
    numbers = []
    for folder in ("rgb", "depth", "depth_preview", "meta"):
        directory = Path(root) / folder
        if directory.is_dir():
            for path in directory.iterdir():
                match = pattern.fullmatch(path.name)
                if match:
                    numbers.append(int(match.group(1)))
    return max(numbers, default=0) + 1


def audit_dataset(root, channel=None, allow_half=False):
    root = Path(root)
    files = {}
    for folder, ext in (("rgb", ".png"), ("depth", ".exr"), ("meta", ".json")):
        directory = root / folder
        if not directory.is_dir():
            raise ValidationError("Missing folder: " + folder)
        files[folder] = {p.stem: p for p in directory.iterdir() if p.is_file()
                         and p.suffix.lower() == ext}
    names = sorted(set().union(*(set(x) for x in files.values())))
    errors, passed, unit_unknown, complete_with_units = [], 0, 0, 0
    sizes = Counter()
    for name in names:
        missing = [f for f in files if name not in files[f]]
        if missing:
            errors.append({"id": name, "reason": "Missing " + ", ".join(missing)})
            continue
        try:
            result = check_pair(files["rgb"][name], files["depth"][name], channel, allow_half)
            meta = json.loads(files["meta"][name].read_text(encoding="utf-8-sig"))
            if not isinstance(meta, dict):
                raise ValidationError("Metadata is not a JSON object")
            if meta.get("export_name", name) != name:
                raise ValidationError("Metadata identifier mismatch")
            passed += 1
            sizes[(result["width"], result["height"])] += 1
            if meta.get("model_units") is None or meta.get("model_unit_to_meter") is None:
                unit_unknown += 1
            else:
                complete_with_units += 1
        except (OSError, ValueError, UnicodeError) as exc:
            errors.append({"id": name, "reason": str(exc)})
    return {"status": "header_check_pass" if names and not errors else "issues",
            "sample_ids": len(names), "paired_header_checks_passed": passed,
            "pairs_with_unit_metadata": complete_with_units,
            "pairs_missing_unit_metadata": unit_unknown,
            "sizes": {f"{w}x{h}": n for (w, h), n in sizes.items()},
            "errors": errors,
            "limitation": "Header checks do not prove pixel validity, physical units, depth semantics, or RGB/depth registration."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="Read EXR channels and data windows")
    p.add_argument("file", type=Path)
    p = sub.add_parser("audit", help="Check pair names, RGB/depth size, EXR type and JSON")
    p.add_argument("root", type=Path)
    p.add_argument("--channel")
    p.add_argument("--allow-half", action="store_true")
    args = parser.parse_args()
    try:
        result = (inspect_exr(args.file) if args.command == "inspect"
                  else audit_dataset(args.root, args.channel, args.allow_half))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result.get("status") == "issues" else 0


if __name__ == "__main__":
    raise SystemExit(main())
