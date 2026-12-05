#!/usr/bin/env python3
"""BYORig — Stage 4 Optional Garment Shrinkwrap & Anti-Poke-Through Fitting CLI (`fit_garment.py`).

Wraps `retopo_bake_core` & `splice_parts` into a standalone Blender 5.2 LTS+ CLI for dressing
garments, sashes, bracers, or armor over a body mesh (or projecting low-poly cloth cages onto high-poly scans):
  - `--mode surface`: Projects cage directly onto a high-poly scan (`ON_SURFACE` two-pass shrinkwrap)
  - `--mode outside-clearance`: Pushes penetrating cloth vertices cleanly outside an inner body mesh (`OUTSIDE_SURFACE`)
  - Optional `--sync-weights`: Synchronizes Pure-LBS seam/surface weights from body -> garment via KDTree!
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import retopo_bake_core as rb  # noqa: E402
import splice_parts as sp  # noqa: E402


def main() -> None:
    rb.check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Garment Shrinkwrap & Clearance Fitting CLI")
    ap.add_argument("--blend-in", required=True, help="Input .blend containing garment and target body/high-poly meshes")
    ap.add_argument("--blend-out", required=True, help="Output .blend path")
    ap.add_argument("--garment", required=True, help="Garment/armor mesh object name to fit")
    ap.add_argument("--target", required=True, help="Target body (for outside-clearance) or high-poly scan (for surface)")
    ap.add_argument("--mode", choices=("outside-clearance", "surface"), default="outside-clearance")
    ap.add_argument("--offset-m", type=float, default=0.005, help="Surface offset / body clearance in meters (default: 0.005)")
    ap.add_argument("--smooth-iters", type=int, default=2, help="Intermediate Laplacian smooth iterations (default: 2)")
    ap.add_argument("--vgroup", default="", help="Optional vertex group restricting shrinkwrap deformation")
    ap.add_argument("--no-smooth-boundaries", action="store_true", help="Disable open-boundary loop smoothing")
    ap.add_argument("--sync-weights", action="store_true", help="Also transfer Pure-LBS weights from --target -> --garment via KDTree")
    ap.add_argument("--sync-dist-m", type=float, default=0.50, help="Max KDTree weight sync distance in meters (default: 0.50 for full garments)")
    args = ap.parse_args(argv)

    bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    garment = bpy.data.objects.get(args.garment)
    target = bpy.data.objects.get(args.target)
    if garment is None or target is None:
        raise RuntimeError(f"Missing objects in {args.blend_in}: garment={args.garment!r}, target={args.target!r}")

    if args.mode == "outside-clearance":
        rb.fit_garment_over_body(
            garment,
            target,
            clearance_m=args.offset_m,
            smooth_iters=args.smooth_iters,
            vgroup=args.vgroup or None,
            smooth_boundaries=not args.no_smooth_boundaries,
        )
    else:
        rb.shrinkwrap_clean(
            garment,
            target,
            offset=args.offset_m,
            smooth_iters=args.smooth_iters,
            second_pass=True,
            vgroup=args.vgroup or None,
        )
        if not args.no_smooth_boundaries:
            rb.smooth_boundary_loops(garment, iters=4, factor=0.40)

    if args.sync_weights:
        sp.sync_seam_weights_kdtree(garment, target, max_dist_m=args.sync_dist_m)
        src_arm = next((m.object for m in target.modifiers if m.type == "ARMATURE" and m.object is not None), None)
        if src_arm is not None and not any(m.type == "ARMATURE" and m.object == src_arm for m in garment.modifiers):
            am = garment.modifiers.new("Armature", "ARMATURE")
            am.object = src_arm
            am.use_deform_preserve_volume = False

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_FITTED_BLEND={out_p}", flush=True)
    print("BYORIG_GARMENT_FIT=OK", flush=True)


if __name__ == "__main__":
    main()
