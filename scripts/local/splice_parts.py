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

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import rig_contract as rc  # noqa: E402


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
    bpy.context.view_layer.update()
    mw = obj.matrix_world
    mw_inv = mw.inverted()
    p_dir = proximal_dir.normalized()
    moved = 0
    for v in obj.data.vertices:
        pw = mw @ v.co
        if x_side_filter is not None and (pw.x * x_side_filter < 0.0):
            continue
        d_prox = (pw - joint_origin).dot(p_dir)
        if d_prox > start_dist_m:
            proj = joint_origin + p_dir * d_prox
            rad_v = pw - proj
            if rad_v.length > max_radius_m:
                v.co = mw_inv @ (proj + rad_v.normalized() * max_radius_m)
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
    weld_vgroup: str = "",
):
    """Physically join `detail_obj` onto `base_obj`, weld matching open boundary vertices, and relax seam normals.

    When `weld_vgroup` is provided, restricts boundary welding to vertices belonging to that vertex group
    (weight > 0.1) so unrelated open boundaries (e.g. cuffs, eyelids, mouth) are never accidentally welded.
    """
    if weld_vgroup:
        if weld_vgroup not in base_obj.vertex_groups:
            raise ValueError(f"weld_vgroup={weld_vgroup!r} not found on base mesh {base_obj.name!r}")
        if weld_vgroup not in detail_obj.vertex_groups:
            raise ValueError(f"weld_vgroup={weld_vgroup!r} not found on detail mesh {detail_obj.name!r}")

    if not keep_separate_materials:
        detail_obj.data.materials.clear()
        for m in base_obj.data.materials:
            detail_obj.data.materials.append(m)

    bpy.ops.object.select_all(action="DESELECT")
    base_obj.select_set(True)
    detail_obj.select_set(True)
    bpy.context.view_layer.objects.active = base_obj
    bpy.ops.object.join()

    vg_idx = base_obj.vertex_groups[weld_vgroup].index if weld_vgroup else -1

    bm = bmesh.new()
    bm.from_mesh(base_obj.data)
    bm.verts.ensure_lookup_table()
    if vg_idx >= 0:
        deform_lay = bm.verts.layers.deform.active
        bverts = [
            v for v in bm.verts
            if v.is_boundary and deform_lay is not None and v[deform_lay].get(vg_idx, 0.0) > 0.1
        ]
    else:
        bverts = [v for v in bm.verts if v.is_boundary]
    bvert_coords = [v.co.copy() for v in bverts]
    pre_count = len(bm.verts)
    if bverts:
        bmesh.ops.remove_doubles(bm, verts=bverts, dist=weld_dist_m)
    post_count = len(bm.verts)
    merged = pre_count - post_count

    if smooth_iters > 0:
        bm.verts.ensure_lookup_table()
        if bvert_coords and merged > 0:
            seam_kd = KDTree(len(bvert_coords))
            for i, co in enumerate(bvert_coords):
                seam_kd.insert(co, i)
            seam_kd.balance()
            seam_verts = [v for v in bm.verts if (not v.is_boundary) and seam_kd.find(v.co)[2] <= weld_dist_m * 2.5]
            for _ in range(smooth_iters):
                if seam_verts:
                    bmesh.ops.smooth_vert(bm, verts=seam_verts, factor=0.35, use_axis_x=True, use_axis_y=True, use_axis_z=True)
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
    if len(src_verts) == 0:
        return 0
    kd = KDTree(len(src_verts))
    for i, v in enumerate(src_verts):
        kd.insert(src_mw @ v.co, i)
    kd.balance()

    src_arm = next((m.object for m in src_obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
    deform_names = {b.name for b in src_arm.data.bones if b.use_deform} if src_arm is not None else None
    src_vg_names = {
        vg.index: vg.name
        for vg in src_obj.vertex_groups
        if deform_names is None or vg.name in deform_names
    }
    synced = 0
    for dv in dst_obj.data.vertices:
        pw = dst_mw @ dv.co
        _co, idx, dist = kd.find(pw)
        if dist > max_dist_m:
            continue
        t = 1.0 if dist <= (max_dist_m - blend_falloff_m) else max(0.0, (max_dist_m - dist) / max(blend_falloff_m, 1e-5))
        sv = src_verts[idx]

        # Collect existing dst deform weights and src deform weights
        dst_w: dict[str, float] = {}
        existing_deform_vgs = []
        for g in dv.groups:
            vg_obj = dst_obj.vertex_groups[g.group]
            if deform_names is None or vg_obj.name in deform_names:
                dst_w[vg_obj.name] = g.weight
                existing_deform_vgs.append(vg_obj)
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
        for vg in existing_deform_vgs:
            vg.remove([dv.index])
        for nm, w in top:
            vg = dst_obj.vertex_groups.get(nm) or dst_obj.vertex_groups.new(name=nm)
            vg.add([dv.index], w / tot, "REPLACE")
        synced += 1

    print(f"[SPLICE-SYNC-WEIGHTS] Synced {synced} seam vertices ({src_obj.name} -> {dst_obj.name}, r<={max_dist_m*100:.1f} cm)", flush=True)
    return synced


def main() -> None:
    rc.check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Optional Modular Part Splicing Toolkit")
    ap.add_argument("--blend-in", required=True, help="Input .blend containing base mesh (and optionally detail mesh)")
    ap.add_argument("--detail-blend", default="", help="Optional separate .blend containing --detail mesh to append before splicing")
    ap.add_argument("--blend-out", required=True, help="Output .blend path")
    ap.add_argument("--mode", choices=("tuck-core", "tuck-stub", "weld", "sync-weights"), required=True)
    ap.add_argument("--base", required=True, help="Base mesh object name (e.g. Character_Body)")
    ap.add_argument("--detail", default="", help="High-detail part object name (required for tuck-core/weld/sync-weights)")
    ap.add_argument("--cavity-center", default="", help="World x,y,z center for --mode tuck-core (required for tuck-core)")
    ap.add_argument("--joint-origin", default="0,0,0", help="World x,y,z joint origin for --mode tuck-stub")
    ap.add_argument("--proximal-dir", default="0,0,1", help="World x,y,z proximal axis direction for --mode tuck-stub")
    ap.add_argument("--start-dist-m", type=float, default=0.005, help="Axial start distance in meters for --mode tuck-stub")
    ap.add_argument("--max-radius-m", type=float, default=0.040, help="Max stub radius in meters for --mode tuck-stub")
    ap.add_argument(
        "--x-side-filter",
        choices=("any", "L", "R"),
        default="any",
        help="Optional X-halfspace filter for --mode tuck-stub: 'L' (+X only), 'R' (-X only), or 'any' (default)",
    )
    ap.add_argument("--shrink-ratio", type=float, default=0.82)
    ap.add_argument("--margin-m", type=float, default=0.008, help="Surface margin in meters for --mode tuck-core")
    ap.add_argument("--weld-dist-m", type=float, default=0.004)
    ap.add_argument("--weld-vgroup", default="", help="Optional vertex group name scoping boundary vertices eligible for --mode weld")
    ap.add_argument("--smooth-iters", type=int, default=3, help="Seam smoothing iterations for --mode weld")
    ap.add_argument("--merge-materials", action="store_true", help="Replace detail materials with base materials on --mode weld")
    ap.add_argument("--sync-dist-m", type=float, default=0.045)
    ap.add_argument("--blend-falloff-m", type=float, default=0.020, help="Falloff distance in meters for --mode sync-weights")
    ap.add_argument("--max-weights", type=int, default=4, help="Max Pure-LBS bone influences per vertex for --mode sync-weights")
    args = ap.parse_args(argv)

    def _parse_vec3(raw: str, flag: str) -> Vector:
        parts = [float(x) for x in raw.split(",")]
        if len(parts) != 3:
            raise ValueError(f"{flag} requires 3 comma-separated floats, got {raw!r}")
        return Vector(parts)

    bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    appended_detail = None
    if args.detail_blend:
        if not args.detail:
            ap.error("--detail-blend requires --detail <object_name>")
        detail_p = Path(args.detail_blend)
        if not detail_p.exists():
            raise FileNotFoundError(f"--detail-blend file not found: {detail_p}")
        with bpy.data.libraries.load(str(detail_p), link=False) as (df, dt):
            if args.detail not in df.objects:
                raise RuntimeError(f"Missing detail object {args.detail!r} in {detail_p} (available: {df.objects})")
            dt.objects = [args.detail]
        if not dt.objects or dt.objects[0] is None:
            raise RuntimeError(f"Failed to append detail object {args.detail!r} from {detail_p}")
        appended_detail = dt.objects[0]
        if appended_detail.type != "MESH":
            raise RuntimeError(
                f"Appended detail object {args.detail!r} from {detail_p} is {appended_detail.type!r}, expected 'MESH'"
            )
        if appended_detail.name not in bpy.context.scene.collection.objects:
            bpy.context.scene.collection.objects.link(appended_detail)
    base_obj = bpy.data.objects.get(args.base)
    if base_obj is None:
        raise RuntimeError(f"Missing base object {args.base!r} in {args.blend_in}")

    resolved_detail = appended_detail if appended_detail is not None else (bpy.data.objects.get(args.detail) if args.detail else None)
    if args.mode == "tuck-stub":
        target_obj = resolved_detail if args.detail else base_obj
        if target_obj is None:
            raise RuntimeError(f"Missing detail object {args.detail!r} in {args.blend_in}")
        side_filter = {"any": None, "L": 1.0, "R": -1.0}[args.x_side_filter]
        tuck_cylindrical_stub(
            target_obj,
            joint_origin=_parse_vec3(args.joint_origin, "--joint-origin"),
            proximal_dir=_parse_vec3(args.proximal_dir, "--proximal-dir"),
            start_dist_m=args.start_dist_m,
            max_radius_m=args.max_radius_m,
            x_side_filter=side_filter,
        )
    else:
        detail_obj = resolved_detail
        if detail_obj is None:
            raise RuntimeError(f"Missing detail object {args.detail!r} in {args.blend_in}")
        if args.mode == "tuck-core":
            if not args.cavity_center.strip():
                ap.error("--cavity-center x,y,z is required for --mode tuck-core")
            tuck_interior_core(
                base_obj,
                detail_obj,
                _parse_vec3(args.cavity_center, "--cavity-center"),
                shrink_ratio=args.shrink_ratio,
                margin_m=args.margin_m,
            )
        elif args.mode == "weld":
            weld_boundary_parts(
                base_obj,
                detail_obj,
                weld_dist_m=args.weld_dist_m,
                smooth_iters=args.smooth_iters,
                keep_separate_materials=not args.merge_materials,
                weld_vgroup=args.weld_vgroup,
            )
        elif args.mode == "sync-weights":
            sync_seam_weights_kdtree(
                detail_obj,
                base_obj,
                max_dist_m=args.sync_dist_m,
                blend_falloff_m=args.blend_falloff_m,
                max_weights=args.max_weights,
            )

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_SPLICED_BLEND={out_p}", flush=True)
    print("BYORIG_SPLICE_DONE=OK", flush=True)


if __name__ == "__main__":
    main()
