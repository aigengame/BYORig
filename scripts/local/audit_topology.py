#!/usr/bin/env python3
"""BYORig — Stage 4 Mesh Watertight, Manifold & Landmark-Aware Joint Topology Auditor (`audit_topology.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) auditing `.blend` or `.glb`/`.gltf` meshes:
  - Universal integrity: watertightness (`boundary_edges == 0`, `non_manifold_edges == 0`,
    `non_manifold_verts == 0`, `loose_verts == 0`, `degenerate_faces == 0`), exact open boundary loop count
    (`--max-boundary-loops` for open garments), disconnected islands, and quad ratio %.
  - Optional `--landmarks <json>` biped joint deformation readiness audit (aligned with
    `docs/TOPOLOGY_CONTRACT.md` & `rig_biped_core.py`): axial ring coverage & circumferential spread on
    `upper_arm/forearm/shin` (L/R), joint-core spherical vertex density (`shoulder/elbow/wrist/hip/knee/ankle`
    L/R + `neck`), and cross-joint spanning-edge checks (including edges straddling the joint zone boundary).
    Pass `--strict-joints` to promote joint diagnostics into a fail-closed CLI gate (`exit 1`).

Pure-Python helpers (`load_biped_landmarks`, `audit_biped_joint_topology`) run without `bpy`.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from collections import deque
from pathlib import Path

Vec3 = tuple[float, float, float]

AUDIT_REQUIRED_LANDMARKS = (
    "shoulder_l",
    "elbow_l",
    "wrist_l",
    "hip_l",
    "knee_l",
    "ankle_l",
    "neck",
    "head_base",
)


def check_blender_version() -> None:
    import bpy

    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def _vsub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vdot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vcross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vlen(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vnorm(a: Vec3, fallback: Vec3 = (0.0, 0.0, 1.0)) -> Vec3:
    mag = _vlen(a)
    if mag < 1e-8:
        return fallback
    return (a[0] / mag, a[1] / mag, a[2] / mag)


def _mirror_x(a: Vec3, sign: float) -> Vec3:
    return (a[0] * sign, a[1], a[2])


def _point_to_segment_dist2(pt: Vec3, a: Vec3, b: Vec3) -> float:
    """Squared Euclidean distance from `pt` to finite 3D segment `[a, b]`."""
    ab = _vsub(b, a)
    ap = _vsub(pt, a)
    ab2 = _vdot(ab, ab)
    if ab2 < 1e-16:
        return _vdot(ap, ap)
    t = max(0.0, min(1.0, _vdot(ap, ab) / ab2))
    closest = (a[0] + ab[0] * t, a[1] + ab[1] * t, a[2] + ab[2] * t)
    d = _vsub(pt, closest)
    return _vdot(d, d)


def load_biped_landmarks(
    path: str | Path,
    *,
    required_keys: tuple[str, ...] = AUDIT_REQUIRED_LANDMARKS,
) -> dict[str, Vec3]:
    """Single-Source-of-Truth loader & geometric validator for Stage 5 biped `landmarks.json` (pure Python)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    lm_raw = raw["landmarks"] if isinstance(raw, dict) and "landmarks" in raw else raw
    if not isinstance(lm_raw, dict):
        raise ValueError("Landmarks JSON must contain a dict or a 'landmarks' dict.")
    missing = [k for k in required_keys if k not in lm_raw]
    if missing:
        raise ValueError(f"Missing required biped landmarks: {missing}")

    out: dict[str, Vec3] = {}
    for k, val in lm_raw.items():
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise ValueError(f"Landmark {k!r} must be a 3-float [x, y, z], got {val!r}")
        if any(isinstance(c, bool) or not isinstance(c, (int, float)) for c in val):
            raise ValueError(f"Landmark {k!r} must contain numeric coordinates, got {val!r}")
        coords = (float(val[0]), float(val[1]), float(val[2]))
        if not all(math.isfinite(c) for c in coords):
            raise ValueError(f"Landmark {k!r} contains non-finite coordinates: {coords}")
        out[k] = coords

    # Coordinate-frame & anatomical invariants (+X = Left, +Z = Up, non-zero limb segments)
    for left_key in ("shoulder_l", "hip_l"):
        if left_key in out and out[left_key][0] <= 0.0:
            raise ValueError(f"Left-side landmark {left_key!r} must have positive X (+X = Left), got {out[left_key]}")

    # Strictly ascending vertical spine/head chain for any present keys
    vertical_chain = [
        k for k in ("hips", "spine_001", "spine_002", "spine_003", "neck", "head_base", "head_top") if k in out
    ]
    for prev_k, next_k in itertools.pairwise(vertical_chain):
        if out[next_k][2] <= out[prev_k][2]:
            raise ValueError(
                f"Landmarks must ascend along +Z: expected {next_k}.z ({out[next_k][2]}) > {prev_k}.z ({out[prev_k][2]})"
            )

    # Non-zero limb segment lengths
    for a_k, b_k in (
        ("shoulder_l", "elbow_l"),
        ("elbow_l", "wrist_l"),
        ("hip_l", "knee_l"),
        ("knee_l", "ankle_l"),
        ("ankle_l", "toe_l"),
        ("toe_l", "toe_tip_l"),
    ):
        if a_k in out and b_k in out and _vlen(_vsub(out[b_k], out[a_k])) < 1e-3:
            raise ValueError(f"Degenerate zero-length limb segment between {a_k!r} and {b_k!r}")

    return out


