#!/usr/bin/env python3
"""BYORig — Stage 4 Modular UV Unwrapping & UV Quality Auditor (`unwrap_uv.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) decoupling UV layout from
Cycles PBR baking so artist-authored seams/UVs are preserved instead of overwritten on re-bake:
  - `--method smart`: Automated Smart UV Project (ideal for props, weapons, and hard-surface parts)
  - `--method seam`:  Angle-Based (ABF++) unwrap respecting existing artist seams (with optional
                      `--auto-seam-angle` sharp-edge marking for organic/garment parts)
  - Built-in texel-density normalization (`average_islands_scale`) & contour island packing (`pack_islands`)
  - Quantitative UV quality audit (`--audit-only` or post-unwrap): UV island count, `[0,1]^2` bounds check,
    degenerate zero-area UV face check, and cumulative UV area coverage %.

Scope boundaries:
  - Each target mesh object is unwrapped and packed independently into `[0, 1]^2` in local mesh space
    (apply non-uniform object transforms before unwrapping if proportional texel density is required).
  - Pure-Python metric & parameter validation helpers (`compute_uv_metrics_from_polygons`,
    `validate_unwrap_params`) work without `bpy`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import deque
from pathlib import Path

VALID_UV_METHODS = ("smart", "seam")
VALID_INPUT_SUFFIXES = (".blend", ".glb", ".gltf")
VALID_OUTPUT_SUFFIXES = (".blend", ".glb")


def check_blender_version() -> None:
    import bpy

    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def validate_unwrap_params(
    *,
    method: str = "smart",
    angle_limit_deg: float = 66.0,
    margin: float = 0.008,
    auto_seam_angle_deg: float | None = None,
    uv_v_max: float = 1.0,
) -> None:
    """Validate UV unwrapping parameters (pure Python; raises `ValueError` on invalid input)."""
    if method not in VALID_UV_METHODS:
        raise ValueError(f"Unsupported UV method {method!r}; expected one of {VALID_UV_METHODS}")
    if not isinstance(margin, (int, float)) or not math.isfinite(margin) or not (0.0 <= margin < 0.5):
        raise ValueError(f"UV island margin must be finite and in [0.0, 0.5), got {margin}")
    if not isinstance(uv_v_max, (int, float)) or not math.isfinite(uv_v_max) or not (0.0 < uv_v_max <= 1.0):
        raise ValueError(f"uv_v_max must be finite and in (0.0, 1.0], got {uv_v_max}")
    if (
        not isinstance(angle_limit_deg, (int, float))
        or not math.isfinite(angle_limit_deg)
        or not (0.0 < angle_limit_deg <= 89.0)
    ):
        raise ValueError(
            f"angle_limit_deg must be finite and in (0.0, 89.0] (Blender smart_project soft_max=89°), got {angle_limit_deg}"
        )
    if auto_seam_angle_deg is not None:
        if method != "seam":
            raise ValueError("auto_seam_angle_deg can only be used with method='seam'")
        if (
            not isinstance(auto_seam_angle_deg, (int, float))
            or not math.isfinite(auto_seam_angle_deg)
            or not (0.0 < auto_seam_angle_deg <= 180.0)
        ):
            raise ValueError(
                f"auto_seam_angle_deg must be finite and in (0.0, 180.0], got {auto_seam_angle_deg}"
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
    uv_islands_override: int | None = None,
) -> dict:
    """Compute pure-Python UV quality metrics from per-face UV coordinate loops.

    Island count defaults to connected components of faces sharing quantized undirected UV edges
    (avoiding false merges at single-corner contacts); callers with mesh topology (such as
    `audit_mesh_uv`) may pass `uv_islands_override` computed from `bmesh` edge adjacency.
    `coverage_pct` is the cumulative sum of 2D UV polygon areas as a percentage of the `[0, 1]^2`
    unit tile (note: overlapping/mirrored UVs can push total area above 100%).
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
    has_finite_loop = False

    edge_to_faces: dict[tuple[tuple[int, int], tuple[int, int]], list[int]] = {}
    scale = 10**quantize_digits
    face_edges: list[list[tuple[tuple[int, int], tuple[int, int]]]] = []

    for fi, poly in enumerate(polys_uv):
        face_finite = True
        keys: list[tuple[int, int]] = []
        for u, v in poly:
            if not (math.isfinite(u) and math.isfinite(v)):
                face_finite = False
                out_of_bounds += 1
                continue
            has_finite_loop = True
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
            keys.append((round(u * scale), round(v * scale)))

        if not face_finite:
            degen_faces += 1
            face_edges.append([])
            continue

        area = _polygon_area_2d(poly)
        total_area += area
        if area < degen_area_eps:
            degen_faces += 1

        edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
        nk = len(keys)
        if nk >= 2:
            for i in range(nk):
                k0 = keys[i]
                k1 = keys[(i + 1) % nk]
                if k0 == k1:
                    continue
                ek = (k0, k1) if k0 < k1 else (k1, k0)
                edges.append(ek)
                edge_to_faces.setdefault(ek, []).append(fi)
        face_edges.append(edges)

    if uv_islands_override is not None:
        islands = int(uv_islands_override)
    else:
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
                for ek in face_edges[cur]:
                    for nb in edge_to_faces[ek]:
                        if not visited[nb]:
                            visited[nb] = True
                            q.append(nb)

    return {
        "faces": n_faces,
        "uv_islands": islands,
        "coverage_pct": round(total_area * 100.0, 2),
        "out_of_bounds_loops": out_of_bounds,
        "degenerate_uv_faces": degen_faces,
        "u_range": [round(u_min, 4), round(u_max, 4)] if has_finite_loop else [0.0, 0.0],
        "v_range": [round(v_min, 4), round(v_max, 4)] if has_finite_loop else [0.0, 0.0],
    }


