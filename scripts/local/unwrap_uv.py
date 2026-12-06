#!/usr/bin/env python3
"""BYORig — Stage 4 Modular UV Unwrapping & UV Quality Auditor (`unwrap_uv.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) decoupling UV layout from
Cycles PBR baking so artist-authored seams/UVs are preserved instead of overwritten on re-bake:
  - `--method smart`: Automated Smart UV Project (ideal for props, weapons, and hard-surface parts)
  - `--method seam`:  Angle-Based LSCM unwrap respecting existing artist seams (with optional
                      `--auto-seam-angle` sharp-edge marking for organic/garment parts)
  - Built-in texel-density normalization (`average_islands_scale`) & contour island packing (`pack_islands`)
  - Quantitative UV quality audit (`--audit-only` or post-unwrap): UV island count, `[0,1]` bounds check,
    degenerate zero-area UV face check, and UV space coverage %.

Pure-Python metric helpers (`compute_uv_metrics_from_polygons`) work without `bpy`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import deque
from pathlib import Path

VALID_UV_METHODS = ("smart", "seam")


def check_blender_version() -> None:
    import bpy

    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def _polygon_area_2d(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        acc += x0 * y1 - x1 * y0
    return abs(acc) * 0.5


def compute_uv_metrics_from_polygons(
    polys_uv: list[list[tuple[float, float]]],
    *,
    out_of_bounds_tol: float = 1e-4,
    degen_area_eps: float = 1e-10,
    quantize_digits: int = 5,
) -> dict:
    """Compute pure-Python UV quality metrics from per-face UV coordinate loops.

    Island count is determined by connected components of faces sharing quantized UV vertices.
    `coverage_pct` is the sum of 2D UV polygon areas as a percentage of the `[0, 1]^2` unit tile
    (note: overlapping UVs can push total area above 100%).
    """
    n_faces = len(polys_uv)
    if n_faces == 0:
        return {
            "faces": 0,
            "uv_islands": 0,
            "coverage_pct": 0.0,
            "out_of_bounds_loops": 0,
            "degenerate_uv_faces": 0,
            "u_range": [0.0, 0.0],
            "v_range": [0.0, 0.0],
        }

    total_area = 0.0
    out_of_bounds = 0
    degen_faces = 0
    u_min = math.inf
    u_max = -math.inf
    v_min = math.inf
    v_max = -math.inf

    vert_to_faces: dict[tuple[int, int], list[int]] = {}
    scale = 10**quantize_digits
    face_keys: list[list[tuple[int, int]]] = []

    for fi, poly in enumerate(polys_uv):
        area = _polygon_area_2d(poly)
        total_area += area
        if area < degen_area_eps:
            degen_faces += 1
        keys: list[tuple[int, int]] = []
        for u, v in poly:
            if u < u_min:
                u_min = u
            if u > u_max:
                u_max = u
            if v < v_min:
                v_min = v
            if v > v_max:
                v_max = v
            if (
                u < -out_of_bounds_tol
                or u > 1.0 + out_of_bounds_tol
                or v < -out_of_bounds_tol
                or v > 1.0 + out_of_bounds_tol
            ):
                out_of_bounds += 1
            k = (round(u * scale), round(v * scale))
            keys.append(k)
            vert_to_faces.setdefault(k, []).append(fi)
        face_keys.append(keys)

    visited = [False] * n_faces
    islands = 0
    for fi in range(n_faces):
        if visited[fi]:
            continue
        islands += 1
        q = deque([fi])
        visited[fi] = True
        while q:
            cur = q.popleft()
            for k in face_keys[cur]:
                for nb in vert_to_faces[k]:
                    if not visited[nb]:
                        visited[nb] = True
                        q.append(nb)

    return {
        "faces": n_faces,
        "uv_islands": islands,
        "coverage_pct": round(total_area * 100.0, 2),
        "out_of_bounds_loops": out_of_bounds,
        "degenerate_uv_faces": degen_faces,
        "u_range": [round(u_min, 4), round(u_max, 4)],
        "v_range": [round(v_min, 4), round(v_max, 4)],
    }


def audit_mesh_uv(obj, *, out_of_bounds_tol: float = 1e-4) -> dict:
    """Audit active UV layer quality metrics on a Blender mesh object."""
    import bmesh

    if not obj.data.uv_layers:
        return {
            "mesh": obj.name,
            "uv_layer": "",
            "has_uv": False,
            **compute_uv_metrics_from_polygons([], out_of_bounds_tol=out_of_bounds_tol),
        }

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    uv_layer = bm.loops.layers.uv.active
    layer_name = obj.data.uv_layers.active.name if obj.data.uv_layers.active else ""
    polys_uv: list[list[tuple[float, float]]] = []
    if uv_layer is not None:
        for f in bm.faces:
            polys_uv.append([(float(loop[uv_layer].uv.x), float(loop[uv_layer].uv.y)) for loop in f.loops])
    bm.free()

    return {
        "mesh": obj.name,
        "uv_layer": layer_name,
        "has_uv": uv_layer is not None,
        **compute_uv_metrics_from_polygons(polys_uv, out_of_bounds_tol=out_of_bounds_tol),
    }


def _mark_sharp_seams_if_requested(obj, auto_seam_angle_deg: float | None) -> tuple[int, int]:
    """Optionally mark edges sharper than `auto_seam_angle_deg` as UV seams (additive to artist seams).

    Returns `(seam_edge_count, boundary_edge_count)` on `obj`.
    """
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    thresh_rad = math.radians(auto_seam_angle_deg) if auto_seam_angle_deg is not None else None
    seams = 0
    boundaries = 0
    for e in bm.edges:
        if e.is_boundary:
            boundaries += 1
        elif thresh_rad is not None and len(e.link_faces) == 2 and e.calc_face_angle(0.0) >= thresh_rad:
            e.seam = True
        if e.seam:
            seams += 1
    if thresh_rad is not None:
        bm.to_mesh(obj.data)
        obj.data.update()
    bm.free()
    return seams, boundaries


def unwrap_mesh_uv(
    obj,
    *,
    method: str = "smart",
    angle_limit_deg: float = 66.0,
    margin: float = 0.008,
    normalize_scale: bool = True,
    pack: bool = True,
    auto_seam_angle_deg: float | None = None,
    uv_v_max: float = 1.0,
    uv_layer_name: str = "UVMap",
) -> dict:
    """Unwrap `obj` using Blender 5.2 built-in UV operators and return quantitative UV audit metrics."""
    import bpy

    if method not in VALID_UV_METHODS:
        raise ValueError(f"Unsupported UV method {method!r}; expected one of {VALID_UV_METHODS}")
    if margin < 0.0 or margin >= 0.5:
        raise ValueError(f"UV island margin must be in [0.0, 0.5), got {margin}")
    if not (0.0 < uv_v_max <= 1.0):
        raise ValueError(f"uv_v_max must be in (0.0, 1.0], got {uv_v_max}")
    if angle_limit_deg <= 0.0 or angle_limit_deg > 180.0:
        raise ValueError(f"angle_limit_deg must be in (0, 180], got {angle_limit_deg}")

    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    obj.hide_viewport = False
    obj.hide_render = False
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    if not obj.data.uv_layers:
        obj.data.uv_layers.new(name=uv_layer_name)

    if method == "seam":
        seams, boundaries = _mark_sharp_seams_if_requested(obj, auto_seam_angle_deg)
        if seams == 0 and boundaries == 0:
            raise ValueError(
                f"Mesh {obj.name!r} is closed with 0 marked UV seams; mark seams in Blender or pass --auto-seam-angle."
            )

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    if method == "smart":
        bpy.ops.uv.smart_project(angle_limit=math.radians(angle_limit_deg), island_margin=margin)
    else:
        bpy.ops.uv.unwrap(method="ANGLE_BASED", margin=margin)

    if normalize_scale:
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.average_islands_scale()
    if pack:
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.pack_islands(margin=margin)
    bpy.ops.object.mode_set(mode="OBJECT")

    if uv_v_max < 0.9999:
        uv_data = obj.data.uv_layers.active.data
        for luv in uv_data:
            luv.uv.y *= uv_v_max
        obj.data.update()

    report = audit_mesh_uv(obj)
    report["method"] = method
    print(
        f"[UV-UNWRAP] {obj.name:24s} | method={method:5s} | islands={report['uv_islands']:4d} | "
        f"coverage={report['coverage_pct']:5.1f}% | oob={report['out_of_bounds_loops']} | degen={report['degenerate_uv_faces']}",
        flush=True,
    )
    return report


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Modular UV Unwrapping & UV Quality Auditor")
    ap.add_argument("--in", dest="in_path", required=True, help="Input .blend or .glb/.gltf file")
    ap.add_argument("--out", dest="out_path", default="", help="Output .blend or .glb path (required unless --audit-only)")
    ap.add_argument("--mesh", default="", help="Optional comma-separated mesh names (defaults to all visible meshes)")
    ap.add_argument("--method", choices=VALID_UV_METHODS, default="smart", help="UV unwrap strategy (default: smart)")
    ap.add_argument("--angle-limit", type=float, default=66.0, help="Smart UV Project angle limit in degrees (default: 66)")
    ap.add_argument(
        "--auto-seam-angle",
        type=float,
        default=None,
        help="Optional sharp-edge angle threshold (deg) to mark seams before --method seam unwrap",
    )
    ap.add_argument("--margin", type=float, default=0.008, help="Island padding margin in UV units (default: 0.008)")
    ap.add_argument("--no-normalize-scale", action="store_true", help="Skip average_islands_scale texel normalization")
    ap.add_argument("--no-pack", action="store_true", help="Skip pack_islands contour packing after unwrap")
    ap.add_argument("--uv-v-max", type=float, default=1.0, help="Optional max V coordinate cap in (0, 1] (default: 1.0)")
    ap.add_argument("--audit-only", action="store_true", help="Audit existing UVs without modifying geometry or writing --out")
    ap.add_argument("--max-out-of-bounds", type=int, default=0, help="Max allowed UV loops outside [0, 1]^2 (default: 0)")
    ap.add_argument("--max-degenerate-faces", type=int, default=0, help="Max allowed zero-area UV faces (default: 0)")
    ap.add_argument("--min-coverage-pct", type=float, default=None, help="Optional minimum UV tile coverage %% threshold")
    ap.add_argument("--json-out", default="", help="Optional output path for JSON UV audit report")
    args = ap.parse_args(argv)

    if not args.audit_only and not args.out_path:
        ap.error("--out is required unless --audit-only is set")

    in_p = Path(args.in_path)
    if in_p.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(in_p))
    elif in_p.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_p))
    else:
        raise ValueError(f"Unsupported input format: {in_p.suffix}")

    allow = {s.strip() for s in args.mesh.split(",") if s.strip()}
    scene_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    targets = [o for o in scene_meshes if not allow or o.name in allow]
    if allow:
        missing = sorted(allow - {o.name for o in targets})
        if missing:
            raise RuntimeError(f"Requested --mesh object(s) not found in {in_p.name}: {missing}")
    if not targets:
        raise RuntimeError(f"No matching meshes found in {in_p}")

    reports = []
    failures: list[str] = []
    for obj in targets:
        if args.audit_only:
            r = audit_mesh_uv(obj)
            print(
                f"[UV-AUDIT]  {obj.name:24s} | has_uv={r['has_uv']!s:5s} | islands={r['uv_islands']:4d} | "
                f"coverage={r['coverage_pct']:5.1f}% | oob={r['out_of_bounds_loops']} | degen={r['degenerate_uv_faces']}",
                flush=True,
            )
        else:
            r = unwrap_mesh_uv(
                obj,
                method=args.method,
                angle_limit_deg=args.angle_limit,
                margin=args.margin,
                normalize_scale=not args.no_normalize_scale,
                pack=not args.no_pack,
                auto_seam_angle_deg=args.auto_seam_angle,
                uv_v_max=args.uv_v_max,
            )
        reports.append(r)

        if not r["has_uv"]:
            failures.append(f"{obj.name}: missing UV layer")
        if r["out_of_bounds_loops"] > args.max_out_of_bounds:
            failures.append(
                f"{obj.name}: out_of_bounds_loops={r['out_of_bounds_loops']} > {args.max_out_of_bounds}"
            )
        if r["degenerate_uv_faces"] > args.max_degenerate_faces:
            failures.append(
                f"{obj.name}: degenerate_uv_faces={r['degenerate_uv_faces']} > {args.max_degenerate_faces}"
            )
        if args.min_coverage_pct is not None and r["coverage_pct"] < args.min_coverage_pct:
            failures.append(
                f"{obj.name}: coverage_pct={r['coverage_pct']}% < min {args.min_coverage_pct}%"
            )

    if not args.audit_only:
        out_p = Path(args.out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if out_p.suffix.lower() == ".blend":
            bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
        elif out_p.suffix.lower() == ".glb":
            bpy.ops.export_scene.gltf(
                filepath=str(out_p),
                export_format="GLB",
                export_yup=True,
                export_texcoords=True,
                export_normals=True,
                export_tangents=True,
                export_materials="EXPORT",
            )
        else:
            raise ValueError(f"Unsupported output format: {out_p.suffix} (expected .blend or .glb)")
        print(f"SAVED_UV_OUT={out_p}", flush=True)

    payload = {"input": str(in_p), "meshes": reports, "failures": failures, "status": "PASS" if not failures else "FAIL"}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"UV_AUDIT_JSON={jp}", flush=True)

    if failures:
        raise AssertionError("UV audit FAILED:\n  - " + "\n  - ".join(failures))
    print("BYORIG_UV_UNWRAP=OK", flush=True)


if __name__ == "__main__":
    main()
