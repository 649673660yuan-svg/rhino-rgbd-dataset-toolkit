"""Generate a standalone synthetic RGB/EXR pair for the offline validator.

Values are made up, in meters, and are not a Rhino render or geometry test.
Uses only the Python standard library and never overwrites an existing sample.
"""
import argparse
import json
import struct
import zlib
from pathlib import Path

from rgbd_io import EXR_MAGIC, next_index


def attribute(name, kind, data):
    return (name.encode("ascii") + b"\0" + kind.encode("ascii") + b"\0" +
            struct.pack("<I", len(data)) + data)


def make_depth_exr(w, h, channels=("Z",)):
    # OpenEXR single-part, scanline, uncompressed, float channel(s).
    bounds = struct.pack("<4i", 0, 0, w-1, h-1)
    chlist = b"".join(name.encode() + b"\0" + struct.pack("<iB3xii", 2, 0, 1, 1)
                     for name in sorted(channels)) + b"\0"
    header = (struct.pack("<II", EXR_MAGIC, 2) +
              attribute("channels", "chlist", chlist) +
              attribute("compression", "compression", b"\x00") +
              attribute("dataWindow", "box2i", bounds) +
              attribute("displayWindow", "box2i", bounds) +
              attribute("lineOrder", "lineOrder", b"\x00") +
              attribute("pixelAspectRatio", "float", struct.pack("<f", 1)) +
              attribute("screenWindowCenter", "v2f", struct.pack("<2f", 0, 0)) +
              attribute("screenWindowWidth", "float", struct.pack("<f", 1)) + b"\0")
    chunks = []
    for y in range(h):
        payload = b"".join(struct.pack("<" + "f"*w, *[2.0 + 3.0*x/max(w-1, 1) for x in range(w)])
                           for _ in channels)
        chunks.append(struct.pack("<ii", y, len(payload)) + payload)
    offset = len(header) + h*8
    offsets = []
    for chunk in chunks:
        offsets.append(offset)
        offset += len(chunk)
    return header + struct.pack("<" + "Q"*h, *offsets) + b"".join(chunks)


def make_rgb_png(w, h):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))
    rows = []
    for _ in range(h):
        rows.append(b"\x00" + b"".join(bytes((int(220-100*x/max(w-1, 1)), 160, 180))
                                       for x in range(w)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def make_demo(root, w=16, h=12):
    root = Path(root)
    for name in ("rgb", "depth", "meta"):
        (root/name).mkdir(parents=True, exist_ok=True)
    sample = f"view_{next_index(root):03d}"
    with (root/"rgb"/(sample+".png")).open("xb") as f:
        f.write(make_rgb_png(w,h))
    with (root/"depth"/(sample+".exr")).open("xb") as f:
        f.write(make_depth_exr(w,h))
    with (root/"meta"/(sample+".json")).open("x", encoding="utf-8") as f:
        json.dump({"export_name": sample, "status": "synthetic_fixture_not_a_render",
                   "width": w, "height": h, "model_units": "Meters",
                   "model_unit_to_meter": 1.0, "depth_semantics": "fictional values from 2 to 5"},
                  f, indent=2)
    return sample


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    print(make_demo(args.root))