def _count_bmesh_uv_islands(bm, uv_layer, *, uv_eps: float = 1e-5) -> int:
    """Count topological UV islands on a BMesh by flood-filling across shared mesh edges whose
    endpoint UV coordinates match within `uv_eps` (handles stacked/mirrored and corner-touching islands)."""
    bm.faces.ensure_lookup_table()
    n_faces = len(bm.faces)
    if n_faces == 0:
        return 0
    for idx, f in enumerate(bm.faces):
        f.index = idx

    def _edge_loops_match_uv(f_a, f_b, edge) -> bool:
        uv_a = {loop.vert.index: loop[uv_layer].uv for loop in f_a.loops if loop.vert in edge.verts}
        uv_b = {loop.vert.index: loop[uv_layer].uv for loop in f_b.loops if loop.vert in edge.verts}
        if len(uv_a) != 2 or len(uv_b) != 2:
            return False
        for vid, pa in uv_a.items():
            pb = uv_b.get(vid)
            if pb is None:
                return False
            if not (math.isfinite(pa.x) and math.isfinite(pa.y) and math.isfinite(pb.x) and math.isfinite(pb.y)):
                return False
            if abs(pa.x - pb.x) > uv_eps or abs(pa.y - pb.y) > uv_eps:
                return False
        return True

    visited = [False] * n_faces
    islands = 0
    for f in bm.faces:
        if visited[f.index]:
            continue
        islands += 1
        q = deque([f])
        visited[f.index] = True
        while q:
            cur = q.popleft()
            for e in cur.edges:
                if len(e.link_faces) < 2:
                    continue
                for nb in e.link_faces:
                    if not visited[nb.index] and _edge_loops_match_uv(cur, nb, e):
                        visited[nb.index] = True
                        q.append(nb)
    return islands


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
    uv_islands_override: int | None = None
    if uv_layer is not None:
        for f in bm.faces:
            polys_uv.append([(float(loop[uv_layer].uv.x), float(loop[uv_layer].uv.y)) for loop in f.loops])
        uv_islands_override = _count_bmesh_uv_islands(bm, uv_layer)
    bm.free()

    return {
        "mesh": obj.name,
        "uv_layer": layer_name,
        "has_uv": uv_layer is not None,
        **compute_uv_metrics_from_polygons(
            polys_uv,
            out_of_bounds_tol=out_of_bounds_tol,
            uv_islands_override=uv_islands_override,
        ),
    }


