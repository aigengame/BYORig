#!/usr/bin/env python3
"""BYORig — Stage 4 Asset-Agnostic Retopology, UV & Cycles EMIT PBR Baking Primitives.

Reusable Blender 5.2 LTS+ library & standalone single-part PBR baking CLI consumed by
character, creature, garment, weapon, and prop pipelines. Zero hardcoded project paths.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import unwrap_uv as uv_mod  # noqa: E402


def check_blender_version() -> None:
    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def load_raw_glb_normalized(
    glb_path: str | Path,
    name: str,
    target_h: float,
    center_xy: bool = True,
    z_min_target: float = 0.0,
    normalize_by: str = "z",
):
    """Import a raw `.glb`, join meshes, apply transforms, and normalize Z-height (or max extent) to `target_h`."""
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    meshes = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No meshes found in {glb_path}")
    bpy.ops.object.select_all(action="DESELECT")
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    mw = obj.matrix_world.copy()
    obj.parent = None
    obj.matrix_world = mw
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in list(bpy.data.objects):
        if o.type == "EMPTY" and len(o.children) == 0:
            bpy.data.objects.remove(o, do_unlink=True)

    pts = np.array([v.co for v in obj.data.vertices], dtype=np.float32)
    bmin, bmax = pts.min(axis=0), pts.max(axis=0)
    ext = bmax - bmin
    ref_dim = float(ext.max()) if normalize_by == "max" else float(ext[2])
    sc = target_h / max(ref_dim, 1e-4)
    cx = float(0.5 * (bmin[0] + bmax[0])) if center_xy else 0.0
    cy = float(0.5 * (bmin[1] + bmax[1])) if center_xy else 0.0
    z0 = float(bmin[2])
    for v in obj.data.vertices:
        v.co = Vector(((v.co.x - cx) * sc, (v.co.y - cy) * sc, (v.co.z - z0) * sc + z_min_target))
    obj.data.update()
    obj.name = name
    return obj


def align_part_to_z_span(
    obj,
    target_z_min: float,
    target_z_max: float,
    y_shift: float = 0.0,
    x_scale: float = 1.0,
    y_scale: float = 1.0,
) -> None:
    """Scale and align an imported garment or modular part cleanly into `[target_z_min, target_z_max]`."""
    pts = np.array([v.co for v in obj.data.vertices], dtype=np.float32)
    bmin, bmax = pts.min(axis=0), pts.max(axis=0)
    cur_h = max(float(bmax[2] - bmin[2]), 1e-4)
    sc = (target_z_max - target_z_min) / cur_h
    cx = float(0.5 * (bmin[0] + bmax[0]))
    cy = float(0.5 * (bmin[1] + bmax[1]))
    z0 = float(bmin[2])
    for v in obj.data.vertices:
        v.co = Vector(
            (
                (v.co.x - cx) * sc * x_scale,
                (v.co.y - cy) * sc * y_scale + y_shift,
                (v.co.z - z0) * sc + target_z_min,
            )
        )
    obj.data.update()


def build_tube_rings_bmesh(bm: bmesh.types.BMesh, ring_specs: list[tuple[Vector, Vector, float, float]], n_seg: int = 16):
    """Build a twist-free parallel-transport quad tube cage along arbitrary `(center, tangent, rx, ry)` rings.

    Works for humanoid limbs, creature legs/tails/necks, sleeves, weapon shafts, and tubular props.
    """
    rings = []
    prev_u = None
    for ctr, tang, rx, ry in ring_specs:
        tang = tang.normalized()
        if prev_u is None:
            ref = Vector((0.0, 1.0, 0.0)) if abs(tang.y) < 0.9 else Vector((0.0, 0.0, 1.0))
            u_ax = (ref - tang * ref.dot(tang)).normalized()
        else:
            u_ax = prev_u - tang * prev_u.dot(tang)
            if u_ax.length < 1e-5:
                fallback = Vector((1.0, 0.0, 0.0)) if abs(tang.y) > 0.9 else Vector((0.0, 1.0, 0.0))
                u_ax = (fallback - tang * fallback.dot(tang)).normalized()
            else:
                u_ax.normalize()
        v_ax = tang.cross(u_ax).normalized()
        prev_u = u_ax
        ring_v = []
        for j in range(n_seg):
            ang = 2.0 * math.pi * j / n_seg
            pt = ctr + u_ax * (math.cos(ang) * rx) + v_ax * (math.sin(ang) * ry)
            ring_v.append(bm.verts.new(pt))
        rings.append(ring_v)
    for r in range(len(rings) - 1):
        r0, r1 = rings[r], rings[r + 1]
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
    return rings


def smooth_boundary_loops(obj, iters: int = 6, factor: float = 0.45) -> None:
    """Laplacian-smooth open boundary loops (collars, cuffs, rims, open shells) to remove sawtooth edges."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bverts = [v for v in bm.verts if v.is_boundary]
    for _ in range(iters):
        new_pos = {}
        for v in bverts:
            nbrs = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(nbrs) == 2:
                avg = (nbrs[0].co + nbrs[1].co) * 0.5
                new_pos[v] = v.co.lerp(avg, factor)
        for v, p in new_pos.items():
            v.co = p
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def shrinkwrap_clean(
    obj,
    target,
    offset: float = 0.0,
    smooth_iters: int = 3,
    smooth_factor: float = 0.35,
    second_pass: bool = True,
    vgroup: str | None = None,
) -> None:
    """Project a clean quad cage onto a high-poly scan/AI mesh with optional intermediate Laplacian smoothing."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    created_mods: list[str] = []
    sw = obj.modifiers.new("SW1", "SHRINKWRAP")
    sw.target = target
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    sw.wrap_mode = "ON_SURFACE"
    sw.offset = offset
    if vgroup:
        sw.vertex_group = vgroup
    created_mods.append(sw.name)
    if smooth_iters > 0:
        sm = obj.modifiers.new("SM", "SMOOTH")
        sm.factor = smooth_factor
        sm.iterations = smooth_iters
        if vgroup:
            sm.vertex_group = vgroup
        created_mods.append(sm.name)
    if second_pass:
        sw2 = obj.modifiers.new("SW2", "SHRINKWRAP")
        sw2.target = target
        sw2.wrap_method = "NEAREST_SURFACEPOINT"
        sw2.wrap_mode = "ON_SURFACE"
        sw2.offset = offset
        if vgroup:
            sw2.vertex_group = vgroup
        created_mods.append(sw2.name)
    for mname in created_mods:
        bpy.ops.object.modifier_apply(modifier=mname)
    for p in obj.data.polygons:
        p.use_smooth = True


def fit_garment_over_body(
    garment_obj,
    body_obj,
    clearance_m: float = 0.005,
    smooth_iters: int = 2,
    smooth_factor: float = 0.30,
    vgroup: str | None = None,
    smooth_boundaries: bool = True,
) -> None:
    """Fit an outer garment/armor shell safely OUTSIDE an inner body mesh (`OUTSIDE_SURFACE` shrinkwrap).

    Pushes only vertices penetrating closer than `clearance_m` safely outside the body while preserving
    natural outer folds and any pre-existing modifiers (such as `ARMATURE`), followed by gentle relaxation,
    optional boundary-loop smoothing, and a final `OUTSIDE_SURFACE` clearance lock.
    """
    bpy.ops.object.select_all(action="DESELECT")
    garment_obj.select_set(True)
    bpy.context.view_layer.objects.active = garment_obj

    created_mods: list[str] = []
    sw = garment_obj.modifiers.new("FitOutside1", "SHRINKWRAP")
    sw.target = body_obj
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    sw.wrap_mode = "OUTSIDE_SURFACE"
    sw.offset = clearance_m
    if vgroup:
        sw.vertex_group = vgroup
    created_mods.append(sw.name)

    if smooth_iters > 0:
        sm = garment_obj.modifiers.new("FitRelax", "SMOOTH")
        sm.factor = smooth_factor
        sm.iterations = smooth_iters
        if vgroup:
            sm.vertex_group = vgroup
        created_mods.append(sm.name)

    for mname in created_mods:
        bpy.ops.object.modifier_apply(modifier=mname)

    if smooth_boundaries:
        smooth_boundary_loops(garment_obj, iters=4, factor=0.40)

    if smooth_iters > 0 or smooth_boundaries:
        sw2 = garment_obj.modifiers.new("FitOutsideFinal", "SHRINKWRAP")
        sw2.target = body_obj
        sw2.wrap_method = "NEAREST_SURFACEPOINT"
        sw2.wrap_mode = "OUTSIDE_SURFACE"
        sw2.offset = clearance_m
        if vgroup:
            sw2.vertex_group = vgroup
        bpy.ops.object.modifier_apply(modifier=sw2.name)

    for p in garment_obj.data.polygons:
        p.use_smooth = True
    garment_obj.data.update()
    print(f"[GARMENT-FIT] {garment_obj.name} outside {body_obj.name} (clearance>={clearance_m*1000:.1f} mm)", flush=True)


def convert_high_material_socket_to_emit(high_obj, socket_name: str = "Base Color") -> list:
    """Temporarily wire a Principled BSDF input socket (e.g. `Base Color` or `Metallic`) directly into
    an Emission node so Cycles `EMIT` bake captures pure, shadowless, metallic-safe maps!"""
    restores = []
    seen_mats: set[int] = set()
    for mat in high_obj.data.materials:
        if mat is None or not mat.use_nodes or id(mat) in seen_mats:
            continue
        seen_mats.add(id(mat))
        nt = mat.node_tree
        out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not out_n or not bsdf or socket_name not in bsdf.inputs:
            continue
        orig_links = [(lnk.from_socket, lnk.to_socket) for lnk in out_n.inputs["Surface"].links]
        emit = nt.nodes.new("ShaderNodeEmission")
        src_in = bsdf.inputs[socket_name]
        if src_in.is_linked:
            nt.links.new(src_in.links[0].from_socket, emit.inputs["Color"])
        else:
            dv = src_in.default_value
            if isinstance(dv, (int, float)):
                emit.inputs["Color"].default_value = (float(dv), float(dv), float(dv), 1.0)
            else:
                emit.inputs["Color"].default_value = tuple(dv)
        for lnk in list(out_n.inputs["Surface"].links):
            nt.links.remove(lnk)
        nt.links.new(emit.outputs["Emission"], out_n.inputs["Surface"])
        restores.append((nt, out_n, emit, orig_links))
    return restores


def convert_high_material_to_emit_for_albedo(high_obj) -> list:
    """Backward-compatible wrapper wiring `Base Color` -> Emission for shadowless Cycles `EMIT` Albedo bake."""
    return convert_high_material_socket_to_emit(high_obj, "Base Color")


def restore_high_materials(restores: list) -> None:
    for nt, out_n, emit, orig_links in restores:
        for lnk in list(out_n.inputs["Surface"].links):
            nt.links.remove(lnk)
        for fs, ts in orig_links:
            nt.links.new(fs, ts)
        nt.nodes.remove(emit)


def unwrap_and_cycles_bake_pbr(
    low_obj,
    high_obj,
    tex_prefix: str,
    tex_dir: str | Path,
    res: int = 2048,
    cage_extrusion: float = 0.05,
    color_gain: tuple[float, float, float] = (1.0, 1.0, 1.0),
    color_gamma: float = 1.0,
    dark_fill_rgb: tuple[float, float, float] | None = None,
    bright_clamp_luma: float | None = None,
    uv_v_max: float = 1.0,
    roughness_range: tuple[float, float] | None = None,
    specular_ior: float | None = None,
    fix_missed_normals: bool = False,
    bake_metallic: bool = False,
    bake_ao: bool = True,
    pack_orm: bool = True,
    reunwrap: bool = True,
    uv_method: str = "smart",
    uv_margin: float = 0.008,
):
    """Unwrap `low_obj` (or preserve existing UVs when `reunwrap=False`) and Cycles-bake Albedo (EMIT),
    Normal, Roughness, optional AO & Metallic, plus optional glTF 2.0 ORM packing."""
    tex_dir_p = Path(tex_dir)
    tex_dir_p.mkdir(parents=True, exist_ok=True)

    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    if reunwrap:
        uv_mod.unwrap_mesh_uv(
            low_obj,
            method=uv_method,
            margin=uv_margin,
            uv_v_max=uv_v_max,
        )
    elif not low_obj.data.uv_layers:
        raise ValueError(
            f"Mesh {low_obj.name!r} has no UV layer and reunwrap=False; unwrap via unwrap_uv.py first."
        )

    mat = bpy.data.materials.new(f"Mat_{tex_prefix}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    low_obj.data.materials.clear()
    low_obj.data.materials.append(mat)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.render.bake.use_selected_to_active = True
    scene.render.bake.cage_extrusion = cage_extrusion
    scene.render.bake.max_ray_distance = cage_extrusion * 3.0
    scene.render.bake.margin = 16

    channels = [
        ("albedo", "EMIT", "sRGB", "Base Color"),
        ("normal", "NORMAL", "Non-Color", None),
        ("roughness", "ROUGHNESS", "Non-Color", None),
    ]
    if bake_ao:
        channels.append(("ao", "AO", "Non-Color", None))
    if bake_metallic:
        channels.append(("metallic", "EMIT", "Non-Color", "Metallic"))

    imgs = {}
    saved_paths: dict[str, Path] = {}
    for ch, btype, cspace, emit_socket in channels:
        restores = convert_high_material_socket_to_emit(high_obj, emit_socket) if emit_socket else []
        try:
            img = bpy.data.images.new(f"{tex_prefix}_{ch}", width=res, height=res, alpha=False)
            img.colorspace_settings.name = cspace
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            tex_n.image = img
            for n in nt.nodes:
                n.select = False
            tex_n.select = True
            nt.nodes.active = tex_n

            bpy.ops.object.select_all(action="DESELECT")
            high_obj.hide_viewport = False
            high_obj.hide_render = False
            high_obj.hide_set(False)
            low_obj.hide_viewport = False
            low_obj.hide_render = False
            low_obj.hide_set(False)
            high_obj.select_set(True)
            low_obj.select_set(True)
            bpy.context.view_layer.objects.active = low_obj
            if not high_obj.select_get() or not low_obj.select_get():
                raise RuntimeError(
                    f"Cannot select high={high_obj.name!r} / low={low_obj.name!r} for Cycles bake "
                    "(check if their collection is excluded from the active ViewLayer)."
                )
            bpy.ops.object.bake(type=btype)

            if ch == "albedo" and (
                color_gain != (1.0, 1.0, 1.0)
                or abs(color_gamma - 1.0) > 1e-3
                or dark_fill_rgb is not None
                or bright_clamp_luma is not None
            ):
                buf = np.empty(res * res * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                px = buf.reshape((-1, 4))
                luma = 0.2126 * px[:, 0] + 0.7152 * px[:, 1] + 0.0722 * px[:, 2]
                fill = np.array(dark_fill_rgb, dtype=np.float32)[None, :] if dark_fill_rgb is not None else None
                if fill is not None:
                    mask = np.clip((0.15 - luma) / 0.08, 0.0, 1.0)[:, None]
                    px[:, :3] = px[:, :3] * (1.0 - mask) + fill * mask
                if bright_clamp_luma is not None:
                    if fill is not None:
                        bmask = np.clip((luma - bright_clamp_luma) / 0.06, 0.0, 1.0)[:, None]
                        px[:, :3] = px[:, :3] * (1.0 - bmask) + fill * bmask
                        sat = px[:, :3].max(axis=1) - px[:, :3].min(axis=1)
                        fmask = np.clip((luma - (bright_clamp_luma - 0.04)) / 0.05, 0.0, 1.0) * np.clip(
                            (0.045 - sat) / 0.025, 0.0, 1.0
                        )
                        px[:, :3] = px[:, :3] * (1.0 - fmask[:, None]) + fill * fmask[:, None]
                    else:
                        over = luma > bright_clamp_luma
                        scale_c = np.where(over, bright_clamp_luma / np.maximum(luma, 1e-6), 1.0)[:, None]
                        px[:, :3] = np.clip(px[:, :3] * scale_c, 0.0, 1.0)
                if color_gain != (1.0, 1.0, 1.0) or abs(color_gamma - 1.0) > 1e-3:
                    for ci in range(3):
                        px[:, ci] = np.clip((np.maximum(px[:, ci], 0.0) ** color_gamma) * color_gain[ci], 0.0, 1.0)
                img.pixels.foreach_set(px.ravel())

            if ch == "roughness" and roughness_range is not None:
                r_min, r_max = roughness_range
                r_mid = 0.5 * (r_min + r_max)
                buf = np.empty(res * res * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                px = buf.reshape((-1, 4))
                missed_thr = min(0.08, max(1e-3, r_min * 0.5))
                missed = px[:, 0] < missed_thr
                px[missed, :3] = r_mid
                px[:, :3] = np.clip(px[:, :3], r_min, r_max)
                px[:, 3] = 1.0
                img.pixels.foreach_set(px.ravel())

            if ch == "normal" and fix_missed_normals:
                buf = np.empty(res * res * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                px = buf.reshape((-1, 4))
                bad_n = (px[:, 2] < 0.55) | ((px[:, 0] + px[:, 1] + px[:, 2]) < 0.30)
                px[bad_n, 0] = 0.5
                px[bad_n, 1] = 0.5
                px[bad_n, 2] = 1.0
                px[:, 3] = 1.0
                img.pixels.foreach_set(px.ravel())

            fpath = tex_dir_p / f"{tex_prefix}_{ch}.png"
            img.filepath_raw = str(fpath)
            img.file_format = "PNG"
            img.save()
            imgs[ch] = (img, tex_n)
            saved_paths[ch] = fpath
            print(f"[BAKE] Saved {fpath}", flush=True)
        finally:
            if restores:
                restore_high_materials(restores)

    nt.links.new(imgs["albedo"][1].outputs["Color"], bsdf.inputs["Base Color"])
    if pack_orm:
        # Pack R=AO, G=Roughness, B=Metallic into one glTF 2.0-ready ORM image & wire via Separate Color!
        orm_img = bpy.data.images.new(f"{tex_prefix}_orm", width=res, height=res, alpha=False)
        orm_img.colorspace_settings.name = "Non-Color"
        orm_rgba = np.ones((res * res, 4), dtype=np.float32)

        def _read_r(key: str, default_val: float) -> np.ndarray:
            if key not in imgs:
                return np.full(res * res, default_val, dtype=np.float32)
            buf = np.empty(res * res * 4, dtype=np.float32)
            imgs[key][0].pixels.foreach_get(buf)
            return buf.reshape((-1, 4))[:, 0]

        orm_rgba[:, 0] = _read_r("ao", 1.0)
        orm_rgba[:, 1] = _read_r("roughness", 0.75)
        orm_rgba[:, 2] = _read_r("metallic", 0.0)
        orm_img.pixels.foreach_set(orm_rgba.ravel())
        orm_path = tex_dir_p / f"{tex_prefix}_orm.png"
        orm_img.filepath_raw = str(orm_path)
        orm_img.file_format = "PNG"
        orm_img.save()
        print(f"[BAKE-ORM] Saved {orm_path} (R=AO G=Rough B=Metal)", flush=True)

        orm_tex = nt.nodes.new("ShaderNodeTexImage")
        orm_tex.image = orm_img
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        # Wire R (Occlusion) into standard glTF Settings node group if available (recognized natively by glTF 2.0 exporter)
        gltf_ng = bpy.data.node_groups.get("glTF Material Output")
        if gltf_ng is None:
            gltf_ng = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        if not any(s.name == "Occlusion" and s.in_out == "INPUT" for s in gltf_ng.interface.items_tree):
            gltf_ng.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        gltf_n = nt.nodes.new("ShaderNodeGroup")
        gltf_n.node_tree = gltf_ng
        nt.links.new(sep.outputs["Red"], gltf_n.inputs["Occlusion"])
        for unused_ch in ("ao", "roughness", "metallic"):
            if unused_ch in imgs:
                nt.nodes.remove(imgs[unused_ch][1])
    else:
        nt.links.new(imgs["roughness"][1].outputs["Color"], bsdf.inputs["Roughness"])
        if "metallic" in imgs:
            nt.links.new(imgs["metallic"][1].outputs["Color"], bsdf.inputs["Metallic"])
        else:
            bsdf.inputs["Metallic"].default_value = 0.0
    if specular_ior is not None and "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular_ior
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(imgs["normal"][1].outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def main() -> None:
    check_blender_version()

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description="BYORig — Stage 4 Standalone Single-Part Cycles EMIT PBR & ORM Baker (wraps unwrap_and_cycles_bake_pbr)"
    )
    ap.add_argument("--blend-in", required=True, help="Input .blend containing spatially aligned high and low meshes")
    ap.add_argument("--high", required=True, help="Name of high-poly source MESH object in --blend-in")
    ap.add_argument("--low", required=True, help="Name of low-poly target MESH object in --blend-in")
    ap.add_argument("--tex-prefix", required=True, help="Single-segment output texture prefix (e.g. asset_body)")
    ap.add_argument("--tex-dir", required=True, help="Output directory for baked PBR & ORM PNG maps")
    ap.add_argument("--blend-out", default="", help="Optional output .blend path with wired baked PBR/ORM material")
    ap.add_argument("--res", type=int, default=2048, help="Bake resolution in pixels (default: 2048)")
    ap.add_argument("--cage-extrusion", type=float, default=0.05, help="Cycles ray cage extrusion in meters (default: 0.05)")
    ap.add_argument(
        "--no-reunwrap",
        action="store_true",
        help="Preserve existing UVs on --low (reunwrap=False; fail closed if --low has no UV layer)",
    )
    ap.add_argument(
        "--uv-method",
        choices=uv_mod.VALID_UV_METHODS,
        default="smart",
        help="UV unwrap method when re-unwrapping (default: smart)",
    )
    ap.add_argument("--uv-margin", type=float, default=0.008, help="UV island margin when re-unwrapping (default: 0.008)")
    ap.add_argument("--uv-v-max", type=float, default=1.0, help="Max V cap in (0, 1] when re-unwrapping (default: 1.0)")
    ap.add_argument("--bake-metallic", action="store_true", help="Also bake Metallic channel via Cycles EMIT")
    ap.add_argument("--no-ao", action="store_true", help="Skip Ambient Occlusion bake")
    ap.add_argument("--no-orm", action="store_true", help="Skip glTF 2.0 ORM channel packing (*_orm.png)")
    args = ap.parse_args(argv)

    in_p = Path(args.blend_in)
    if in_p.suffix.lower() != ".blend":
        raise ValueError(f"--blend-in must be a .blend file, got {in_p.suffix!r}")
    if not in_p.exists():
        raise FileNotFoundError(f"Input .blend not found: {in_p}")
    if args.blend_out and Path(args.blend_out).suffix.lower() != ".blend":
        raise ValueError(f"--blend-out must be a .blend file, got {Path(args.blend_out).suffix!r}")
    if args.high == args.low:
        raise ValueError(f"--high and --low must be distinct objects, both were {args.high!r}")
    if not args.tex_prefix or "/" in args.tex_prefix or "\\" in args.tex_prefix or ".." in args.tex_prefix:
        raise ValueError(f"--tex-prefix must be a clean single filename segment, got {args.tex_prefix!r}")
    if args.res < 16:
        raise ValueError(f"--res must be >= 16, got {args.res}")
    if not math.isfinite(args.cage_extrusion) or args.cage_extrusion < 0.0:
        raise ValueError(f"--cage-extrusion must be finite and >= 0.0, got {args.cage_extrusion}")
    if not args.no_reunwrap:
        uv_mod.validate_unwrap_params(method=args.uv_method, margin=args.uv_margin, uv_v_max=args.uv_v_max)

    bpy.ops.wm.open_mainfile(filepath=str(in_p))
    high_obj = bpy.data.objects.get(args.high)
    low_obj = bpy.data.objects.get(args.low)
    if high_obj is None or high_obj.type != "MESH":
        raise RuntimeError(f"High-poly MESH {args.high!r} not found in {in_p.name}")
    if low_obj is None or low_obj.type != "MESH":
        raise RuntimeError(f"Low-poly MESH {args.low!r} not found in {in_p.name}")

    unwrap_and_cycles_bake_pbr(
        high_obj=high_obj,
        low_obj=low_obj,
        tex_prefix=args.tex_prefix,
        tex_dir=args.tex_dir,
        res=args.res,
        cage_extrusion=args.cage_extrusion,
        uv_v_max=args.uv_v_max,
        bake_metallic=args.bake_metallic,
        bake_ao=not args.no_ao,
        pack_orm=not args.no_orm,
        reunwrap=not args.no_reunwrap,
        uv_method=args.uv_method,
        uv_margin=args.uv_margin,
    )

    if args.blend_out:
        out_p = Path(args.blend_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
        print(f"SAVED_BAKED_BLEND={out_p}", flush=True)
    print("BYORIG_BAKE_PBR=OK", flush=True)


if __name__ == "__main__":
    main()
