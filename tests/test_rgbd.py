import io
import tempfile
import unittest
from pathlib import Path

from make_demo import make_demo, make_depth_exr, make_rgb_png
from rgbd_io import (read_exr_header, inspect_exr, select_depth_channel,
                     check_pair, audit_dataset, next_index, ValidationError)


class HeaderTests(unittest.TestCase):
    def test_float_z(self):
        h = read_exr_header(io.BytesIO(make_depth_exr(16,12)))
        self.assertEqual((h["width"], h["height"]), (16,12))
        self.assertEqual(select_depth_channel(h)["type"], "FLOAT")

    def test_reject_color_only(self):
        h = read_exr_header(io.BytesIO(make_depth_exr(16,12,("R","G","B","A"))))
        with self.assertRaises(ValidationError):
            select_depth_channel(h)

    def test_ambiguous_depth(self):
        h = read_exr_header(io.BytesIO(make_depth_exr(16,12,("Z","Distance"))))
        with self.assertRaises(ValidationError):
            select_depth_channel(h)
        self.assertEqual(select_depth_channel(h, "Z")["name"], "Z")

    def test_half_requires_opt_in(self):
        h = read_exr_header(io.BytesIO(make_depth_exr(16,12)))
        h["channels"][0]["type"] = "HALF"
        with self.assertRaises(ValidationError):
            select_depth_channel(h)
        self.assertEqual(select_depth_channel(h, allow_half=True)["type"], "HALF")

    def test_invalid_header(self):
        with self.assertRaises(ValidationError):
            read_exr_header(io.BytesIO(b"not exr"))

    def test_deep_and_multipart_rejected(self):
        import struct
        for flag in (0x800, 0x1000):
            fixture = bytearray(make_depth_exr(16,12))
            struct.pack_into("<I", fixture, 4, 2 | flag)
            with self.assertRaises(ValidationError):
                read_exr_header(io.BytesIO(fixture))

    def test_pair_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sample = make_demo(root)
            rgb, depth = root/"rgb"/(sample+".png"), root/"depth"/(sample+".exr")
            rgb.write_bytes(make_rgb_png(8,8))
            with self.assertRaises(ValidationError):
                check_pair(rgb, depth)

    def test_resume_and_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sample = make_demo(root)
            self.assertEqual(sample, "view_001")
            self.assertEqual(make_demo(root), "view_002")
            (root/"rgb"/"view_099.png").write_bytes(make_rgb_png(16,12))
            self.assertEqual(next_index(root),100)
            report = audit_dataset(root)
            self.assertEqual(report["paired_header_checks_passed"],2)
            self.assertEqual(report["status"],"issues")
            self.assertEqual(report["errors"][0]["id"],"view_099")

    def test_clean_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_demo(root)
            report = audit_dataset(root)
            self.assertEqual(report["status"],"header_check_pass")
            self.assertEqual(report["pairs_with_unit_metadata"],1)


if __name__ == "__main__":
    unittest.main()