def _mark_sharp_seams_and_check_components(obj, auto_seam_angle_deg: float | None) -> int:
    """Optionally mark edges sharper than `auto_seam_angle_deg` as UV seams (additive to artist seams),
    then return the number of closed face-connected mesh components that still have 0 UV seams."""
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    thresh_rad = math.radians(auto_seam_angle_deg) if auto_seam_angle_deg is not None else None
    if thresh_rad is not None:
        for e in bm.edges:
            if not e.is_boundary and len(e.link_faces) == 2 and e.calc_face_angle(0.0) >= thresh_rad:
                e.seam = True
        bm.to_mesh(obj.data)
        obj.data.update()

    for idx, f in enumerate(bm.faces):
        f.index = idx
    visited = [False] * len(bm.faces)
    closed_seamless_components = 0
    for f in bm.faces:
        if visited[f.index]:
            continue
        q = deque([f])
        visited[f.index] = True
        comp_edges = set()
        while q:
            cur = q.popleft()
            for e in cur.edges:
                comp_edges.add(e)
                for nb in e.link_faces:
                    if not visited[nb.index]:
                        visited[nb.index] = True
                        q.append(nb)
        comp_boundaries = sum(1 for e in comp_edges if e.is_boundary)
        comp_seams = sum(1 for e in comp_edges if e.seam)
        if comp_boundaries == 0 and comp_seams == 0:
            closed_seamless_components += 1

    bm.free()
    return closed_seamless_components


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
    uv_layer_name: str | None = None,
) -> dict:
    """Unwrap `obj` using Blender 5.2 built-in UV operators and return quantitative UV audit metrics.

    If `uv_layer_name` is `None`, reuses the active UV layer (creating `'UVMap'` if missing).
    If `uv_layer_name` is a non-empty string, selects or creates that named UV layer and sets it active.
    Restores prior Blender mode, object visibility (`hide_viewport`, `hide_render`, Outliner `hide_get`),
    active object, and selection on exit.
    """
    validate_unwrap_params(
        method=method,
        angle_limit_deg=angle_limit_deg,
        margin=margin,
        auto_seam_angle_deg=auto_seam_angle_deg,
        uv_v_max=uv_v_max,
    )

    import bpy

    if obj is None or getattr(obj, "type", None) != "MESH":
        raise ValueError(f"Expected a Blender MESH object, got {obj!r}")
    if len(obj.data.polygons) == 0:
        raise ValueError(f"Mesh {obj.name!r} has 0 faces; cannot unwrap.")

    view_layer = bpy.context.view_layer
    prev_mode = bpy.context.mode
    prev_active = view_layer.objects.active
    prev_selected = [o for o in view_layer.objects if o.select_get()]
    prev_hide_viewport = obj.hide_viewport
    prev_hide_render = obj.hide_render
    prev_hide_view = obj.hide_get()

    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        obj.hide_viewport = False
        obj.hide_render = False
        obj.hide_set(False)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        view_layer.objects.active = obj
        if not obj.select_get():
            raise RuntimeError(
                f"Cannot select mesh {obj.name!r} for UV unwrapping (is its collection excluded from the active ViewLayer?)."
            )

        if uv_layer_name:
            target_layer = obj.data.uv_layers.get(uv_layer_name) or obj.data.uv_layers.new(name=uv_layer_name)
            obj.data.uv_layers.active = target_layer
        elif not obj.data.uv_layers:
            target_layer = obj.data.uv_layers.new(name="UVMap")
            obj.data.uv_layers.active = target_layer

        if method == "seam":
            seamless_closed = _mark_sharp_seams_and_check_components(obj, auto_seam_angle_deg)
            if seamless_closed > 0:
                raise ValueError(
                    f"Mesh {obj.name!r} has {seamless_closed} closed component(s) with 0 marked UV seams; "
                    "mark seams in Blender or pass --auto-seam-angle."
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
    finally:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        obj.hide_viewport = prev_hide_viewport
        obj.hide_render = prev_hide_render
        obj.hide_set(prev_hide_view)
        bpy.ops.object.select_all(action="DESELECT")
        for o in prev_selected:
            if o.name in bpy.data.objects and not o.hide_viewport and not o.hide_get():
                o.select_set(True)
        if prev_active is not None and prev_active.name in bpy.data.objects:
            view_layer.objects.active = prev_active
            if prev_mode.startswith("EDIT") and not prev_active.hide_viewport and not prev_active.hide_get():
                bpy.ops.object.mode_set(mode="EDIT")


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description=(
            "BYORig — Stage 4 Modular UV Unwrapping & UV Quality Auditor "
            "(unwraps/packs each target mesh independently into [0,1]^2 in local mesh space)"
        )
    )
    ap.add_argument("--in", dest="in_path", required=True, help="Input .blend or .glb/.gltf file")
    ap.add_argument("--out", dest="out_path", default="", help="Output .blend or .glb path (required unless --audit-only)")
    ap.add_argument("--mesh", default="", help="Optional comma-separated mesh names (defaults to all visible meshes)")
    ap.add_argument("--method", choices=VALID_UV_METHODS, default="smart", help="UV unwrap strategy: smart or seam (ABF++) (default: smart)")
    ap.add_argument("--angle-limit", type=float, default=66.0, help="Smart UV Project angle limit in degrees in (0, 89] (default: 66)")
    ap.add_argument(
        "--auto-seam-angle",
        type=float,
        default=None,
        help="Optional sharp-edge angle threshold in degrees (0, 180] to mark seams before --method seam unwrap",
    )
    ap.add_argument("--margin", type=float, default=0.008, help="Island padding margin in UV units [0, 0.5) (default: 0.008)")
    ap.add_argument("--no-normalize-scale", action="store_true", help="Skip average_islands_scale texel normalization")
    ap.add_argument("--no-pack", action="store_true", help="Skip pack_islands contour packing after unwrap")
    ap.add_argument(
        "--uv-v-max",
        type=float,
        default=1.0,
        help="Optional non-uniform V scale cap in (0, 1] applied after packing (default: 1.0; not enforced by --audit-only)",
    )
    ap.add_argument("--audit-only", action="store_true", help="Audit existing UVs without modifying geometry or writing --out")
    ap.add_argument("--max-out-of-bounds", type=int, default=0, help="Max allowed UV loops outside [0, 1]^2 (default: 0)")
    ap.add_argument("--max-degenerate-faces", type=int, default=0, help="Max allowed zero-area UV faces (default: 0)")
    ap.add_argument(
        "--min-coverage-pct",
        type=float,
        default=None,
        help="Optional minimum cumulative UV polygon area %% threshold",
    )
    ap.add_argument(
        "--max-coverage-pct",
        type=float,
        default=None,
        help="Optional maximum cumulative UV polygon area %% threshold (e.g. 100.5 to catch overlapping UVs)",
    )
    ap.add_argument("--json-out", default="", help="Optional output path for JSON UV audit report")
    args = ap.parse_args(argv)

    in_p = Path(args.in_path)
    if in_p.suffix.lower() not in VALID_INPUT_SUFFIXES:
        raise ValueError(f"Unsupported input format: {in_p.suffix} (expected {', '.join(VALID_INPUT_SUFFIXES)})")

    if not args.audit_only:
        if not args.out_path:
            ap.error("--out is required unless --audit-only is set")
        out_p = Path(args.out_path)
        if out_p.suffix.lower() not in VALID_OUTPUT_SUFFIXES:
            raise ValueError(
                f"Unsupported output format: {out_p.suffix} (expected {', '.join(VALID_OUTPUT_SUFFIXES)})"
            )
        validate_unwrap_params(
            method=args.method,
            angle_limit_deg=args.angle_limit,
            margin=args.margin,
            auto_seam_angle_deg=args.auto_seam_angle,
            uv_v_max=args.uv_v_max,
        )

    if in_p.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(in_p))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_p))

    allow = {s.strip() for s in args.mesh.split(",") if s.strip()}
    visible_meshes = sorted(
        (
            o
            for o in bpy.context.scene.objects
            if o.type == "MESH" and not o.hide_render and not o.hide_viewport and not o.hide_get()
        ),
        key=lambda o: o.name,
    )
    targets = [o for o in visible_meshes if not allow or o.name in allow]
    if allow:
        missing = sorted(allow - {o.name for o in targets})
        if missing:
            raise RuntimeError(f"Requested --mesh object(s) not found or hidden in {in_p.name}: {missing}")
    if not targets:
        raise RuntimeError(f"No matching visible meshes found in {in_p}")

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
        if args.max_coverage_pct is not None and r["coverage_pct"] > args.max_coverage_pct:
            failures.append(
                f"{obj.name}: coverage_pct={r['coverage_pct']}% > max {args.max_coverage_pct}%"
            )

    payload = {"input": str(in_p), "meshes": reports, "failures": failures, "status": "PASS" if not failures else "FAIL"}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"UV_AUDIT_JSON={jp}", flush=True)

    if failures:
        print("UV audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)

    if not args.audit_only:
        out_p = Path(args.out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if out_p.suffix.lower() == ".blend":
            bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
        else:
            prev_active = bpy.context.view_layer.objects.active
            prev_sel = [o for o in bpy.context.view_layer.objects if o.select_get()]
            try:
                bpy.ops.object.select_all(action="DESELECT")
                for o in targets:
                    o.select_set(True)
                if targets:
                    bpy.context.view_layer.objects.active = targets[0]
                bpy.ops.export_scene.gltf(
                    filepath=str(out_p),
                    export_format="GLB",
                    use_selection=True,
                    export_yup=True,
                    export_texcoords=True,
                    export_normals=True,
                    export_tangents=True,
                    export_materials="EXPORT",
                )
            finally:
                bpy.ops.object.select_all(action="DESELECT")
                for o in prev_sel:
                    if o and o.name in bpy.data.objects:
                        o.select_set(True)
                if prev_active and prev_active.name in bpy.data.objects:
                    bpy.context.view_layer.objects.active = prev_active
        print(f"SAVED_UV_OUT={out_p}", flush=True)

    print("BYORIG_UV_UNWRAP=OK", flush=True)


if __name__ == "__main__":
    main()
