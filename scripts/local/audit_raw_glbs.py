#!/usr/bin/env python3
"""BYORig — Stage 3 Gate-2 Local Blender 5.2 Visual & 3D Geometry Auditor.

Asset-agnostic: audits humanoids, garments, quadrupeds/creatures, weapons, and props.
Run via Blender 5.2 LTS+:
  blender -b --python scripts/local/audit_raw_glbs.py -- --manifest jobs.json --raw-dir raw/ --out-dir qc/
  blender -b --python scripts/local/audit_raw_glbs.py -- --glb prop.glb --asset-type prop --target-height 0.5 --out-dir qc/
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


def check_blender_version() -> None:
    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def clear_scene(res_x: int = 960, res_y: int = 720) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 24
    world = bpy.data.worlds.new("Gate2World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.38, 0.40, 0.43, 1.0)
        bg.inputs[1].default_value = 0.9

    for nm, loc, rot, en in [
        ("Key", (2.5, -3.2, 2.8), (math.radians(55), 0, math.radians(38)), 3.2),
        ("Fill", (-2.8, -2.5, 2.0), (math.radians(65), 0, math.radians(-45)), 1.8),
        ("Back", (0.0, 3.2, 2.4), (math.radians(60), 0, math.radians(180)), 2.2),
    ]:
        ld = bpy.data.lights.new(nm, type="SUN")
        ld.energy = en
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = rot


def import_and_normalize(glb_path: str, target_size: float = 1.80, normalize_by: str = "z") -> tuple[np.ndarray, int]:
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
    scale = target_size / max(ref_dim, 1e-4)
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
    cam_d.lens = 50.0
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
    asset_type: str,
    target_h: float,
    out_dir: Path,
    render: bool = True,
) -> dict:
    clear_scene()
    if not glb_path.exists():
        raise FileNotFoundError(f"Missing raw GLB: {glb_path}")
    is_humanoid = asset_type in ("humanoid_body", "humanoid")
    norm_mode = "max" if asset_type in ("prop", "creature", "quadruped") else "z"
    arr, tris = import_and_normalize(str(glb_path), target_size=target_h, normalize_by=norm_mode)
    bmin, bmax = arr.min(axis=0), arr.max(axis=0)
    ext = bmax - bmin
    info: dict = {
        "file": str(glb_path),
        "asset_type": asset_type,
        "tris": tris,
        "extents_m": [round(float(x), 3) for x in ext],
    }

    if is_humanoid:
        lr_ax = 0 if ext[0] >= ext[1] else 1
        torso = arr[(arr[:, 2] >= target_h * 0.40) & (arr[:, 2] <= target_h * 0.75)]
        x_mid = float(np.median(torso[:, lr_ax])) if len(torso) > 50 else float(np.median(arr[:, lr_ax]))
        l_ext = float(bmax[lr_ax] - x_mid)
        r_ext = float(x_mid - bmin[lr_ax])
        sym_err = abs(l_ext - r_ext) / max(l_ext, r_ext, 1e-4) * 100.0
        gaps = []
        for frac in (0.62, 0.65, 0.68, 0.71, 0.74):
            zm = round(target_h * frac, 2)
            band = arr[np.abs(arr[:, 2] - zm) < 0.015]
            if len(band) > 100:
                xs = np.sort(band[:, lr_ax])
                d = np.diff(xs)
                big = sorted([float(v) * 100.0 for v in d if v > 0.02], reverse=True)
                gaps.append({"z_m": zm, "gaps_cm": [round(x, 2) for x in big[:2]]})
        info["lr_axis"] = "X" if lr_ax == 0 else "Y"
        info["sym_err_pct"] = round(sym_err, 2)
        info["armpit_gaps"] = gaps
        if render:
            dist = max(target_h * 1.75, 1.5)
            cz = target_h * 0.52
            if lr_ax == 0:
                specs = [
                    ("front", (0, -dist, cz), (0, 0, cz)),
                    ("back", (0, +dist, cz), (0, 0, cz)),
                    ("side", (+dist, 0, cz), (0, 0, cz)),
                    ("34", (-dist * 0.68, -dist * 0.75, cz + target_h * 0.12), (0, 0, cz)),
                ]
            else:
                specs = [
                    ("front", (+dist, 0, cz), (0, 0, cz)),
                    ("back", (-dist, 0, cz), (0, 0, cz)),
                    ("side", (0, -dist, cz), (0, 0, cz)),
                    ("34", (+dist * 0.68, -dist * 0.75, cz + target_h * 0.12), (0, 0, cz)),
                ]
            info["renders"] = render_views(specs, out_dir, f"gate2_{name}")
    else:
        if render:
            d = max(float(ext.max()) * 2.2, 0.35)
            cz = float(0.5 * (bmin[2] + bmax[2]))
            specs = [
                ("front34", (-d * 0.55, -d, cz + d * 0.20), (0, 0, cz)),
                ("back34", (+d * 0.55, +d, cz + d * 0.20), (0, 0, cz)),
                ("side", (+d * 1.05, 0.0, cz), (0, 0, cz)),
            ]
            info["renders"] = render_views(specs, out_dir, f"gate2_{name}")

    print(f"[GATE2:{name}] type={asset_type} tris={tris} ext={info['extents_m']}", flush=True)
    return info


def main() -> None:
    check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Gate-2 Blender 5.2 Raw GLB Auditor")
    ap.add_argument("--manifest", default="", help="JSON manifest describing assets in --raw-dir")
    ap.add_argument("--raw-dir", default="", help="Directory containing raw .glb files (required with --manifest)")
    ap.add_argument("--glb", default="", help="Single raw .glb path (alternative to --manifest)")
    ap.add_argument("--name", default="asset", help="Asset tag when using --glb")
    ap.add_argument("--asset-type", choices=("humanoid_body", "humanoid", "garment", "creature", "quadruped", "prop"), default="prop")
    ap.add_argument("--target-height", type=float, default=1.0, help="Normalized Z-height (humanoid/garment) or max extent (prop/creature) in meters")
    ap.add_argument("--job-filter", default="", help="Optional comma-separated job names to audit from --manifest")
    ap.add_argument("--out-dir", required=True, help="Output directory for renders and gate2_blender_audit.json")
    ap.add_argument("--no-render", action="store_true", help="Skip EEVEE renders and compute geometry metrics only")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {}

    if args.manifest:
        if not args.raw_dir:
            ap.error("--raw-dir is required when using --manifest")
        raw_dir = Path(args.raw_dir)
        data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        jobs = data["jobs"] if isinstance(data, dict) else data
        if args.job_filter:
            allow = {s.strip() for s in args.job_filter.split(",") if s.strip()}
            jobs = [j for j in jobs if j["name"] in allow]
            if not jobs:
                raise ValueError(f"No job in {args.manifest} matched --job-filter={args.job_filter!r}")
        for job in jobs:
            nm = job["name"]
            glb_p = raw_dir / f"{nm}.glb"
            report[nm] = audit_single_asset(
                glb_p,
                name=nm,
                asset_type=job.get("asset_type", "prop"),
                target_h=float(job.get("target_height_m", 1.0)),
                out_dir=out_dir,
                render=not args.no_render,
            )
    elif args.glb:
        report[args.name] = audit_single_asset(
            Path(args.glb),
            name=args.name,
            asset_type=args.asset_type,
            target_h=args.target_height,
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
