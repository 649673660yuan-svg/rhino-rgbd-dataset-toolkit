"""Decode a verified single-part OpenEXR depth channel to NumPy.

Requires the official OpenEXR Python module (3.3+) and numpy.
The caller must establish units and semantics with a known-geometry test.
"""
import argparse
import json
import math
from pathlib import Path

from rgbd_io import inspect_exr, select_depth_channel


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path, help="Output .npy path")
    p.add_argument("--channel")
    p.add_argument("--unit-to-meter", type=float, default=None,
                   help="Explicit positive conversion factor; omitted = native units")
    p.add_argument("--max-valid", type=float, default=None,
                   help="Optional upper valid threshold in output units (mask only)")
    p.add_argument("--allow-half", action="store_true")
    args = p.parse_args()
    if args.output.suffix.lower() != ".npy":
        p.error("Output must have the .npy extension")
    if args.unit_to_meter is not None and (not math.isfinite(args.unit_to_meter) or args.unit_to_meter <= 0):
        p.error("Unit conversion must be finite and positive")
    if args.max_valid is not None and (not math.isfinite(args.max_valid) or args.max_valid <= 0):
        p.error("Max-valid must be finite and positive")
    meta = args.output.with_suffix(".json")
    mask_path = args.output.with_name(args.output.stem + "_valid.npy")
    if any(f.exists() for f in (args.output, meta, mask_path)):
        p.error("Refusing to overwrite any output")
    import numpy as np
    import OpenEXR
    header = inspect_exr(args.input)
    selected = select_depth_channel(header, args.channel, args.allow_half)
    with OpenEXR.File(str(args.input), separate_channels=True) as f:
        depth = np.array(f.channels()[selected["name"]].pixels, dtype=np.float32)
    if depth.shape != (header["height"], header["width"]):
        p.error("Decoded channel dimensions disagree with header")
    if args.unit_to_meter is not None:
        depth = depth * np.float32(args.unit_to_meter)
    valid = np.isfinite(depth) & (depth > 0)
    if args.max_valid is not None:
        valid &= depth <= args.max_valid
    if not valid.any():
        p.error("No valid numeric samples")
    np.save(args.output, depth, allow_pickle=False)
    np.save(mask_path, valid, allow_pickle=False)
    report = {"channel": selected["name"], "shape": list(depth.shape),
              "dtype": str(depth.dtype), "units": "meter" if args.unit_to_meter is not None else "native",
              "unit_to_meter": args.unit_to_meter, "max_valid": args.max_valid,
              "valid_fraction": float(valid.mean()), "valid_min": float(depth[valid].min()),
              "valid_max": float(depth[valid].max()),
              "warning": "Numeric decoding does not establish depth semantics or pixel registration."}
    with meta.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
