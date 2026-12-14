#!/usr/bin/env python3
"""BYORig — Stage 3 Gate-2 Local Blender 5.2 Visual & 3D Geometry Auditor.

Asset-agnostic: audits humanoids, garments, quadrupeds/creatures, weapons, and props.
Run via Blender 5.2 LTS+:
  blender -b --python scripts/local/audit_raw_glbs.py -- --manifest jobs.json --raw-dir raw/ --out-dir qc/
  blender -b --python scripts/local/audit_raw_glbs.py -- --glb prop.glb --asset-role prop --target-height 0.5 --out-dir qc/
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import contract_schemas as cs  # noqa: E402
import rig_contract as rc  # noqa: E402

# Gate-2 Blender EEVEE visual studio & geometry audit constants (asset-independent)
GATE2_RENDER_RES_X = 960  # Default Gate-2 preview render width (px)
GATE2_RENDER_RES_Y = 720  # Default Gate-2 preview render height (px)
GATE2_EEVEE_TAA_SAMPLES = 24  # EEVEE TAA render sample count
GATE2_BG_RGBA: tuple[float, float, float, float] = (0.38, 0.40, 0.43, 1.0)  # Neutral mid-gray cyclorama background
GATE2_BG_STRENGTH = 0.9  # World background emission strength
GATE2_CAM_LENS_MM = 50.0  # Portrait-equivalent orthographic-like lens focal length (mm)
GATE2_SUN_LIGHTS: tuple[tuple[str, tuple[float, float, float], tuple[float, float, float], float], ...] = (
    ("Key", (2.5, -3.2, 2.8), (55.0, 0.0, 38.0), 3.2),
    ("Fill", (-2.8, -2.5, 2.0), (65.0, 0.0, -45.0), 1.8),
    ("Back", (0.0, 3.2, 2.4), (60.0, 0.0, 180.0), 2.2),
)
NORM_DIM_EPS_M = 1e-4  # Floor denominator (m) avoiding division by zero during metric scaling
METERS_TO_CM = 100.0  # Metric unit conversion (m -> cm)
PERCENT_SCALE = 100.0  # Dimensionless ratio-to-percentage multiplier (%)
BODY_TORSO_Z_MIN_RATIO = 0.40  # Lower torso height fraction for L/R symmetry median
BODY_TORSO_Z_MAX_RATIO = 0.75  # Upper torso height fraction for L/R symmetry median
BODY_MIN_TORSO_VERTS = 50  # Minimum torso vertex samples for symmetry median
BODY_ARMPIT_HEIGHT_FRACS: tuple[float, ...] = (0.62, 0.65, 0.68, 0.71, 0.74)  # Armpit clearance probe heights
BODY_ARMPIT_BAND_HALF_M = 0.015  # Vertical half-thickness (m) of armpit slice band
BODY_ARMPIT_MIN_BAND_VERTS = 100  # Minimum vertices in armpit slice band
BODY_ARMPIT_MIN_GAP_M = 0.02  # Minimum horizontal gap (m) counted as an armpit separation
BODY_CAM_DIST_RATIO = 1.75  # Camera distance multiplier relative to body target height
BODY_CAM_MIN_DIST_M = 1.5  # Minimum body preview camera distance (m)
BODY_CAM_CENTER_Z_RATIO = 0.52  # Look-at height fraction of body target height
BODY_CAM_34_X_RATIO = 0.68  # 3/4 view lateral offset ratio of camera distance
BODY_CAM_34_Y_RATIO = 0.75  # 3/4 view depth offset ratio of camera distance
BODY_CAM_34_Z_LIFT_RATIO = 0.12  # 3/4 view vertical lift ratio of body target height
PROP_CAM_DIST_RATIO = 2.2  # Camera distance multiplier relative to prop max extent
PROP_CAM_MIN_DIST_M = 0.35  # Minimum prop preview camera distance (m)
PROP_CAM_34_X_RATIO = 0.55  # Prop 3/4 view lateral offset ratio of camera distance
PROP_CAM_34_Z_LIFT_RATIO = 0.20  # Prop 3/4 view vertical lift ratio of camera distance
PROP_CAM_SIDE_DIST_RATIO = 1.05  # Prop side view distance multiplier


def clear_scene(res_x: int = GATE2_RENDER_RES_X, res_y: int = GATE2_RENDER_RES_Y) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = GATE2_EEVEE_TAA_SAMPLES
    world = bpy.data.worlds.new("Gate2World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = GATE2_BG_RGBA
        bg.inputs[1].default_value = GATE2_BG_STRENGTH

    for nm, loc, rot_deg, en in GATE2_SUN_LIGHTS:
        ld = bpy.data.lights.new(nm, type="SUN")
        ld.energy = en
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)


def import_and_normalize(glb_path: str, target_size: float, normalize_by: str = "z") -> tuple[np.ndarray, int]:
    clean_target = cs.validate_finite_float(target_size, "target_size", positive=True)
    bpy.ops.import_scene.gltf(filepath=glb_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh objects in {glb_path}")
    bpy.context.view_layer.update()

    pts = []
    for o in meshes:
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    arr = np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float32)
    bmin, bmax = arr.min(axis=0), arr.max(axis=0)
    ext = bmax - bmin
    ref_dim = float(ext.max()) if normalize_by == "max" else float(ext[2])
    scale = clean_target / max(ref_dim, NORM_DIM_EPS_M)
    cx, cy, z0 = float(0.5 * (bmin[0] + bmax[0])), float(0.5 * (bmin[1] + bmax[1])), float(bmin[2])

    root = bpy.data.objects.new("NormRoot", None)
    bpy.context.collection.objects.link(root)
    for o in list(bpy.context.scene.objects):
        if o != root and o.parent is None and o.type in ("MESH", "EMPTY", "ARMATURE"):
            o.parent = root
    root.scale = (scale, scale, scale)
    root.location = (-cx * scale, -cy * scale, -z0 * scale)
    bpy.context.view_layer.update()

    pts_n = []
    total_tris = 0
    for o in meshes:
        mw = o.matrix_world
        total_tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
        for v in o.data.vertices:
            pts_n.append(mw @ v.co)
    arr_n = np.array([[p.x, p.y, p.z] for p in pts_n], dtype=np.float32)
    return arr_n, total_tris


def render_views(cam_specs: list[tuple[str, tuple, tuple]], out_dir: Path, out_prefix: str) -> list[str]:
    scene = bpy.context.scene
    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = GATE2_CAM_LENS_MM
    cam_o = bpy.data.objects.new("Cam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered = []
    for tag, pos, tgt in cam_specs:
        cam_o.location = Vector(pos)
        cam_o.rotation_euler = (Vector(tgt) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        fp = str(out_dir / f"{out_prefix}_{tag}.png")
        scene.render.filepath = fp
        bpy.ops.render.render(write_still=True)
        rendered.append(fp)
    return rendered


def audit_single_asset(
    glb_path: Path,
    name: str,
    asset_role: str,
    target_h: float,
    out_dir: Path,
    render: bool = True,
) -> dict:
    clear_scene()
    if not glb_path.exists():
        raise FileNotFoundError(f"Missing raw GLB: {glb_path}")
    is_body = asset_role == "body"
    norm_mode = "max" if asset_role in ("prop", "creature") else "z"
    arr, tris = import_and_normalize(str(glb_path), target_size=target_h, normalize_by=norm_mode)
    bmin, bmax = arr.min(axis=0), arr.max(axis=0)
    ext = bmax - bmin
    info: dict = {
        "file": str(glb_path),
        "asset_role": asset_role,
        "tris": tris,
        "extents_m": [round(float(x), 3) for x in ext],
    }

    if is_body:
        lr_ax = 0 if ext[0] >= ext[1] else 1
        torso = arr[
            (arr[:, 2] >= target_h * BODY_TORSO_Z_MIN_RATIO)
            & (arr[:, 2] <= target_h * BODY_TORSO_Z_MAX_RATIO)
        ]
        x_mid = float(np.median(torso[:, lr_ax])) if len(torso) > BODY_MIN_TORSO_VERTS else float(np.median(arr[:, lr_ax]))
        l_ext = float(bmax[lr_ax] - x_mid)
        r_ext = float(x_mid - bmin[lr_ax])
        sym_err = abs(l_ext - r_ext) / max(l_ext, r_ext, NORM_DIM_EPS_M) * PERCENT_SCALE
        gaps = []
        for frac in BODY_ARMPIT_HEIGHT_FRACS:
            zm = round(target_h * frac, 2)
            band = arr[np.abs(arr[:, 2] - zm) < BODY_ARMPIT_BAND_HALF_M]
            if len(band) > BODY_ARMPIT_MIN_BAND_VERTS:
                xs = np.sort(band[:, lr_ax])
                d = np.diff(xs)
                big = sorted([float(v) * METERS_TO_CM for v in d if v > BODY_ARMPIT_MIN_GAP_M], reverse=True)
                gaps.append({"z_m": zm, "gaps_cm": [round(x, 2) for x in big[:2]]})
        info["lr_axis"] = "X" if lr_ax == 0 else "Y"
        info["sym_err_pct"] = round(sym_err, 2)
        info["armpit_gaps"] = gaps
        if render:
            dist = max(target_h * BODY_CAM_DIST_RATIO, BODY_CAM_MIN_DIST_M)
            cz = target_h * BODY_CAM_CENTER_Z_RATIO
            if lr_ax == 0:
                specs = [
                    ("front", (0, -dist, cz), (0, 0, cz)),
                    ("back", (0, +dist, cz), (0, 0, cz)),
                    ("side", (+dist, 0, cz), (0, 0, cz)),
                    (
                        "34",
                        (-dist * BODY_CAM_34_X_RATIO, -dist * BODY_CAM_34_Y_RATIO, cz + target_h * BODY_CAM_34_Z_LIFT_RATIO),
                        (0, 0, cz),
                    ),
                ]
            else:
                specs = [
                    ("front", (+dist, 0, cz), (0, 0, cz)),
                    ("back", (-dist, 0, cz), (0, 0, cz)),
                    ("side", (0, -dist, cz), (0, 0, cz)),
                    (
                        "34",
                        (+dist * BODY_CAM_34_X_RATIO, -dist * BODY_CAM_34_Y_RATIO, cz + target_h * BODY_CAM_34_Z_LIFT_RATIO),
                        (0, 0, cz),
                    ),
                ]
            info["renders"] = render_views(specs, out_dir, f"gate2_{name}")
    else:
        if render:
            d = max(float(ext.max()) * PROP_CAM_DIST_RATIO, PROP_CAM_MIN_DIST_M)
            cz = float(0.5 * (bmin[2] + bmax[2]))
            specs = [
                ("front34", (-d * PROP_CAM_34_X_RATIO, -d, cz + d * PROP_CAM_34_Z_LIFT_RATIO), (0, 0, cz)),
                ("back34", (+d * PROP_CAM_34_X_RATIO, +d, cz + d * PROP_CAM_34_Z_LIFT_RATIO), (0, 0, cz)),
                ("side", (+d * PROP_CAM_SIDE_DIST_RATIO, 0.0, cz), (0, 0, cz)),
            ]
            info["renders"] = render_views(specs, out_dir, f"gate2_{name}")

    print(f"[GATE2:{name}] role={asset_role} tris={tris} ext={info['extents_m']}", flush=True)
    return info


def main() -> None:
    rc.check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Gate-2 Blender 5.2 Raw GLB Auditor")
    ap.add_argument("--manifest", default="", help="JSON AssetManifest describing assets in --raw-dir")
    ap.add_argument("--raw-dir", default="", help="Directory containing raw .glb files (required with --manifest)")
    ap.add_argument("--glb", default="", help="Single raw .glb path (alternative to --manifest)")
    ap.add_argument("--name", default="asset", help="Asset tag when using --glb")
    ap.add_argument("--asset-role", choices=rc.VALID_ASSET_ROLES, default="prop")
    ap.add_argument(
        "--target-height",
        type=float,
        default=None,
        help="Required in --glb mode (mutually exclusive with --manifest): normalized Z-height (body/garment) or max extent (prop/creature) in meters",
    )
    ap.add_argument("--job-filter", default="", help="Optional comma-separated job names to audit from --manifest")
    ap.add_argument("--out-dir", required=True, help="Output directory for renders and gate2_blender_audit.json")
    ap.add_argument("--no-render", action="store_true", help="Skip EEVEE renders and compute geometry metrics only")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {}

    if args.manifest and args.glb:
        ap.error("--manifest and --glb are mutually exclusive; provide only one")

    if args.manifest:
        if not args.raw_dir:
            ap.error("--raw-dir is required when using --manifest")
        if args.target_height is not None:
            ap.error("--target-height cannot be combined with --manifest; set target_height_m per AssetManifest job")
        raw_dir = Path(args.raw_dir)
        data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        raw_jobs = data["jobs"] if isinstance(data, dict) and "jobs" in data else data
        if not isinstance(raw_jobs, list):
            raise ValueError(
                f"AssetManifest {args.manifest} must be a JSON list of jobs or an object with a 'jobs' list."
            )
        jobs = [cs.AssetManifestJob.from_dict(raw_job, source=str(args.manifest)) for raw_job in raw_jobs]
        if args.job_filter:
            allow = {s.strip() for s in args.job_filter.split(",") if s.strip()}
            jobs = [j for j in jobs if j.name in allow]
            if not jobs:
                raise ValueError(f"No job in {args.manifest} matched --job-filter={args.job_filter!r}")
        for job in jobs:
            glb_p = raw_dir / f"{job.name}.glb"
            report[job.name] = audit_single_asset(
                glb_p,
                name=job.name,
                asset_role=job.asset_role,
                target_h=job.target_height_m,
                out_dir=out_dir,
                render=not args.no_render,
            )
    elif args.glb:
        if args.target_height is None:
            ap.error("--target-height is required when using --glb (zero hardcoded height fallback)")
        target_h = cs.validate_finite_float(args.target_height, "--target-height", positive=True)
        report[args.name] = audit_single_asset(
            Path(args.glb),
            name=args.name,
            asset_role=args.asset_role,
            target_h=target_h,
            out_dir=out_dir,
            render=not args.no_render,
        )
    else:
        ap.error("Provide either --manifest (+ --raw-dir) or --glb")

    out_json = out_dir / "gate2_blender_audit.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"GATE2_REPORT={out_json}", flush=True)
    print("GATE2_BLENDER_AUDIT=OK", flush=True)


if __name__ == "__main__":
    main()
