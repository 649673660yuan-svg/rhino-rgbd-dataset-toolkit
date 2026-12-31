# Rhino RGB-D Dataset Toolkit

A personal technical project for generating paired RGB images, floating-point depth data and camera metadata from synthetic scenes in Rhino 8. It combines batch Named View rendering, EXR header inspection, dataset integrity checks and optional numeric depth extraction.

**Independent project.** Not an official university, laboratory, or McNeel project. No proprietary scenes, participant data, unpublished research methods, or experimental datasets are included.

## Why this exists

An EXR extension does not guarantee that an exported image contains metric depth. A valid HDR EXR may contain only R, G, B and A. A viewport grayscale preview may show distance visually while lacking the original floating-point values or matching render resolution.

This toolkit addresses practical rendering/export problems encountered in a previous Rhino workflow. It does not estimate depth using AI: it exports renderer-generated information and checks whether it meets a dataset's structural requirements.

## Workflow

    Rhino 8 scene + saved Named Views
        |
        | Rhino Render (Cycles), RGBA + Distance
        v
    Batch render and unique sample IDs
        +-- rgb/view_001.png
        +-- depth/view_001.exr
        +-- depth_preview/view_001.png   (optional viewport preview only)
        +-- meta/view_001.json
        |
        v
    Verify EXR channel type, extent and RGB/depth matching
        |
        v
    Decode depth numerically; validate units and geometry
        |
        v
    Paired synthetic dataset

## Components

| File | Purpose |
|---|---|
| `rhino_export.py` | Rhino 8 Python 3 batch export using saved views; unique IDs, camera metadata, header-based quality gate. |
| `rgbd_io.py` | Standalone OpenEXR header inspector and RGB/depth/metadata audit. Standard library only. |
| `extract_depth.py` | Optional numeric extraction to NPY and a validity mask; explicit unit conversion. |
| `make_demo.py` | Creates a tiny artificial PNG/EXR/JSON example without Rhino. |
| `tests/test_rgbd.py` | Tests color-only and invalid EXR handling, depth channel selection, dimension mismatch, pairing, and safe continuation. |

## Quick start: offline demonstration

Python 3.9+ is recommended for the standalone checks.

```bash
python make_demo.py demo_dataset
python rgbd_io.py inspect demo_dataset/depth/view_001.exr
python rgbd_io.py audit demo_dataset
python -m unittest discover -s tests -v
```

The demo values are entirely fictional (2–5 in model-independent units labeled meters); the demo is not a Rhino render or geometric accuracy result. It exists to exercise the I/O workflow.

## Rhino 8 export

1. Open a non-sensitive test scene and use a perspective viewport.
2. Select **Rhino Render** (Cycles), rather than Legacy Rhino Render.
3. In render properties, choose custom render channels and enable **RGBA** and **Distance**.
4. Save Named Views, and set a known physical model unit (e.g. millimeters or meters). Set the desired render resolution.
5. Keep `rhino_export.py` and `rgbd_io.py` together. Open and run `rhino_export.py` in Rhino 8 ScriptEditor using Python 3. Start with the default one-view smoke test.
6. Choose an output folder and view count. The optional ShowZBuffer image is a viewport preview, not training depth.
7. Check the output EXR with the inspector. If the specific Rhino build or export dialog produces RGBA-only EXR, the code rejects it and stops; inspect the renderer settings and save options rather than treating a color file as depth. The official .rimage format preserves render channels; it is a useful troubleshooting fallback, not currently decoded automatically by this toolkit.
8. Only after a known-geometry check succeeds, batch more views. Re-running continues from the largest existing sample number across output folders; files are never intentionally overwritten. If a partial export occurs, it is retained for inspection and reported by the validator.

**The output metadata records native model units and camera position/target/direction/up/projection and lens length.** This is not a complete intrinsic camera matrix. If pixel-to-3D reconstruction is required, export and verify the actual rendering frustum, principal point, camera orientation, resolution, crop/overscan, and coordinate conventions independently.

## Optional pixel decoding

Install the official OpenEXR Python bindings and NumPy into a separate environment:

```bash
pip install -r requirements-optional.txt
python extract_depth.py demo_dataset/depth/view_001.exr sample.npy --unit-to-meter 1
```

For a verified millimeter depth channel, the conversion factor to meters is `0.001`, not automatically inferred from the extension or channel name.

The tool retains decoded numeric values in the .npy array and creates a separate valid-pixel mask. The optional maximum validity threshold is applied only to the mask, not to the stored depth values. It never silently normalizes the original depth to 0–1 or 8-bit.

## Technical lessons / 踩坑记录

| Problem | Explanation | Practical response |
|---|---|---|
| EXR contains only R/G/B/A | EXR is a container; a renderer or save mode may output color only. HALF is often used for HDR color, not guaranteed metric depth. | Inspect declared channels before trusting outputs; default to explicit Z/Depth/Distance and FLOAT. Reject ambiguous or missing channels. |
| Legacy renderer lacks expected channels | Renderer capabilities and UI differ. Rhino Render is not Legacy Rhino Render. | Check current renderer and custom channels. Re-render after enabling Distance. |
| Depth looks completely black/white | A raw distance channel may contain physical values outside 0–1. | Normalize only a separate preview, never replace metric depth with the preview. |
| Historical RhinoCycles depth behavior changed | McNeel developer explained that February 2024 fixed older 0–1 quantization/resolution behavior; modern Distance uses actual camera-to-surface distances in scene units. | Record exact version and model units; verify real values with known geometry. See official forum link below. |
| Camera distance is not optical-axis Z | For a rectified perspective pinhole camera with unit ray direction d, camera-space axial depth is Euclidean range times d_z. They differ away from the principal point. | Confirm conventions; do not rename a channel Z and assume axial depth. |
| Viewport Z-buffer is not ground truth | ShowZBuffer matches viewport dimensions and is a visual grayscale display. | Keep separate preview folder; use raw float channels for numeric work. |
| RGB and depth dimensions match but are shifted | Matching size is necessary, not sufficient. Frustum, clipping, crop, render channels and pixel orientation can differ. | Export from the same view and compare silhouette boundaries and a known target. |
| Existing numbered files are overwritten | Counting files fails when there are deletions or incomplete exports. | Use maximum existing view number + 1 across all output folders, retain partial files and audit them. |
| Camera position moves when changing target | RhinoCommon camera setters can have coupled behavior. Some projection changes also alter the camera. | Restore an existing Named View. If programmatically constructing a view, set perspective first, then explicitly set camera location and direction; inspect the resulting view before rendering. |

