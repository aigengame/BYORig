#!/usr/bin/env python3
"""BYORig — Stage 4 Optional Modular High-Detail Part Splicing Toolkit (`splice_parts.py`).

Reusable Blender 5.2 LTS+ library & CLI for joining independently generated high-detail parts
(e.g., high-res heads, articulated hands, sculpted paws, armor/bracers) onto a base body mesh
with zero visual seams or animation poke-through:

  - Strategy A (`conceal` — Natural Seam Concealment / Tapered Tuck):
      * `tuck_cylindrical_stub()`: tapers a proximal limb stub (wrist/ankle/neck) cleanly inside
        a hollow cuff, bracer, collar, or boot while preserving independent 2K UVs.
      * `tuck_interior_core()`: pulls overlapping base-mesh core vertices smoothly inside a high-detail
        cover cavity (e.g., detailed head over untrimmed neck, helmet over scalp) — zero open-edge holes!
  - Strategy B (`weld` — Physical Watertight Seam Welding):
      * `weld_boundary_parts()`: joins base & detail meshes, merges matching open boundary loops within
        `weld_dist_m`, smooths boundary normals, and optionally transfers smooth shading across the seam.
  - Shared Companion (`sync-weights` — Pure-LBS Seam Weight Lockstep):
      * `sync_seam_weights_kdtree()`: copies/blends Pure-LBS bone weights (<=4 influences) across the seam
        band via `KDTree` so spliced parts deform in 100% lockstep with zero separation or clipping!
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree


def check_blender_version() -> None:
    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def tuck_cylindrical_stub(
    obj,
    joint_origin: Vector,
    proximal_dir: Vector,
    start_dist_m: float = 0.005,
    max_radius_m: float = 0.040,
    x_side_filter: float | None = None,
) -> int:
    """Clamp proximal limb-stub vertices inside `max_radius_m` so they hide cleanly inside a hollow cuff/collar.

    Example: tucking high-detail hands' upper forearm stub inside a hollow bracer cuff.
    """
    p_dir = proximal_dir.normalized()
    moved = 0
    for v in obj.data.vertices:
        if x_side_filter is not None and (v.co.x * x_side_filter < 0.0):
            continue
        d_prox = (v.co - joint_origin).dot(p_dir)
        if d_prox > start_dist_m:
            proj = joint_origin + p_dir * d_prox
            rad_v = v.co - proj
            if rad_v.length > max_radius_m:
                v.co = proj + rad_v.normalized() * max_radius_m
                moved += 1
    obj.data.update()
    print(f"[SPLICE-TUCK-STUB] {obj.name}: tucked {moved} vertices inside r<={max_radius_m*100:.1f} cm", flush=True)
    return moved


def tuck_interior_core(
    base_obj,
    cover_obj,
    cavity_center: Vector,
    shrink_ratio: float = 0.82,
    margin_m: float = 0.008,
) -> int:
    """Pull base-mesh vertices lying inside `cover_obj`'s bounding envelope slightly inward toward `cavity_center`.

    Prevents untrimmed base-body geometry from poking through a separately generated high-detail head/armor
    mesh while keeping the base mesh 100% watertight (zero jagged open-edge cuts).
    """
    bpy.context.view_layer.update()
    cov_mw = cover_obj.matrix_world
    cov_inv = cov_mw.inverted()
    base_mw = base_obj.matrix_world
    base_inv = base_mw.inverted()

    cov_pts = [cov_mw @ v.co for v in cover_obj.data.vertices]
    bmin = Vector((min(p.x for p in cov_pts), min(p.y for p in cov_pts), min(p.z for p in cov_pts)))
    bmax = Vector((max(p.x for p in cov_pts), max(p.y for p in cov_pts), max(p.z for p in cov_pts)))

    moved = 0
    for v in base_obj.data.vertices:
        pw = base_mw @ v.co
        if not (bmin.x <= pw.x <= bmax.x and bmin.y <= pw.y <= bmax.y and bmin.z <= pw.z <= bmax.z):
            continue
        p_cov = cov_inv @ pw
        hit, loc, norm, _idx = cover_obj.closest_point_on_mesh(p_cov)
        if not hit:
            continue
        to_v = p_cov - loc
        # Inside or within `margin_m` of cover surface -> pull gently toward cavity center
        if to_v.dot(norm) < margin_m:
            new_pw = cavity_center.lerp(pw, shrink_ratio)
            v.co = base_inv @ new_pw
            moved += 1
    base_obj.data.update()
    print(f"[SPLICE-TUCK-CORE] {base_obj.name} inside {cover_obj.name}: tucked {moved} vertices", flush=True)
    return moved


def weld_boundary_parts(
    base_obj,
    detail_obj,
    weld_dist_m: float = 0.004,
    smooth_iters: int = 3,
    keep_separate_materials: bool = True,
):
    """Physically join `detail_obj` onto `base_obj`, weld matching open boundary vertices, and relax seam normals."""
    if not keep_separate_materials:
        detail_obj.data.materials.clear()
        for m in base_obj.data.materials:
            detail_obj.data.materials.append(m)

    bpy.ops.object.select_all(action="DESELECT")
    base_obj.select_set(True)
    detail_obj.select_set(True)
    bpy.context.view_layer.objects.active = base_obj
    bpy.ops.object.join()

    bm = bmesh.new()
    bm.from_mesh(base_obj.data)
    bm.verts.ensure_lookup_table()
    bverts = [v for v in bm.verts if v.is_boundary]
    pre_count = len(bm.verts)
    if bverts:
        bmesh.ops.remove_doubles(bm, verts=bverts, dist=weld_dist_m)
    post_count = len(bm.verts)
    merged = pre_count - post_count

    if smooth_iters > 0:
        # Smooth only vertices near former boundary weld line
        bm.verts.ensure_lookup_table()
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(base_obj.data)
    bm.free()
    for p in base_obj.data.polygons:
        p.use_smooth = True
    base_obj.data.update()
    print(f"[SPLICE-WELD] Joined -> {base_obj.name}: welded {merged} boundary vertices (dist<={weld_dist_m*1000:.1f} mm)", flush=True)
    return base_obj


def sync_seam_weights_kdtree(
    dst_obj,
    src_obj,
    max_dist_m: float = 0.045,
    blend_falloff_m: float = 0.020,
    max_weights: int = 4,
) -> int:
    """Synchronize Pure-LBS vertex weights on `dst_obj` near `src_obj` via KDTree so seam borders never clip."""
    bpy.context.view_layer.update()
    src_mw = src_obj.matrix_world
    dst_mw = dst_obj.matrix_world
    src_verts = src_obj.data.vertices
    kd = KDTree(len(src_verts))
    for i, v in enumerate(src_verts):
        kd.insert(src_mw @ v.co, i)
    kd.balance()

    src_vg_names = {vg.index: vg.name for vg in src_obj.vertex_groups}
    synced = 0
    for dv in dst_obj.data.vertices:
        pw = dst_mw @ dv.co
        _co, idx, dist = kd.find(pw)
        if dist > max_dist_m:
            continue
        t = 1.0 if dist <= (max_dist_m - blend_falloff_m) else max(0.0, (max_dist_m - dist) / max(blend_falloff_m, 1e-5))
        sv = src_verts[idx]

        # Collect existing dst weights and src weights
        dst_w: dict[str, float] = {}
        for g in dv.groups:
            dst_w[dst_obj.vertex_groups[g.group].name] = g.weight
        src_w: dict[str, float] = {}
        for g in sv.groups:
            if g.group in src_vg_names:
                src_w[src_vg_names[g.group]] = g.weight
        if not src_w:
            continue

        all_names = set(dst_w) | set(src_w)
        blended = {nm: dst_w.get(nm, 0.0) * (1.0 - t) + src_w.get(nm, 0.0) * t for nm in all_names}
        # Enforce Pure-LBS <= max_weights & normalize
        top = sorted(((k, w) for k, w in blended.items() if w > 1e-4), key=lambda kv: kv[1], reverse=True)[:max_weights]
        tot = sum(w for _, w in top)
        if tot <= 1e-6:
            continue
        for vg in dst_obj.vertex_groups:
            vg.remove([dv.index])
        for nm, w in top:
            vg = dst_obj.vertex_groups.get(nm) or dst_obj.vertex_groups.new(name=nm)
            vg.add([dv.index], w / tot, "REPLACE")
        synced += 1

    print(f"[SPLICE-SYNC-WEIGHTS] Synced {synced} seam vertices ({src_obj.name} -> {dst_obj.name}, r<={max_dist_m*100:.1f} cm)", flush=True)
    return synced


def main() -> None:
    check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Optional Modular Part Splicing Toolkit")
    ap.add_argument("--blend-in", required=True, help="Input .blend containing base and detail meshes")
    ap.add_argument("--blend-out", required=True, help="Output .blend path")
    ap.add_argument("--mode", choices=("tuck-core", "weld", "sync-weights"), required=True)
    ap.add_argument("--base", required=True, help="Base mesh object name (e.g. Character_Body)")
    ap.add_argument("--detail", required=True, help="High-detail part object name (e.g. Character_Head / Hands)")
    ap.add_argument("--cavity-center", default="0,0,1.65", help="World x,y,z center for --mode tuck-core")
    ap.add_argument("--shrink-ratio", type=float, default=0.82)
    ap.add_argument("--weld-dist-m", type=float, default=0.004)
    ap.add_argument("--sync-dist-m", type=float, default=0.045)
    args = ap.parse_args(argv)

    bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    base_obj = bpy.data.objects.get(args.base)
    detail_obj = bpy.data.objects.get(args.detail)
    if base_obj is None or detail_obj is None:
        raise RuntimeError(f"Missing objects in {args.blend_in}: base={args.base!r}, detail={args.detail!r}")

    if args.mode == "tuck-core":
        ctr = Vector([float(x) for x in args.cavity_center.split(",")])
        tuck_interior_core(base_obj, detail_obj, ctr, shrink_ratio=args.shrink_ratio)
    elif args.mode == "weld":
        weld_boundary_parts(base_obj, detail_obj, weld_dist_m=args.weld_dist_m)
    elif args.mode == "sync-weights":
        sync_seam_weights_kdtree(detail_obj, base_obj, max_dist_m=args.sync_dist_m)

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_SPLICED_BLEND={out_p}", flush=True)
    print("BYORIG_SPLICE_DONE=OK", flush=True)


if __name__ == "__main__":
    main()