def audit_biped_joint_topology(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    landmarks: dict[str, Vec3],
) -> dict:
    """Pure-Python landmark-aware biped joint deformation readiness audit (zero `bpy`).

    Evaluates physical deformation-readiness metrics across Stage 5 biped limbs & joints:
      1. Axial ring coverage, circumferential quadrant spread & spanning-edge limits on
         `upper_arm.L/R`, `forearm.L/R`, and `shin.L/R`.
      2. Joint-core spherical vertex density & cross-joint spanning-edge limits (including edges
         touching or straddling the sphere boundary) on `shoulder/elbow/wrist/hip/knee/ankle.L/R` and `neck`.
    """
    failures: list[str] = []
    if not verts or not edges:
        return {
            "segments": {},
            "joints": {},
            "failures": ["mesh has no vertices or edges for joint audit"],
            "status": "FAIL",
        }

    non_finite_count = sum(1 for pt in verts if not (math.isfinite(pt[0]) and math.isfinite(pt[1]) and math.isfinite(pt[2])))
    if non_finite_count > 0:
        return {
            "segments": {},
            "joints": {},
            "failures": [f"mesh contains {non_finite_count} vertex/vertices with non-finite (NaN/Inf) coordinates"],
            "status": "FAIL",
        }

    sh_l = landmarks["shoulder_l"]
    el_l = landmarks["elbow_l"]
    wr_l = landmarks["wrist_l"]
    hip_l = landmarks["hip_l"]
    kn_l = landmarks["knee_l"]
    an_l = landmarks["ankle_l"]
    neck = landmarks["neck"]
    head_base = landmarks["head_base"]

    arm_seg_len = max(0.05, _vlen(_vsub(el_l, sh_l)))
    forearm_len = max(0.05, _vlen(_vsub(wr_l, el_l)))
    thigh_len = max(0.05, _vlen(_vsub(kn_l, hip_l)))
    shin_len = max(0.05, _vlen(_vsub(an_l, kn_l)))
    neck_len = max(0.03, _vlen(_vsub(head_base, neck)))

    # 1. Axial limb-segment ring coverage, circumferential spread & spanning-edge check
    segment_specs = [
        # (name, p0_l, p1_l, radius_ratio, n_bins, min_bins, max_t_span)
        ("upper_arm", sh_l, el_l, 0.42, 4, 3, 0.50),
        ("forearm", el_l, wr_l, 0.40, 5, 4, 0.45),
        ("shin", kn_l, an_l, 0.36, 4, 3, 0.50),
    ]
    seg_reports: dict[str, dict] = {}
    for base_name, p0_l, p1_l, rad_ratio, n_bins, min_bins, max_t_span in segment_specs:
        for side, sgn in (("L", +1.0), ("R", -1.0)):
            p0 = _mirror_x(p0_l, sgn)
            p1 = _mirror_x(p1_l, sgn)
            axis = _vsub(p1, p0)
            seg_len = _vlen(axis)
            if seg_len < 1e-4:
                failures.append(f"{base_name}.{side}: degenerate bone segment length {seg_len:.4f}m")
                continue
            inv_len = 1.0 / seg_len
            ax_u = (axis[0] * inv_len, axis[1] * inv_len, axis[2] * inv_len)
            # Orthonormal cross-section basis for circumferential quadrant spread check
            ref = (0.0, 1.0, 0.0) if abs(ax_u[1]) < 0.9 else (0.0, 0.0, 1.0)
            r_u = _vnorm(_vcross(ax_u, ref))
            r_v = _vnorm(_vcross(ax_u, r_u))
            cyl_r = seg_len * rad_ratio
            cyl_r2 = cyl_r * cyl_r

            in_cyl_t: dict[int, float] = {}
            bins = [0] * n_bins
            quadrants_hit: set[int] = set()
            for vi, pt in enumerate(verts):
                rel = _vsub(pt, p0)
                t = _vdot(rel, ax_u) * inv_len
                if 0.10 <= t <= 0.90:
                    proj = (ax_u[0] * (t * seg_len), ax_u[1] * (t * seg_len), ax_u[2] * (t * seg_len))
                    perp = _vsub(rel, proj)
                    if _vdot(perp, perp) <= cyl_r2:
                        in_cyl_t[vi] = t
                        b_idx = min(n_bins - 1, int(((t - 0.10) / 0.80) * n_bins))
                        bins[b_idx] += 1
                        pu = _vdot(perp, r_u)
                        pv = _vdot(perp, r_v)
                        quadrants_hit.add((1 if pu >= 0.0 else 0) + (2 if pv >= 0.0 else 0))

            populated = sum(1 for c in bins if c >= 4)
            # Check edges touching the cylinder (either endpoint inside) or straddling the midline
            seg_mid = (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]), 0.5 * (p0[2] + p1[2]))
            max_span = 0.0
            for u, v in edges:
                in_u = u in in_cyl_t
                in_v = v in in_cyl_t
                if not (in_u or in_v) and _point_to_segment_dist2(seg_mid, verts[u], verts[v]) > cyl_r2:
                    continue
                tu = in_cyl_t[u] if in_u else _vdot(_vsub(verts[u], p0), ax_u) * inv_len
                tv = in_cyl_t[v] if in_v else _vdot(_vsub(verts[v], p0), ax_u) * inv_len
                span = abs(tu - tv)
                if span > max_span:
                    max_span = span

            key = f"{base_name}.{side}"
            spread_ok = len(quadrants_hit) >= 3
            seg_ok = populated >= min_bins and max_span <= max_t_span and spread_ok
            seg_reports[key] = {
                "axial_bins": bins,
                "populated_bins": populated,
                "min_bins": min_bins,
                "circumferential_quadrants": len(quadrants_hit),
                "max_axial_edge_span": round(max_span, 3),
                "max_allowed_span": max_t_span,
                "pass": seg_ok,
            }
            if populated < min_bins:
                failures.append(
                    f"{key}: populated axial bins={populated}/{n_bins} < min {min_bins} (bins={bins})"
                )
            if not spread_ok:
                failures.append(
                    f"{key}: circumferential quadrants covered={len(quadrants_hit)}/4 < min 3 (one-sided vertex cluster)"
                )
            if max_span > max_t_span:
                failures.append(
                    f"{key}: max axial edge span={max_span:.3f} > {max_t_span:.2f} (segment too coarse for axial deformation)"
                )

    # 2. Joint-core spherical vertex density & cross-joint spanning edge check
    joint_specs: list[tuple[str, Vec3, float, int]] = []
    for side, sgn in (("L", +1.0), ("R", -1.0)):
        joint_specs.extend(
            [
                (f"shoulder.{side}", _mirror_x(sh_l, sgn), arm_seg_len * 0.42, 16),
                (f"elbow.{side}", _mirror_x(el_l, sgn), forearm_len * 0.32, 16),
                (f"wrist.{side}", _mirror_x(wr_l, sgn), forearm_len * 0.24, 12),
                (f"hip.{side}", _mirror_x(hip_l, sgn), thigh_len * 0.34, 16),
                (f"knee.{side}", _mirror_x(kn_l, sgn), shin_len * 0.28, 16),
                (f"ankle.{side}", _mirror_x(an_l, sgn), shin_len * 0.24, 12),
            ]
        )
    joint_specs.append(("neck", (neck[0], neck[1], 0.5 * (neck[2] + head_base[2])), max(0.08, neck_len * 1.10), 12))

    joint_reports: dict[str, dict] = {}
    for jname, center, radius, min_verts in joint_specs:
        r2 = radius * radius
        in_sphere: set[int] = set()
        for vi, pt in enumerate(verts):
            dx = pt[0] - center[0]
            dy = pt[1] - center[1]
            dz = pt[2] - center[2]
            if dx * dx + dy * dy + dz * dz <= r2:
                in_sphere.add(vi)

        # Inspect every edge touching OR straddling through the joint sphere
        max_edge_len = 0.0
        for u, v in edges:
            if u in in_sphere or v in in_sphere or _point_to_segment_dist2(center, verts[u], verts[v]) <= r2:
                elen = _vlen(_vsub(verts[u], verts[v]))
                if elen > max_edge_len:
                    max_edge_len = elen

        max_allowed_edge = radius * 1.70
        j_ok = len(in_sphere) >= min_verts and max_edge_len <= max_allowed_edge
        joint_reports[jname] = {
            "verts_in_zone": len(in_sphere),
            "min_verts": min_verts,
            "zone_radius_m": round(radius, 4),
            "max_edge_len_m": round(max_edge_len, 4),
            "max_allowed_edge_m": round(max_allowed_edge, 4),
            "pass": j_ok,
        }
        if len(in_sphere) < min_verts:
            failures.append(f"joint {jname}: verts_in_zone={len(in_sphere)} < min {min_verts}")
        if max_edge_len > max_allowed_edge:
            failures.append(
                f"joint {jname}: max_edge_len={max_edge_len:.4f}m > {max_allowed_edge:.4f}m (coarse edge crosses joint)"
            )

    return {
        "segments": seg_reports,
        "joints": joint_reports,
        "failures": failures,
        "status": "PASS" if not failures else "FAIL",
    }