## Scientific validation protocol

1. Use a simple independently created scene with two planes at known positions and several objects at different depths.
2. Render one view with a known physical unit, inspect channel names/types and the bounds, and decode numeric values.
3. At the optical center and away from it, compare known geometric distances with the raw values. Determine whether the channel is ray range or optical-axis Z. Also verify unit scale, missing/background policy and valid depth range.
4. Check that edges of RGB and depth align; matching dimensions alone cannot prove registration.
5. Confirm that reported camera pose and actual render camera agree. Repeat with a different viewpoint and only then generate a larger dataset.

## Verification status and limits

- The historical Rhino export routine was recovered and refactored into this standalone toolkit. The current workstation does not have Rhino installed, so the refactored Rhino integration must be smoke-tested on a Rhino 8 installation. Renderer behavior and save options can differ by version.
- The independent EXR header and pairing validator was tested separately from Rhino: all nine included unit tests passed, and the generated synthetic PNG/EXR/JSON sample passed the CLI audit. Header inspection distinguishes the declared pixel type and depth channel, but does not validate pixel payload, unit accuracy, or geometric alignment.
- The optional decoder requires OpenEXR 3.3+ and NumPy. Its runtime must be tested in an environment with these dependencies.
- No claims of general-purpose metric accuracy, complete intrinsics, or real-scene applicability are made.

## References / official documentation

- [McNeel developer discussion: Rhino Render EXR not saving distance channel](https://discourse.mcneel.com/t/rhino-render-exr-not-saving-distance-channel/206145) — February 2024 depth correction explained in the June 2025 replies.
- [Rhino Render documentation](https://docs.mcneel.com/rhino/8/help/en-us/commands/render.htm) — render channels, render saving and .rimage format.
- [ShowZBuffer](https://docs.mcneel.com/rhino/8/help/en-us/commands/showzbuffer.htm) — viewport preview behavior.
- [RhinoScriptSyntax reference](https://developer.rhino3d.com/api/RhinoScriptSyntax/) and [RhinoCommon RhinoMath API](https://developer.rhino3d.com/api/rhinocommon/type/rhino.rhinomath/) — named views, camera utilities and unit conversion.
- [OpenEXR Technical Introduction](https://openexr.com/en/latest/TechnicalIntroduction.html) and [File Layout](https://openexr.com/en/latest/OpenEXRFileLayout.html) — FLOAT/HALF, channel lists, windows and scanline encoding.
- [OpenEXR Python Module](https://openexr.com/en/latest/python.html) — explicit separate-channel numerical decoding.

## 中文说明

本项目是一个个人技术工具，面向使用 Rhino 8 创建合成 RGB-D 数据集的研究人员与开发者。通过 Named Views 批量恢复相机、渲染 RGB、导出 EXR、记录相机元数据，并对输出文件进行结构验证。

**核心功能**：批量渲染、浮点深度通道检查、RGB 与深度图尺寸与编号配对、相机与单位元数据记录、自动续号、可选 NPY 数值转换和有效像素掩码。

**关键踩坑**：EXR 文件不必然包含深度；旧 Rhino Render 与 RhinoCycles 的通道支持不同；0–1 灰度预览不同于原始距离；相机到表面射线距离与光轴 Z 深度不同；分辨率一致不代表逐像素配准。2024 年 RhinoCycles 的距离通道修复详见上方 McNeel 官方开发者说明。务必以已知几何场景确认数据定义、尺度、背景值与配准。

桌面示例是独立虚拟数据，不是真实实验或 Rhino 实际渲染结果。仓库不包含任何个人或机构的真实研究数据，不代表任何机构。核心结构验证器和测试可独立运行；重构后的 Rhino 端需在实际 Rhino 8 环境进行冒烟测试。

## 한국어 소개

Rhino 8 기반 합성 RGB-D 데이터셋 생성 및 검증을 위한 개인 기술 프로젝트입니다. Named View 기반 일괄 렌더링, RGB 이미지와 EXR 깊이 채널 내보내기, 카메라 정보 저장, 파일 번호 자동 이어쓰기 및 데이터셋 구조 검증 기능을 제공합니다.

EXR 확장자만으로 깊이 데이터의 존재를 보장할 수 없습니다. 실제 거리와 Z-depth의 정의, 모델 단위, RGB–Depth 정합 및 시각화용 회색조 이미지를 구분해야 합니다. 관련 기술적 문제와 공식 문헌은 위에 정리했습니다.

본 저장소에는 실제 연구 데이터 및 비공개 연구 자료가 포함되지 않으며 특정 대학이나 연구실의 공식 프로젝트가 아닙니다. 현재 환경에서 Rhino 8 통합 실행 검증은 수행되지 않았으므로 실제 설치 환경에서 소규모 시험을 먼저 진행해야 합니다.
