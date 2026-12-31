"""Batch RGB + EXR export inside Rhino 8 ScriptEditor (Python 3).

Start with one named view. Select the current renderer and enable RGBA and
Distance in Rhino Render Channels before running. Keep rgbd_io.py beside this
file. Only files that pass the header and pairing checks receive metadata.
This script does not create a scene or assume an EXR contains metric depth.
"""
import json
import math
import sys
import time
from pathlib import Path

# Run this file from ScriptEditor, not as an anonymous pasted snippet.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rgbd_io import check_pair, next_index


def command(Rhino, text):
    if not Rhino.RhinoApp.RunScript(text, False):
        raise RuntimeError("Rhino command failed: " + text)


def quoted_path(path):
    text = str(path)
    if '"' in text or "\n" in text:
        raise ValueError("Unsupported character in output path")
    return '"' + text + '"'


def camera_metadata(Rhino, document):
    vp = document.Views.ActiveView.ActiveViewport
    camera, target = vp.CameraLocation, vp.CameraTarget
    direction, up = vp.CameraDirection, vp.CameraUp
    points = lambda v: [float(v.X), float(v.Y), float(v.Z)]
    if str(document.ModelUnitSystem) in {"None", "Unset", "CustomUnits"}:
        raise RuntimeError("Set a supported physical model unit before export")
    scale = float(Rhino.RhinoMath.UnitScale(document.ModelUnitSystem,
                                           Rhino.UnitSystem.Meters))
    if not math.isfinite(scale) or scale <= 0:
        raise RuntimeError("Unknown model unit conversion; set known model units")
    return {"camera_location": points(camera), "camera_target": points(target),
            "camera_direction": points(direction), "camera_up": points(up),
            "lens_length_mm": float(vp.Camera35mmLensLength),
            "projection": "parallel" if vp.IsParallelProjection else "perspective",
            "model_units": str(document.ModelUnitSystem), "model_unit_to_meter": scale,
            "depth_units": "renderer_native; verify against known geometry",
            "depth_semantics": "unverified; RhinoCycles Distance is camera-to-surface",
            "calibration_note": "Lens length alone is not a complete intrinsic matrix."}


def run():
    import Rhino
    import rhinoscriptsyntax as rs
    import scriptcontext as sc

    views = rs.NamedViews()
    if not views:
        print("No Named Views found. Save one or more perspective views first.")
        return
    target = rs.BrowseForFolder(message="Choose an RGB-D output folder")
    if not target:
        return
    count = rs.GetInteger("Number of Named Views to render (0 = all)", 1, 0, len(views))
    if count is None:
        return
    count = len(views) if count == 0 else count
    preview = rs.GetString("Save viewport Z-buffer preview? (not ground truth)", "No", ["Yes", "No"])
    if preview is None:
        return
    root = Path(target)
    for name in ("rgb", "depth", "depth_preview", "meta"):
        (root / name).mkdir(parents=True, exist_ok=True)
    index = next_index(root)
    for view_name in list(views)[:count]:
        sample = f"view_{index:03d}"
        rgb, exr = root/"rgb"/(sample+".png"), root/"depth"/(sample+".exr")
        meta, viz = root/"meta"/(sample+".json"), root/"depth_preview"/(sample+".png")
        if any(p.exists() for p in (rgb, exr, meta, viz)):
            raise FileExistsError("Refusing to overwrite " + sample)
        render_started = False
        try:
            current = rs.CurrentView()
            if not current or not rs.RestoreNamedView(view_name, current):
                raise RuntimeError("Could not restore Named View: " + view_name)
            sc.doc.Views.Redraw()
            time.sleep(0.2)
            camera = camera_metadata(Rhino, sc.doc)
            if camera["projection"] != "perspective":
                raise ValueError("This toolkit supports perspective Named Views only")
            render_started = True
            command(Rhino, "_Render")
            time.sleep(0.3)
            # Historical working command sequence. EXR options can vary by build.
            command(Rhino, '-_SaveRenderWindowAs ' + quoted_path(rgb))
            command(Rhino, '-_SaveRenderWindowAs ' + quoted_path(exr))
            verified = check_pair(rgb, exr)
            record = {"index": index, "export_name": sample,
                      "original_named_view": view_name, **camera, **verified,
                      "status": "header_check_pass; numeric_and_geometric_validation_pending"}
        except Exception as exc:
            print(f"{sample}: export stopped: {exc}")
            print("Partial files, if present, are retained. Check renderer/options;")
            print("a color-only EXR is not a depth image. Next run uses a new index.")
            return
        finally:
            if render_started:
                try:
                    command(Rhino, "_CloseRenderWindow")
                except Exception as exc:
                    print(f"Render window cleanup: {exc}")

        record["preview_status"] = "not_requested"
        if preview == "Yes":
            toggled = False
            try:
                command(Rhino, "_ShowZBuffer")
                toggled = True
                time.sleep(0.2)
                command(Rhino, '-_ViewCaptureToFile ' + quoted_path(viz) + ' _Enter')
                record["preview_status"] = "viewport_only" if viz.is_file() else "missing"
            except Exception as exc:
                record["preview_status"] = "failed"
                print(f"Optional viewport preview: {exc}")
            finally:
                if toggled:
                    try:
                        command(Rhino, "_ShowZBuffer")
                    except Exception as exc:
                        print(f"Check viewport display mode manually: {exc}")
                sc.doc.Views.Redraw()
        # Write metadata only after the pair passes structural validation.
        with meta.open("x", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        print(sample + ": paired EXR header and RGB size passed")
        index += 1
    print("Export finished. Run rgbd_io.py audit and validate numeric geometry before use.")


if __name__ == "__main__":
    run()