def _count_boundary_loops(bm) -> int:
    b_edges = [e for e in bm.edges if e.is_boundary]
    visited: set[int] = set()
    loops = 0
    for e in b_edges:
        if e.index in visited:
            continue
        loops += 1
        q = deque([e])
        visited.add(e.index)
        while q:
            cur = q.popleft()
            for v in cur.verts:
                for ne in v.link_edges:
                    if ne.is_boundary and ne.index not in visited:
                        visited.add(ne.index)
                        q.append(ne)
    return loops


def _count_connected_components(bm) -> int:
    visited: set[int] = set()
    comps = 0
    for v in bm.verts:
        if v.index in visited:
            continue
        comps += 1
        q = deque([v])
        visited.add(v.index)
        while q:
            cur = q.popleft()
            for e in cur.link_edges:
                ov = e.other_vert(cur)
                if ov.index not in visited:
                    visited.add(ov.index)
                    q.append(ov)
    return comps


def audit_mesh_topology(obj) -> dict:
    """Compute quantitative watertightness & manifold topology metrics for a Blender mesh object."""
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for i, v in enumerate(bm.verts):
        v.index = i
    for i, e in enumerate(bm.edges):
        e.index = i

    n_verts = len(bm.verts)
    n_faces = len(bm.faces)
    n_quads = sum(1 for f in bm.faces if len(f.verts) == 4)
    n_tris = sum(len(f.verts) - 2 for f in bm.faces)
    boundary_edges = sum(1 for e in bm.edges if e.is_boundary)
    non_manifold_edges = sum(1 for e in bm.edges if (not e.is_manifold) and (not e.is_boundary))
    non_manifold_verts = sum(1 for v in bm.verts if (not v.is_manifold) and (not v.is_boundary))
    loose_verts = sum(1 for v in bm.verts if len(v.link_edges) == 0)
    degen_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
    boundary_loops = _count_boundary_loops(bm) if boundary_edges > 0 else 0
    components = _count_connected_components(bm) if n_verts > 0 else 0
    bm.free()

    is_watertight = (
        (boundary_edges == 0)
        and (non_manifold_edges == 0)
        and (non_manifold_verts == 0)
        and (loose_verts == 0)
        and (degen_faces == 0)
        and (n_faces > 0)
    )
    return {
        "mesh": obj.name,
        "verts": n_verts,
        "faces": n_faces,
        "tris": n_tris,
        "quad_ratio_pct": round(100.0 * n_quads / max(n_faces, 1), 1),
        "is_watertight": is_watertight,
        "boundary_edges": boundary_edges,
        "boundary_loops": boundary_loops,
        "non_manifold_edges": non_manifold_edges,
        "non_manifold_verts": non_manifold_verts,
        "loose_verts": loose_verts,
        "degenerate_faces": degen_faces,
        "connected_components": components,
    }


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Watertight & Joint Topology Integrity Auditor")
    ap.add_argument("--in", dest="in_path", required=True, help="Input .blend or .glb/.gltf file")
    ap.add_argument("--mesh", default="", help="Optional comma-separated mesh object names (defaults to all visible meshes)")
    ap.add_argument("--expect-watertight", action="store_true", help="Fail if any audited mesh is not strictly watertight")
    ap.add_argument("--max-boundary-loops", type=int, default=None, help="Optional upper bound on open boundary loops (for open garments)")
    ap.add_argument("--max-non-manifold", type=int, default=0, help="Max allowed non-manifold edges (default: 0)")
    ap.add_argument(
        "--landmarks",
        default="",
        help="Optional biped landmarks JSON to run local joint deformation-readiness diagnostics",
    )
    ap.add_argument(
        "--strict-joints",
        action="store_true",
        help="Promote --landmarks joint audit diagnostics into fail-closed CLI failures",
    )
    ap.add_argument("--json-out", default="", help="Optional output path for JSON topology report")
    args = ap.parse_args(argv)

    if args.strict_joints and not args.landmarks:
        ap.error("--strict-joints requires --landmarks <json>")

    landmarks = load_biped_landmarks(args.landmarks) if args.landmarks else None

    in_p = Path(args.in_path)
    if in_p.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(in_p))
    elif in_p.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_p))
    else:
        raise ValueError(f"Unsupported input format: {in_p.suffix}")

    allow = {s.strip() for s in args.mesh.split(",") if s.strip()}
    scene_meshes = sorted(
        (
            o
            for o in bpy.context.scene.objects
            if o.type == "MESH" and not o.hide_render and not o.hide_viewport and not o.hide_get()
        ),
        key=lambda o: o.name,
    )
    targets = [o for o in scene_meshes if not allow or o.name in allow]
    if allow:
        found = {o.name for o in targets}
        missing = sorted(allow - found)
        if missing:
            raise RuntimeError(f"Requested --mesh object(s) not found or hidden in {in_p}: {missing}")
    if not targets:
        raise RuntimeError(f"No matching visible meshes found in {in_p}")

    results = []
    failures: list[str] = []
    for obj in targets:
        rep = audit_mesh_topology(obj)
        joint_tag = ""
        if landmarks is not None:
            verts_world = [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]
            edges_idx = [(e.vertices[0], e.vertices[1]) for e in obj.data.edges]
            jrep = audit_biped_joint_topology(verts_world, edges_idx, landmarks)
            rep["joint_audit"] = jrep
            joint_tag = f" | joints={jrep['status']}({len(jrep['failures'])} warn)"
            if args.strict_joints and jrep["failures"]:
                for jf in jrep["failures"]:
                    failures.append(f"{rep['mesh']}: {jf}")

        results.append(rep)
        print(
            f"[TOPO] {rep['mesh']:24s} | watertight={'YES' if rep['is_watertight'] else 'NO ':3s} | "
            f"loops={rep['boundary_loops']:2d} | b_edges={rep['boundary_edges']:4d} | "
            f"non_man={rep['non_manifold_edges']:3d} | quad={rep['quad_ratio_pct']:5.1f}% | "
            f"comps={rep['connected_components']}{joint_tag}",
            flush=True,
        )
        if rep["non_manifold_edges"] > args.max_non_manifold:
            failures.append(f"{rep['mesh']}: non_manifold_edges={rep['non_manifold_edges']} > {args.max_non_manifold}")
        if args.expect_watertight and not rep["is_watertight"]:
            failures.append(
                f"{rep['mesh']}: not watertight (boundary_edges={rep['boundary_edges']}, "
                f"non_manifold={rep['non_manifold_edges']}, loose={rep['loose_verts']}, "
                f"degenerate_faces={rep['degenerate_faces']})"
            )
        if args.max_boundary_loops is not None and rep["boundary_loops"] > args.max_boundary_loops:
            failures.append(f"{rep['mesh']}: boundary_loops={rep['boundary_loops']} > {args.max_boundary_loops}")

    summary = {"input": str(in_p), "meshes": results, "failures": failures, "status": "PASS" if not failures else "FAIL"}
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"TOPO_AUDIT_REPORT={out_p}", flush=True)

    if failures:
        print("Topology audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)
    print("BYORIG_TOPO_AUDIT=PASS", flush=True)


if __name__ == "__main__":
    main()
